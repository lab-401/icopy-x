"""A successful process alone cannot establish FPGA compatibility."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

SPEC = importlib.util.spec_from_file_location(
    'pm3_client_smoke', Path(__file__).resolve().parents[2] / 'tools/pm3_client_smoke.py')
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


@pytest.mark.parametrize('part', smoke.PARTS)
def test_requires_correct_diagnostic_and_complete_exchange(part):
    commands = [smoke.PING, smoke.CAPABILITIES, smoke.VERSION, smoke.UNIQUE_ID, smoke.QUIT]
    output = ('Communicating with PM3\nfpga_icopyx_hf.ncd image ' + part + '\nAT91SAM7S512\n')
    correct = output + ('chip mismatch' if part != smoke.PARTS[0] else '')
    result = SimpleNamespace(returncode=0, stdout=correct.encode())
    smoke.check_result(result, commands, [], part)
    wrong = output + ('chip mismatch' if part == smoke.PARTS[0] else '')
    with pytest.raises(ValueError, match='Incorrect FPGA diagnostic'):
        smoke.check_result(SimpleNamespace(returncode=0, stdout=wrong.encode()), commands, [], part)
    with pytest.raises(ValueError, match='Incomplete PM3 exchange'):
        smoke.check_result(result, commands[:-1], [], part)
    with pytest.raises(ValueError, match='Client/fixture failed'):
        smoke.check_result(result, commands, ['Unsupported packet'], part)


def test_startup_failure_retains_evidence(tmp_path, monkeypatch):
    binary = tmp_path / 'client.exe'
    binary.write_bytes(b'fixture')
    monkeypatch.setattr(smoke, 'execute', lambda *a: SimpleNamespace(returncode=0xc0000135, stdout=b''))
    output = tmp_path / 'report'
    report = smoke.smoke(binary, output)
    assert report['status'] == 'FAIL'
    assert 'startup failed' in report['error']
    assert report['cases'] == []
    assert (output / 'report.json').is_file()
