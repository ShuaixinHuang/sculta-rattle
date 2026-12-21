#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Rebuild the two profile programs, both stock CLIs and the neutral timer.
set -euo pipefail
cd "$(dirname "$0")"
sdk=$(realpath "${1:?Provide the extracted Rattle 0.20.0 SDK}")
test -x "$sdk/bin/rattle"
test "$(cat "$sdk/REVISION")" = 1a74fc53dc9b0c3fc5571b4aacc1f3b817d4e216
mkdir -p bin
python3 src/compose.py
export RATTLE_STACK_BYTES=67108864
ulimit -s 65536 || true
linker="$(rustc --print sysroot)/lib/rustlib/$(rustc -vV|sed -n 's/^host: //p')/bin/rust-lld"
rflags=(--target aarch64-unknown-linux-musl --edition=2021 -D warnings -O -C strip=symbols -C linker="$linker")
rustc "${rflags[@]}" src/horology.rs -o bin/meridian-rust
libs=()
for name in core os access heap global alloc std;do
    test -s "$sdk/lib/$name.rtb"
    libs+=("$name=$sdk/lib/$name.rti")
done
native_build() {
    "$sdk/bin/rattle" build --unproved -O3 --whole-program --no-fallback --target aarch64-android \
        --table-space 4194304 --library-crates core,os,access,heap,global,alloc,std \
        --crate-name "$1" --threads 2 --output "$2" "${libs[@]}" "$1=$3,core,std"
}
native_build horology bin/meridian-rattle src/horology.rt
# Retain relative paths when rebuilding the stock commands.
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/build" "$tmp/src"
cp upstream/arm64-fast.rt "$tmp/src/main.rt"
tail -n +2 upstream/rust-compat.rt >"$tmp/build/main.rs"
dest=$PWD/bin
(
    cd "$tmp"
    rustc "${rflags[@]}" build/main.rs -o "$dest/sculta-rattle"
    native_build sculta "$dest/sculta-rattle-native" src/main.rt
)
if [[ -n "${ZIG:-}" ]] || command -v zig >/dev/null;then
    "${ZIG:-zig}" cc -target aarch64-linux-musl -mcpu=generic -O2 -Wall -Wextra -s src/batch.c -o bin/batch
else
    "${CC:-cc}" -O2 -Wall -Wextra -s src/batch.c -o bin/batch
fi
sha256sum bin/*
