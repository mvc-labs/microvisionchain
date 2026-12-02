#!/usr/bin/env python3
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from repro_common import PrunedPeerReproBase
from test_framework.framework import legacy_binary, run_test_main


class LegacyRestartControlTest(PrunedPeerReproBase):
    def node_a_binary(self):
        return legacy_binary('0.2.1')

    def run_test(self):
        _, tip_time = self.build_history(110)
        mocktime = tip_time + 25 * 60 * 60
        self.nodes[0].restart(self.nodes[0].extra_args + [f'-mocktime={mocktime}'])
        self.nodes[1].rpc('setmocktime', mocktime)
        self.wait_connected(timeout=60)

        block_hash = self.mine_one_on_b()
        deadline = time.time() + 30
        while time.time() < deadline and self.nodes[0].rpc('getbestblockhash') != block_hash:
            time.sleep(0.2)

        assert self.nodes[0].rpc('getbestblockhash') != block_hash, \
            'legacy restarted A unexpectedly downloaded the block'
        print('legacy 0.2.1 restart control still stalls: passed', flush=True)


if __name__ == '__main__':
    run_test_main(LegacyRestartControlTest)
