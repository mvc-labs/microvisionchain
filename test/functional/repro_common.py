"""Shared setup for pruned-peer block download reproduction tests."""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_framework.framework import MVCTestFramework, allocate_port
from test_framework.test_node import TestNode
from test_framework.util import sync_blocks, wait_until


class PrunedPeerReproBase(MVCTestFramework):
    def node_a_extra_args(self):
        return []

    def node_a_binary(self):
        return self.mvcd

    def setup_network(self):
        self.initial_mocktime = int(time.time())
        self.nodes = []
        for index in range(2):
            self.nodes.append(TestNode(
                index=index,
                datadir=os.path.join(self.tmpdir, f'node{index}'),
                rpchost='127.0.0.1',
                rpcport=allocate_port(),
                p2pport=allocate_port(),
                binary=self.node_a_binary() if index == 0 else self.mvcd,
            ))
        node_a, node_b = self.nodes
        node_a.extra_args = self.node_a_extra_args() + [
            '-allowblockdownloadfromclient=1',
            f'-mocktime={self.initial_mocktime}',
        ]
        node_b.extra_args = [
            '-prune=550',
            f'-connect={node_a.p2p_address}',
            f'-mocktime={self.initial_mocktime}',
        ]
        node_a.start()
        node_b.start()
        self.wait_connected()

    def wait_connected(self, timeout=30):
        node_a, node_b = self.nodes
        wait_until(lambda: len(node_a.rpc('getpeerinfo')) == 1 and len(node_b.rpc('getpeerinfo')) == 1,
                   timeout=timeout,
                   message='B is not connected to A')

    def build_history(self, blocks=110):
        node_a, node_b = self.nodes
        address = node_a.rpc('getnewaddress')
        node_a.rpc('generatetoaddress', blocks, address)
        sync_blocks(self.nodes, timeout=60)
        tip = node_b.rpc('getbestblockhash')
        header = node_b.rpc('getblockheader', tip)
        assert node_a.rpc('getbestblockhash') == tip
        return tip, header['time']

    def mine_one_on_b(self):
        node_b = self.nodes[1]
        address = node_b.rpc('getnewaddress')
        hashes = node_b.rpc('generatetoaddress', 1, address)
        return hashes[0]

    def collect_download_evidence(self, block_hash):
        node_a, node_b = self.nodes
        chain_a = node_a.rpc('getblockchaininfo')
        chain_b = node_b.rpc('getblockchaininfo')
        peers_a = node_a.rpc('getpeerinfo')
        debug_log = node_a.read_debug_log()
        log_lines = debug_log.splitlines()
        request_lines_for_hash = [
            line for line in log_lines
            if block_hash in line and 'Requesting block' in line
        ]
        interesting = [
            line for line in log_lines
            if block_hash in line or 'Requesting block' in line
        ][-30:]
        evidence = {
            'block_hash': block_hash,
            'A_blocks': chain_a.get('blocks'),
            'A_headers': chain_a.get('headers'),
            'A_bestblockhash': chain_a.get('bestblockhash'),
            'B_blocks': chain_b.get('blocks'),
            'B_bestblockhash': chain_b.get('bestblockhash'),
            'A_peerinfo': [
                {
                    'addr': peer.get('addr'),
                    'services': peer.get('services'),
                    'synced_headers': peer.get('synced_headers'),
                    'synced_blocks': peer.get('synced_blocks'),
                    'inbound': peer.get('inbound'),
                }
                for peer in peers_a
            ],
            'A_log_has_requesting_block_for_hash': bool(request_lines_for_hash),
            'A_log_requesting_block_lines_for_hash': request_lines_for_hash[-10:],
            'A_log_excerpt': interesting,
        }
        print('evidence: ' + json.dumps(evidence, indent=2, sort_keys=True), flush=True)
        return evidence

    def assert_a_downloads_within_30s(self, block_hash, test_name):
        node_a, node_b = self.nodes
        try:
            wait_until(lambda: node_a.rpc('getbestblockhash') == block_hash,
                       timeout=30,
                       interval=0.2)
        except AssertionError:
            evidence = self.collect_download_evidence(block_hash)
            raise AssertionError(
                f'{test_name}: expected fixed node behaviour: A downloads the block announced by pruned peer B '
                f'within 30 seconds. A remained at height {evidence["A_blocks"]} with headers '
                f'{evidence["A_headers"]}; B height was {evidence["B_blocks"]}.')
        assert node_a.rpc('getblockcount') == node_b.rpc('getblockcount')
        print(f'{test_name}: passed', flush=True)

    def restart_node(self, index, extra_args):
        self.nodes[index].restart(extra_args)
        self.wait_connected(timeout=60)
