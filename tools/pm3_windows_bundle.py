#!/usr/bin/env python3
"""Bundle the MinGW DLLs actually imported by a built Windows PM3 client."""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess


def imports(binary, objdump):
    output = subprocess.check_output([str(objdump), '-p', str(binary)], text=True)
    names = re.findall(r'^\s*DLL Name:\s*(\S+)\s*$', output, re.MULTILINE)
    if not names:
        raise ValueError('No PE imports found: ' + str(binary))
    for name in names:
        if '/' in name or '\\' in name or not name.lower().endswith('.dll'):
            raise ValueError('Invalid DLL import: ' + name)
    return names


def bundle(binary, mingw_bin, system_dir, objdump):
    """Resolve transitive imports; Windows supplies system DLLs, MinGW the rest."""
    pending = [binary]
    seen = set()
    copied = []
    while pending:
        current = pending.pop()
        for name in imports(current, objdump):
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            source = mingw_bin / name
            if source.is_file():
                target = binary.parent / name
                shutil.copy2(source, target)
                copied.append(name)
                pending.append(target)
            elif not (system_dir / name).is_file():
                raise ValueError('Unresolved DLL import {} from {}'.format(name, current.name))
    return sorted(copied)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--mingw-bin', type=Path, required=True)
    parser.add_argument('--objdump', type=Path, required=True)
    args = parser.parse_args()
    system_dir = Path(os.environ['SystemRoot']) / 'System32'
    for name in bundle(args.binary.resolve(), args.mingw_bin, system_dir, args.objdump):
        print('Bundled ' + name)


if __name__ == '__main__':
    main()
