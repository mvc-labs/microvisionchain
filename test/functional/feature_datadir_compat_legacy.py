#!/usr/bin/env python3
"""Regression test: one data directory, opened by one binary version
after the other.

v0.2.1 creates the regtest chain, the wallet, a legacy (v1) output and leaves
a legacy transaction in its mempool; v0.3.0 opens the same directory
(in-place upgrade), reads the chain, the UTXO set and mempool.dat, spends the
legacy output with a v10 transaction and leaves a v10 transaction in its
mempool; v0.2.1 opens it again (rollback), reads what v0.3.0 wrote, confirms
the v10 transaction and spends it with a v1 transaction; v0.3.0 opens it a
last time and spends the legacy output again.  Nothing in the repository
covers the in-place upgrade of an existing data directory, which every
operator of the current release does.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import (COIN, FEE, check, grep_log, log_len, mempool, mine, mk, out_utxo, try_send)
from test_framework.framework import MVCTestFramework, legacy_binary, run_test_main


class DatadirUpgradeTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.extra_args = [[]]

    @staticmethod
    def switch(node, binary, expect):
        node.stop()
        node.binary = binary
        node.start()
        version = node.rpc('getnetworkinfo')['subversion']
        check(f'v{expect} is running', expect in version, version)
        return version

    @staticmethod
    def state(node):
        info = node.rpc('gettxoutsetinfo')
        return {
            'hash': node.rpc('getbestblockhash'),
            'blocks': node.rpc('getblockcount'),
            'txouts': info['txouts'],
            'utxo_hash': info['hash_serialized'],
            'balance': node.rpc('getbalance'),
        }

    @staticmethod
    def read_state(node, label, previous):
        current = DatadirUpgradeTest.state(node)
        check(f'{label}: chain, UTXO set (incl. hash) and wallet are what the previous version left',
              current == previous, f'{previous} vs {current}')

    @staticmethod
    def build(node, keys, version, utxo):
        spk = keys['K1']['spk_bytes']
        tx = mk(node, keys, version, [utxo], [(utxo['value'] - FEE, spk)])
        sent = try_send(node, tx['hex'])
        check(f'v{version} transaction spending the previous output is accepted', sent['accepted'], str(sent))
        return tx, out_utxo(tx['txid'], 0, utxo['value'] - FEE, spk, 'K1')

    @classmethod
    def spend(cls, node, keys, version, utxo, blocks, parent_version):
        """Mine a transaction of the given version that spends utxo."""
        tx, out = cls.build(node, keys, version, utxo)
        spk = keys['K1']['spk_bytes']
        result, _, _, _ = mine(node, [tx['hex']], spk)
        node.rpc('generatetoaddress', blocks, keys['K1']['addr'])
        raw = node.rpc('getrawtransaction', tx['txid'], True)
        spent = raw['vin'][0]['txid'] == utxo['txid'] and raw['vin'][0]['vout'] == utxo['vout']
        check(f'v{version} transaction is mined and spends the v{parent_version} output',
              result is None and raw['blockhash'] is not None and raw['version'] == version
              and len(raw['vin']) == 1 and spent and parent_version != version,
              str((result, raw['version'], raw['vin'])))
        return out

    def run_test(self):
        node = self.nodes[0]
        old = legacy_binary('0.2.1')
        mark = log_len(node)

        # 1. v0.2.1 creates the chain, the wallet, a legacy (v1) output and a
        #    pending legacy transaction
        self.switch(node, old, '0.2.1')
        addr = node.rpc('getnewaddress')
        keys = {'K1': {'addr': addr, 'wif': node.rpc('dumpprivkey', addr),
                       'spk_bytes': bytes.fromhex(node.rpc('validateaddress', addr)['scriptPubKey'])}}
        spk = keys['K1']['spk_bytes']
        node.rpc('generatetoaddress', 20, addr)
        node.rpc('sendtoaddress', addr, 10)
        node.rpc('generatetoaddress', 1, addr)
        coin = next(u for u in node.rpc('listunspent', 1, 999)
                    if u['scriptPubKey'] == node.rpc('validateaddress', addr)['scriptPubKey'])
        first = out_utxo(coin['txid'], coin['vout'], int(round(coin['amount'] * COIN)), spk, 'K1')
        half = first['value'] // 2
        legacy = mk(node, keys, 1, [first], [(half, spk), (first['value'] - FEE - half, spk)])
        sent = try_send(node, legacy['hex'])
        check('v1 transaction with two P2PKH outputs is accepted', sent['accepted'], str(sent))
        mine(node, [legacy['hex']], spk)
        legacy_out = out_utxo(legacy['txid'], 0, half, spk, 'K1')
        other = out_utxo(legacy['txid'], 1, first['value'] - FEE - half, spk, 'K1')
        node.rpc('generatetoaddress', 4, addr)
        # stays in the mempool when the node is stopped
        pending, _ = self.build(node, keys, 1, other)
        written_by_old = self.state(node)
        check('v0.2.1: chain with a legacy output, a pending legacy transaction and a wallet balance',
              written_by_old['blocks'] == 26 and written_by_old['txouts'] > 26
              and written_by_old['balance'] > 0 and pending['txid'] in mempool(node), str(written_by_old))

        # 2. v0.3.0 opens the same directory
        self.switch(node, self.mvcd, '0.3.0')
        self.read_state(node, 'v0.3.0', written_by_old)
        check('v0.3.0 loads the pending legacy transaction from mempool.dat', pending['txid'] in mempool(node),
              str(mempool(node)))
        mine(node, [pending['hex']], spk)
        v10_out = self.spend(node, keys, 10, legacy_out, 2, 1)
        pending_v10, _ = self.build(node, keys, 10, v10_out)
        written_by_new = self.state(node)
        check('v0.3.0: v10 transaction left pending', pending_v10['txid'] in mempool(node))

        # 3. v0.2.1 again: rollback
        self.switch(node, old, '0.2.1')
        self.read_state(node, 'v0.2.1 (rollback)', written_by_new)
        check('v0.2.1 loads the pending v10 transaction from mempool.dat', pending_v10['txid'] in mempool(node),
              str(mempool(node)))
        result, _, _, _ = mine(node, [pending_v10['hex']], spk)
        check('v0.2.1 mines the pending v10 transaction', result is None, repr(result))
        v10_out = out_utxo(pending_v10['txid'], 0, v10_out['value'] - FEE, spk, 'K1')
        legacy_out = self.spend(node, keys, 1, v10_out, 3, 10)
        written_by_old_again = self.state(node)

        # 4. v0.3.0 a last time
        self.switch(node, self.mvcd, '0.3.0')
        self.read_state(node, 'v0.3.0 (again)', written_by_old_again)
        self.spend(node, keys, 10, legacy_out, 2, 1)

        errors = grep_log(node, r'Assertion|corrupt|Corrupt|Deserialisation Error|non-canonical|ERROR', mark)
        check('no assertion, corruption or deserialisation error in any of the four starts', not errors,
              str(errors[:3]))


if __name__ == '__main__':
    run_test_main(DatadirUpgradeTest)
