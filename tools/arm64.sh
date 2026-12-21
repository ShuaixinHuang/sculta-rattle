#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Use a separately installed ARM64 compiler, without running the x86 bootstrap.
set -euo pipefail
cd "$(dirname "$0")/.."
fail() { echo "ARM64 Rattle: $*" >&2; exit 1; }

sdk=${RATTLE_ARM64_SDK:-}
[[ -n "$sdk" ]] || fail "Set RATTLE_ARM64_SDK to the extracted ARM64 SDK directory."
[[ -x "$sdk/bin/rattle" && -f "$sdk/SHA256SUMS" ]] ||
    fail "Expected bin/rattle and SHA256SUMS in $sdk."
args=()
for crate in core os access heap global alloc std; do
    for ext in rti rtc rtb; do
        [[ -s "$sdk/lib/$crate.$ext" ]] || fail "Missing lib/$crate.$ext in $sdk."
    done
    args+=("$crate=$sdk/lib/$crate.rti")
done
(cd "$sdk" && sha256sum --quiet -c SHA256SUMS)

# A failed build must leave the last working CLI intact.
mkdir -p build
tmp=$(mktemp -d build/arm64.XXXXXXXX)
trap 'rm -rf "$tmp"' EXIT
export RATTLE_STACK_BYTES=${RATTLE_STACK_BYTES:-67108864}
"$sdk/bin/rattle" build --target aarch64-android --unproved -O3 --whole-program --no-fallback \
    --threads 2 --table-space 4194304 --crate-name sculta_rattle \
    --library-crates core,os,access,heap,global,alloc,std \
    --output "$tmp/cli" "${args[@]}" sculta_rattle=src/main.rt,core,std
"$tmp/cli" --version
mv -f "$tmp/cli" build/sculta-rattle-arm64
