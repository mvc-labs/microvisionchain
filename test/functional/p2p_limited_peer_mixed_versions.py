#!/usr/bin/env python3
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from test_framework.framework import MVCTestFramework, run_test_main, legacy_binary
from test_framework.util import connect_nodes, disconnect_nodes, sync_blocks, wait_until


class MixedVersionsTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes = 5
        # 0 new full, 1 new pruned, 2 legacy 0.2.1 pruned,
        # 3 legacy 0.2.0 pruned, 4 legacy 0.2.1 full.
        self.node_binaries = [
            self.mvcd,
            self.mvcd,
            legacy_binary('0.2.1'),
            legacy_binary('0.2.0'),
            legacy_binary('0.2.1'),
        ]
        self.extra_args = [
            ['-allowunsolicitedaddr=1', '-connect=0'],
            # Loopback addresses are not routable and cannot enter addrman.
            # NP therefore advertises this test external address at its real
            # regtest listening port.
            ['-prune=550', '-externalip=1.2.3.4', '-connect=0'],
            ['-prune=550', '-connect=0'],
            ['-prune=550', '-connect=0'],
            ['-connect=0'],
        ]
        # -connect=0 keeps the dummy routable externalip from triggering
        # automatic outbound connections; manual addnode connections still work.

    def setup_network(self):
        self.setup_nodes()
        nf, np, l1p, l0p, l1f = self.nodes

        # Seed the initial chain while the two full nodes are connected.  The
        # final topology has no full-full connection: every pruned node peers
        # with both full nodes, and the full nodes otherwise only have those
        # inbound pruned peers.
        connect_nodes(l1f, nf)
        for pruned in (np, l1p, l0p):
            connect_nodes(pruned, nf)
            connect_nodes(pruned, l1f)

    def reconnect(self, from_node, to_node):
        try:
            from_node.rpc('disconnectnode', to_node.p2p_address)
        except Exception:
            pass
        time.sleep(0.5)
        connect_nodes(from_node, to_node)

    def run_test(self):
        nf, np, l1p, l0p, l1f = self.nodes

        assert int(np.rpc('getnetworkinfo')['localservices'], 16) & 0x400
        print('new pruned node advertises NODE_NETWORK_LIMITED locally: passed', flush=True)

        nf.rpc('generatetoaddress', 110, nf.rpc('getnewaddress'))
        sync_blocks(self.nodes, timeout=60)
        initial_tip = nf.rpc('getbestblockhash')

        # Reconnect the new pruned node after it has left IBD so its outbound
        # version-handshake path advertises its listening address to NF.
        self.reconnect(np, nf)
        wait_until(
            lambda: any(a['address'] == '1.2.3.4' and a['port'] == np.p2pport and (int(a['services']) & 0x400)
                        for a in nf.rpc('getnodeaddresses', 0)),
            timeout=20,
            message='NF did not learn NP address with NODE_NETWORK_LIMITED')
        print('getnodeaddresses contains new pruned peer with service bit 0x400: passed', flush=True)

        np_peer = next(peer for peer in nf.rpc('getpeerinfo') if int(peer.get('services', '0'), 16) & 0x400)
        assert np_peer['limited'] is True
        print('new pruned node service bit visible in peerinfo: passed', flush=True)

        # Remove the temporary full-full link.  Pruned nodes remain connected
        # to both full nodes; there are no whitelists or addnode download
        # privileges involved in the block-download decision.
        disconnect_nodes(l1f, nf)

        header = nf.rpc('getblockheader', initial_tip)
        mocktime = header['time'] + 201 * 60
        for node in self.nodes:
            node.rpc('setmocktime', mocktime)
        time.sleep(1)

        l1f_tip_before_gap = l1f.rpc('getbestblockhash')
        for miner in (np, l1p, l0p):
            block_hash = miner.rpc('generatetoaddress', 1, miner.rpc('getnewaddress'))[0]
            wait_until(lambda: nf.rpc('getbestblockhash') == block_hash, timeout=30,
                       message=f'new full node did not receive block mined by node{miner.index}')
            for pruned in (np, l1p, l0p):
                wait_until(lambda pruned=pruned: pruned.rpc('getbestblockhash') == block_hash,
                           timeout=30,
                           message=f'pruned node{pruned.index} did not catch up before the next mining step')
            print(f'new full accepted post-gap block from node{miner.index}: passed', flush=True)

        # The old full node has no limited-peer download logic.  Since the
        # full-full link was removed, it can hear about these blocks only from
        # pruned peers and is expected to remain behind.
        time.sleep(2)
        assert l1f.rpc('getbestblockhash') == l1f_tip_before_gap, \
            'legacy full node unexpectedly downloaded post-gap blocks from pruned peers'
        print('documented legacy-full stall: still at pre-gap tip', flush=True)

        # The upgraded full node relays the new chain back to the legacy
        # pruned nodes, which can download from it because it is a full peer.
        final_tip = nf.rpc('getbestblockhash')
        for node in (np, l1p, l0p):
            wait_until(lambda node=node: node.rpc('getbestblockhash') == final_tip, timeout=30)
        assert nf.rpc('getbestblockhash') == np.rpc('getbestblockhash')
        print('upgraded nodes and legacy pruned nodes end on the same tip: passed', flush=True)


if __name__ == '__main__':
    run_test_main(MixedVersionsTest)
