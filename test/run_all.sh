#!/bin/sh
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

if [ ! -x src/test/test_mvc ]; then
    echo "src/test/test_mvc is missing; configure with --enable-tests and build first" >&2
    exit 1
fi

src/test/test_mvc
python3 test/functional/test_runner.py
