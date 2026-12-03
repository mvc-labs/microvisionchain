#!/usr/bin/env python3
import argparse
import glob
import os
import subprocess
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TESTS = [
    'feature_regtest_smoke.py',
    'feature_strict_tx_version_policy.py',
    'feature_strict_tx_version_oldnode.py',
    'feature_strict_tx_version_activation.py',
    'feature_strict_tx_version_reorg.py',
    'feature_strict_tx_version_mixed.py',
    'feature_strict_tx_version_reorg_deep.py',
    'feature_strict_tx_version_mempool_persist.py',
    'feature_datadir_compat_legacy.py',
    'feature_legacy_interop_smoke.py',
    'p2p_pruned_peer_block_download.py',
    'p2p_pruned_peer_block_download_restart.py',
    'mining_after_long_gap_restart.py',
    'p2p_pruned_peer_block_download_disabled.py',
    'p2p_limited_peer_window.py',
    'p2p_limited_peer_ibd.py',
    'p2p_limited_peer_mixed_versions.py',
    'p2p_limited_peer_unresponsive.py',
    'p2p_invalid_fork_best_header.py',
    'p2p_whitelist_relay_strict_tx.py',
    'p2p_block_sync_stall_alert.py',
    'p2p_block_sync_stall_inflight.py',
    'mining_header_lag.py',
    'feature_mainnet_startup_args.py',
    'feature_utxo_canonical_hash.py',
]

REPRO_TESTS = [
    'p2p_pruned_peer_block_download_legacy_control.py',
    'p2p_pruned_peer_block_download_restart_legacy_control.py',
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('tests', nargs='*')
    parser.add_argument('--jobs', type=int, default=1)
    parser.add_argument('--include-repro', action='store_true',
                        help='also run reproduction tests that are expected to fail before the fixes land')
    args = parser.parse_args()

    names = args.tests or DEFAULT_TESTS
    if args.include_repro and not args.tests:
        names = names + REPRO_TESTS
    paths = []
    for name in names:
        path = name if os.path.isabs(name) else os.path.join(BASE_DIR, name)
        if not os.path.exists(path):
            matches = glob.glob(os.path.join(BASE_DIR, name))
            if len(matches) == 1:
                path = matches[0]
        if not os.path.exists(path):
            print(f'unknown test: {name}')
            return 1
        paths.append(path)

    results = []
    running = []
    index = 0
    while index < len(paths) or running:
        while index < len(paths) and len(running) < max(1, args.jobs):
            path = paths[index]
            print(f'RUN {os.path.basename(path)}', flush=True)
            proc = subprocess.Popen([sys.executable, path], cwd=BASE_DIR)
            running.append((path, proc, time.time()))
            index += 1
        time.sleep(0.05)
        still = []
        for path, proc, started in running:
            rc = proc.poll()
            if rc is None:
                still.append((path, proc, started))
            else:
                results.append((path, rc, time.time() - started))
                print(f'{"PASS" if rc == 0 else "FAIL"} {os.path.basename(path)} ({time.time() - started:.1f}s)', flush=True)
        running = still

    failed = [item for item in results if item[1] != 0]
    print(f'\n{len(results) - len(failed)}/{len(results)} passed')
    if failed:
        print('failed: ' + ', '.join(os.path.basename(path) for path, _, _ in failed))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
