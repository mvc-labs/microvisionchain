"""Small assertion and synchronization helpers."""
import time


def wait_until(predicate, timeout=30, interval=0.1, message=None):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return
        time.sleep(interval)
    raise AssertionError(message or f'predicate not true after {timeout} seconds')


def assert_equal(actual, expected, message=None):
    if actual != expected:
        raise AssertionError(message or f'expected {expected!r}, got {actual!r}')


def assert_raises_rpc_error(code, substring, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except Exception as exc:
        exc_code = getattr(exc, 'code', None)
        exc_message = getattr(exc, 'message', str(exc))
        if code is not None and exc_code != code:
            raise AssertionError(f'expected RPC code {code}, got {exc_code}: {exc_message}')
        if substring is not None and substring not in exc_message:
            raise AssertionError(f'expected RPC error containing {substring!r}, got {exc_message!r}')
        return exc
    raise AssertionError('expected RPC error, but call succeeded')


def peer_connected(node, address):
    return any(peer.get('addr') == address or peer.get('addrlocal') == address for peer in node.rpc('getpeerinfo'))


def connect_nodes(from_node, to_node):
    from_node.rpc('addnode', to_node.p2p_address, 'onetry')
    wait_until(lambda: any(peer.get('addr') == to_node.p2p_address for peer in from_node.rpc('getpeerinfo')),
               timeout=20,
               message=f'node{from_node.index} did not connect to node{to_node.index}')
    wait_until(lambda: len(to_node.rpc('getpeerinfo')) > 0,
               timeout=20,
               message=f'node{to_node.index} did not accept inbound connection')


def disconnect_nodes(from_node, to_node):
    try:
        from_node.rpc('disconnectnode', to_node.p2p_address)
    except Exception:
        pass
    wait_until(lambda: not any(peer.get('addr') == to_node.p2p_address for peer in from_node.rpc('getpeerinfo')),
               timeout=10,
               message=f'node{from_node.index} did not disconnect from node{to_node.index}')


def sync_blocks(nodes, timeout=30):
    wait_until(lambda: len({node.rpc('getbestblockhash') for node in nodes}) == 1,
               timeout=timeout,
               message='nodes did not synchronize blocks: ' + repr([node.rpc('getbestblockhash') for node in nodes]))


def sync_mempools(nodes, timeout=30):
    wait_until(lambda: len({tuple(sorted(node.rpc('getrawmempool'))) for node in nodes}) == 1,
               timeout=timeout,
               message='nodes did not synchronize mempools')


def count_matching_lines(path, needle):
    try:
        with open(path, errors='replace') as log_file:
            return sum(1 for line in log_file if needle in line)
    except FileNotFoundError:
        return 0
