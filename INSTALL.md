# Installing and running MicroVisionChain

## Prebuilt binaries

Release tarballs contain statically linked Linux x86-64 binaries. They run on
Ubuntu 20.04, 22.04, and 24.04 without installing MVC-specific libraries.
Unpack the tarball, copy `mvcd`, `mvc-cli`, and optionally `mvc-tx` to a
directory in `PATH`, and configure the node as described below.

## Upgrading from v0.2.x

v0.3.0 must be running before block 203000; see
[the release notes](doc/release-notes-v0.3.0.md). The existing data directory is
used as is: no reindex and no resync.

1. Download and verify the release:

   ```sh
   wget https://github.com/mvc-labs/microvisionchain/releases/download/v0.3.0/microvisionchain-0.3.0-x86_64-linux.tar.gz
   wget https://github.com/mvc-labs/microvisionchain/releases/download/v0.3.0/microvisionchain-0.3.0-x86_64-linux.tar.gz.sha256
   sha256sum -c microvisionchain-0.3.0-x86_64-linux.tar.gz.sha256
   tar -xzf microvisionchain-0.3.0-x86_64-linux.tar.gz
   ```

2. Stop the node cleanly and wait until the process has exited and `mvcd.log`
   ends with `Shutdown: done`. Use `mvc-cli stop`, or `systemctl stop <unit>` if
   the node runs under systemd. With `Restart=always`, `mvc-cli stop` is not
   enough because systemd starts the node again. With a large `dbcache`, flushing
   can take longer than the systemd default of 90 seconds, so set
   `TimeoutStopSec=1800` in the unit first. Never stop the node with `kill -9`:
   unflushed state is lost, and the node has to re-sync from an older height.

3. Back up the old binaries, then replace `mvcd`, `mvc-cli` and `mvc-tx` with the
   files from `bin/`. The new binaries need no Boost, OpenSSL, BerkeleyDB,
   libevent or ZeroMQ libraries; a library directory shipped with an older
   release can stay and is simply not used.

4. Review `mvc.conf`:
   - remove `reindex=1` or `reindex-chainstate=1`;
   - do not set `stricttxversionheight`; mainnet refuses to start with it;
   - the chain economics are built in, so `chaininitparam`, `firstBlockReward`,
     `initialReward`, `subsidyHalvingInterval`, `firstBlockGenesisLockScript`
     and `genesisLockHeight` can be removed. If they are kept, they must match
     the network values exactly (for example `subsidyHalvingInterval=147000`);
     otherwise the node refuses to start;
   - `whitelist` entries and raised `peertimeout`, `blockstallingtimeout`,
     `blockdownloadslowfetchtimeout` or `blockstallingmindownloadspeed=0`
     values that were only added to get past block-sync stalls are no longer
     needed and can be removed;
   - pruned mining nodes need no other change.

5. Start the node and check it:

   ```sh
   mvc-cli getnetworkinfo | grep subversion
   mvc-cli getblockchaininfo | grep -E '"(blocks|headers|stricttxversionheight|sync_stalled)"'
   ```

   Expect `/MicroVisionChain:0.3.0/` and `stricttxversionheight` 203000. Once the
   node has caught up, `blocks` equals `headers` and `sync_stalled` is false.
   Mining RPCs refuse to return templates while the node is more than six
   blocks behind the best known header, so start mining after it has caught up.

Until block 203000, the backed-up binaries can be restored on the same
data directory. Do not downgrade after block 203000.

## Build from source on Ubuntu 20.04

Install the build dependencies:

```sh
apt-get update
apt-get install -y ca-certificates build-essential autoconf automake \
  libtool pkg-config python3 libssl-dev libevent-dev \
  libboost-system-dev libboost-filesystem-dev libboost-chrono-dev \
  libboost-program-options-dev libboost-thread-dev libdb5.3++-dev \
  libzmq3-dev
```

`libboost-test-dev` is also required when building with `--enable-tests`.
Then build:

```sh
./autogen.sh
./configure --without-gui --disable-tests --disable-bench --without-miniupnpc
make -j4
```

## Static build with depends

The static release build uses the bundled depends tree:

```sh
make -C depends HOST=x86_64-pc-linux-gnu NO_QT=1 NO_UPNP=1 -j3
./autogen.sh
export CONFIG_SITE=$PWD/depends/x86_64-pc-linux-gnu/share/config.site
./configure --prefix=$PWD/depends/x86_64-pc-linux-gnu \
  --without-gui --disable-tests --disable-bench --without-miniupnpc \
  --enable-reduce-exports LDFLAGS=-static-libstdc++
make -j3 src/mvcd src/mvc-cli src/mvc-tx
```

The resulting binaries depend only on the normal glibc-family system runtime. The release binaries were verified on clean Ubuntu 20.04, 22.04, and 24.04 systems.

## Hardware and initial sync

Measurements from December 2026 on an 8 vCPU / 32 GB RAM cloud server with
cloud SSD storage and LAN connectivity to the seed nodes:

- about 4 hours with `-dbcache=16000`;
- about 6 hours with `-dbcache=1000` (v0.2.1; v0.3 ships a valid assumevalid
  by default);
- block data is about 310 GB and growing;
- memory during initial sync is approximately `dbcache + maxmempool + 10 GB`.
  A peak of 19.8 GB was measured with `dbcache=1000` and `maxmempool=6000`.

On small-memory machines, lower `maxmempool` (for example `300`) for the
initial sync. Leave enough memory for the operating system and never run large
parallel builds on the same machine while a node is syncing.

## Configuration templates

### Mining node

`prune=20000` is in MiB. It must be at least 550, and the node always keeps at
least the last 288 blocks. This template uses no transaction index:

```ini
testnet=0
prune=20000
dbcache=4000
maxmempool=1000
blockmaxsize=4000000000
blockassembler=journaling
maxscriptsizepolicy=0
blockmintxfee=0.00000250
server=1
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcauth=<generated by share/rpcuser/rpcuser.py>
```

Generate the `rpcauth=` value with `share/rpcuser/rpcuser.py` rather than
placing a plaintext RPC password in the configuration.

### Full/indexing node

```ini
testnet=0
txindex=1
dbcache=4000
server=1
rpcbind=127.0.0.1
rpcallowip=127.0.0.1
rpcauth=<generated by share/rpcuser/rpcuser.py>
```

Do not set `prune` on an indexing node.

## Important warnings

Never put `reindex=1` or `reindex-chainstate=1` in `mvc.conf`: the node would
re-index on every start. Use `-reindex` once on the command line when needed.
Never expose RPC to the internet; keep it bound to localhost or a trusted
management network.

From v0.3.0 the mainnet `chaininitparam` is built in. If `chaininitparam` is
kept in `mvc.conf`, it must match the built-in mainnet value exactly; otherwise
the node refuses to start.

## Running with systemd and monitoring

A sample unit is provided in `contrib/init/mvcd.service`; see
`contrib/init/README.md`. Create the service account and data directory before
enabling it:

```sh
useradd --system --home /var/lib/mvc --shell /usr/sbin/nologin mvc
mkdir -p /var/lib/mvc
chown mvc:mvc /var/lib/mvc
```

Do not set `-assumevalid` to a block above the built-in default unless you have verified it yourself.

Useful monitoring interfaces include:

- `getblockchaininfo` fields `sync_stalled` and `stalled_since`;
- `-blocksyncstallalert=<minutes>` for stalled block-sync detection;
- `-alertnotify=<command>` for external alert handling.
