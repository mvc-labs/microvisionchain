"""Node process and JSON-RPC handling for MVC functional tests."""
import base64
import json
import os
import secrets
import subprocess
import time
import urllib.error
import urllib.request

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class RPCError(Exception):
    def __init__(self, code, message):
        super().__init__(f'{code}: {message}')
        self.code = code
        self.message = message


class TestNode:
    def __init__(self, index, datadir, rpchost, rpcport, p2pport, binary, extra_args=None):
        self.index = index
        self.datadir = datadir
        self.rpchost = rpchost
        self.rpcport = rpcport
        self.p2pport = p2pport
        self.binary = binary
        self.extra_args = list(extra_args or [])
        self.rpcuser = secrets.token_hex(8)
        self.rpcpassword = secrets.token_hex(16)
        self.process = None
        self.stdout = None

    @property
    def p2p_address(self):
        return f'127.0.0.1:{self.p2pport}'

    def arguments(self):
        return [
            '-regtest',
            f'-datadir={self.datadir}',
            '-server',
            '-listen=1',
            '-dnsseed=0',
            '-discover=0',
            '-upnp=0',
            '-printtoconsole=0',
            '-logtimemicros',
            '-debug=net',
            '-disablesafemode=1',
            '-keypool=5',
            f'-rpcuser={self.rpcuser}',
            f'-rpcpassword={self.rpcpassword}',
            f'-rpcport={self.rpcport}',
            '-rpcbind=127.0.0.1',
            '-rpcallowip=127.0.0.1',
            f'-port={self.p2pport}',
        ] + self.extra_args

    def start(self):
        if self.process is not None and self.process.poll() is None:
            raise RuntimeError(f'node{self.index} is already running')
        os.makedirs(self.datadir, exist_ok=True)
        os.makedirs(os.path.dirname(self.stdout_path()), exist_ok=True)
        self.stdout = open(self.stdout_path(), 'ab')
        self.process = subprocess.Popen(
            [self.binary] + self.arguments(),
            stdout=self.stdout,
            stderr=subprocess.STDOUT,
        )
        self.wait_for_rpc()
        return self

    def wait_for_rpc(self, timeout=60):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(
                    f'node{self.index} exited with code {self.process.returncode}; see {self.stdout_path()}')
            try:
                self.rpc('getblockcount')
                return
            except RPCError as exc:
                if exc.code != -28:
                    raise
            except (ConnectionError, urllib.error.URLError, OSError):
                pass
            time.sleep(0.1)
        raise RuntimeError(f'node{self.index} RPC did not become ready')

    def rpc(self, method, *params):
        body = json.dumps({'jsonrpc': '1.0', 'id': 'mvc-test', 'method': method, 'params': list(params)}).encode()
        auth = base64.b64encode(f'{self.rpcuser}:{self.rpcpassword}'.encode()).decode()
        request = urllib.request.Request(
            f'http://{self.rpchost}:{self.rpcport}/',
            data=body,
            headers={'Authorization': 'Basic ' + auth, 'Content-Type': 'application/json'},
        )
        try:
            with _OPENER.open(request, timeout=30) as response:
                payload = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            data = exc.read()
            try:
                payload = json.loads(data)
            except Exception:
                raise RPCError(exc.code, data.decode(errors='replace'))
        if payload.get('error'):
            raise RPCError(payload['error']['code'], payload['error']['message'])
        return payload['result']

    def stop(self):
        if self.process is None:
            return
        if self.process.poll() is None:
            try:
                self.rpc('stop')
            except Exception:
                pass
            try:
                self.process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                self.process.terminate()
                try:
                    self.process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=10)
        if self.stdout is not None:
            self.stdout.close()
            self.stdout = None

    def restart(self, extra_args=None):
        self.stop()
        if extra_args is not None:
            self.extra_args = list(extra_args)
        self.start()

    def debug_log_path(self):
        return os.path.join(self.datadir, 'regtest', 'mvcd.log')

    def stdout_path(self):
        return os.path.join(self.datadir, 'stdout.log')

    def read_debug_log(self):
        try:
            with open(self.debug_log_path(), errors='replace') as log_file:
                return log_file.read()
        except FileNotFoundError:
            return ''
