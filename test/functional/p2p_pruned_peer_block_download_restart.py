#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from repro_common import PrunedPeerReproBase
from test_framework.framework import run_test_main


class PrunedPeerBlockDownloadRestartTest(PrunedPeerReproBase):
    def run_test(self):
        _, tip_time = self.build_history(110)
        new_mocktime = tip_time + 25 * 60 * 60
        self.nodes[0].restart([
            '-allowblockdownloadfromclient=1',
            f'-mocktime={new_mocktime}',
        ])
        self.nodes[1].rpc('setmocktime', new_mocktime)
        self.wait_connected(timeout=60)
        block_hash = self.mine_one_on_b()
        self.assert_a_downloads_within_30s(block_hash, 'T-1b')


if __name__ == '__main__':
    run_test_main(PrunedPeerBlockDownloadRestartTest)
