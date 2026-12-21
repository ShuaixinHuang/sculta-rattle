#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Called in the pinned rattle checkout with the toolchain lock held.
set -euo pipefail
source bootstrap/steps.sh

positive() { [[ $1 =~ ^[1-9][0-9]{0,3}$ ]] || { echo "Invalid $2: $1" >&2; exit 2; }; }
memory=${RATTLE_JOB_GIB:-4}
positive "$memory" RATTLE_JOB_GIB
available=$(awk '/^MemAvailable:/ {print int($2/1048576)}' /proc/meminfo)
if [[ -r /sys/fs/cgroup/memory.max && -r /sys/fs/cgroup/memory.current ]]; then
    limit=$(cat /sys/fs/cgroup/memory.max)
    if [[ $limit =~ ^[0-9]+$ ]]; then
        left=$(( (limit - $(cat /sys/fs/cgroup/memory.current)) / 1073741824 ))
        if ((left < available)); then available=$left; fi
    fi
fi
jobs=${RATTLE_JOBS:-$(nproc)}
positive "$jobs" RATTLE_JOBS
fit=$(( (available - 1) / memory ))
if ((fit < 1)); then fit=1; fi
if ((jobs > fit)); then jobs=$fit; fi
export JOBS=$jobs JOB_MEMORY=$memory CARGO_BUILD_JOBS=$jobs
export ANTT_CACHE_DIR=$PWD/build/stage1/antt-cache
unset SOURCE_BYTES BATCH BATCH_BYTES
echo "Bootstrap: up to $JOBS Cargo and AnTT jobs, $memory GiB per initial AnTT worker"

# Immutable snapshots live outside the stage directories. Publish only after
# the entire stage succeeds. The checkout is private to this bootstrap mode.
state=.sculta-checkpoints-v1
mkdir -p "$state" build/stage{1..5}
tmp=
monitor=
cleanup() {
    if [[ -n $monitor ]]; then kill "$monitor" 2>/dev/null || true; fi
    if [[ -n $tmp ]]; then rm -rf -- "$tmp"; fi
}
trap cleanup EXIT

# Keep the v1 ordering and hash each file once. Reject links and special
# files before hashing so cp -a cannot restore unchecked entries.
stage_manifest() {
    local unexpected
    unexpected=$(find build ! -type d ! -type f -print -quit) || return 1
    [[ -z $unexpected ]] || return 1
    find build -type f -print0 | sort -z | xargs -0 -r sha256sum
}

save_stage() {
    local number=$1
    shift
    tmp=$(mktemp -d "$state/.saving.XXXXXXXX")
    cp -a --parents -- "$@" "$tmp/"
    (cd "$tmp" && stage_manifest > SHA256SUMS && test -s SHA256SUMS)
    mv -T "$tmp" "$state/$number"
    tmp=
    echo "Saved stage $number"
}

restore_stage() {
    local dir=$state/$1
    if ! (cd "$dir" && [[ -f SHA256SUMS && -s SHA256SUMS && ! -L SHA256SUMS ]] &&
          stage_manifest | cmp -s - SHA256SUMS); then
        echo "Stage $1 checkpoint verification FAILED: $dir" >&2
        return 1
    fi
    cp -a -- "$dir/build/." build/
    echo "Restored stage $1"
}

# The pinned assembler clears completed evaluations before each run.
# Generate private launchers in build/ so the upstream checkout stays intact.
# Keep the original $0 for scripts that resolve paths relative to themselves.
assemble_cached() {
    local script=$here/../../bootstrap/assemble.sh
    {
        printf '%s\n' "$JOBS"
        sha256sum "$script" src/Whole.antt src/Mir[0-9]*.antt statics src/BuiltIn.antt src/Definers.antt
    } > assembly.inputs.new
    if ! cmp -s assembly.inputs.new assembly.inputs; then
        rm -f Survey* Piece* Count
        mv assembly.inputs.new assembly.inputs
    fi
    # Recreate derived lists every time. AnTT publishes raw results by rename.
    sed 's/^rm -f _\* Survey\* Entries\* Piece\* Count /rm -f _* Survey*.lines Entries* /' \
        "$script" > .assemble-resume.sh
    bash -c 'source ./.assemble-resume.sh' "$script" made
}

prepare_launchers() {
    export -f assemble_cached
    sed 's@^.*bootstrap/assemble.sh" made$@assemble_cached@' \
        reference/stage0/stage0.sh > build/sculta-stage0.sh
    grep -qx assemble_cached build/sculta-stage0.sh
    sed 's@reference/stage0/stage0.sh --unproved@bash -c '\''source build/sculta-stage0.sh'\'' reference/stage0/stage0.sh --unproved@' \
        bootstrap/steps.sh > build/sculta-steps.sh
    grep -q 'source build/sculta-stage0.sh' build/sculta-steps.sh
    source build/sculta-steps.sh
}

progress() {
    local work=build/stage1/bootstrap.work
    while sleep 30; do
        if [[ -d $work ]]; then
            find "$work" -maxdepth 1 -type f -printf '%f\n' |
                awk '/^Mir[0-9]+$/ {m++} /^Survey_[0-9]+_[a-z]+$/ {s++}
                     /^Piece[0-9]+$/ {p++}
                     END {printf "Stage 1 completed batches: MIR %d, survey %d, code %d\n",m,s,p}'
        fi
    done
}

echo "Stage 0"
if [[ -d $state/0 ]]; then
    restore_stage 0
else
    build_antt
    generate_sources
    save_stage 0 build/cargo/release/antt build/compiler
fi
bootstrap/mounts/generate.sh

echo "Stage 1"
if [[ -d $state/1 ]]; then
    restore_stage 1
else
    # AnTT reuses completed evaluations in bootstrap.work and ignores .out files.
    prepare_launchers
    progress &
    monitor=$!
    compile_with_antt build/stage1/bootstrap
    kill "$monitor" 2>/dev/null || true
    wait "$monitor" || true
    monitor=
    require_plain_files build/stage1/bootstrap
    save_stage 1 build/stage1/bootstrap
fi

for stage in 2 3 4 5; do
    echo "Stage $stage"
    dir=build/stage$stage
    rm -rf -- "$dir"
    mkdir "$dir"
    if [[ -d $state/$stage ]]; then
        restore_stage "$stage"
        continue
    fi
    previous=build/stage$((stage-1))/rattle
    if ((stage == 2)); then
        previous=build/stage1/bootstrap
        compile_with_prover "$previous" "$dir"
        build_image
    elif ((stage == 3)); then
        optimize "$previous" "$dir"
    else
        optimize "$previous" "$dir" -O3 --profile compiler/cli/rattle/profile.txt
    fi
    link "$previous" "$dir" rattle --image "$image"
    require_plain_files "$dir/rattle"
    case $stage in
        2) save_stage 2 "$dir/rattle" "$image" ;;
        3) save_stage 3 "$dir/rattle" ;;
        4) save_stage 4 "$dir" ;;
    esac
done
diff --recursive --brief build/stage4 build/stage5
install build/stage5/rattle build/rattle
sha256sum build/rattle
