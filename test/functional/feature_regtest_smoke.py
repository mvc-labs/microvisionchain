#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.util import assert_equal, sync_blocks


class RegtestSmokeTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 2

    def run_test(self):
        address0 = self.nodes[0].rpc('getnewaddress')
        self.nodes[0].rpc('generatetoaddress', 101, address0)
        sync_blocks(self.nodes)
        assert_equal(self.nodes[1].rpc('getblockcount'), 101)

        address1 = self.nodes[1].rpc('getnewaddress')
        txid = self.nodes[0].rpc('sendtoaddress', address1, 1.0)
        assert txid
        self.nodes[0].rpc('generatetoaddress', 1, address0)
        sync_blocks(self.nodes)
        assert_equal(self.nodes[0].rpc('getblockcount'), 102)
        assert_equal(self.nodes[1].rpc('getblockcount'), 102)

        for node in self.nodes:
            chain = node.rpc('getblockchaininfo')
            assert chain['sync_stalled'] is False, chain
            assert chain['stalled_since'] == 0, chain


if __name__ == '__main__':
    run_test_main(RegtestSmokeTest)
