#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Prepend the original Sculta Mesh and its writer to one shared profile module."""
from pathlib import Path
import hashlib
root=Path(__file__).resolve().parents[1]
for path,is_rt in [('rust-compat.rt',False),('arm64-fast.rt',True)]:
    code=(root/'upstream'/path).read_text()
    prelude=code[:code.index('struct Point')]
    if not is_rt: prelude=prelude.split('\n',1)[1]
    writer=code[code.index('struct Mesh {'):code.index('fn budget(')]
    profile=(root/'src/horology.inc').read_text()
    out=root/'src'/('horology.rt' if is_rt else 'horology.rs')
    out.write_text(prelude+writer+profile)
    print(out.name,hashlib.sha256(out.read_bytes()).hexdigest())
