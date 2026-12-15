#!/usr/bin/env python3
"""Trim a PyInstaller bundle before it goes into the AppImage.

Removes Qt's GTK3 theme plugin and the GTK/Cairo/Pango libraries it pulled in
(mixing those with the host's GTK stack is a common cause of AppImage crashes),
the C++ runtime (the host's newer one must be used so graphics drivers load),
and Qt translations. Then deletes any bundled library nothing needs anymore.

    python3 prune_bundle.py path/to/dist/AutoPad
"""
import struct, sys
from pathlib import Path

ALWAYS_REMOVE = ('libstdc++.so', 'libgcc_s.so')
DROP_DIRS = ('PySide6/Qt/translations',)
DROP_PLUGINS = ('platformthemes/libqgtk3.so',)


def needed(path):
    """DT_NEEDED entries of a 64-bit little-endian ELF file (empty if not ELF)."""
    try:
        data = path.read_bytes()
    except OSError:
        return []
    if data[:4] != b'\x7fELF' or data[4] != 2 or data[5] != 1:
        return []
    shoff, = struct.unpack_from('<Q', data, 0x28)
    shentsize, shnum = struct.unpack_from('<HH', data, 0x3A)
    sections = [struct.unpack_from('<IIQQQQIIQQ', data, shoff + i * shentsize) for i in range(shnum)]
    out = []
    for s in sections:
        if s[1] != 6:                       # SHT_DYNAMIC
            continue
        strtab = sections[s[6]]             # sh_link -> string table
        stroff = strtab[4]
        for off in range(s[4], s[4] + s[5], 16):
            tag, val = struct.unpack_from('<qQ', data, off)
            if tag == 0:
                break
            if tag == 1:                    # DT_NEEDED
                end = data.index(b'\0', stroff + val)
                out.append(data[stroff + val:end].decode())
    return out


def main(dist):
    dist = Path(dist)
    internal = dist / '_internal'
    removed = 0
    for d in DROP_DIRS:
        p = internal / d
        if p.is_dir():
            for f in sorted(p.rglob('*'), reverse=True):
                f.unlink() if f.is_file() else f.rmdir()
            p.rmdir()
    plugins = internal / 'PySide6/Qt/plugins'
    for rel in DROP_PLUGINS:
        p = plugins / rel
        if p.exists():
            p.unlink()
    for f in internal.iterdir():
        if f.name.startswith(ALWAYS_REMOVE):
            f.unlink()
            removed += 1

    # Libraries PyInstaller copied from the build system sit directly in _internal.
    candidates = {f.name: f for f in internal.iterdir() if f.is_file() and '.so' in f.name}
    qtlib = internal / 'PySide6/Qt/lib'
    roots = [dist / 'AutoPad'] + [f for f in internal.rglob('*') if f.is_file() and f.parent != internal
                                  and ('.so' in f.name)]
    keep, todo = set(), list(roots)
    seen = set()
    while todo:
        f = todo.pop()
        if f in seen:
            continue
        seen.add(f)
        for name in needed(f):
            if name in candidates:
                keep.add(name)
                todo.append(candidates[name])
            elif (qtlib / name).exists():
                todo.append(qtlib / name)
    # libpython is loaded by the bootloader with dlopen, not DT_NEEDED.
    for name, f in candidates.items():
        if name.startswith('libpython') or name in keep:
            continue
        f.unlink()
        removed += 1
    print(f'pruned {removed} libraries')


if __name__ == '__main__':
    main(sys.argv[1])
