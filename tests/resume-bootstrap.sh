#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
runner=$(realpath tools/resume-bootstrap.sh)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
mkdir -p bootstrap/mounts reference/stage0
cat > reference/stage0/stage0.sh <<'STAGE'
set -euo pipefail
[[ $1 == --unproved ]]
source bootstrap/steps.sh
run_fixture build/stage1/bootstrap
here=$(realpath reference/stage0)
cd build/stage1/bootstrap.work
mkdir -p src
touch src/{Whole,Mir0,BuiltIn,Definers}.antt statics
"$here/../../bootstrap/assemble.sh" made
STAGE
cat > bootstrap/assemble.sh <<'ASSEMBLY'
set -eu
rm -f _* Survey* Entries* Piece* Count src/{StepSurvey,StepPiece,Entries}*
if [[ ! -e started ]]; then
    touch started Survey_1000_aa Survey_1000_aa.lines
    exit 21
fi
[[ -e Survey_1000_aa && ! -e Survey_1000_aa.lines ]]
ASSEMBLY
printf '#!/bin/bash\nexit 0\n' > bootstrap/mounts/generate.sh
chmod +x bootstrap/mounts/generate.sh
cat > bootstrap/steps.sh <<'STEPS'
image=build/cargo/image.bin
build_antt() {
    echo stage0 >> trace
    mkdir -p build/cargo/release
    echo stage0 > build/cargo/release/antt
}
generate_sources() { mkdir -p build/compiler; echo generated > build/compiler/source; }
require_plain_files() { test -f "$1" && test ! -L "$1"; }
compile_with_antt() {
    reference/stage0/stage0.sh --unproved fake
}
run_fixture() {
    echo "workers $JOBS $JOB_MEMORY" >> trace
    mkdir -p "$1.work"
    if [[ ! -e "$1.work/Mir0" ]]; then
        echo cached > "$1.work/Mir0"
        exit 19
    fi
    grep -qx cached "$1.work/Mir0"
    echo stage1 > "$1"
}
compile_with_prover() { grep -qx stage1 "$1"; echo stage2 >> trace; }
build_image() { echo image > "$image"; }
optimize() {
    grep -qx binary "$1"
    grep -qx image "$image"
    echo "$2" >> trace
    if [[ "$2" == build/stage3 && ! -e retry ]]; then
        touch retry "$2/partial"
        exit 20
    fi
    test ! -e "$2/partial"
}
link() {
    echo binary > "$2/rattle"
    if [[ "$2" == build/stage5 && ! -e agree ]]; then echo changed > "$2/rattle"; fi
}
STEPS
export RATTLE_JOBS=1 RATTLE_JOB_GIB=2
expect_failure() {
    local rc=0
    bash "$runner" >log 2>&1 || rc=$?
    [[ $rc == "$1" && ! -e build/rattle ]] || { cat log; exit 1; }
}
RATTLE_JOBS=0 expect_failure 2
expect_failure 19
expect_failure 21
expect_failure 20
rm build/stage1/bootstrap build/cargo/image.bin
expect_failure 1
grep -q 'differ' log
touch agree
bash "$runner"
test -x build/rattle
[[ $(grep -cx stage0 trace) == 1 && $(grep -cx stage2 trace) == 1 ]]
[[ $(grep -cx 'workers 1 2' trace) == 3 ]]
[[ $(grep -cx build/stage4 trace) == 1 ]]
rm build/rattle
snapshot=.sculta-checkpoints-v1/1
extra=$snapshot/build/stage1/untracked
for kind in file link; do
    if [[ $kind == file ]]; then touch "$extra"; else ln -s bootstrap "$extra"; fi
    expect_failure 1
    grep -q FAILED log
    [[ ! -e build/stage1/untracked && ! -L build/stage1/untracked ]]
    rm "$extra"
done
cp "$snapshot/SHA256SUMS" original
: > "$snapshot/SHA256SUMS"
expect_failure 1
grep -q FAILED log
mv original "$snapshot/SHA256SUMS"
echo damaged > .sculta-checkpoints-v1/1/build/stage1/bootstrap
expect_failure 1
grep -q FAILED log
echo "Bootstrap interruption, recovery, comparison and corruption checks passed"
