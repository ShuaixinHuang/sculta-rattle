#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
cp "$(dirname "$0")/../gpu.sh" "$tmp"
cd "$tmp"
mkdir -p showcase build/gpu
ffmpeg -v error -f lavfi -i color=s=64x64:r=25:d=24 -f lavfi -i sine=duration=24 \
  -c:v libx264 -c:a aac showcase/Sculta-Rattle-EN.mp4
ffmpeg -v error -f lavfi -i color=s=32x32 -frames:v 1 -threads 1 build/gpu/0000.png
for n in {0001..0599}; do ln build/gpu/0000.png "build/gpu/$n.png"; done
echo old > build/gpu/EN.mp4
echo old > build/gpu/ZH.mp4
fail_safe() {
  if bash gpu.sh --encode-only >log 2>&1; then exit 1; fi
  grep -qx old build/gpu/EN.mp4
  grep -qx old build/gpu/ZH.mp4
  if compgen -G 'build/gpu/.encode.*' >/dev/null; then exit 1; fi
}
rm build/gpu/0300.png
fail_safe
grep -q '0300.png' log
echo corrupt >build/gpu/0300.png
fail_safe
rm build/gpu/0300.png
ln build/gpu/0000.png build/gpu/0300.png
# Missing second movie must not publish the successful first one.
fail_safe
grep -q 'Sculta-Rattle.mp4' log
# A decodable but truncated movie should fail the frame count check.
ffmpeg -v error -i showcase/Sculta-Rattle-EN.mp4 -t 1 -c:v libx264 -c:a copy showcase/Sculta-Rattle.mp4
fail_safe
grep -q 'expected 600' log
cp showcase/Sculta-Rattle-EN.mp4 showcase/Sculta-Rattle.mp4
bash gpu.sh --encode-only
for lang in EN ZH; do
  count=$(ffprobe -v error -select_streams v:0 -show_entries stream=nb_frames \
    -of csv=p=0 "build/gpu/$lang.mp4")
  [[ $count == 600 ]]
done
