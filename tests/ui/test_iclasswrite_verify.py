"""Regression tests for iclasswrite.verify readback parsing (PR #139, Astra A001).

Verify must not return success when readback bytes mismatch, with or
without whitespace before /0x, and must reject unparseable readback
instead of skipping the comparison.
"""
import pytest

import iclasswrite


class FakeExecutor:
    def __init__(self, content):
        self._content = content

    def startPM3Task(self, cmd, timeout):
        return 0

    def getPrintContent(self):
        return self._content


@pytest.fixture
def dump_file(tmp_path):
    data = bytearray(19 * 8)
    data[7 * 8:8 * 8] = bytes.fromhex('0000000006C804C9')
    path = tmp_path / 'dump.bin'
    path.write_bytes(bytes(data))
    return str(path)


def run_verify(monkeypatch, dump_file, content):
    monkeypatch.setattr(iclasswrite, 'hficlass', None)
    monkeypatch.setattr(iclasswrite, 'executor', FakeExecutor(content))
    monkeypatch.setattr(iclasswrite, 'getNeedWriteBlock', lambda typ: [7])
    return iclasswrite.verify({'type': 17, 'key': '2020666666668888'}, dump_file)


def test_verify_match_no_space(monkeypatch, dump_file):
    content = ' block   7/0x07 : 00 00 00 00 06 C8 04 C9'
    assert run_verify(monkeypatch, dump_file, content) == 1


def test_verify_match_space_before_0x(monkeypatch, dump_file):
    content = ' block 7 /0x07 : 00 00 00 00 06 C8 04 C9'
    assert run_verify(monkeypatch, dump_file, content) == 1


def test_verify_mismatch_no_space(monkeypatch, dump_file):
    content = ' block   7/0x07 : 00 00 00 00 06 C8 04 CA'
    assert run_verify(monkeypatch, dump_file, content) == -1


def test_verify_mismatch_space_before_0x(monkeypatch, dump_file):
    content = ' block 7 /0x07 : 00 00 00 00 06 C8 04 CA'
    assert run_verify(monkeypatch, dump_file, content) == -1


def test_verify_unparseable_readback_rejected(monkeypatch, dump_file):
    content = 'hf iclass rdbl failed: no tag found'
    assert run_verify(monkeypatch, dump_file, content) == -1


KEY_A = 'A' * 16
KEY_B = 'B' * 16
DEFAULT_KEY = '2020666666668888'
WRBL = 'hf iclass wrbl --blk 7 -d 0000000006C804C9 -k '
RDBL = 'hf iclass rdbl --blk 07 -k '


class RecordingExecutor:
    def __init__(self, content=''):
        self._content = content
        self.commands = []

    def startPM3Task(self, cmd, timeout):
        self.commands.append(cmd)
        return 0

    def getPrintContent(self):
        return self._content

    def hasKeyword(self, keyword):
        return True


def run_write(monkeypatch, infos, bundle):
    executor = RecordingExecutor()
    monkeypatch.setattr(iclasswrite, 'executor', executor)
    monkeypatch.setattr(iclasswrite, 'getNeedWriteBlock', lambda typ: [7])
    assert iclasswrite.write(infos, bundle) == 1
    return executor.commands


def test_write_infos_key_wins(monkeypatch, dump_file):
    cmds = run_write(monkeypatch, {'type': 17, 'key': KEY_A},
                     {'file': dump_file, 'key': KEY_B})
    assert cmds == [WRBL + KEY_A]


def test_write_bundle_key_fallback(monkeypatch, dump_file):
    cmds = run_write(monkeypatch, {'type': 17},
                     {'file': dump_file, 'key': KEY_B})
    assert cmds == [WRBL + KEY_B]


def test_write_default_key_fallback(monkeypatch, dump_file):
    cmds = run_write(monkeypatch, {'type': 17}, dump_file)
    assert cmds == [WRBL + DEFAULT_KEY]


def run_verify_key(monkeypatch, infos, bundle):
    content = ' block   7/0x07 : 00 00 00 00 06 C8 04 C9'
    executor = RecordingExecutor(content)
    monkeypatch.setattr(iclasswrite, 'hficlass', None)
    monkeypatch.setattr(iclasswrite, 'executor', executor)
    monkeypatch.setattr(iclasswrite, 'getNeedWriteBlock', lambda typ: [7])
    assert iclasswrite.verify(infos, bundle) == 1
    return executor.commands


def test_verify_infos_key_wins(monkeypatch, dump_file):
    cmds = run_verify_key(monkeypatch, {'type': 17, 'key': KEY_A},
                          {'file': dump_file, 'key': KEY_B})
    assert cmds == [RDBL + KEY_A]


def test_verify_bundle_key_fallback(monkeypatch, dump_file):
    cmds = run_verify_key(monkeypatch, {'type': 17},
                          {'file': dump_file, 'key': KEY_B})
    assert cmds == [RDBL + KEY_B]


def test_verify_default_key_fallback(monkeypatch, dump_file):
    cmds = run_verify_key(monkeypatch, {'type': 17}, dump_file)
    assert cmds == [RDBL + DEFAULT_KEY]
