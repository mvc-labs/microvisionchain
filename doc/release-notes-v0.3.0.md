# MicroVisionChain v0.3.0 release notes (draft)

This document is a draft for owner review.

From v0.3.0 onward, version numbers use three components (major.minor.patch).

## Upgrade urgency

A consensus change activates at block 205344. All miners and nodes must
upgrade before then.

## Consensus

From block 205344, regular (non-coinbase) transactions with nVersion < 10 are valid only if they are plain P2PKH transfers: every input spends a standard P2PKH output with a standard <signature> <public key> unlocking script, and every output is a standard P2PKH output. All other transactions must use nVersion 10, the default of current wallets. Coinbase transactions are unaffected. Upgraded nodes apply the same rule to mempool acceptance immediately (-stricttxversionpolicy, default 1).

## Networking

This release adds support for fetching recent blocks from pruned peers without
whitelisting, NODE_NETWORK_LIMITED handling, outbound/address-management
improvements, `-allowlimitedpeerblockdownload`, and a block-sync stall alert
controlled by `-blocksyncstallalert`. The recent-block window for limited peers
is 264 blocks.

## Mining

`getminingcandidate` behavior after long gaps was improved. Mining RPCs also
refuse templates while the active tip is more than six blocks behind a
higher-work header chain. `-maxtipage` now
defaults to 7 days. `-blockversion` and `-mocktime`/`setmocktime` are now
regtest-only facilities. `-stricttxversionheight` cannot be changed on
mainnet.

## Chain parameters

Mainnet assumevalid, minimum chain work, and checkpoints were refreshed at
height 201000. Mainnet economic parameters are built in, and the fixed seed
list was updated.

## RPC changes

`getpeerinfo` exposes additional block-download capability fields. New or
updated interfaces include `getnodeaddresses`, `getblockchaininfo`
`sync_stalled`/`stalled_since`, `gettxoutsetinfo canonical_v1`, and 64-bit
transaction counts.

## Build

The release build is statically linked for Linux x86-64 and depends only on the
normal glibc-family system runtime. It was verified on clean Ubuntu 20.04,
22.04, and 24.04 systems. Regtest support and the unit/functional test coverage
were expanded.

## Configuration advice

Remove any persistent `reindex=1` or `reindex-chainstate=1` setting, keep RPC
local only, and plan memory use carefully during initial synchronization.
