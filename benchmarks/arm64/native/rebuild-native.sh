#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# ARM64 Linux / Android. Run from any directory. Keep the relative source path.
set -euo pipefail
sdk=$(realpath "${1:?path to the extracted Rattle 0.20.0 SDK}")
cd "$(dirname "$0")"
test "$(cat "$sdk/REVISION")" = 1a74fc53dc9b0c3fc5571b4aacc1f3b817d4e216
mode=${2:-mir}
input=src/main.rt
case "$mode" in
    mir) flags=(-O3 --whole-program --no-fallback); ext=rtb;;
    upstream) flags=(-O3 --whole-program --no-fallback); ext=rtb; input=../../../src/main.rt;;
    baseline) flags=(--baseline); ext=rto;;
    *) echo 'Choose mir, upstream or baseline' >&2; exit 2;;
esac
mkdir -p build
output="build/rebuilt-$mode"
args=()
for name in core os access heap global alloc std; do
    for suffix in rti rtc "$ext"; do test -s "$sdk/lib/$name.$suffix"; done
    args+=("$name=$sdk/lib/$name.rti")
done
export RATTLE_STACK_BYTES=67108864
"$sdk/bin/rattle" build --unproved --target aarch64-android --threads 2 \
    --library-crates core,os,access,heap,global,alloc,std --crate-name sculta \
    --table-space 4194304 --output "$output" "${flags[@]}" "${args[@]}" \
    "sculta=$input,core,std"
test "$("$output" --version)" = "sculta-rattle 0.1.0"
python3 ../../../tests/geometry.py "$output"
sha256sum "$output"
