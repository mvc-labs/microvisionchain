#!/usr/bin/env python3
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from repro_common import PrunedPeerReproBase
from test_framework.framework import run_test_main

class PrunedPeerBlockDownloadDisabledTest(PrunedPeerReproBase):
    def node_a_extra_args(self):
        return ['-allowlimitedpeerblockdownload=0']

    def run_test(self):
        _, tip_time = self.build_history(110)
        mocktime = tip_time + 201 * 60
        self.nodes[0].rpc('setmocktime', mocktime)
        self.nodes[1].rpc('setmocktime', mocktime)
        self.wait_connected()
        block_hash = self.mine_one_on_b()
        import time
        deadline = time.time() + 30
        while time.time() < deadline and self.nodes[0].rpc('getbestblockhash') != block_hash:
            time.sleep(0.2)
        assert self.nodes[0].rpc('getbestblockhash') != block_hash, 'A downloaded the block despite disabled limited-peer download'
        chain_a = self.nodes[0].rpc('getblockchaininfo')
        height_b = self.nodes[1].rpc('getblockcount')
        assert chain_a['headers'] == height_b, f'A did not even receive the header: {chain_a}'
        assert chain_a['blocks'] == height_b - 1, f'A unexpectedly connected a block: {chain_a}'
        request_lines = [line for line in self.nodes[0].read_debug_log().splitlines()
                         if block_hash in line and 'Requesting block' in line]
        assert not request_lines, f'A requested the block despite the switch: {request_lines[:3]}'
        print('switch-off stall: passed', flush=True)

if __name__ == '__main__':
    run_test_main(PrunedPeerBlockDownloadDisabledTest)
