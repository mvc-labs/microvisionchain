#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from strict_common import (Coins, FEE, OP_RETURN_DATA, VALUE, check, grep_log, log_len, mempool,
                           mine, mk, setup_chain, template_scriptsig, try_send, wait_for)
from test_framework.framework import MVCTestFramework, legacy_binary, run_test_main


class StrictTxVersionMixedNetworkTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 2
        self.activation_height = 105
        self.node_binaries = [self.mvcd, legacy_binary('0.2.1')]
        self.extra_args = [[f'-stricttxversionheight={self.activation_height}', '-checkmempool=1', '-debug=txnval'],
                           ['-debug=txnval']]

    def peer_on_new(self):
        peers = self.nodes[0].rpc('getpeerinfo')
        return peers[0] if len(peers) == 1 else None

    def relay_from_old(self, label, tx, accepted_on_new, reason=None, code=None, config=None):
        new, old = self.nodes
        mark = log_len(new)
        if config:
            result = old.rpc('sendrawtransactions', [{'hex': tx['hex'], 'config': config}])
            accepted = not result.get('invalid')
            details = result
        else:
            result = try_send(old, tx['hex'])
            accepted = result['accepted']
            details = result
        check(f'{label}: old node accepts the transaction', accepted, str(details))
        if accepted_on_new:
            check(f'{label}: relayed to and accepted by upgraded node',
                  wait_for(lambda: tx['txid'] in mempool(new), 20))
            return mark
        pattern = f'p2p: .*txn= {tx["txid"]} rejected'
        check(f'{label}: relayed to and rejected by upgraded node',
              wait_for(lambda: bool(grep_log(new, pattern, mark)), 20))
        lines = grep_log(new, pattern, mark)
        check(f'{label}: rejection reason/code is {reason}/{code}',
              lines and f'{reason} (code {code})' in lines[0] and tx['txid'] not in mempool(new), str(lines[:2]))
        return mark

    def assert_no_ban(self, label, peer_before, mark):
        new = self.nodes[0]
        misbehaving = grep_log(new, r'Misbehaving|BAN THRESHOLD', mark)
        peer = self.peer_on_new()
        check(f'{label}: old peer remains connected with banscore 0',
              peer is not None and peer['id'] == peer_before['id'] and peer.get('banscore', 0) == 0, str(peer))
        check(f'{label}: transaction relay causes no ban score', not misbehaving, str(misbehaving[:3]))

    def run_test(self):
        new, old = self.nodes
        h = self.activation_height
        keys, utxos = setup_chain(new)
        check('legacy node syncs the base chain', wait_for(lambda: old.rpc('getblockcount') == 102, 30))
        info_new, info_old = new.rpc('getblockchaininfo'), old.rpc('getblockchaininfo')
        peer = self.peer_on_new()
        check('new node sees one inbound non-whitelisted legacy peer with banscore 0',
              peer is not None and peer.get('inbound') and peer.get('banscore', 0) == 0 and not peer.get('whitelisted'), str(peer))
        check('legacy node exposes no stricttxversion fields',
              'stricttxversionheight' not in info_old and all(s.get('id') != 'stricttxversion' for s in info_old.get('softforks', [])))
        check('new node reports the activation height', info_new.get('stricttxversionheight') == h)

        coins = Coins(utxos)
        spk1, spk2 = keys['K1']['spk_bytes'], keys['K2']['spk_bytes']
        tmpl = template_scriptsig(old, keys, coins.p2pkh[-1])
        reason_out = 'bad-txns-legacy-version-non-p2pkh-output'

        # Pre-activation relay: old relay policy is looser, but upgraded policy rejects without punishing the peer.
        ta = mk(old, keys, 1, [coins.take()], [(VALUE - FEE, spk2)])
        self.relay_from_old('pre Ta v1 P2PKH', ta, True)
        tb = mk(old, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        mark = self.relay_from_old('pre Tb v2 OP_RETURN', tb, False, reason_out, 64)
        self.assert_no_ban('pre Tb', peer, mark)

        template = new.rpc('getblocktemplate')
        check('new node template for H-2 contains Ta', template['height'] == h - 2 and ta['txid'] in {t['txid'] for t in template['transactions']})
        result, bh_h2, _, _ = mine(new, [t['data'] for t in template['transactions']], spk1)
        check('new node mines block H-2', result is None and new.rpc('getbestblockhash') == bh_h2, repr(result))
        check('legacy node syncs upgraded node block H-2', wait_for(lambda: old.rpc('getbestblockhash') == bh_h2, 30))

        template = old.rpc('getblocktemplate')
        check('legacy template for H-1 contains Tb', template['height'] == h - 1 and tb['txid'] in {t['txid'] for t in template['transactions']})
        result, bh_h1, _, _ = mine(old, [t['data'] for t in template['transactions']], spk1, tag=b'-old')
        check('legacy node mines block H-1', result is None and old.rpc('getbestblockhash') == bh_h1, repr(result))
        check('new node accepts pre-activation legacy miner block H-1', wait_for(lambda: new.rpc('getbestblockhash') == bh_h1, 30))

        peer = self.peer_on_new()
        tc = mk(old, keys, 1, [coins.take()], [(VALUE - FEE, spk2)])
        self.relay_from_old('post Tc v1 P2PKH', tc, True)
        td1 = mk(old, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        td2 = mk(old, keys, 1, [coins.take_op2drop()], [(VALUE - FEE, spk1)], scriptsigs=[tmpl])
        td3 = mk(old, keys, 1, [coins.take()], [(VALUE - FEE, spk1)], patch=lambda s: b'\x51' + s)
        post_mark = log_len(new)
        self.relay_from_old('post Td1 v2 OP_RETURN', td1, False, reason_out, 16)
        self.relay_from_old('post Td2 spends OP_2DROP', td2, False, 'bad-txns-legacy-version-non-p2pkh-input', 16)
        self.relay_from_old('post Td3 scriptSig shape', td3, False, 'bad-txns-legacy-version-non-p2pkh-scriptsig', 16,
                            {'skipscriptflags': ['CLEANSTACK']})
        self.assert_no_ban('post Td1..Td3', peer, post_mark)

        # The legacy miner can confirm its own non-compliant transactions, but the upgraded node rejects the block.
        template = old.rpc('getblocktemplate')
        old_ids = {t['txid'] for t in template['transactions']}
        check('legacy activation template contains Tc and Td1..Td3',
              template['height'] == h and {tc['txid'], td1['txid'], td2['txid'], td3['txid']} <= old_ids, str(old_ids))
        block_mark = log_len(new)
        result, old_h, _, _ = mine(old, [t['data'] for t in template['transactions']], spk1, tag=b'-old')
        check('legacy node accepts its non-compliant activation block', result is None and old.rpc('getbestblockhash') == old_h, repr(result))
        check('upgraded node rejects the legacy activation block and stays at H-1',
              wait_for(lambda: {t['hash']: t['status'] for t in new.rpc('getchaintips')}.get(old_h) == 'invalid', 30)
              and new.rpc('getblockcount') == h - 1, str(new.rpc('getchaintips')))
        block_mark_lines = grep_log(new, r'Misbehaving|bad-txns-legacy-version', block_mark)
        check('legacy block rejection names the strict transaction rule', any('bad-txns-legacy-version' in line for line in block_mark_lines), str(block_mark_lines[-5:]))
        check('legacy block rejection does not raise a peer ban score', not any('Misbehaving' in line for line in block_mark_lines), str(block_mark_lines[-5:]))
        peer_after_block = self.peer_on_new()
        check('block rejection does not ban or disconnect the legacy peer', peer_after_block is not None and peer_after_block.get('banscore', 0) == 0, str(peer_after_block))

        template = new.rpc('getblocktemplate')
        new_ids = {t['txid'] for t in template['transactions']}
        check('upgraded activation template contains only Tc', template['height'] == h and new_ids == {tc['txid']}, str(new_ids))
        result, new_h, _, _ = mine(new, [t['data'] for t in template['transactions']], spk1)
        check('upgraded node mines compliant activation block', result is None and new.rpc('getbestblockhash') == new_h, repr(result))
        result, new_h1, _, _ = mine(new, [], spk1)
        check('upgraded node extends its chain to H+1', result is None and new.rpc('getbestblockhash') == new_h1, repr(result))
        check('legacy node reorganises onto the longer upgraded chain', wait_for(lambda: old.rpc('getbestblockhash') == new_h1, 60),
              f'old tip={old.rpc("getbestblockhash")}')
        old_tips = {t['hash']: t['status'] for t in old.rpc('getchaintips')}
        check('legacy node keeps its activation block only as a fork', old_tips.get(old_h) in ('valid-fork', 'valid-headers'), str(old_tips))
        check('Tc confirms in the upgraded activation block on both nodes',
              old.rpc('getrawtransaction', tc['txid'], 1).get('blockhash') == new_h and
              new.rpc('getrawtransaction', tc['txid'], 1).get('blockhash') == new_h)

        tf = mk(old, keys, 2, [coins.take()], [(0, OP_RETURN_DATA), (VALUE - FEE, spk1)])
        final_peer = self.peer_on_new()
        mark = self.relay_from_old('final Tf v2 OP_RETURN', tf, False, reason_out, 16)
        self.assert_no_ban('final Tf', final_peer, mark)


if __name__ == '__main__':
    run_test_main(StrictTxVersionMixedNetworkTest)
