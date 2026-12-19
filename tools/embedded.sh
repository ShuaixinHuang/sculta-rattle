#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"
crates=(core os access heap global alloc std)
fail() { echo "Embedded Rattle: $*" >&2; exit 1; }

compile() {
    local bundle=$1 output=$2 c
    local args=()
    (cd "$bundle" && sha256sum --quiet -c SHA256SUMS)
    for c in "${crates[@]}"; do
        args+=("$c=$bundle/lib/$c.rti")
    done
    "$bundle/bin/rattle" build --unproved --crate-name sculta_rattle \
        --output "$output" --library-crates core,os,access,heap,global,alloc,std \
        "${args[@]}" "sculta_rattle=$root/src/main.rt,core,std"
}

case ${1:-} in
    native)
        mkdir -p build
        compile "$root/vendor/rattle" "$root/build/sculta-rattle-native"
        ;;
    pack)
        dir=$(bash tools/rattle-toolchain.sh path)
        dir=$(cd "$dir" && pwd)
        labels=()
        for c in "${crates[@]}"; do labels+=("//library/$c"); done
        (cd "$dir" && bazel build --output_groups=code "${labels[@]}")
        mkdir -p build
        tmp=$(mktemp -d "$root/build/.compiler.XXXXXXXX")
        trap 'rm -rf -- "$tmp"' EXIT
        bundle="$tmp/vendor/rattle"
        mkdir -p "$bundle"/{bin,lib}
        install -m755 "$dir/build/rattle" "$bundle/bin/rattle"
        cp "$dir"/{LICENSE,NOTICE} "$bundle/"
        for c in "${crates[@]}"; do
            for ext in rti rtc rtg rts; do
                cp -L "$dir/bazel-bin/library/$c/$c.$ext" "$bundle/lib/"
            done
        done
        (cd "$bundle" && sha256sum bin/rattle lib/* LICENSE NOTICE >SHA256SUMS)
        compile "$bundle" "$tmp/sculta-rattle-native"
        python3 tests/geometry.py "$tmp/sculta-rattle-native"
        tar -C "$tmp" -czf "$tmp/compiler.tar.gz" vendor/rattle
        mv "$tmp/compiler.tar.gz" build/Sculta-Rattle-Compiler-linux-x86_64.tar.gz
        ;;
    *) fail "Expected pack or native" ;;
esac
