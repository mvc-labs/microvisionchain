"""Minimal MVC P2P test peer."""
import socket
import struct
import threading
import time

from test_framework.messages import compact_size, dsha, read_compact_size

REGTEST_MAGIC = bytes.fromhex('dab5bffa')
PROTOCOL_VERSION = 70016
MSG_BLOCK = 2


def _ser_address(host, port, services=0):
    try:
        packed = socket.inet_pton(socket.AF_INET, host)
        ip = b'\x00' * 10 + b'\xff\xff' + packed
    except OSError:
        ip = socket.inet_pton(socket.AF_INET6, host)
    return struct.pack('<Q', services) + ip + struct.pack('>H', port)


def parse_inv_payload(payload):
    count, pos = read_compact_size(payload, 0)
    invs = []
    for _ in range(count):
        inv_type = struct.unpack_from('<I', payload, pos)[0]
        pos += 4
        inv_hash = payload[pos:pos + 32][::-1].hex()
        pos += 32
        invs.append({'type': inv_type, 'hash': inv_hash})
    return invs


class P2PTestPeer:
    """Small threaded test peer that can announce blocks and record messages."""

    def __init__(self, services=0x24, user_agent=b'/mvc-p2p-test:0.1/',
                 ignore_getdata=True, getdata_handler=None):
        self.services = services
        self.user_agent = user_agent
        self.ignore_getdata = ignore_getdata
        self.getdata_handler = getdata_handler
        self.sock = None
        self.thread = None
        self.running = False
        self.lock = threading.Lock()
        self.received_messages = []
        self.getdata_invs = []
        self.handshake_complete = threading.Event()
        self.last_error = None
        self.verack_sent = False

    def connect(self, host, port, timeout=10):
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(0.5)
        local_host, local_port = self.sock.getsockname()[:2]
        timestamp = int(time.time())
        nonce = int.from_bytes(dsha(struct.pack('<Q', timestamp))[:8], 'little')
        payload = (
            struct.pack('<iQq', PROTOCOL_VERSION, self.services, timestamp)
            + _ser_address(host, port, 0)
            + _ser_address(local_host, local_port, self.services)
            + struct.pack('<Q', nonce)
            + compact_size(len(self.user_agent)) + self.user_agent
            + struct.pack('<i', 0)
            + b'\x01'
        )
        self.send_message('version', payload)
        self.running = True
        self.thread = threading.Thread(target=self._read_loop, daemon=True)
        self.thread.start()
        if not self.handshake_complete.wait(timeout):
            raise TimeoutError('P2P handshake did not complete')
        return self

    def close(self):
        self.running = False
        if self.sock is not None:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
        if self.thread is not None and self.thread.is_alive():
            self.thread.join(timeout=2)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def send_message(self, command, payload=b''):
        command_bytes = command.encode()
        assert len(command_bytes) <= 12
        header = (
            REGTEST_MAGIC
            + command_bytes + b'\x00' * (12 - len(command_bytes))
            + struct.pack('<I', len(payload))
            + dsha(payload)[:4]
        )
        self.sock.sendall(header + payload)

    def _recv_exact(self, size):
        data = b''
        while len(data) < size and self.running:
            try:
                chunk = self.sock.recv(size - len(data))
            except socket.timeout:
                continue
            if not chunk:
                raise EOFError('peer closed connection')
            data += chunk
        if len(data) != size:
            raise EOFError('connection closed while reading')
        return data

    def _read_loop(self):
        try:
            while self.running:
                header = self._recv_exact(24)
                if header[:4] != REGTEST_MAGIC:
                    raise ValueError('bad network magic')
                command = header[4:16].split(b'\x00', 1)[0].decode('ascii')
                length = struct.unpack_from('<I', header, 16)[0]
                checksum = header[20:24]
                payload = self._recv_exact(length)
                if dsha(payload)[:4] != checksum:
                    raise ValueError(f'bad checksum for {command}')

                with self.lock:
                    self.received_messages.append((command, payload))

                if command == 'version' and not self.verack_sent:
                    self.send_message('verack')
                    self.verack_sent = True
                elif command == 'verack':
                    self.handshake_complete.set()
                elif command == 'ping':
                    self.send_message('pong', payload)
                elif command == 'getdata':
                    invs = parse_inv_payload(payload)
                    with self.lock:
                        self.getdata_invs.extend(invs)
                    if not self.ignore_getdata and self.getdata_handler is not None:
                        self.getdata_handler(self, invs)
        except Exception as exc:
            if self.running:
                self.last_error = exc
            self.running = False

    def messages(self, command=None):
        with self.lock:
            if command is None:
                return list(self.received_messages)
            return [payload for cmd, payload in self.received_messages if cmd == command]

    def wait_for_message(self, command, timeout=10, predicate=None):
        deadline = time.time() + timeout
        while time.time() < deadline:
            for payload in self.messages(command):
                if predicate is None or predicate(payload):
                    return payload
            if self.last_error is not None:
                raise RuntimeError(f'P2P reader failed: {self.last_error}')
            time.sleep(0.05)
        raise TimeoutError(f'did not receive {command} within {timeout} seconds')

    def wait_for_getdata(self, block_hash=None, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                invs = list(self.getdata_invs)
            matches = [inv for inv in invs if block_hash is None or inv['hash'] == block_hash]
            if matches:
                return matches
            if self.last_error is not None:
                raise RuntimeError(f'P2P reader failed: {self.last_error}')
            time.sleep(0.05)
        raise TimeoutError(f'did not receive getdata for {block_hash} within {timeout} seconds')

    def send_headers(self, block_hex):
        block = bytes.fromhex(block_hex)
        header = block[:80]
        payload = compact_size(1) + header + b'\x00'
        self.send_message('headers', payload)

    def send_inv_block(self, block_hash):
        payload = compact_size(1) + struct.pack('<I', MSG_BLOCK) + bytes.fromhex(block_hash)[::-1]
        self.send_message('inv', payload)

    def send_block(self, block_hex):
        self.send_message('block', bytes.fromhex(block_hex))
