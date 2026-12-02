"""Shared helpers for strict transaction version functional tests."""
import json
import re
import time

from test_framework.messages import (
    COIN, compact_size, dsha, mine_and_submit_block, parse_tx, push_data,
    script_num, serialize_tx,
)
from test_framework.test_node import RPCError

FEE = 100_000
VALUE = 50_000_000
OP_RETURN_DATA = b'\x00\x6a' + push_data(b'mvc-strict-version-test')
OP_2DROP_TRUE = b'\x6d\x51'
OP_TRUE = b'\x51'
SKIP_ALL = ['DERSIG', 'MINIMALDATA', 'NULLDUMMY', 'DISCOURAGE_UPGRADABLE_NOPS', 'CLEANSTACK']


def check(name, condition, detail=''):
    if not condition:
        raise AssertionError(f'{name} failed' + (f': {detail}' if detail else ''))
    print(f'PASS {name}', flush=True)


def txid_of(node, tx_hex):
    return node.rpc('decoderawtransaction', tx_hex)['txid']


def p2pk(pubkey_hex):
    return push_data(bytes.fromhex(pubkey_hex)) + b'\xac'


def out_utxo(txid, vout, value, script, key=None):
    utxo = {'txid': txid, 'vout': vout, 'value': value, 'script': script}
    if key:
        utxo['key'] = key
    return utxo


def mk(node, keys, version, inputs, outputs, locktime=0, seq=0xffffffff, scriptsigs=None, patch=None):
    tx = {
        'version': version,
        'vin': [{'txid': u['txid'], 'vout': u['vout'], 'script': b'', 'seq': seq} for u in inputs],
        'vout': [{'value': value, 'script': script} for value, script in outputs],
        'locktime': locktime,
    }
    need_sign = [i for i, u in enumerate(inputs) if u.get('key') and (scriptsigs is None or scriptsigs[i] is None)]
    if need_sign:
        prevtxs = [
            {
                'txid': u['txid'],
                'vout': u['vout'],
                'scriptPubKey': u['script'].hex() if isinstance(u['script'], bytes) else u['script'],
                'amount': u['value'] / COIN,
            }
            for u in inputs
        ]
        wifs = sorted({keys[inputs[i]['key']]['wif'] for i in need_sign})
        result = node.rpc('signrawtransaction', serialize_tx(tx).hex(), prevtxs, wifs)
        signed = parse_tx(result['hex'])
        for i in need_sign:
            if not signed['vin'][i]['script']:
                raise RuntimeError(f'input {i} not signed: {result.get("errors")}')
            tx['vin'][i]['script'] = signed['vin'][i]['script']
    if scriptsigs:
        for i, script_sig in enumerate(scriptsigs):
            if script_sig is not None:
                tx['vin'][i]['script'] = script_sig
    if patch:
        tx['vin'][0]['script'] = patch(tx['vin'][0]['script'])
    tx_hex = serialize_tx(tx).hex()
    return {'hex': tx_hex, 'txid': txid_of(node, tx_hex), 'tx': tx}


def template_scriptsig(node, keys, utxo):
    tx = mk(node, keys, 1, [utxo], [(utxo['value'] - FEE, keys['K1']['spk_bytes'])])
    return tx['tx']['vin'][0]['script']


def try_send(node, tx_hex, *args):
    try:
        return {'accepted': True, 'result': node.rpc('sendrawtransaction', tx_hex, *args)}
    except RPCError as exc:
        return {'accepted': False, 'code': exc.code, 'message': exc.message}


def mempool(node):
    return set(node.rpc('getrawmempool'))


def nonfinal(node):
    try:
        return set(node.rpc('getrawnonfinalmempool'))
    except RPCError:
        return set()


def sf_status(node):
    forks = node.rpc('getblockchaininfo').get('softforks', [])
    for fork in forks:
        if fork.get('id') == 'stricttxversion':
            return fork['reject']['status']
    return None


def grep_log(node, pattern, since_line=0):
    lines = node.read_debug_log().splitlines()[since_line:]
    return [line for line in lines if re.search(pattern, line)]


