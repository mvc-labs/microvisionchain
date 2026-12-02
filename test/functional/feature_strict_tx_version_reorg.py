#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import (Coins, FEE, OP_RETURN_DATA, VALUE, check, mempool, mine, mk,
                           setup_chain, sf_status, template_scriptsig, try_send)
from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.messages import build_and_mine_block


class StrictTxVersionReorgTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.activation_height = 112
        self.extra_args = [[f'-stricttxversionheight={self.activation_height}', '-stricttxversionpolicy=0',
                            '-checkmempool=1', '-checkblockindex=1', '-safemodeminforklength=999999999', '-standalone']]

    def run_test(self):
        node = self.nodes[0]
        keys, utxos = setup_chain(node)
        h = self.activation_height
        node.rpc('generatetoaddress', h - 2 - node.rpc('getblockcount'), keys['K1']['addr'])
        check('chain positioned at H-2', node.rpc('getblockcount') == h - 2)
        coins = Coins(utxos)
        spk1, spk2 = keys['K1']['spk_bytes'], keys['K2']['spk_bytes']
        tmpl = template_scriptsig(node, keys, coins.p2pkh[-1])

        # Main chain: H-1 is the last block where non-compliant legacy transactions are valid.
        tb1 = mk(node, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        tb2 = mk(node, keys, 1, [coins.take_op2drop()], [(VALUE - FEE, spk1)], scriptsigs=[tmpl])
        tc = mk(node, keys, 10, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk2)])
        for tx in (tb1, tb2, tc):
            res = try_send(node, tx['hex'])
            check(f'{tx["txid"]} accepted before H-1', res['accepted'], str(res))
        res, bh_h1, _, _ = mine(node, [tb1['hex'], tb2['hex']], spk1)
        check('main block H-1 accepted', res is None and node.rpc('getblockcount') == h - 1, repr(res))
        check('compliant transaction survives activation cleanup', tc['txid'] in mempool(node))
        res, bh_h, _, _ = mine(node, [tc['hex']], spk1)
        check('main activation block H accepted', res is None and node.rpc('getbestblockhash') == bh_h, repr(res))
        check('strict activation active at tip H', sf_status(node) is True)

        # Invalidate/reconsider across the activation boundary.
        node.rpc('invalidateblock', bh_h)
        check('invalidateblock crosses back below activation', node.rpc('getblockcount') == h - 1 and sf_status(node) is False)
        check('activation transaction returns to mempool while H is invalid', tc['txid'] in mempool(node))
        node.rpc('reconsiderblock', bh_h)
        check('reconsiderblock restores activation tip', node.rpc('getbestblockhash') == bh_h and sf_status(node) is True)
        check('reconsidered activation block re-confirms its transaction', tc['txid'] not in mempool(node))

        parent = bh_h1
        parent_header = node.rpc('getblockheader', parent)

        # A longer branch is invalid because its activation-height block contains a non-compliant legacy transaction.
        badtx = mk(node, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        bad_hex, bad_h, _ = build_and_mine_block(node, [badtx['hex']], spk1, prev=parent, height=h)
        submit_bad = node.rpc('submitblock', bad_hex)
        fork_hashes = [bad_h]
        prev, height = bad_h, h
        for _ in range(1):
            height += 1
            child_hex, child_hash, _ = build_and_mine_block(node, [], spk1, prev=prev, height=height)
            node.rpc('submitblock', child_hex)
            fork_hashes.append(child_hash)
            prev = child_hash
        tips = {t['hash']: t['status'] for t in node.rpc('getchaintips')}

        check('invalid longer branch does not replace the valid activation chain', node.rpc('getbestblockhash') == bh_h, str(tips))
        check('invalid longer branch tip is marked invalid', tips.get(fork_hashes[-1]) == 'invalid', f'submit={submit_bad!r} tips={tips}')

        # A longer valid branch over the same fork point reorganises the node across activation.
        valid_hashes = []
        prev, height = bh_h1, h - 1
        for i in range(3):
            height += 1
            tx_hexes = []
            if height == h:
                tv = mk(node, keys, 10, [coins.take()], [(VALUE - FEE, spk2)])
                tx_hexes = [tv['hex']]
            branch_hex, branch_hash, _ = build_and_mine_block(node, tx_hexes, spk1, prev=prev, height=height)
            submit = node.rpc('submitblock', branch_hex)
            valid_hashes.append(branch_hash)
            prev = branch_hash
        check('valid longer branch reorganises across activation', node.rpc('getbestblockhash') == valid_hashes[-1],
              str(node.rpc('getchaintips')))
        check('reorganised chain has strict rules active', sf_status(node) is True)
        check('old activation block remains as a valid fork', {t['hash']: t['status'] for t in node.rpc('getchaintips')}.get(bh_h) in ('valid-fork', 'valid-headers'))
        log = node.read_debug_log()
        check('no assertion failure during cross-activation reorgs', 'Assertion failure' not in log and 'assertion' not in log.lower())


if __name__ == '__main__':
    run_test_main(StrictTxVersionReorgTest)
