#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Exercise source staging without network access or a native build.
set -euo pipefail
unset RATTLE_DIR
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
export RATTLE_CACHE="$work/compiler cache"
export RATTLE_SOURCE="$work/local source"
git init -q "$RATTLE_SOURCE"
mkdir -p "$RATTLE_SOURCE"/{antt,rattle,x86-model}
touch "$RATTLE_SOURCE"/{antt,x86-model}/placeholder "$RATTLE_SOURCE/rattle/bootstrap.sh"
chmod +x "$RATTLE_SOURCE/rattle/bootstrap.sh"
git -C "$RATTLE_SOURCE" add .
git -C "$RATTLE_SOURCE" -c user.name=fixture -c user.email=fixture@example.invalid \
    -c commit.gpgsign=false commit -qm fixture
rev=$(git -C "$RATTLE_SOURCE" rev-parse HEAD)
sed "s/^revision=.*/revision=$rev/" tools/rattle-toolchain.sh > "$work/tool"
bash "$work/tool" source
dir=$(bash "$work/tool" path)
[[ "$dir" == "$RATTLE_CACHE/$rev/rattle" && -x "$dir/bootstrap.sh" ]]
export RATTLE_SOURCE="$work/unavailable"
bash "$work/tool" source
if RATTLE_DIR="$dir" bash "$work/tool" build 2>/dev/null; then exit 1; fi
git -C "$dir" -c user.name=fixture -c user.email=fixture@example.invalid \
    -c commit.gpgsign=false commit --allow-empty -qm changed
if bash "$work/tool" source 2>/dev/null; then exit 1; fi
echo "Offline compiler source, cache and rejection checks passed"

# Exercise bundled source restoration and ensure invalid binary packs fail closed.
mkdir -p "$work/kit"/{tools,vendor/rattle}
cp "$work/tool" "$work/kit/tools/rattle-toolchain.sh"
cp tools/embedded.sh "$work/kit/tools/"
git -C "$work/local source" pack-objects --stdout --all > "$work/kit/vendor/rattle-source.pack"
unset RATTLE_SOURCE
export RATTLE_CACHE="$work/restored"
bash "$work/kit/tools/rattle-toolchain.sh" source
[[ $(git -C "$RATTLE_CACHE/$rev" rev-parse HEAD) == "$rev" ]]
echo "invalid" > "$work/kit/vendor/rattle/SHA256SUMS"
if bash "$work/kit/tools/embedded.sh" native 2>/dev/null; then exit 1; fi
echo "Bundled source and corrupt manifest checks passed"
