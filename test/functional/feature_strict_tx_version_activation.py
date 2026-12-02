#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import (Coins, FEE, OP_RETURN_DATA, OP_TRUE, VALUE, check, mempool, mine,
                           mk, nonfinal, out_utxo, setup_chain, sf_status, template_scriptsig,
                           try_send)
from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.messages import parse_tx


class StrictTxVersionActivationTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.activation_height = 110
        self.extra_args = [[f'-stricttxversionheight={self.activation_height}', '-stricttxversionpolicy=0', '-checkmempool=1', '-standalone']]

    def run_test(self):
        node = self.nodes[0]
        keys, utxos = setup_chain(node)
        h = self.activation_height
        node.rpc('generatetoaddress', h - 3 - node.rpc('getblockcount'), keys['K1']['addr'])
        check('chain positioned at H-3', node.rpc('getblockcount') == h - 3)
        coins = Coins(utxos)
        spk1, spk2 = keys['K1']['spk_bytes'], keys['K2']['spk_bytes']
        tmpl = template_scriptsig(node, keys, coins.p2pkh[-1])

        # H-2: a compliant legacy transaction is mined; two non-compliant legacy transactions remain for H-1.
        ta = mk(node, keys, 1, [coins.take()], [(VALUE // 2, spk1), (VALUE // 2 - FEE, spk2)])
        res = try_send(node, ta['hex'])
        check('Ta compliant v1 accepted pre-activation', res['accepted'], str(res))
        result, bh_h2, _, _ = mine(node, [ta['hex']], spk1)
        check('block H-2 accepted', result is None and node.rpc('getblockcount') == h - 2, repr(result))

        # H-1: the last pre-activation block may still carry non-compliant legacy transactions.
        # Transactions that would be invalid at H are accepted now and are cleaned out when H-1 connects.
        tb1 = mk(node, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        tb2 = mk(node, keys, 1, [coins.take_op2drop()], [(VALUE - FEE, spk1)], scriptsigs=[tmpl])
        tx_pending = mk(node, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        tx_nf = mk(node, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk2)], locktime=h, seq=1)
        txc = mk(node, keys, 10, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk2)])
        for name, tx in (('Tb1', tb1), ('Tb2', tb2), ('pending legacy', tx_pending),
                         ('non-final legacy', tx_nf), ('compliant v10', txc)):
            res = try_send(node, tx['hex'])
            check(f'{name} {tx["txid"]} accepted before H-1 connects', res['accepted'], str(res))
        check('non-final pool contains the locktimed legacy transaction', tx_nf['txid'] in nonfinal(node))
        template = node.rpc('getblocktemplate')
        check('H-1 template contains the pre-activation mempool transactions',
              template['height'] == h - 1 and {tb1['txid'], tb2['txid'], tx_pending['txid'], txc['txid']} <= {t['txid'] for t in template['transactions']})
        result, bh_h1, _, _ = mine(node, [tb1['hex'], tb2['hex']], spk1)
        check('block H-1 accepted with the last non-compliant legacy transactions',
              result is None and node.rpc('getblockcount') == h - 1, repr(result))
        check('strict softfork still inactive at H-1', sf_status(node) is False)
        check('legacy mempool transaction removed by activation cleanup', tx_pending['txid'] not in mempool(node))
        check('legacy non-final transaction removed by activation cleanup', tx_nf['txid'] not in nonfinal(node))
        check('compliant v10 transaction survives activation cleanup', txc['txid'] in mempool(node))

        template = node.rpc('getblocktemplate')
        check('activation template holds exactly the compliant v10 transaction',
              template['height'] == h and {t['txid'] for t in template['transactions']} == {txc['txid']},
              str(template['transactions']))
        result, bh_h, txids, _ = mine(node, [t['data'] for t in template['transactions']], spk1)
        check('activation block H accepted', result is None and node.rpc('getbestblockhash') == bh_h, repr(result))
        check('strict softfork active at H', sf_status(node) is True)

        # Consensus rejection after activation, independent of standardness policy.
        td = mk(node, keys, 1, [coins.take_op2drop()], [(VALUE - FEE, spk1)], scriptsigs=[tmpl])
        res = try_send(node, td['hex'])
        check('post-activation legacy non-compliant transaction rejected as consensus-invalid',
              not res['accepted'] and res['code'] == -26 and res['message'].startswith('16: bad-txns-legacy-version'), str(res))
        te = mk(node, keys, 10, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        res = try_send(node, te['hex'])
        check('post-activation v10 non-P2PKH transaction remains valid', res['accepted'], str(res))

        template = node.rpc('getblocktemplate')
        valid_txs = [t['data'] for t in template['transactions']]
        result, valid_hash, _, valid_hex = mine(node, valid_txs, spk1)
        check('valid post-activation submitblock accepted', result is None and node.rpc('getbestblockhash') == valid_hash, repr(result))

        tip_before_bad = node.rpc('getbestblockhash')
        bad_cases = [
            ('output', mk(node, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)]),
             'bad-txns-legacy-version-non-p2pkh-output'),
            ('input', mk(node, keys, 1, [coins.take_op2drop()], [(VALUE - FEE, spk1)], scriptsigs=[tmpl]),
             'bad-txns-legacy-version-non-p2pkh-input'),
            ('scriptSig', mk(node, keys, 1, [coins.take()], [(VALUE - FEE, spk1)], patch=lambda s: b'\x51' + s),
             'bad-txns-legacy-version-non-p2pkh-scriptsig'),
        ]
        for label, bad, reason in bad_cases:
            result, bad_hash, _, _ = mine(node, [bad['hex']], spk1)
            tips = {t['hash']: t['status'] for t in node.rpc('getchaintips')}
            check(f'post-activation block with legacy {label} rejected with {reason}',
                  result == reason and node.rpc('getbestblockhash') == tip_before_bad and tips.get(bad_hash) == 'invalid',
                  f'submit={result!r} status={tips.get(bad_hash)}')

        address = node.rpc('getnewaddress')
        wallet_txid = node.rpc('sendtoaddress', address, 0.01)
        raw = node.rpc('getrawtransaction', wallet_txid)
        decoded = parse_tx(raw)
        check('wallet sendtoaddress creates version 10 after activation', decoded['version'] == 10, str(decoded['version']))
        node.restart([f'-stricttxversionheight={h}', '-stricttxversionpolicy=0', '-checkmempool=1', '-standalone'])
        check('wallet transaction survives restart', node.rpc('getrawtransaction', wallet_txid) == raw)


if __name__ == '__main__':
    run_test_main(StrictTxVersionActivationTest)
