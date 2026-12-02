#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import check
from test_framework.framework import MVCTestFramework, legacy_binary, run_test_main
from test_framework.util import sync_blocks


class LegacyInteropSmokeTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 3
        self.node_binaries = [self.mvcd, legacy_binary('0.2.1'), legacy_binary('0.2.0')]

    def run_test(self):
        versions = [node.rpc('getnetworkinfo')['subversion'] for node in self.nodes]
        print('subversions:', versions)
        check('one current, one 0.2.1 and one 0.2.0 node are running',
              'stricttxversionheight' in self.nodes[0].rpc('getblockchaininfo') and
              'stricttxversionheight' not in self.nodes[1].rpc('getblockchaininfo') and
              '0.2.1' in versions[1] and '0.2.0' in versions[2], str(versions))
        address = self.nodes[0].rpc('getnewaddress')
        self.nodes[0].rpc('generatetoaddress', 101, address)
        sync_blocks(self.nodes, timeout=60)
        check('legacy nodes sync the initial regtest chain', len({n.rpc('getblockcount') for n in self.nodes}) == 1)

        for index, node in enumerate(self.nodes):
            addr = node.rpc('getnewaddress')
            hashes = node.rpc('generatetoaddress', 1, addr)
            check(f'node{index} mines one block', len(hashes) == 1)
            sync_blocks(self.nodes, timeout=60)
            heights = [n.rpc('getblockcount') for n in self.nodes]
            check(f'all nodes sync after node{index} mines', heights == [102 + index] * 3, str(heights))
        check('all three nodes finish on the same tip',
              len({n.rpc('getbestblockhash') for n in self.nodes}) == 1)


if __name__ == '__main__':
    run_test_main(LegacyInteropSmokeTest)
