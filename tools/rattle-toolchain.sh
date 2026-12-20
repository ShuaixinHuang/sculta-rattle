#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail

revision=3237c1496bb7566637d2bacf51c67d8c984d4e56
cache=${RATTLE_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/sculta-rattle}
release="$cache/$revision"
case ${RATTLE_RESUME:-0} in
    0) ;;
    1) release="$release-resume-v1" ;;
    *) echo "RATTLE_RESUME must be 0 or 1" >&2; exit 2 ;;
esac
compiler=${RATTLE_DIR:-$release/rattle}
source_repo=${RATTLE_SOURCE:-https://github.com/anthropics/rattle.git}
mode=${1:-doctor}

fail() { echo "Rattle: $*" >&2; exit 1; }
ready() {
    [[ -x "$compiler/build/rattle" && -d "$compiler/library" ]] &&
        [[ -n ${RATTLE_DIR:-} || -f "$release/.sculta-complete" ]]
}

case "$mode" in
    path) printf '%s\n' "$compiler"; exit ;;
    doctor|source|build) ;;
    *) fail "Expected doctor, source, build or path" ;;
esac

if [[ -n ${RATTLE_DIR:-} ]]; then
    ready || fail "RATTLE_DIR must contain build/rattle and library/. Unset it to bootstrap."
    [[ "$mode" != source ]] || fail "Unset RATTLE_DIR to fetch the pinned source."
fi

if [[ "$mode" != source ]]; then
    [[ $(uname -sm) == "Linux x86_64" ]] || fail "Requires x86-64 Linux"
    grep -qw avx2 /proc/cpuinfo || fail "Requires AVX2"
    missing=()
    commands=(gcc)
    case ${RATTLE_LIBS:-bazel} in
        bazel) commands+=(bazel) ;;
        source) ;;
        *) fail "RATTLE_LIBS must be bazel or source" ;;
    esac
    if ! ready; then
        commands+=(git rustup cargo flock)
        (( BASH_VERSINFO[0] > 4 || (BASH_VERSINFO[0] == 4 && BASH_VERSINFO[1] >= 4) )) ||
            fail "Bootstrap requires Bash 4.4+"
        awk '/^MemTotal:/ {printf "Memory: %.1f GiB (upstream recommends 32 GiB for bootstrap)\n", $2/1048576}' /proc/meminfo
    fi
    echo "Compiler: $compiler/build/rattle"
    for cmd in "${commands[@]}"; do
        command -v "$cmd" >/dev/null || missing+=("$cmd")
    done
    (( ${#missing[@]} == 0 )) || fail "Missing: ${missing[*]}. Install Bazelisk as bazel and Rust via rustup."
    if ready; then
        if [[ -z ${RATTLE_DIR:-} ]]; then
            [[ $(git -C "$release" rev-parse HEAD) == "$revision" ]] || fail "Unexpected cached revision"
        fi
        echo "Using existing compiler"
        exit
    fi
    if [[ "$mode" == doctor ]]; then echo "Host tools present. Bootstrap pending."; exit; fi
fi

mkdir -p "$cache"
exec 9>"$cache/$revision.lock"
flock 9
if [[ ! -d "$release/.git" ]]; then
    [[ ! -e "$release" ]] || fail "Unexpected cache entry: $release"
    tmp=$(mktemp -d "$cache/.fetch.XXXXXXXX")
    trap 'rm -rf -- "$tmp"' EXIT
    if [[ -d "$source_repo" ]]; then source_repo=$(realpath "$source_repo"); fi
    git init -q "$tmp"
    pack="$(dirname "$0")/../vendor/rattle-source.pack"
    if [[ -z ${RATTLE_SOURCE:-} && -f "$pack" ]]; then
        echo "Unpacking embedded compiler sources"
        git -C "$tmp" index-pack --stdin < "$pack"
        git -C "$tmp" cat-file -e "$revision^{commit}"
        git -C "$tmp" fsck --connectivity-only --no-dangling "$revision"
    else
        git -C "$tmp" fetch --depth=1 "$source_repo" "$revision"
    fi
    git -C "$tmp" checkout -q --detach "$revision"
    mv "$tmp" "$release"
    trap - EXIT
fi
[[ $(git -C "$release" rev-parse HEAD) == "$revision" ]] || fail "Unexpected cached revision"
[[ -x "$compiler/bootstrap.sh" && -d "$release/antt" && -d "$release/x86-model" ]] ||
    fail "Incomplete upstream source"
echo "Source: $release"
if [[ "$mode" == source ]] || ready; then exit; fi
(cd "$release/antt" && rustup target add x86_64-unknown-linux-musl)
rm -f "$release/.sculta-complete"
if [[ ${RATTLE_RESUME:-0} == 1 ]]; then
    runner=$(realpath "$(dirname "$0")/resume-bootstrap.sh")
    (cd "$compiler" && bash "$runner")
else
    (cd "$compiler" && ./bootstrap.sh)
fi
touch "$release/.sculta-complete"
ready || fail "Bootstrap did not produce build/rattle"
echo "Compiler ready: $compiler/build/rattle"
