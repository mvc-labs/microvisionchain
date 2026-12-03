#!/usr/bin/env python3
"""A peer that never answers a block request still triggers the stall alert."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.messages import build_and_mine_block
from test_framework.p2p import P2PTestPeer
from test_framework.util import wait_until


class BlockSyncStallInflightTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.alert_file = os.path.join(self.tmpdir, 'stall-alert.txt')
        self.extra_args = [[
            '-blocksyncstallalert=1', '-blocksyncstallcheckinterval=2',
            f'-alertnotify=echo %s >> {self.alert_file}', '-connect=0',
        ]]

    def run_test(self):
        node = self.nodes[0]
        node.rpc('generatetoaddress', 110, node.rpc('getnewaddress'))
        script = bytes.fromhex(node.rpc('validateaddress', node.rpc('getnewaddress'))['scriptPubKey'])
        block_hex, block_hash, _ = build_and_mine_block(node, [], script)
        peer = P2PTestPeer(services=0x24)
        try:
            peer.connect('127.0.0.1', node.p2pport)
            peer.send_headers(block_hex)
            peer.wait_for_getdata(block_hash, timeout=10)
            mocktime = int(time.time())
            stalled = False
            for _ in range(4):
                mocktime += 120
                node.rpc('setmocktime', mocktime)
                deadline = time.time() + 3
                while time.time() < deadline:
                    if node.rpc('getblockchaininfo')['sync_stalled']:
                        stalled = True
                        break
                    time.sleep(0.1)
                if stalled:
                    break
            assert stalled, 'in-flight but unanswered block did not trigger the stall alert'
            peer.wait_for_message('getheaders', timeout=5)
            assert os.path.exists(self.alert_file) and 'Block sync stalled' in open(self.alert_file).read()
        finally:
            peer.close()


if __name__ == '__main__':
    run_test_main(BlockSyncStallInflightTest)
