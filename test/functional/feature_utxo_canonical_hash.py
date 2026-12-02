#!/usr/bin/env python3
import os
import sys
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.messages import (COIN, build_and_mine_block, compact_size, dsha,
                                     p2pkh_from_pubkey_hash, push_data,
                                     serialize_tx, sign_transaction)
from test_framework.util import connect_nodes, sync_blocks, wait_until

BLACKHOLE_SCRIPT = p2pkh_from_pubkey_hash(b'\x00' * 20)
TAG = b'MVC-UTXO-CANONICAL-V1'


def amount_decimal(value):
    return int((Decimal(str(value)) * COIN).to_integral_value())


def serialize_varint(n):
    tmp = []
    while True:
        tmp.append((n & 0x7f) | (0x80 if tmp else 0))
        if n <= 0x7f:
            break
        n = (n >> 7) - 1
    return bytes(reversed(tmp))


def reference_utxo_hash(node):
    utxos = {}
    tip = node.rpc('getblockcount')
    for height in range(tip + 1):
        block_hash = node.rpc('getblockhash', height)
        block = node.rpc('getblock', block_hash, 2)
        for tx_index, tx in enumerate(block['tx']):
            coinbase = tx_index == 0
            if not coinbase:
                for txin in tx['vin']:
                    utxos.pop((txin['txid'], txin['vout']), None)
            txid = tx['txid']
            for n, out in enumerate(tx['vout']):
                script = bytes.fromhex(out['scriptPubKey']['hex'])
                # The genesis coinbase and provably unspendable OP_FALSE
                # OP_RETURN outputs never enter the coins database.
                if height == 0 or (len(script) > 1 and script[0] == 0 and script[1] == 0x6a):
                    continue
                utxos[(txid, n)] = {
                    'height': height,
                    'coinbase': coinbase,
                    'amount': amount_decimal(out['value']),
                    'script': script,
                }

    payload = TAG
    counted = 0
    excluded = 0
    total = 0
    for (txid, n), coin in sorted(utxos.items(), key=lambda item: (bytes.fromhex(item[0][0])[::-1], serialize_varint(item[0][1]))):
        script = coin['script']
        if script == BLACKHOLE_SCRIPT:
            excluded += 1
            continue
        payload += bytes.fromhex(txid)[::-1]
        payload += n.to_bytes(4, 'little')
        payload += ((coin['height'] << 1) | int(coin['coinbase'])).to_bytes(4, 'little')
        payload += coin['amount'].to_bytes(8, 'little', signed=True)
        payload += compact_size(len(script)) + script
        counted += 1
        total += coin['amount']
    return dsha(payload)[::-1].hex(), counted, excluded, total, len(utxos)


class UTXOCanonicalHashTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.extra_args = [[], ['-cacheBlockHoleAddress=0']]

    def setup_network(self):
        self.setup_nodes()
        connect_nodes(self.nodes[1], self.nodes[0])

    def mine_tx_block(self, node, tx_hexes, tag):
        script = bytes.fromhex(node.rpc('validateaddress', node.rpc('getnewaddress'))['scriptPubKey'])
        block_hex, block_hash, _ = build_and_mine_block(node, tx_hexes, script, tag=tag)
        result = node.rpc('submitblock', block_hex)
        assert result is None, result
        sync_blocks(self.nodes, timeout=30)
        return block_hash

    def run_test(self):
        A, B = self.nodes
        addr = A.rpc('getnewaddress')
        wif = A.rpc('dumpprivkey', addr)
        A.rpc('generatetoaddress', 105, addr)
        sync_blocks(self.nodes, timeout=60)

        first_block = A.rpc('getblock', A.rpc('getblockhash', 1), 2)
        coinbase_txid = first_block['tx'][0]['txid']
        prev_script = bytes.fromhex(A.rpc('validateaddress', addr)['scriptPubKey'])
        out1 = A.rpc('getnewaddress')
        wif1 = A.rpc('dumpprivkey', out1)
        out1_script = bytes.fromhex(A.rpc('validateaddress', out1)['scriptPubKey'])
        large_script = push_data(b'x' * 10000)
        opreturn_script = b'\x00\x6a' + push_data(b'canonical-test')

        tx1 = {
            'version': 10,
            'vin': [{'txid': coinbase_txid, 'vout': 0, 'script': b'', 'seq': 0xffffffff}],
            'vout': [
                {'value': 2 * COIN, 'script': out1_script},
                {'value': COIN, 'script': large_script},
                {'value': 0, 'script': opreturn_script},
                {'value': COIN, 'script': BLACKHOLE_SCRIPT},
            ],
            'locktime': 0,
        }
        tx1_hex = sign_transaction(A, tx1, [{'txid': coinbase_txid, 'vout': 0, 'script': prev_script, 'value': 50 * COIN}], [wif])
        tx1_hash = self.mine_tx_block(A, [tx1_hex], b'canonical-1')
        tx1_txid = A.rpc('getblock', tx1_hash, 2)['tx'][1]['txid']

        before_hash, before_count, before_excluded, before_total, _ = reference_utxo_hash(A)
        before_rpc = B.rpc('gettxoutsetinfo', 'canonical_v1')
        assert before_rpc['canonical_hash'] == before_hash, (before_rpc, before_hash, before_count, before_excluded)
        assert before_rpc['txouts'] == before_count
        assert before_rpc['excluded_blackhole_txouts'] == before_excluded
        assert before_excluded >= 1
        print('independent canonical hash and counts match: passed', flush=True)

        tx2 = {
            'version': 10,
            'vin': [{'txid': A.rpc('getblock', tx1_hash, 2)['tx'][1]['txid'], 'vout': 0, 'script': b'', 'seq': 0xffffffff}],
            'vout': [{'value': COIN, 'script': prev_script}],
            'locktime': 0,
        }
        tx2_hex = sign_transaction(A, tx2, [{'txid': tx2['vin'][0]['txid'], 'vout': 0, 'script': out1_script, 'value': 2 * COIN}], [wif1])
        second_hash = self.mine_tx_block(A, [tx2_hex], b'canonical-2')

        after_hash, after_count, after_excluded, after_total, _ = reference_utxo_hash(A)
        rpc_a = A.rpc('gettxoutsetinfo', 'canonical_v1')
        rpc_b = B.rpc('gettxoutsetinfo', 'canonical_v1')
        assert rpc_b['canonical_hash'] == after_hash, (rpc_b, after_hash, after_count, after_excluded)
        assert rpc_b['txouts'] == after_count
        assert rpc_b['excluded_blackhole_txouts'] == after_excluded
        assert rpc_a['canonical_hash'] == rpc_b['canonical_hash']
        legacy_a = A.rpc('gettxoutsetinfo')
        legacy_b = B.rpc('gettxoutsetinfo')
        print(f"legacy hashes equal={legacy_a['hash_serialized'] == legacy_b['hash_serialized']}", flush=True)

        B.rpc('invalidateblock', second_hash)
        wait_until(lambda: B.rpc('gettxoutsetinfo', 'canonical_v1')['height'] == 106,
                   timeout=10, message='coins view did not finish disconnecting the second block')
        reorg_rpc = B.rpc('gettxoutsetinfo', 'canonical_v1')
        assert reorg_rpc['canonical_hash'] == before_hash, (reorg_rpc, before_hash)
        B.rpc('reconsiderblock', second_hash)
        wait_until(lambda: B.rpc('gettxoutsetinfo', 'canonical_v1')['height'] == 107,
                   timeout=10, message='coins view did not finish reconnecting the second block')
        assert B.rpc('gettxoutsetinfo', 'canonical_v1')['canonical_hash'] == after_hash
        print('cache-independence and reorg restoration: passed', flush=True)


if __name__ == '__main__':
    run_test_main(UTXOCanonicalHashTest)
