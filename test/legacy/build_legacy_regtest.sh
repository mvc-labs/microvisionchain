#!/bin/sh
# Build legacy mvcd/mvc-cli binaries with the regtest network patch applied.
set -eu

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
OUTROOT="$ROOT/test/legacy/bin"
REGTEST_COMMIT=$(git -C "$ROOT" log --format=%H -1 --grep='^chainparams: add a regtest network')
[ -n "$REGTEST_COMMIT" ] || { echo "regtest commit not found in history" >&2; exit 1; }
BDB=/opt/homebrew/opt/berkeley-db@5
SSL=/opt/homebrew/opt/openssl@3
BOOST=/opt/homebrew/opt/boost@1.85
EVENT=/opt/homebrew/opt/libevent
ZMQ=/opt/homebrew/opt/zeromq

if [ "$(uname -s)" = Darwin ]; then
    CONFIGURE_CPPFLAGS="-I$BDB/include -I$SSL/include -I$BOOST/include -I$EVENT/include -I$ZMQ/include"
    CONFIGURE_LDFLAGS="-L$BDB/lib -L$SSL/lib -L$BOOST/lib -L$EVENT/lib -L$ZMQ/lib"
    BOOST_ARGS="--with-boost=$BOOST --with-boost-libdir=$BOOST/lib"
else
    CONFIGURE_CPPFLAGS=
    CONFIGURE_LDFLAGS=
    BOOST_ARGS=
fi

build_one() {
    version=$1
    commit=$2
    tmp=$(mktemp -d /tmp/mvc-legacy-build.XXXXXX)
    wt="$tmp/src"
    cleanup() {
        git -C "$ROOT" worktree remove --force "$wt" >/dev/null 2>&1 || true
        rm -rf "$tmp"
    }
    trap cleanup EXIT INT TERM

    echo "==> $version: worktree $commit"
    git -C "$ROOT" worktree add --detach "$wt" "$commit"
    cd "$wt"
    git cherry-pick --no-commit "$REGTEST_COMMIT" >/dev/null || {
        echo "cherry-pick of $REGTEST_COMMIT was not clean for $version" >&2
        exit 1
    }

    # Old releases do not have the strict transaction version consensus field.
    if ! grep -q 'strictTxVersionHeight' src/consensus/params.h; then
        grep -v 'consensus\.strictTxVersionHeight' src/chainparams.cpp > src/chainparams.cpp.tmp
        mv src/chainparams.cpp.tmp src/chainparams.cpp
    fi

    mkdir -p contrib/devtools
    cp "$ROOT/contrib/devtools/boost185_compat.hpp" contrib/devtools/boost185_compat.hpp
    ./autogen.sh
    compat_cxxflags=
    if [ "$(uname -s)" = Darwin ]; then
        compat_cxxflags="-include $wt/contrib/devtools/boost185_compat.hpp"
    fi
    CPPFLAGS="$CONFIGURE_CPPFLAGS" LDFLAGS="$CONFIGURE_LDFLAGS" \
        ./configure --without-gui --disable-tests --disable-bench --without-miniupnpc $BOOST_ARGS
    jobs=4
    if command -v nproc >/dev/null 2>&1 && [ "$(nproc)" -lt "$jobs" ]; then
        jobs=$(nproc)
    fi
    make -j"$jobs" src/mvcd src/mvc-cli \
        CXXFLAGS="-g -O2 -Wall -Wextra -Wformat -Wvla -Wformat-security -Wno-unused-parameter $compat_cxxflags"

    mkdir -p "$OUTROOT/$version"
    cp src/mvcd src/mvc-cli "$OUTROOT/$version/"
    echo "==> $version: installed in $OUTROOT/$version"
    cleanup
    trap - EXIT INT TERM
}

build_one 0.2.1 748db4bee273c5f824d69334b7597570a6183828
build_one 0.2.0 30875db4fb27f2316c839f1dbbbcff90d5548f67
