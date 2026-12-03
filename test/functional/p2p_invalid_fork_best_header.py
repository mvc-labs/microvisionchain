#!/usr/bin/env python3
"""Rejected header chains must not leave the best-header height above the active tip."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import OP_RETURN_DATA, FEE, mk, setup_chain
from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.messages import (
    COIN, block_header, build_and_mine_block, compact_size, compact_target,
    dsha, make_coinbase_tx, merkle_root, serialize_tx,
)
from test_framework.p2p import P2PTestPeer
from test_framework.util import wait_until


def mine_header_chain(prev_hash, prev_time, start_height, count, spk, bits=0x207fffff):
    headers = []
    cur_hash = prev_hash
    cur_time = prev_time
    target = compact_target(bits)
    for idx in range(count):
        height = start_height + idx
        cb_hex = serialize_tx(make_coinbase_tx(height, spk, 50 * COIN, tag=b'-hdr')).hex()
        mr = merkle_root([dsha(bytes.fromhex(cb_hex))[::-1].hex()])
        cur_time += 1
        nonce = 0
        while True:
            hdr = block_header(0x20000000, cur_hash, mr, cur_time, bits, nonce)
            h_hex = dsha(hdr)[::-1].hex()
            if int(h_hex, 16) <= target:
                break
            nonce += 1
        headers.append(hdr)
        cur_hash = h_hex
    return headers


def send_headers_batch(peer, raw_headers):
    payload = compact_size(len(raw_headers)) + b''.join(h + b'\x00' for h in raw_headers)
    peer.send_message('headers', payload)


class InvalidForkBestHeaderTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.extra_args = [[
            '-stricttxversionheight=105',
            '-stricttxversionpolicy=0',
            '-blocksyncstallalert=1',
            '-blocksyncstallcheckinterval=2',
            '-connect=0',
        ]]

    def run_test(self):
        node = self.nodes[0]
        keys, utxos = setup_chain(node, setup_height=102)
        cb_spk = keys['K1']['spk_bytes']
        while node.rpc('getblockcount') < 104:
            node.rpc('generatetoaddress', 1, keys['K1']['addr'])
        assert node.rpc('getblockcount') == 104

        bad_tx = mk(node, keys, 1, [utxos['p2pkh'][0]],
                    [(utxos['p2pkh'][0]['value'] - FEE, keys['K1']['spk_bytes']),
                     (0, OP_RETURN_DATA)])
        b105_hex, b105_hash, _ = build_and_mine_block(node, [bad_tx['hex']], cb_spk, height=105)
        b105_time = int.from_bytes(bytes.fromhex(b105_hex)[68:72], 'little')
        extra_hdrs = mine_header_chain(b105_hash, b105_time, 106, 283, cb_spk)

        peer_full = P2PTestPeer(services=0x25)
        peer_lim = P2PTestPeer(services=0x424)
        try:
            peer_full.connect('127.0.0.1', node.p2pport)
            peer_lim.connect('127.0.0.1', node.p2pport)
            wait_until(lambda: len(node.rpc('getpeerinfo')) == 2, timeout=10)

            send_headers_batch(peer_full, [bytes.fromhex(b105_hex)[:80]] + extra_hdrs)
            wait_until(lambda: node.rpc('getblockchaininfo')['headers'] == 388, timeout=10)
            peer_full.wait_for_getdata(b105_hash, timeout=10)
            peer_full.send_block(b105_hex)
            wait_until(
                lambda: 'bad-txns-legacy-version-non-p2pkh-output' in node.read_debug_log(),
                timeout=10,
                message='node did not reject the activation block',
            )

            info = node.rpc('getblockchaininfo')
            assert info['blocks'] == 104, info
            assert info['headers'] == 104, info
            limited = [p for p in node.rpc('getpeerinfo') if p['limited']][0]
            assert limited['can_download_blocks'] is True, limited

            mock_t = int(time.time())
            for _ in range(4):
                mock_t += 120
                node.rpc('setmocktime', mock_t)
                time.sleep(0.2)
            stalled_info = node.rpc('getblockchaininfo')
            assert stalled_info['sync_stalled'] is False, stalled_info
            assert stalled_info['stalled_since'] == 0, stalled_info

            # A valid invalidation/reconsider cycle restores both heights without
            # waiting for another announcement.
            tip_hash = node.rpc('getbestblockhash')
            node.rpc('invalidateblock', tip_hash)
            assert node.rpc('getblockchaininfo')['blocks'] == 103
            node.rpc('reconsiderblock', tip_hash)
            wait_until(lambda: node.rpc('getblockchaininfo')['blocks'] == 104, timeout=10)
            restored = node.rpc('getblockchaininfo')
            assert restored['headers'] == 104, restored
        finally:
            peer_full.close()
            peer_lim.close()


if __name__ == '__main__':
    run_test_main(InvalidForkBestHeaderTest)
