#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Make a separate build with one revised operation. The original executables stay intact.
set -euo pipefail
cd "$(dirname "$0")"
dst=$(realpath -m "${1:?Provide a new directory for the cached variant}")
if [[ -e "$dst" || "$dst/" == "$PWD/"* ]];then echo "Please choose a new sibling directory" >&2; exit 2;fi
mkdir -p "$dst"
cp -a bin src tests upstream scene licenses LICENSE NOTICE.md rebuild.sh build-watch.sh requirements.txt "$dst/"
python3 - "$dst/src/horology.inc" <<'PY'
from pathlib import Path
import sys
p=Path(sys.argv[1])
a=p.read_text()
b=a.index('fn rose(')
e=a.index('// Involute flanks',b)
p.write_text(a[:b]+Path('variant/rose-cached.inc').read_text()+'\n\n'+a[e:])
PY
if [[ -n "${2:-}" ]];then
    bash "$dst/rebuild.sh" "$2"
else
    (cd "$dst" && python3 src/compose.py)
    cp variant/bin/meridian-{rust,rattle} "$dst/bin/"
fi
