#!/usr/bin/env bash
set -euo pipefail
out=${DOTMATCH_ZLIB_DIR:-"$PWD/build/zlib-ng"}
version=2.3.3
sha=f9c65aa9c852eb8255b636fd9f07ce1c406f061ec19a2e7d508b318ca0c907d1
mkdir -p "$out"
out=$(cd "$out" && pwd)
if [[ -f "$out/libz.a" && -f "$out/LICENSE.md" && -f "$out/source.sha256" && "$(cat "$out/source.sha256")" == "$sha" ]]; then
    exit 0
fi
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
python3 - "$version" "$sha" <<'PY'
import hashlib
from pathlib import Path
import sys
import time
from urllib.request import urlopen

version, digest = sys.argv[1:]
url = f"https://codeload.github.com/zlib-ng/zlib-ng/tar.gz/refs/tags/{version}"
for retry in range(3):
    try:
        with urlopen(url, timeout=60) as response:
            payload = response.read()
        break
    except OSError:
        if retry == 2:
            raise
        time.sleep(2)
if hashlib.sha256(payload).hexdigest() != digest:
    raise SystemExit("zlib-ng source digest mismatch")
Path("source.tgz").write_bytes(payload)
PY
tar xzf source.tgz
cd "zlib-ng-$version"
./configure --zlib-compat --static
make -j2 libz.a
cp libz.a LICENSE.md "$out/"
printf '%s\n' "$sha" > "$out/source.sha256"
