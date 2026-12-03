#!/usr/bin/env python3
"""Whitelist force-relay must not forward transactions rejected by the legacy-version rules."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import (Coins, FEE, OP_RETURN_DATA, VALUE, check, grep_log, log_len, mempool,
                           mk, setup_chain, sf_status, try_send)
from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.p2p import P2PTestPeer


class WhitelistRelayStrictTxTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.activation_height = 105
        self.base_args = [f'-stricttxversionheight={self.activation_height}', '-standalone',
                          '-whitelist=127.0.0.1', '-debug=txnval', '-debug=mempool']
        self.extra_args = [self.base_args]

    def relayed(self, node, tx):
        raw = bytes.fromhex(tx['hex'])
        inv_hash = bytes.fromhex(tx['txid'])[::-1]
        with P2PTestPeer(services=0x25) as sender, P2PTestPeer(services=0x25) as observer:
            sender.connect('127.0.0.1', node.p2pport)
            observer.connect('127.0.0.1', node.p2pport)
            time.sleep(1)
            mark = log_len(node)
            sender.send_message('tx', raw)
            time.sleep(3)
            relayed_tx = [p for p in observer.messages('tx') if p == raw]
            relayed_inv = [p for p in observer.messages('inv') if inv_hash in p]
            return bool(relayed_tx or relayed_inv), grep_log(node, r'Force relaying tx', mark)

    def run_test(self):
        node = self.nodes[0]
        keys, utxos = setup_chain(node)
        coins = Coins(utxos)
        spk1 = keys['K1']['spk_bytes']

        # Pre-activation this is a policy rejection because the strict policy
        # is enabled. It must not be force-relayed.
        bad_pre = mk(node, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        relayed, force_log = self.relayed(node, bad_pre)
        check('pre-activation legacy rejection is not relayed', not relayed and not force_log,
              f'relayed={relayed} log={force_log[:1]}')

        node.rpc('generatetoaddress', self.activation_height - node.rpc('getblockcount'), keys['K1']['addr'])
        check('strict rules active', sf_status(node) is True)
        bad_post = mk(node, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        res = try_send(node, bad_post['hex'])
        check('RPC submission of the legacy OP_RETURN transaction is rejected',
              not res['accepted'] and 'bad-txns-legacy-version' in res['message'], str(res))
        relayed, force_log = self.relayed(node, bad_post)
        check('post-activation legacy rejection is not relayed', not relayed and not force_log,
              f'relayed={relayed} log={force_log[:1]}')

        # Control: ordinary policy rejections retain the gateway behaviour.
        lowfee = mk(node, keys, 10, [coins.take()], [(VALUE - 1, spk1)])
        relayed, force_log = self.relayed(node, lowfee)
        check('ordinary policy rejection is still force-relayed', relayed and bool(force_log),
              f'relayed={relayed} log={force_log[:1]}')


if __name__ == '__main__':
    run_test_main(WhitelistRelayStrictTxTest)
