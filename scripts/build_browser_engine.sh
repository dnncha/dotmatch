#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -z "${WASI_SDK_PATH:-}" ]]; then
    folder=$(mktemp -d)
    trap 'rm -rf "$folder"' EXIT
    sdk=wasi-sdk-35.0-x86_64-linux
    curl -fsSL --retry 2 -o "$folder/sdk.tgz" "https://github.com/WebAssembly/wasi-sdk/releases/download/wasi-sdk-35/$sdk.tar.gz"
    printf '%s  %s\n' 92848e3c1e3ba924d88489232ab916af7e7ff143ae9dd5f0e437ee0ba4e88d72 "$folder/sdk.tgz" | sha256sum -c -
    tar xzf "$folder/sdk.tgz" -C "$folder"
    WASI_SDK_PATH="$folder/$sdk"
fi
mkdir -p public/engine
"$WASI_SDK_PATH/bin/clang" -std=c11 -O3 -flto -Wall -Wextra -Werror -Iinclude -mexec-model=reactor \
    -Wl,--strip-all,--max-memory=268435456,--export=dm_targets,--export=dm_build,--export=dm_assign,--export=dm_reset \
    wasm/count.c src/qdalign.c -o public/engine/count.wasm
node scripts/check_browser_engine.mjs --write
