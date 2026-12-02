"""Transaction and script serialization helpers for functional tests."""
import hashlib
import struct

COIN = 100_000_000


def dsha(data):
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()


def compact_size(n):
    if n < 0xfd:
        return bytes([n])
    if n <= 0xffff:
        return b'\xfd' + struct.pack('<H', n)
    if n <= 0xffffffff:
        return b'\xfe' + struct.pack('<I', n)
    return b'\xff' + struct.pack('<Q', n)


def push_data(data):
    n = len(data)
    if n < 0x4c:
        return bytes([n]) + data
    if n <= 0xff:
        return b'\x4c' + bytes([n]) + data
    if n <= 0xffff:
        return b'\x4d' + struct.pack('<H', n) + data
    return b'\x4e' + struct.pack('<I', n) + data


def script_num(n):
    if n == 0:
        return b''
    out = bytearray()
    while n:
        out.append(n & 0xff)
        n >>= 8
    if out[-1] & 0x80:
        out.append(0)
    return bytes(out)


def serialize_tx(tx):
    out = struct.pack('<i', tx['version']) + compact_size(len(tx['vin']))
    for txin in tx['vin']:
        out += bytes.fromhex(txin['txid'])[::-1]
        out += struct.pack('<I', txin['vout'])
        out += compact_size(len(txin['script'])) + txin['script']
        out += struct.pack('<I', txin.get('seq', 0xffffffff))
    out += compact_size(len(tx['vout']))
    for txout in tx['vout']:
        out += struct.pack('<q', txout['value'])
        out += compact_size(len(txout['script'])) + txout['script']
    return out + struct.pack('<I', tx.get('locktime', 0))


def read_compact_size(buf, pos):
    value = buf[pos]
    if value < 0xfd:
        return value, pos + 1
    if value == 0xfd:
        return struct.unpack_from('<H', buf, pos + 1)[0], pos + 3
    if value == 0xfe:
        return struct.unpack_from('<I', buf, pos + 1)[0], pos + 5
    return struct.unpack_from('<Q', buf, pos + 1)[0], pos + 9


def parse_tx(hex_tx):
    buf = bytes.fromhex(hex_tx)
    pos = 0
    version = struct.unpack_from('<i', buf, pos)[0]
    pos += 4
    count, pos = read_compact_size(buf, pos)
    vin = []
    for _ in range(count):
        txid = buf[pos:pos + 32][::-1].hex()
        pos += 32
        vout = struct.unpack_from('<I', buf, pos)[0]
        pos += 4
        length, pos = read_compact_size(buf, pos)
        script = buf[pos:pos + length]
        pos += length
        seq = struct.unpack_from('<I', buf, pos)[0]
        pos += 4
        vin.append({'txid': txid, 'vout': vout, 'script': script, 'seq': seq})
    count, pos = read_compact_size(buf, pos)
    vout = []
    for _ in range(count):
        value = struct.unpack_from('<q', buf, pos)[0]
        pos += 8
        length, pos = read_compact_size(buf, pos)
        vout.append({'value': value, 'script': buf[pos:pos + length]})
        pos += length
    locktime = struct.unpack_from('<I', buf, pos)[0]
    pos += 4
    if pos != len(buf):
        raise ValueError('trailing transaction bytes')
    return {'version': version, 'vin': vin, 'vout': vout, 'locktime': locktime}


def p2pkh_from_pubkey_hash(pubkey_hash):
    return b'\x76\xa9\x14' + pubkey_hash + b'\x88\xac'


def txid_from_serialized(serialized):
    return dsha(serialized)[::-1].hex()


def sign_transaction(node, tx, prevs, wifs):
    """Sign a serialized transaction using the node's signrawtransaction RPC."""
    prevtxs = [
        {
            'txid': prev['txid'],
            'vout': prev['vout'],
            'scriptPubKey': prev['script'].hex(),
            'amount': prev['value'] / COIN,
        }
        for prev in prevs
    ]
    result = node.rpc('signrawtransaction', serialize_tx(tx).hex(), prevtxs, wifs)
    if not result.get('complete'):
        raise RuntimeError(f'signing incomplete: {result.get("errors")}')
    return result['hex']


def make_coinbase_tx(height, script_pubkey, value, version=1, tag=b''):
    script_sig = push_data(script_num(height)) + push_data(b'mvc-functional-test' + tag)
    return {
        'version': version,
        'vin': [{'txid': '00' * 32, 'vout': 0xffffffff, 'script': script_sig, 'seq': 0xffffffff}],
        'vout': [{'value': value, 'script': script_pubkey}],
        'locktime': 0,
    }


def merkle_root(txids_hex):
    layer = [bytes.fromhex(txid)[::-1] for txid in txids_hex]
    while len(layer) > 1:
        if len(layer) % 2:
            layer.append(layer[-1])
        layer = [dsha(layer[i] + layer[i + 1]) for i in range(0, len(layer), 2)]
    return layer[0]


def compact_target(bits):
    size = bits >> 24
    word = bits & 0x007fffff
    if size <= 3:
        return word >> (8 * (3 - size))
    return word << (8 * (size - 3))


def block_header(version, prev_hash, merkle, timestamp, bits, nonce):
    return (
        struct.pack('<i', version)
        + bytes.fromhex(prev_hash)[::-1]
        + merkle
        + struct.pack('<III', timestamp, bits, nonce)
    )


def build_and_mine_block(node, tx_hexes, coinbase_script_pubkey, coinbase_version=1,
                         coinbase_value=50 * COIN, tag=b'', prev=None, height=None,
                         bits=0x207fffff):
    """Build a regtest block and solve its easy proof of work."""
    if prev is None:
        prev = node.rpc('getbestblockhash')
    prev_header = node.rpc('getblockheader', prev)
    if height is None:
        height = prev_header['height'] + 1
    coinbase = serialize_tx(make_coinbase_tx(height, coinbase_script_pubkey, coinbase_value, coinbase_version, tag)).hex()
    tx_hexes = [coinbase] + list(tx_hexes)
    txids = [node.rpc('decoderawtransaction', tx_hex)['txid'] for tx_hex in tx_hexes]
    merkle = merkle_root(txids)
    timestamp = max(prev_header['time'] + 1, prev_header.get('mediantime', 0) + 1)
    target = compact_target(bits)
    nonce = 0
    while True:
        header = block_header(0x20000000, prev, merkle, timestamp, bits, nonce)
        block_hash = dsha(header)[::-1].hex()
        if int(block_hash, 16) <= target:
            break
        nonce += 1
        if nonce == 0xffffffff:
            timestamp += 1
            nonce = 0
    block = header + compact_size(len(tx_hexes)) + b''.join(bytes.fromhex(tx_hex) for tx_hex in tx_hexes)
    return block.hex(), block_hash, txids


def mine_and_submit_block(node, tx_hexes, coinbase_script_pubkey, **kwargs):
    block_hex, block_hash, txids = build_and_mine_block(node, tx_hexes, coinbase_script_pubkey, **kwargs)
    result = node.rpc('submitblock', block_hex)
    return result, block_hash, txids, block_hex
