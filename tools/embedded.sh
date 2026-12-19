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
    local exe="$bundle/bin/rattle"
    if [[ ${3:-} == workspace ]]; then
        exe="$bundle/build/rattle"
    else
        (cd "$bundle" && sha256sum --quiet -c SHA256SUMS)
    fi
    if [[ -d "$bundle/library" ]]; then
        local deps=("" ",core" ",core,os" ",core,access,os" ",core" ",core,global"
                    ",core,access,alloc,global,heap,os")
        local i
        for i in "${!crates[@]}"; do
            c=${crates[i]}
            args+=("$c=$bundle/library/$c/src/lib.rt${deps[i]}")
        done
    else
        for c in "${crates[@]}"; do
            args+=("$c=$bundle/lib/$c.rti")
        done
    fi
    "$exe" build --unproved --crate-name sculta_rattle \
        --output "$output" --library-crates core,os,access,heap,global,alloc,std \
        "${args[@]}" "sculta_rattle=$root/src/main.rt,core,std"
}

case ${1:-} in
    source)
        mkdir -p build
        dir=$(bash tools/rattle-toolchain.sh path)
        compile "$(cd "$dir" && pwd)" "$root/build/sculta-rattle-native" workspace
        ;;
    native)
        mkdir -p build
        compile "$root/vendor/rattle" "$root/build/sculta-rattle-native"
        ;;
    pack)
        dir=$(bash tools/rattle-toolchain.sh path)
        dir=$(cd "$dir" && pwd)
        mkdir -p build
        tmp=$(mktemp -d "$root/build/.compiler.XXXXXXXX")
        trap 'rm -rf -- "$tmp"' EXIT
        bundle="$tmp/vendor/rattle"
        mkdir -p "$bundle"/{bin,lib}
        install -m755 "$dir/build/rattle" "$bundle/bin/rattle"
        cp "$dir"/{LICENSE,NOTICE} "$bundle/"
        if [[ ${RATTLE_LIBS:-bazel} == source ]]; then
            for c in "${crates[@]}"; do
                mkdir -p "$bundle/library/$c"
                cp -RL "$dir/library/$c/src" "$bundle/library/$c/"
            done
        else
            labels=()
            for c in "${crates[@]}"; do labels+=("//library/$c"); done
            (cd "$dir" && bazel build --output_groups=code "${labels[@]}")
            for c in "${crates[@]}"; do
                for ext in rti rtc rtg rts; do
                    cp -L "$dir/bazel-bin/library/$c/$c.$ext" "$bundle/lib/"
                done
            done
        fi
        (cd "$bundle" && find . -type f ! -name SHA256SUMS -print0 |
            LC_ALL=C sort -z | xargs -0 sha256sum >SHA256SUMS)
        compile "$bundle" "$tmp/sculta-rattle-native"
        python3 tests/geometry.py "$tmp/sculta-rattle-native"
        tar -C "$tmp" -czf "$tmp/compiler.tar.gz" vendor/rattle
        mv "$tmp/compiler.tar.gz" build/Sculta-Rattle-Compiler-linux-x86_64.tar.gz
        ;;
    *) fail "Expected pack, source or native" ;;
esac
