#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from repro_common import PrunedPeerReproBase
from test_framework.framework import run_test_main


class PrunedPeerBlockDownloadTest(PrunedPeerReproBase):
    def run_test(self):
        _, tip_time = self.build_history(110)

        control_mocktime = tip_time + 60
        self.nodes[0].rpc('setmocktime', control_mocktime)
        self.nodes[1].rpc('setmocktime', control_mocktime)
        self.wait_connected()
        control_hash = self.mine_one_on_b()
        self.assert_a_downloads_within_30s(control_hash, 'T-1 control phase')

        peer = self.nodes[0].rpc('getpeerinfo')[0]
        assert peer['limited'] is True
        assert peer['can_download_blocks'] is True
        assert peer['preferred_download'] is False
        print('T-1 N5 peer fields: passed', flush=True)

        tip_time = self.nodes[1].rpc('getblockheader', control_hash)['time']
        new_mocktime = tip_time + 201 * 60
        self.nodes[0].rpc('setmocktime', new_mocktime)
        self.nodes[1].rpc('setmocktime', new_mocktime)
        self.wait_connected()
        block_hash = self.mine_one_on_b()
        self.assert_a_downloads_within_30s(block_hash, 'T-1 stall phase')


if __name__ == '__main__':
    run_test_main(PrunedPeerBlockDownloadTest)
