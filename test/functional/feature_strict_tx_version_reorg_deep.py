#!/usr/bin/env python3
"""Regression test: a reorg that drops the tip back below the activation
height and then crosses it again on a different branch.

The pre-activation policy is switched off (-stricttxversionpolicy=0), which is
the only configuration in which non-compliant legacy transactions can be in a
mempool.  -checkmempool=1 enables the mempool consistency assert, so a stale
transaction left behind by the cleanup would abort the node.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import (Coins, OP_2DROP_TRUE, OP_RETURN_DATA, VALUE, check, grep_log, log_len, mempool,
                           mine, mk, setup_chain, sf_status, template_scriptsig, try_send)
from test_framework.framework import MVCTestFramework, run_test_main

FEE_SAT = 100_000


class ReorgCrossingTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.activation_height = 110
        self.extra_args = [[f'-stricttxversionheight={self.activation_height}', '-stricttxversionpolicy=0',
                            '-checkmempool=1', '-standalone']]

    def run_test(self):
        node = self.nodes[0]
        keys, utxos = setup_chain(node)
        h = self.activation_height
        node.rpc('generatetoaddress', h - 2 - node.rpc('getblockcount'), keys['K1']['addr'])
        check('chain at H-2', node.rpc('getblockcount') == h - 2)
        coins = Coins(utxos)
        spk1, spk2 = keys['K1']['spk_bytes'], keys['K2']['spk_bytes']
        tmpl = template_scriptsig(node, keys, coins.p2pkh[-1])

        tb1 = mk(node, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE_SAT, spk1)])
        tb2 = mk(node, keys, 1, [coins.take_op2drop()], [(VALUE - FEE_SAT, spk1)], scriptsigs=[tmpl])
        for tx in (tb1, tb2):
            res = try_send(node, tx['hex'])
            check('non-compliant legacy transaction accepted before H-1', res['accepted'], str(res))
        result, bh_h1, _, _ = mine(node, [tb1['hex'], tb2['hex']], spk1)
        check('block H-1 accepted', result is None and node.rpc('getblockcount') == h - 1, repr(result))

        tc = mk(node, keys, 10, [coins.take()], [(VALUE - FEE_SAT, spk2)])
        res = try_send(node, tc['hex'])
        check('v10 transaction accepted at H-1', res['accepted'], str(res))
        result, bh_h, _, _ = mine(node, [tc['hex']], spk1)
        check('activation block H accepted', result is None and sf_status(node) is True, repr(result))

        # Drop back below the activation height: the legacy transactions of
        # block H-1 are valid again and return to the mempool.
        node.rpc('invalidateblock', bh_h)
        node.rpc('invalidateblock', bh_h1)
        check('tip is H-2 again', node.rpc('getblockcount') == h - 2 and sf_status(node) is False)
        check('legacy transactions of the disconnected block are back in the mempool',
              {tb1['txid'], tb2['txid'], tc['txid']} <= mempool(node), str(mempool(node)))
        template = node.rpc('getblocktemplate')
        check('template for H-1 contains them again', template['height'] == h - 1 and
              {tb1['txid'], tb2['txid'], tc['txid']} <= {t['txid'] for t in template['transactions']})

        # A different branch: H-1' and H' without the legacy transactions.
        mark = log_len(node)
        result, bh_h1_new, _, _ = mine(node, [], spk1)
        check('new block H-1 accepted', result is None and node.rpc('getblockcount') == h - 1, repr(result))
        check('crossing on the new branch removes the legacy transactions from the mempool',
              not ({tb1['txid'], tb2['txid']} & mempool(node)), str(mempool(node)))
        check('v10 transaction survives', tc['txid'] in mempool(node))
        template = node.rpc('getblocktemplate')
        check('template for H holds only the v10 transaction',
              template['height'] == h and {t['txid'] for t in template['transactions']} == {tc['txid']})
        result, bh_h_new, _, _ = mine(node, [tc['hex']], spk1)
        check('new activation block accepted', result is None and node.rpc('getbestblockhash') == bh_h_new, repr(result))
        check('no assertion during the reorg', not grep_log(node, r'Assertion|assertion', mark))
        check('node still answers RPC after the reorg', node.rpc('getblockcount') == h)


if __name__ == '__main__':
    run_test_main(ReorgCrossingTest)
