#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from repro_common import PrunedPeerReproBase
from test_framework.framework import run_test_main
from test_framework.test_node import RPCError


class MiningAfterLongGapRestartTest(PrunedPeerReproBase):
    def run_test(self):
        node_a, node_b = self.nodes
        _, tip_time = self.build_history(110)
        new_mocktime = tip_time + 25 * 60 * 60
        node_b.restart([
            '-prune=550',
            f'-connect={node_a.p2p_address}',
            f'-mocktime={new_mocktime}',
        ])
        self.wait_connected(timeout=60)
        chain_b = node_b.rpc('getblockchaininfo')
        try:
            candidate = node_b.rpc('getminingcandidate')
        except RPCError as exc:
            raise AssertionError(
                'T-8: expected fixed node behaviour: getminingcandidate succeeds after a long-gap restart; '
                f'it failed with RPC error {exc.code}: {exc.message}; '
                f'B blocks={chain_b.get("blocks")} headers={chain_b.get("headers")} '
                f'bestblockhash={chain_b.get("bestblockhash")}')
        if not isinstance(candidate, dict):
            raise AssertionError('T-8: getminingcandidate returned an unexpected result')


if __name__ == '__main__':
    run_test_main(MiningAfterLongGapRestartTest)
