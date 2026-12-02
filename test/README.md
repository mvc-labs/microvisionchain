# MVC test infrastructure

This tree contains a regtest network, Boost unit tests and a Python functional-test framework. Tests are opt-in: a plain `./configure` does not require Boost.Test.

## macOS build

Install dependencies with Homebrew. The build used for this branch uses Berkeley DB 5, OpenSSL 3, Boost 1.85, libevent and ZeroMQ:

```sh
brew install berkeley-db@5 openssl@3 boost@1.85 libevent zeromq autoconf automake libtool pkg-config
```

Boost 1.85 removed compatibility names used by this source tree, so build with the local compatibility header. It is force-included; production sources are not changed.

```sh
./autogen.sh
CPPFLAGS="-I/opt/homebrew/opt/berkeley-db@5/include \
          -I/opt/homebrew/opt/openssl@3/include \
          -I/opt/homebrew/opt/boost@1.85/include \
          -I/opt/homebrew/opt/libevent/include \
          -I/opt/homebrew/opt/zeromq/include" \
LDFLAGS="-L/opt/homebrew/opt/berkeley-db@5/lib \
         -L/opt/homebrew/opt/openssl@3/lib \
         -L/opt/homebrew/opt/boost@1.85/lib \
         -L/opt/homebrew/opt/libevent/lib \
         -L/opt/homebrew/opt/zeromq/lib" \
./configure --without-gui --without-miniupnpc --enable-tests \
  --with-boost=/opt/homebrew/opt/boost@1.85 \
  --with-boost-libdir=/opt/homebrew/opt/boost@1.85/lib

make -j8 CXXFLAGS="-g -O2 -Wall -Wextra -Wformat -Wvla -Wformat-security \
  -Wno-unused-parameter -include $(pwd)/contrib/devtools/boost185_compat.hpp"
```

Omit `--enable-tests` for a normal node-only build; the configure summary must show `with test = no`.

## Ubuntu 20.04 build

Install the release dependencies plus the Boost.Test development package:

```sh
apt-get update
apt-get install -y ca-certificates build-essential autoconf automake libtool \
  pkg-config python3 libssl-dev libevent-dev libboost-system-dev \
  libboost-filesystem-dev libboost-chrono-dev libboost-program-options-dev \
  libboost-test-dev libboost-thread-dev libdb5.3++-dev libzmq3-dev
./autogen.sh
./configure --without-gui --without-miniupnpc --enable-tests
make -j"$(nproc)"
```

## Running tests

Unit tests:

```sh
src/test/test_mvc
make check
```

Default functional tests (the tests expected to pass):

```sh
python3 test/functional/test_runner.py
```

Everything expected to pass, unit plus functional:

```sh
test/run_all.sh
```

The reproduction tests for the block-download and mining stalls are not part of the default list because they fail before the fixes land. Run them explicitly with:

```sh
python3 test/functional/test_runner.py --include-repro
```

Functional tests use `src/mvcd` and `src/mvc-cli` by default. Override them with `MVCD` and `MVCCLI`. Tests allocate distinct ports and can be run in parallel with `--jobs`.

## Legacy regtest binaries

`test/legacy/build_legacy_regtest.sh` builds v0.2.1.0 (`748db4b`) and v0.2.0.0 (`30875db`) in temporary detached worktrees, applies the regtest commit `7a2eb75`, and copies the resulting binaries to the gitignored directory:

```text
test/legacy/bin/0.2.1/{mvcd,mvc-cli}
test/legacy/bin/0.2.0/{mvcd,mvc-cli}
```

The script never moves tags or branches and removes its temporary worktrees. These binaries are required by the legacy interop smoke test and the mixed old/new strict-transaction-version test. Alternative paths can be supplied through `MVCD_LEGACY_0_2_1` and `MVCD_LEGACY_0_2_0`.
