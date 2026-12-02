#!/usr/bin/env python3
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import (Coins, FEE, OP_RETURN_DATA, OP_TRUE, SKIP_ALL, VALUE, check,
                           mempool, mk, p2pk, setup_chain, template_scriptsig, try_send)
from test_framework.framework import MVCTestFramework, run_test_main


class StrictTxVersionPolicyTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.activation_height = 120
        self.extra_args = [[f'-stricttxversionheight={self.activation_height}']]

    def run_test(self):
        node = self.nodes[0]
        keys, utxos = setup_chain(node)
        info = node.rpc('getblockchaininfo')
        fork = [s for s in info['softforks'] if s['id'] == 'stricttxversion'][0]
        check('tip below activation and stricttxversion inactive',
              info['blocks'] == 102 and info['stricttxversionheight'] == self.activation_height and fork['reject']['status'] is False,
              json.dumps({'blocks': info['blocks'], 'height': info.get('stricttxversionheight')}))

        coins = Coins(utxos)
        spk1, spk2 = keys['K1']['spk_bytes'], keys['K2']['spk_bytes']
        tmpl = template_scriptsig(node, keys, coins.p2pkh[-1])
        rejected = []
        u = coins.take(); rejected.append(('R1 v=1 OP_FALSE OP_RETURN output', mk(node, keys, 1, [u], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)]), 'bad-txns-legacy-version-non-p2pkh-output'))
        u = coins.take(); rejected.append(('R2 v=2 OP_FALSE OP_RETURN output', mk(node, keys, 2, [u], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)]), 'bad-txns-legacy-version-non-p2pkh-output'))
        u = coins.take(); rejected.append(('R3 v=1 P2PK output', mk(node, keys, 1, [u], [(VALUE - FEE, p2pk(keys['K1']['pubkey']))]), 'bad-txns-legacy-version-non-p2pkh-output'))
        u = coins.take(); rejected.append(('R4 v=2 OP_TRUE output', mk(node, keys, 2, [u], [(1000, OP_TRUE), (VALUE - FEE - 1000, spk1)]), 'bad-txns-legacy-version-non-p2pkh-output'))
        u = coins.take_op2drop(); rejected.append(('R5 v=1 spends OP_2DROP OP_TRUE output', mk(node, keys, 1, [u], [(VALUE - FEE, spk1)], scriptsigs=[tmpl]), 'bad-txns-legacy-version-non-p2pkh-input'))
        u = coins.take(); rejected.append(('R6 v=1 OP_1-prefixed scriptSig', mk(node, keys, 1, [u], [(VALUE - FEE, spk1)], patch=lambda s: b'\x51' + s), 'bad-txns-legacy-version-non-p2pkh-scriptsig'))
        u = coins.take(); rejected.append(('R7 v=2 extra-push scriptSig', mk(node, keys, 2, [u], [(VALUE - FEE, spk1)], patch=lambda s: b'\x14' + b'\x11' * 20 + s), 'bad-txns-legacy-version-non-p2pkh-scriptsig'))

        cfg = {'skipscriptflags': SKIP_ALL, 'acceptnonstdoutputs': True}
        methods = [
            ('sendrawtransaction(hex)', lambda hx: try_send(node, hx)),
            ('sendrawtransaction(hex, true, true)', lambda hx: try_send(node, hx, True, True)),
            ('sendrawtransactions(per-tx config)', lambda hx: node.rpc('sendrawtransactions', [{'hex': hx, 'allowhighfees': True, 'dontcheckfee': True, 'config': cfg}])),
            ('sendrawtransactions(shared config)', lambda hx: node.rpc('sendrawtransactions', [{'hex': hx}], cfg)),
        ]
        for name, tx, reason in rejected:
            for method_name, fn in methods:
                res = fn(tx['hex'])
                if method_name.startswith('sendrawtransactions'):
                    invalid = res.get('invalid', [])
                    ok = len(invalid) == 1 and invalid[0]['txid'] == tx['txid'] and invalid[0]['reject_code'] == 64 and invalid[0]['reject_reason'] == reason
                else:
                    ok = not res['accepted'] and res['code'] == -26 and res['message'] == f'64: {reason}'
                check(f'{name} rejected via {method_name}', ok, json.dumps(res))

        accepted = []
        for variant in ('a', 'b'):
            u = coins.take(); accepted.append((f'A1{variant} v=1 strict P2PKH', mk(node, keys, 1, [u], [(VALUE // 2, spk1), (VALUE // 2 - FEE, spk2)])))
            u = coins.take(); accepted.append((f'A2{variant} v=2 strict P2PKH', mk(node, keys, 2, [u], [(VALUE - FEE, spk2)])))
            u = coins.take(); accepted.append((f'A3{variant} v=10 OP_RETURN + P2PKH', mk(node, keys, 10, [u], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])))
            u = coins.take_op2drop(); accepted.append((f'A4{variant} v=10 spends OP_2DROP', mk(node, keys, 10, [u], [(1000, OP_TRUE), (VALUE - FEE - 1000, spk1)], scriptsigs=[tmpl])))
            u = coins.take(); accepted.append((f'A5{variant} v=10 P2PK output', mk(node, keys, 10, [u], [(VALUE - FEE, p2pk(keys['K1']['pubkey']))])))
        for name, tx in accepted:
            if name[2] == 'a':
                res = try_send(node, tx['hex'])
                check(f'{name} accepted via sendrawtransaction', res['accepted'] and res['result'] == tx['txid'], json.dumps(res))
            else:
                res = node.rpc('sendrawtransactions', [{'hex': tx['hex'], 'config': cfg}])
                check(f'{name} accepted via sendrawtransactions', not res.get('invalid'), json.dumps(res))
        mp = mempool(node)
        check('mempool holds exactly the 10 accepted transactions', mp == {tx['txid'] for _, tx in accepted}, f'size={len(mp)}')
        check('no rejected transaction entered mempool', not (mp & {tx['txid'] for _, tx, _ in rejected}))

        node.restart([f'-stricttxversionheight={self.activation_height}', '-stricttxversionpolicy=0'])
        for name, tx, _ in rejected:
            if 'scriptSig' in name:
                res = node.rpc('sendrawtransactions', [{'hex': tx['hex'], 'config': {'skipscriptflags': ['CLEANSTACK']}}])
                check(f'control {name} accepted with policy=0', not res.get('invalid'), json.dumps(res))
            else:
                res = try_send(node, tx['hex'])
                check(f'control {name} accepted with policy=0', res['accepted'], json.dumps(res))


if __name__ == '__main__':
    run_test_main(StrictTxVersionPolicyTest)
