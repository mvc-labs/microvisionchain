#!/usr/bin/env python3
"""Mining RPCs refuse templates while the active tip lags known headers."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.messages import COIN, block_header, compact_size, compact_target, dsha, make_coinbase_tx, merkle_root, serialize_tx
from test_framework.p2p import P2PTestPeer
from test_framework.test_node import RPCError
from test_framework.util import wait_until


def mine_empty_chain(prev_hash, prev_time, start_height, count, spk, bits=0x207fffff):
    blocks = []
    cur_hash = prev_hash
    cur_time = prev_time
    target = compact_target(bits)
    for idx in range(count):
        height = start_height + idx
        cb_hex = serialize_tx(make_coinbase_tx(height, spk, 50 * COIN, tag=b'-lag')).hex()
        merkle = merkle_root([dsha(bytes.fromhex(cb_hex))[::-1].hex()])
        cur_time += 1
        nonce = 0
        while True:
            header = block_header(0x20000000, cur_hash, merkle, cur_time, bits, nonce)
            h_hex = dsha(header)[::-1].hex()
            if int(h_hex, 16) <= target:
                break
            nonce += 1
        body = header + compact_size(1) + bytes.fromhex(cb_hex)
        blocks.append((h_hex, body))
        cur_hash = h_hex
    return blocks


def send_headers(peer, blocks):
    peer.send_message('headers', compact_size(len(blocks)) + b''.join(block[:80] + b'\x00' for _, block in blocks))


class MiningHeaderLagTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.extra_args = [['-connect=0']]

    def template_allowed(self):
        try:
            self.nodes[0].rpc('getblocktemplate')
            self.nodes[0].rpc('getminingcandidate')
            return True
        except RPCError as exc:
            if 'downloading blocks' in exc.message:
                return False
            raise

    def run_test(self):
        node = self.nodes[0]
        addr = node.rpc('getnewaddress')
        spk = bytes.fromhex(node.rpc('validateaddress', addr)['scriptPubKey'])
        node.rpc('generatetoaddress', 104, addr)
        tip = node.rpc('getbestblockhash')
        header = node.rpc('getblockheader', tip)
        blocks = mine_empty_chain(tip, header['time'], 105, 7, spk)

        peer = P2PTestPeer(services=0x25)
        try:
            peer.connect('127.0.0.1', node.p2pport)
            send_headers(peer, blocks[:6])
            wait_until(lambda: node.rpc('getblockchaininfo')['headers'] == 110, timeout=10)
            assert self.template_allowed(), 'lag of six blocks must still be served'

            send_headers(peer, blocks[6:])
            wait_until(lambda: node.rpc('getblockchaininfo')['headers'] == 111, timeout=10)
            wait_until(lambda: not self.template_allowed(), timeout=10)

            for _, block in blocks:
                peer.send_block(block.hex())
            wait_until(lambda: node.rpc('getblockcount') == 111, timeout=10)
            assert self.template_allowed(), 'templates must return after the bodies arrive'
        finally:
            peer.close()


if __name__ == '__main__':
    run_test_main(MiningHeaderLagTest)
