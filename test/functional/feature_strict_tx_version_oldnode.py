#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import (Coins, FEE, OP_RETURN_DATA, VALUE, check, mine, mk, setup_chain,
                           template_scriptsig, try_send, wait_for)
from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.util import sync_blocks


class StrictTxVersionOldNodeTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.activation_height = 120
        self.extra_args = [[f'-stricttxversionheight={self.activation_height}'],
                           [f'-stricttxversionheight={self.activation_height}', '-stricttxversionpolicy=0']]

    def run_test(self):
        upgraded, old_policy = self.nodes
        keys, utxos = setup_chain(upgraded)
        sync_blocks(self.nodes)
        coins = Coins(utxos)
        tmpl = template_scriptsig(old_policy, keys, coins.p2pkh[-1])

        txa = mk(old_policy, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, keys['K1']['spk_bytes'])])
        txb = mk(old_policy, keys, 1, [coins.take_op2drop()], [(VALUE - FEE, keys['K1']['spk_bytes'])], scriptsigs=[tmpl])
        direct = try_send(upgraded, txa['hex'])
        check('upgraded node rejects the OP_RETURN transaction as non-standard before activation',
              not direct['accepted'] and direct['message'] == '64: bad-txns-legacy-version-non-p2pkh-output', str(direct))
        for tx in (txa, txb):
            res = try_send(old_policy, tx['hex'])
            check(f'old-policy node accepts {tx["txid"]}', res['accepted'], str(res))
        check('upgraded node mempool remains empty after relay',
              wait_for(lambda: not upgraded.rpc('getrawmempool'), 10))

        result = old_policy.rpc('getblocktemplate')
        txs = [t['data'] for t in result['transactions']]
        res, block_hash, txids, _ = mine(old_policy, txs, keys['K1']['spk_bytes'])
        check('old-policy node accepts its own non-strict block', res is None and old_policy.rpc('getbestblockhash') == block_hash, repr(res))
        check('upgraded node accepts and syncs the pre-activation block',
              wait_for(lambda: upgraded.rpc('getbestblockhash') == block_hash, 30))
        block = upgraded.rpc('getblock', block_hash)
        check('block contains both non-strict transactions', txa['txid'] in block['tx'] and txb['txid'] in block['tx'])
        tips = upgraded.rpc('getchaintips')
        check('upgraded node has only the active chain tip',
              all(t.get('status') == 'active' for t in tips), str(tips))
        check('no validation failure for the block in upgraded node log',
              'InvalidChainFound' not in upgraded.read_debug_log() and 'ERROR: ConnectBlock' not in upgraded.read_debug_log())


if __name__ == '__main__':
    run_test_main(StrictTxVersionOldNodeTest)
