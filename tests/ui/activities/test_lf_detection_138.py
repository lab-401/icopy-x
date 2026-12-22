"""Replay the LF search and T55xx detection outcomes from issue 138."""
from types import SimpleNamespace

import pytest

import executor
import scan
import tagtypes


NO_PROTOCOL = "[-] No known 125/134 kHz tags found!\n"
CHIPSET = "[=] Searching for auth LF and special cases...\n[+] Chipset... T55xx\n"


@pytest.fixture
def replay(monkeypatch):
    results = {}

    def respond(command, *args, **kwargs):
        monkeypatch.setattr(executor, 'CONTENT_OUT_IN__TXT_CACHE', results.pop(command))
        return 1

    monkeypatch.setattr(executor, 'startPM3Task', respond)
    return results


def test_valid_em410x_with_t55xx_hint(replay):
    replay['lf sea'] = ("[+] EM 410x ID 0012345678\n[+] EM410x ( RF/64 )\n"
                        "[+] Valid EM410x ID found!\n" + CHIPSET)
    result = scan.scan_lfsea()
    assert result['found']
    assert result['type'] == tagtypes.EM410X_ID
    assert result['data'] == '0012345678'


@pytest.mark.parametrize('duration_ms', [10480, 10494, 11163, 30000])
def test_slow_lf_search_is_bounded_and_does_not_replay(monkeypatch, duration_ms):
    """Use the real executor's poll and drain with a virtual response clock."""
    calls = []

    class SlowSearch:
        now = 0.0

        def sendall(self, data):
            calls.append(data)

        def settimeout(self, seconds):
            self.timeout = seconds

        def recv(self, size):
            self.now += self.timeout
            if self.now < duration_ms / 1000:
                raise executor.socket.timeout
            return b"[=] Couldn't identify a chipset\nNikola.D: 0\n"

    wire = SlowSearch()
    monkeypatch.setattr(executor, 'time', SimpleNamespace(monotonic=lambda: wire.now))
    monkeypatch.setattr(executor, '_socket_instance', wire)
    monkeypatch.setattr(executor, 'pm3_compat', None)
    monkeypatch.setattr(executor, 'pm3_localize', None)
    monkeypatch.setattr(executor, '_pipeline_uncertain', False)
    monkeypatch.setattr(executor, '_pipeline_needs_cleanup', False)
    monkeypatch.setattr(executor, '_consecutive_reworks', 0)
    monkeypatch.setattr(executor, 'CONTENT_OUT_IN__TXT_CACHE', '')
    result = scan.scan_lfsea()
    expected = scan.createTagNoFound(1) if duration_ms < 30000 else scan.createExecTimeout(1)
    assert result == expected
    assert calls == [b'Nikola.D.CMD = lf sea\n']
    assert executor._pipeline_uncertain is (duration_ms == 30000)
    assert wire.now <= 15 + executor.RESPONSE_DRAIN_SECONDS + 0.001


@pytest.mark.parametrize('word', ['000880E0', '000880E8', '00148040'])
def test_t55xx_detection_accepts_other_block_zero_values(replay, monkeypatch, word):
    import lft55xx

    monkeypatch.setattr(lft55xx, 'KEY_TEMP', None)
    monkeypatch.setattr(lft55xx, 'DUMP_TEMP', None)
    replay['lf t55xx detect'] = (
        '[=] Chip type......... T55x7\n[=] Modulation........ ASK\n'
        '[=] Block0............ ' + word + ' (auto detect)\n')
    result = scan.scan_t55xx()
    assert result['found'] and result['b0'] == word
    assert lft55xx.parser_b0() == word


@pytest.mark.parametrize('text', [
    'ambiguous, one of:\n[=]                    000880E0\n[=]                    000880E8',
    '000880E',
    '000880E00',
    '\n000880E0',
])
def test_incomplete_or_ambiguous_block_zero_stays_unknown(monkeypatch, text):
    import lft55xx

    monkeypatch.setattr(executor, 'CONTENT_OUT_IN__TXT_CACHE',
                        '[=] Chip type......... T55x7\n[=] Block0............ ' + text + '\n')
    assert lft55xx.parser_b0() == ''
    assert lft55xx.parser()['b0'] == ''


@pytest.mark.parametrize('suffix', [CHIPSET, "[=] Couldn't identify a chipset\n"])
def test_no_protocol_and_failed_modulation_detection(replay, suffix):
    replay['lf sea'] = NO_PROTOCOL + suffix
    replay['lf t55xx detect'] = "[!] Could not detect modulation automatically.\n"
    assert scan.scan_lfsea() == scan.createTagNoFound(1)
    assert scan.scan_t55xx() == scan.createTagNoFound(3)
    assert not replay


@pytest.mark.parametrize('completed', [False, True], ids=['command-failed', 'clean-miss'])
def test_mixed_scan_stops_only_on_command_failure(monkeypatch, completed):
    """After an uncertain command, don't start new detection stages in that scan."""
    import lft55xx

    monkeypatch.setattr(lft55xx, 'KEY_TEMP', None)
    monkeypatch.setattr(scan, 'INFOS_CACHE_ENABLE', False)
    attempts = []
    results = []
    scanner = scan.Scanner()
    scanner.call_resulted = results.append
    monkeypatch.setattr(scan, 'scan_14a', lambda: scan.createTagNoFound(0))
    monkeypatch.setattr(scan, 'scan_lfsea', lambda: scan.createTagNoFound(1))
    monkeypatch.setattr(scan, 'scan_hfsea', lambda: scan.createTagNoFound(2))

    def detect(command, *args, **kwargs):
        attempts.append(command)
        reply = "Could not detect modulation automatically." if completed else ""
        monkeypatch.setattr(executor, 'CONTENT_OUT_IN__TXT_CACHE', reply)
        return 1 if completed else -1

    def other_stage(name, progress):
        attempts.append(name)
        return scan.createTagNoFound(progress)

    monkeypatch.setattr(executor, 'startPM3Task', detect)
    monkeypatch.setattr(scan, 'scan_em4x05', lambda: other_stage('em', 4))
    monkeypatch.setattr(scan, 'scan_felica', lambda: other_stage('felica', 5))
    scanner.scan_all_synchronous()
    if completed:
        assert attempts == ['lf t55xx detect', 'em', 'felica']
        assert results == [scan.createTagNoFound(5)]
    else:
        assert attempts == ['lf t55xx detect']
        assert results == [scan.createExecTimeout(3)]

    # A fresh HF attempt must be allowed without a retry of the old request.
    good = {'found': True, 'type': tagtypes.M1_S50_1K_4B, 'progress': 0}
    monkeypatch.setattr(scan, 'scan_14a', lambda: good)
    scanner.scan_all_synchronous()
    assert results[-1] == good
    assert attempts.count('lf t55xx detect') == 1
