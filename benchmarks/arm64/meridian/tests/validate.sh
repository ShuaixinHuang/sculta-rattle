#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Supply the directory written by scene/stress.py and optionally GODOT and NODE_PATH.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
work=$(realpath "${1:?Run folder required}")
test -f "$work/results/summary.json"
cd "$work/models"
mkdir -p ../audit
for level in high travel stress; do
    if ! test -f "$level-rust.glb"; then continue; fi
    echo "Verifying $level"
    python3 "$root/scene/check.py" "$level-rust" "$level-rattle" > "../audit/$level.json"
    python3 "$root/scene/attributes.py" "$level-rust.glb" "$level-rattle.glb" > "../audit/$level-attributes.json"
    python3 - "../audit/$level.json" <<'PY'
import sys,json
s=json.load(open(sys.argv[1]))
print(s['source'],s['glb_buffers_identical'],s['layout_identical'],flush=True)
PY
    if command -v node >/dev/null && (cd "$root/tests";node -e 'require("gltf-validator")' >/dev/null 2>&1); then
        node "$root/tests/validate.cjs" "$level-rust.glb" "$level-rattle.glb"
        mv "$level-rust.glb.validation.json" "$level-rattle.glb.validation.json" ../audit/
    fi
    if [[ -n "${GODOT:-}" && "$level" == high ]];then
        for engine in rust rattle;do
            part="$level-$engine"
            read -r instances triangles < <(python3 -c 'import sys,json;d=json.load(open(sys.argv[1])); print(d["instances"],d["triangles_drawn"])' "$part/pack.json")
            GODOT_SILENCE_ROOT_WARNING=1 "$GODOT" --headless --path "$root/tests/godot" --script res://check.gd -- "$PWD/$part.glb" "$instances" "$triangles" 2>&1 | tee "../audit/$part.godot.txt"
        done
    fi
done
