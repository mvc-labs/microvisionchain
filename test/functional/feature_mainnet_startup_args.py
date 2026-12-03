#!/usr/bin/env python3
"""Mainnet startup rejects strict-height overrides and accepts equivalent hex casing."""
import base64
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import urllib.request

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_framework.framework import MVCTestFramework, allocate_port, run_test_main


class MainnetStartupArgsTest(MVCTestFramework):
    def setup_network(self):
        pass

    def start_mainnet(self, extra):
        datadir = tempfile.mkdtemp(prefix='mvc-mainnet-args-')
        rpcport = allocate_port()
        user = secrets.token_hex(8)
        password = secrets.token_hex(16)
        args = [
            self.mvcd,
            f'-datadir={datadir}',
            '-server', '-daemon=0', '-connect=0', '-listen=0', '-dnsseed=0', '-discover=0', '-upnp=0',
            f'-rpcuser={user}', f'-rpcpassword={password}', f'-rpcport={rpcport}',
            '-rpcbind=127.0.0.1', '-rpcallowip=127.0.0.1',
        ] + extra
        out = open(os.path.join(datadir, 'stdout.log'), 'wb')
        proc = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT)
        proc._mvc_stdout = out
        return proc, datadir, rpcport, user, password

    @staticmethod
    def rpc(port, user, password, method):
        body = json.dumps({'method': method, 'params': []}).encode()
        auth = base64.b64encode(f'{user}:{password}'.encode()).decode()
        req = urllib.request.Request(f'http://127.0.0.1:{port}/', data=body,
                                     headers={'Authorization': 'Basic ' + auth})
        return json.loads(_OPENER.open(req, timeout=2).read())

    def wait_ready(self, proc, port, user, password):
        deadline = time.time() + 20
        while time.time() < deadline:
            if proc.poll() is not None:
                return False
            try:
                self.rpc(port, user, password, 'getblockcount')
                return True
            except Exception:
                time.sleep(0.2)
        return False

    def run_test(self):
        proc, _, _, _, _ = self.start_mainnet(['-stricttxversionheight=1'])
        assert proc.wait(timeout=15) != 0, 'mainnet accepted a strict activation override'

        uppercase_lock = 'FBB4F97162E02D3BE2C860C7F4DF5D860030B07F'
        proc, _, port, user, password = self.start_mainnet([
            f'-firstBlockGenesisLockScript={uppercase_lock}'
        ])
        try:
            assert self.wait_ready(proc, port, user, password), 'mainnet did not start with equivalent uppercase hex'
            assert self.rpc(port, user, password, 'getblockchaininfo')['result']['chain'] == 'main'
        finally:
            proc.terminate()
            proc.wait(timeout=15)


if __name__ == '__main__':
    run_test_main(MainnetStartupArgsTest)
