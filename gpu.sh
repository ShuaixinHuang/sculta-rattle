#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build/gpu
exec 9>build/gpu/lock
flock -n 9 || { echo "Render already running"; exit 1; }
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv
[[ $(uname -m) == x86_64 ]] || { echo "Requires x86_64 Linux"; exit 1; }
(( $(df -Pk . | awk 'END {print $4}') > 4194304 )) || { echo "Need 4 GiB free"; exit 1; }
ff=$(command -v ffmpeg || true)
if [[ -z "$ff" ]]; then
  python3 -m pip install --target build/tools imageio-ffmpeg==0.6.0
  ff=$(PYTHONPATH=build/tools python3 -c 'import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())')
fi
bin=$(command -v blender || true)
if [[ -z "$bin" ]] || ! "$bin" -v | grep -E '^Blender 4\.[5]' >/dev/null; then
  version=blender-4.5.3-linux-x64
  bin="$PWD/build/$version/blender"
  if [[ ! -x "$bin" ]]; then
    echo 'Fetching official Blender 4.5.3'
    (
      cd build
      url=https://download.blender.org/release/Blender4.5
      curl --connect-timeout 12 --max-time 600 --retry 1 -C - -fL "$url/$version.tar.xz" -o "$version.tar.xz"
      curl --connect-timeout 12 --max-time 30 -fsSL "$url/blender-4.5.3.sha256" | grep -F "$version.tar.xz" | sha256sum -c -
      tar -xf "$version.tar.xz"
    )
  fi
fi
echo "Rendering to $PWD/build/gpu"
unset LOCAL_SMOKE
"$bin" -b --factory-startup --python-exit-code 1 -P showcase/gpu.py >build/gpu/blender.log 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' INT TERM
while kill -0 "$pid" 2>/dev/null; do
  sleep 5
  grep -E '^(Using (OPTIX|CUDA)|Preview ready|Progress)' build/gpu/blender.log | tail -1 || true
done
wait "$pid" || { tail -25 build/gpu/blender.log; exit 1; }
[[ ${PREVIEW_ONLY:-0} != 1 ]] || exit 0
for lang in EN ZH; do
  src=showcase/Sculta-Rattle-EN.mp4
  [[ $lang == EN ]] || src=showcase/Sculta-Rattle.mp4
  "$ff" -v error -y -i "$src" -framerate 25 -i build/gpu/%04d.png \
    -filter_complex '[1:v]scale=900:846[stage];[0:v][stage]overlay=956:118:shortest=1[v]' \
    -map '[v]' -map 0:a -c:v libx264 -preset fast -crf 18 -pix_fmt yuv420p -c:a copy -movflags faststart "build/gpu/$lang.mp4"
  "$ff" -v error -xerror -i "build/gpu/$lang.mp4" -f null -
done
echo "DONE: $PWD/build/gpu/{EN,ZH}.mp4"
