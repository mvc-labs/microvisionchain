#!/usr/bin/env python3
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.messages import build_and_mine_block
from test_framework.p2p import P2PTestPeer
from test_framework.util import wait_until


class BlockSyncStallAlertTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 1
        self.alert_file = os.path.join(self.tmpdir, 'stall-alert.txt')
        self.extra_args = [[
            '-blocksyncstallalert=1',
            '-blocksyncstallcheckinterval=2',
            f'-alertnotify=echo %s >> {self.alert_file}',
            '-disablesafemode=0',
            '-connect=0',
        ]]

    def run_test(self):
        A = self.nodes[0]
        A.rpc('generatetoaddress', 110, A.rpc('getnewaddress'))
        initial_height = A.rpc('getblockcount')
        first_height = initial_height + 1
        second_height = initial_height + 2
        assert A.rpc('getblockchaininfo')['sync_stalled'] is False

        script = bytes.fromhex(A.rpc('validateaddress', A.rpc('getnewaddress'))['scriptPubKey'])
        first_hex, first_hash, _ = build_and_mine_block(A, [], script)

        announcer = P2PTestPeer(services=0x24)
        listener = P2PTestPeer(services=0x24)
        try:
            announcer.connect('127.0.0.1', A.p2pport)
            announcer.send_headers(first_hex)
            wait_until(lambda: A.rpc('getblockchaininfo')['headers'] == first_height,
                       timeout=10, message='A did not record the first undeliverable header')
            announcer.wait_for_getdata(first_hash, timeout=10)

            # A now knows the first header, so the framework block builder can
            # use its header timestamp while constructing the consecutive child.
            second_hex, second_hash, _ = build_and_mine_block(A, [], script, prev=first_hash)
            announcer.send_headers(second_hex)
            wait_until(lambda: A.rpc('getblockchaininfo')['headers'] == second_height,
                       timeout=10, message='A did not record the second undeliverable header')
            assert A.rpc('getblockcount') == initial_height
            announcer.close()
            wait_until(lambda: len(A.rpc('getpeerinfo')) == 0, timeout=10,
                       message='unresponsive peer did not disconnect')

            listener.connect('127.0.0.1', A.p2pport)
            wait_until(lambda: len(A.rpc('getpeerinfo')) == 1, timeout=10,
                       message='rescue listener peer did not connect')

            base_time = int(time.time())
            mock_now = {'value': base_time}

            def advance_until_stalled():
                # Advance mocktime in repeated jumps. If the scheduler first
                # observes the stall only after one jump, the next jump still
                # carries that episode across the one-minute threshold.
                for _ in range(4):
                    mock_now['value'] += 120
                    A.rpc('setmocktime', mock_now['value'])
                    deadline = time.time() + 3
                    while time.time() < deadline:
                        if A.rpc('getblockchaininfo')['sync_stalled'] is True:
                            return
                        time.sleep(0.1)
                raise AssertionError('sync_stalled did not become true')

            first_message = f'Block sync stalled: best header {second_height}, tip {initial_height}'
            log_mark = len(A.read_debug_log().splitlines())
            advance_until_stalled()
            info = A.rpc('getblockchaininfo')
            assert info['stalled_since'] > 0, info
            assert first_message in A.rpc('getnetworkinfo')['warnings']
            listener.wait_for_message('getheaders', timeout=5)

            wait_until(lambda: os.path.exists(self.alert_file) and first_message in open(self.alert_file).read(),
                       timeout=5, message='alertnotify did not write the first stall message')
            lines = A.read_debug_log().splitlines()[log_mark:]
            assert any(first_message in line and 'rescue_getheaders_sent=1' in line for line in lines), lines[-20:]

            # These must not be rejected: the misc warning is statusbar-only.
            assert A.rpc('getblockcount') == info['blocks']
            assert len(A.rpc('getpeerinfo')) == 1
            assert isinstance(A.rpc('getwalletinfo'), dict)
            print('first stall alert, notification, rescue getheaders and RPC access: passed', flush=True)

            # Tip progress ends the active alert episode even though the second
            # header is still missing. submitblock cannot be used here because
            # the header index is already known and the RPC reports duplicate.
            recovery_mark = len(A.read_debug_log().splitlines())
            listener.send_block(first_hex)
            wait_until(lambda: A.rpc('getbestblockhash') == first_hash, timeout=10,
                       message='A did not connect the first delivered block')
            wait_until(lambda: A.rpc('getblockchaininfo')['sync_stalled'] is False,
                       timeout=12, message='sync_stalled did not clear after tip progress')
            recovered = A.rpc('getblockchaininfo')
            assert recovered['stalled_since'] == 0, recovered
            assert first_message not in A.rpc('getnetworkinfo')['warnings']
            lines = A.read_debug_log().splitlines()[recovery_mark:]
            assert any('Block sync stall recovered' in line for line in lines), lines[-20:]
            assert A.rpc('getblockchaininfo')['headers'] == second_height
            print('tip progress ended first episode while still behind: passed', flush=True)

            # The still-undeliverable second header starts a new episode. Its
            # alert must describe the advanced tip rather than the stale first tip.
            second_message = f'Block sync stalled: best header {second_height}, tip {first_height}'
            second_mark = len(A.read_debug_log().splitlines())
            advance_until_stalled()
            info = A.rpc('getblockchaininfo')
            assert info['sync_stalled'] is True, info
            assert info['stalled_since'] > 0, info
            assert second_message in A.rpc('getnetworkinfo')['warnings']
            lines = A.read_debug_log().splitlines()[second_mark:]
            assert any(second_message in line and 'rescue_getheaders_sent=1' in line for line in lines), lines[-20:]
            alert_text = open(self.alert_file).read()
            assert alert_text.count('Block sync stalled') >= 2, alert_text
            assert second_message in alert_text, alert_text
            print('new episode fired after tip progress with updated heights: passed', flush=True)

            recovery_mark = len(A.read_debug_log().splitlines())
            listener.send_block(second_hex)
            wait_until(lambda: A.rpc('getbestblockhash') == second_hash, timeout=10,
                       message='A did not connect the second delivered block')
            wait_until(lambda: A.rpc('getblockchaininfo')['sync_stalled'] is False,
                       timeout=12, message='sync_stalled did not clear after final delivery')
            recovered = A.rpc('getblockchaininfo')
            assert recovered['stalled_since'] == 0, recovered
            assert 'Block sync stalled' not in A.rpc('getnetworkinfo')['warnings']
            lines = A.read_debug_log().splitlines()[recovery_mark:]
            assert any('Block sync stall recovered' in line for line in lines), lines[-20:]
            print('final delivery cleared second stall episode: passed', flush=True)
        finally:
            announcer.close()
            listener.close()


if __name__ == '__main__':
    run_test_main(BlockSyncStallAlertTest)
