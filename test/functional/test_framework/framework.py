"""Base class for MVC functional tests."""
import argparse
import os
import shutil
import sys
import tempfile
import traceback

from test_framework.test_node import TestNode
from test_framework.util import connect_nodes, sync_blocks

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))
DEFAULT_MVCD = os.path.join(REPO_ROOT, 'src', 'mvcd')
DEFAULT_MVCCLI = os.path.join(REPO_ROOT, 'src', 'mvc-cli')


_PORT_BASE = None
_PORT_OFFSET = 0


def _claim_port_block():
    import fcntl
    lock_path = os.path.join(tempfile.gettempdir(), 'mvc-functional-test-ports.lock')
    count_path = os.path.join(tempfile.gettempdir(), 'mvc-functional-test-ports.txt')
    with open(lock_path, 'w') as lock_file:
        fcntl.flock(lock_file, fcntl.LOCK_EX)
        try:
            with open(count_path) as count_file:
                counter = int(count_file.read().strip())
        except Exception:
            counter = 0
        counter += 1
        with open(count_path, 'w') as count_file:
            count_file.write(str(counter))
    # 100 ports per test process, 400 distinct process slots.
    return 20000 + (counter % 400) * 100


def allocate_port():
    global _PORT_BASE, _PORT_OFFSET
    import socket
    if _PORT_BASE is None:
        _PORT_BASE = _claim_port_block()
    for _ in range(100):
        port = _PORT_BASE + (_PORT_OFFSET % 100)
        _PORT_OFFSET += 1
        sock = socket.socket()
        try:
            sock.bind(('127.0.0.1', port))
        except OSError:
            sock.close()
            continue
        sock.close()
        return port
    raise RuntimeError('no free ports in allocated functional-test port block')


class MVCTestFramework:
    def __init__(self):
        self.num_nodes = 1
        self.extra_args = None
        self.nodes = []
        self.tmpdir = None
        self.options = None
        self.mvcd = os.environ.get('MVCD', DEFAULT_MVCD)
        self.mvccli = os.environ.get('MVCCLI', DEFAULT_MVCCLI)

    def set_test_params(self):
        pass

    def setup_network(self):
        self.setup_nodes()
        for index in range(self.num_nodes - 1):
            connect_nodes(self.nodes[index + 1], self.nodes[index])
        sync_blocks(self.nodes)

    def setup_nodes(self):
        self.nodes = []
        for index in range(self.num_nodes):
            extra = None
            if self.extra_args is not None:
                extra = self.extra_args[index]
            node = TestNode(
                index=index,
                datadir=os.path.join(self.tmpdir, f'node{index}'),
                rpchost='127.0.0.1',
                rpcport=allocate_port(),
                p2pport=allocate_port(),
                binary=(self.node_binaries[index] if hasattr(self, "node_binaries") and self.node_binaries else self.mvcd),
                extra_args=extra,
            )
            self.nodes.append(node)
        for node in self.nodes:
            node.start()

    def run_test(self):
        raise NotImplementedError

    def parse_args(self, argv):
        parser = argparse.ArgumentParser()
        parser.add_argument('--nocleanup', action='store_true')
        parser.add_argument('--tmpdir')
        self.options = parser.parse_args(argv)

    def run(self, argv=None):
        self.parse_args(argv if argv is not None else sys.argv[1:])
        self.tmpdir = self.options.tmpdir or tempfile.mkdtemp(prefix='mvc_func_test_')
        os.makedirs(self.tmpdir, exist_ok=True)
        success = False
        try:
            self.set_test_params()
            self.setup_network()
            self.run_test()
            success = True
            print('PASS')
            return 0
        except Exception:
            traceback.print_exc()
            return 1
        finally:
            for node in self.nodes:
                try:
                    node.stop()
                except Exception:
                    pass
            if not self.options.nocleanup and os.path.isdir(self.tmpdir):
                shutil.rmtree(self.tmpdir, ignore_errors=True)
            if not success:
                print('FAIL')


def run_test_main(test_class):
    return sys.exit(test_class().run())


def legacy_binary(version):
    env_name = 'MVCD_LEGACY_' + version.replace('.', '_')
    if os.environ.get(env_name):
        return os.environ[env_name]
    return os.path.join(REPO_ROOT, 'test', 'legacy', 'bin', version, 'mvcd')
