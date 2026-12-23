#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Usage: bash build-watch.sh rust|rattle travel|high|stress file.glb
set -euo pipefail
if [[ $# != 3 || "$3" != *.glb ]];then echo 'Usage: bash build-watch.sh rust|rattle travel|high|stress file.glb' >&2;exit 2;fi
dir=$(cd "$(dirname "$0")" && pwd)
if [[ -e "$3" ]];then echo "Output already exists" >&2;exit 2;fi
out=$(realpath -m "$3")
mkdir -p "$(dirname "$out")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
python3 "$dir/scene/emit.py" "$1" "$2" "$work/obj"
python3 "$dir/scene/pack.py" "$work/obj" "$work/file.glb"
mv -n "$work/file.glb" "$out"
sha256sum "$out"
