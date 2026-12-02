#!/usr/bin/env python3
import os,re,sys,time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.util import assert_raises_rpc_error

class LimitedPeerIBDTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes=3
        # Regtest's hardcoded genesis is exempt from the tip-age IBD
        # check, so give A a small nonzero minimum-work floor.  The
        # suppliers' 300-block chain is still far above that floor.
        self.extra_args=[['-minimumchainwork=0000000000000000000000000000000000000000000000000000000000000010'],[],[]]
    def setup_network(self):
        # Start suppliers first, build history, then start fresh A and connect it to them.
        from test_framework.util import connect_nodes, sync_blocks
        self.setup_nodes()
        A,B,C=self.nodes
        A.stop()
        connect_nodes(C,B)
        B.rpc('generatetoaddress',300,B.rpc('getnewaddress'))
        sync_blocks([B,C],timeout=60)
        B.restart(['-prune=550'])
        C.restart(['-prune=550'])
        self.supplier_height=B.rpc('getblockcount')
        A.start()
        connect_nodes(B,A); connect_nodes(C,A)
    def run_test(self):
        A=self.nodes[0]
        peers=A.rpc('getpeerinfo')
        assert len(peers)==2 and all(peer['limited'] for peer in peers), peers
        assert_raises_rpc_error(-10, 'downloading blocks', A.rpc, 'getblocktemplate')
        time.sleep(30)
        heights=re.findall(r'Requesting block [0-9a-f]+ \((\d+)\)',A.read_debug_log())
        assert not heights, f'A in IBD requested blocks from limited peers: {heights[:10]}'
        assert A.rpc('getblockcount')==0, f'A connected blocks it cannot fully validate: {A.rpc("getblockcount")}'
        print(f'IBD limited peers: no block requests; suppliers at {self.supplier_height}',flush=True)
if __name__=='__main__': run_test_main(LimitedPeerIBDTest)
