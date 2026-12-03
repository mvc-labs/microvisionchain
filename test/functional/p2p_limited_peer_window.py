#!/usr/bin/env python3
import os,re,sys,time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_framework.framework import MVCTestFramework, run_test_main
from test_framework.util import sync_blocks, wait_until

class LimitedPeerWindowTest(MVCTestFramework):
    def set_test_params(self):
        self.num_nodes=3
        self.extra_args=[[],['-prune=550'],[]]
    def disconnect(self,a,b):
        for x,y in ((a,b),(b,a)):
            try:x.rpc('disconnectnode',y.p2p_address)
            except Exception: pass
    def run_test(self):
        A,B,C=self.nodes
        A.rpc('generatetoaddress',110,A.rpc('getnewaddress'))
        sync_blocks(self.nodes)
        self.disconnect(A,B); self.disconnect(A,C)
        time.sleep(1)
        B.rpc('generatetoaddress',300,B.rpc('getnewaddress'))
        sync_blocks([B,C],timeout=60)
        best=B.rpc('getblockcount')
        mark=len(A.read_debug_log().splitlines())
        B.rpc('addnode',A.p2p_address,'onetry')
        wait_until(lambda: len(A.rpc('getpeerinfo'))==1,timeout=20)
        time.sleep(8)
        new_log='\n'.join(A.read_debug_log().splitlines()[mark:])
        request_lines=[line for line in new_log.splitlines() if 'Requesting block' in line]
        heights=[int(x) for x in re.findall(r'Requesting block [0-9a-f]+ \((\d+)\)', new_log)]
        assert len(heights)==len(request_lines), f'unparsed block-request log lines: {request_lines[:5]}'
        floor=max(0,best-264)
        assert all(h>=floor for h in heights), f'requested heights below window floor {floor}: {sorted(h for h in heights if h<floor)[:5]}'
        assert not request_lines, f'A is outside the limited-peer window but still requested blocks: {request_lines[:5]}'
        assert A.rpc('getblockcount')<best, f'A unexpectedly caught up: {A.rpc("getblockcount")} vs {best}'
        print(f'window floor respected: requests={len(heights)} floor={floor} A={A.rpc("getblockcount")} B={best}',flush=True)
        C.rpc('addnode',A.p2p_address,'onetry')
        wait_until(lambda:A.rpc('getbestblockhash')==B.rpc('getbestblockhash'),timeout=60)
        print('caught up from full peer: passed',flush=True)
if __name__=='__main__': run_test_main(LimitedPeerWindowTest)
