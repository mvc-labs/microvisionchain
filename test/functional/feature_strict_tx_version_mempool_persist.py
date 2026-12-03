#!/usr/bin/env python3
"""Regression test: a node that was down across the activation height
restarts with a persisted mempool that still holds a non-compliant legacy
transaction.

node0 is stopped at H-2 with the transaction in its mempool.  node1 mines H-1
and H meanwhile.  node0 restarts, reloads mempool.dat (its tip is still below
H, so the transaction is accepted again), syncs, crosses the activation height
and has to drop the transaction.  -checkmempool=1 enables the mempool
consistency assert.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import (Coins, OP_RETURN_DATA, VALUE, check, grep_log, log_len, mempool, mine, mk,
                           setup_chain, sf_status, try_send, wait_for)
from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.util import connect_nodes

FEE_SAT = 100_000


class PersistedMempoolCrossingTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.activation_height = 110
        args = [f'-stricttxversionheight={self.activation_height}', '-stricttxversionpolicy=0', '-checkmempool=1']
        self.extra_args = [args, args]

    def run_test(self):
        node0, node1 = self.nodes
        keys, utxos = setup_chain(node0)
        check('node1 synced the base chain', wait_for(lambda: node1.rpc('getblockcount') == 102, 30))
        h = self.activation_height
        node0.rpc('generatetoaddress', h - 2 - node0.rpc('getblockcount'), keys['K1']['addr'])
        check('both nodes at H-2', wait_for(lambda: node1.rpc('getblockcount') == h - 2, 30))
        coins = Coins(utxos)
        spk1 = keys['K1']['spk_bytes']

        tx_bad = mk(node0, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE_SAT, spk1)])
        res = try_send(node0, tx_bad['hex'])
        check('non-compliant legacy transaction accepted at H-2 (policy off)', res['accepted'], str(res))
        node0.stop()

        # node1 mines H-1 and H without the transaction
        result, bh_h1, _, _ = mine(node1, [], spk1)
        check('node1: block H-1 accepted', result is None, repr(result))
        result, bh_h, _, _ = mine(node1, [], spk1)
        check('node1: block H accepted', result is None and sf_status(node1) is True, repr(result))

        node0.start()
        mark = log_len(node0)
        check('node0 reloaded and re-accepted the legacy transaction below H',
              wait_for(lambda: tx_bad['txid'] in mempool(node0), 10), str(mempool(node0)))
        connect_nodes(node1, node0)
        check('node0 synced to node1', wait_for(lambda: node0.rpc('getbestblockhash') == bh_h, 60))
        check('strict rules active on node0', sf_status(node0) is True)
        check('legacy transaction removed from the reloaded mempool by the crossing', tx_bad['txid'] not in mempool(node0))
        check('no assertion on node0', not grep_log(node0, r'Assertion|assertion', mark))
        template = node0.rpc('getblocktemplate')
        check('node0 builds a template for H+1 without the legacy transaction',
              template['height'] == h + 1 and tx_bad['txid'] not in {t['txid'] for t in template['transactions']})


if __name__ == '__main__':
    run_test_main(PersistedMempoolCrossingTest)
