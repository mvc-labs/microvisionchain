#!/usr/bin/env python3
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.messages import build_and_mine_block
from test_framework.p2p import P2PTestPeer
from test_framework.util import connect_nodes, disconnect_nodes, sync_blocks, wait_until


class LimitedPeerUnresponsiveTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.extra_args = [[], ['-prune=550']]

    def setup_network(self):
        self.setup_nodes()
        connect_nodes(self.nodes[1], self.nodes[0])

    def run_test(self):
        A, B = self.nodes
        A.rpc('generatetoaddress', 110, A.rpc('getnewaddress'))
        sync_blocks(self.nodes, timeout=60)
        disconnect_nodes(B, A)

        script = bytes.fromhex(A.rpc('validateaddress', A.rpc('getnewaddress'))['scriptPubKey'])
        block_hex, block_hash, _ = build_and_mine_block(A, [], script)
        result = B.rpc('submitblock', block_hex)
        assert result is None, f'B rejected the preloaded block: {result}'
        assert B.rpc('getbestblockhash') == block_hash
        assert A.rpc('getbestblockhash') != block_hash

        peer = P2PTestPeer(services=0x24)
        start = None
        try:
            peer.connect('127.0.0.1', A.p2pport)
            peer.send_headers(block_hex)
            wait_until(lambda: A.rpc('getblockchaininfo')['headers'] == A.rpc('getblockchaininfo')['blocks'] + 1,
                       timeout=10, message='A did not record the announced header')
            requested = peer.wait_for_getdata(block_hash, timeout=10)
            assert any(inv['type'] == 2 for inv in requested), requested
            assert A.process.poll() is None, 'A exited after the unresponsive peer announcement'

            start = time.time()
            connect_nodes(B, A)
            wait_until(lambda: A.rpc('getbestblockhash') == block_hash, timeout=50,
                       message='A did not eventually download the block from the real pruned peer')
            elapsed = time.time() - start
            log = A.read_debug_log()
            assert 'Triggering parallel block download' in log, 'expected the slow-fetch parallel-download path in the debug log'
            assert 'Timeout downloading block' not in log, 'the peer timeout fired before the slow-fetch parallel download'
            print(f'unresponsive peer recovered through slow-fetch parallel download after {elapsed:.1f}s: passed', flush=True)
        finally:
            peer.close()


if __name__ == '__main__':
    run_test_main(LimitedPeerUnresponsiveTest)
