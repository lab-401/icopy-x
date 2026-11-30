"""Toolchain dependency changes must not produce a non-starting companion."""
import importlib.util
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    'pm3_windows_bundle', Path(__file__).resolve().parents[2] / 'tools/pm3_windows_bundle.py')
bundle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bundle)


def test_collects_actual_zlib_and_transitive_dlls(tmp_path, monkeypatch):
    output, mingw, system = [tmp_path / n for n in ('out', 'mingw', 'system')]
    for directory in (output, mingw, system):
        directory.mkdir()
    binary = output / 'proxmark3.exe'
    binary.write_bytes(b'client')
    (mingw / 'libz-1.dll').write_bytes(b'new zlib')
    (mingw / 'zlib1.dll').write_bytes(b'unused compatibility library')
    (mingw / 'libwinpthread-1.dll').write_bytes(b'threads')
    (system / 'KERNEL32.dll').write_bytes(b'Windows supplied')
    imports = {'proxmark3.exe': ['libz-1.dll', 'KERNEL32.dll'],
               'libz-1.dll': ['libwinpthread-1.dll', 'KERNEL32.dll'],
               'libwinpthread-1.dll': ['libz-1.dll', 'KERNEL32.dll']}
    monkeypatch.setattr(bundle, 'imports', lambda path, _: imports[path.name])
    assert bundle.bundle(binary, mingw, system, 'objdump') == ['libwinpthread-1.dll', 'libz-1.dll']
    assert (output / 'libz-1.dll').read_bytes() == b'new zlib'
    assert not (output / 'zlib1.dll').exists()
    assert not (output / 'KERNEL32.dll').exists()
    (mingw / 'libwinpthread-1.dll').unlink()
    with pytest.raises(ValueError, match='Unresolved DLL import libwinpthread-1.dll'):
        bundle.bundle(binary, mingw, system, 'objdump')


@pytest.mark.parametrize('output', ['', 'DLL Name: ../escape.dll', 'DLL Name: C:\\escape.dll'])
def test_invalid_imports_fail(monkeypatch, output):
    monkeypatch.setattr(bundle.subprocess, 'check_output', lambda *a, **kw: output)
    with pytest.raises(ValueError):
        bundle.imports('client.exe', 'objdump')
