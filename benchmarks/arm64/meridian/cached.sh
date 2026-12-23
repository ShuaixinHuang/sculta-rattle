#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Make a separate build with one revised operation. The original executables stay intact.
set -euo pipefail
dst=$(realpath -m "${1:?Provide a new directory for the cached variant}")
sdk=$(realpath "${2:?Provide the extracted Rattle 0.20.0 SDK}")
cd "$(dirname "$0")"
if [[ -e "$dst" || "$dst/" == "$PWD/"* ]];then echo "Please choose a new sibling directory" >&2; exit 2;fi
mkdir "$dst"
cp -a src tests scene rebuild.sh build-watch.sh requirements.txt "$dst/"
python3 - "$dst/src/horology.inc" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
a=p.read_text()
b=a.index('fn rose(')
e=a.index('// Involute flanks',b)
p.write_text(a[:b]+Path('variant/rose-cached.inc').read_text()+'\n\n'+a[e:])
PY
bash "$dst/rebuild.sh" "$sdk" "$(realpath ../../..)"