def log_len(node):
    return len(node.read_debug_log().splitlines())


def wait_for(predicate, timeout=30, interval=0.2):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if predicate():
                return True
        except Exception:
            pass
        time.sleep(interval)
    return False


def mine(node, tx_hexes, coinbase_spk, **kwargs):
    return mine_and_submit_block(node, tx_hexes, coinbase_spk, **kwargs)


def setup_chain(node, setup_height=102):
    """Create the same mixed UTXO set as the reference scenarios on regtest."""
    keys = {}
    for name in ('K1', 'K2'):
        address = node.rpc('getnewaddress')
        info = node.rpc('validateaddress', address)
        keys[name] = {
            'addr': address,
            'wif': node.rpc('dumpprivkey', address),
            'spk': info['scriptPubKey'],
            'spk_bytes': bytes.fromhex(info['scriptPubKey']),
            'pubkey': info.get('pubkey'),
        }
    node.rpc('generatetoaddress', 101, keys['K1']['addr'])
    spk1 = keys['K1']['spk_bytes']
    coinbase1 = node.rpc('getblock', node.rpc('getblockhash', 1))['tx'][0]

    tx1 = {'version': 1, 'vin': [{'txid': coinbase1, 'vout': 0, 'script': b''}],
           'vout': [{'value': 2_499_900_000, 'script': spk1}, {'value': 2_499_900_000, 'script': spk1}],
           'locktime': 0}
    prev = {'txid': coinbase1, 'vout': 0, 'script': spk1, 'value': 50 * COIN, 'key': 'K1'}
    tx1_signed = mk(node, keys, 1, [prev], [(o['value'], o['script']) for o in tx1['vout']])
    tx1_id = tx1_signed['txid']

    outputs2 = [(VALUE, spk1) for _ in range(30)] + [(VALUE, OP_2DROP_TRUE) for _ in range(8)]
    change2 = 2_499_900_000 - sum(v for v, _ in outputs2) - 300_000
    outputs2.append((change2, spk1))
    tx2 = mk(node, keys, 10, [out_utxo(tx1_id, 0, 2_499_900_000, spk1, 'K1')], outputs2)
    tx2_id = tx2['txid']

    outputs3 = [(VALUE, keys['K2']['spk_bytes']) for _ in range(20)]
    change3 = 2_499_900_000 - sum(v for v, _ in outputs3) - 300_000
    outputs3.append((change3, spk1))
    tx3 = mk(node, keys, 2, [out_utxo(tx1_id, 1, 2_499_900_000, spk1, 'K1')], outputs3)
    tx3_id = tx3['txid']

    for tx in (tx1_signed, tx2, tx3):
        result = try_send(node, tx['hex'], False, True)
        if not result['accepted']:
            raise RuntimeError(f'setup transaction rejected: {result}')
    node.rpc('generatetoaddress', 1, keys['K1']['addr'])
    if node.rpc('getblockcount') != setup_height:
        raise RuntimeError(f'unexpected setup height {node.rpc("getblockcount")}')

    utxos = {
        'p2pkh': [out_utxo(tx2_id, i, VALUE, spk1, 'K1') for i in range(30)] +
                 [out_utxo(tx3_id, i, VALUE, keys['K2']['spk_bytes'], 'K2') for i in range(20)],
        'op2drop': [out_utxo(tx2_id, 30 + i, VALUE, OP_2DROP_TRUE) for i in range(8)],
    }
    return keys, utxos


class Coins:
    def __init__(self, utxos):
        self.p2pkh = [dict(u) for u in utxos['p2pkh']]
        self.op2drop = [dict(u) for u in utxos['op2drop']]

    def take(self):
        return self.p2pkh.pop(0)

    def take_op2drop(self):
        return self.op2drop.pop(0)


def dump_state(node):
    chain = node.rpc('getblockchaininfo')
    return json.dumps({'blocks': chain.get('blocks'), 'headers': chain.get('headers'), 'tip': chain.get('bestblockhash')})
