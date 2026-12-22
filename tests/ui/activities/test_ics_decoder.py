import base64
import json
from pathlib import Path

import pytest

import actstack
import ics_credentials
import ics_decoder
from _constants import KEY_DOWN, KEY_LEFT, KEY_M1, KEY_M2, KEY_OK, KEY_PWR, KEY_RIGHT, KEY_UP
from activity_main import ICSDecoderActivity
from lib.actmain import MainActivity
from tests.ui.conftest import MockCanvas


class LayerCanvas(MockCanvas):
    def tag_lower(self, tag_or_id, below=None):
        lowered = set(self._resolve_ids(tag_or_id))
        self._items = {
            **{key: value for key, value in self._items.items() if key in lowered},
            **{key: value for key, value in self._items.items() if key not in lowered},
        }


@pytest.fixture(autouse=True)
def activity_stack():
    actstack._reset()
    actstack._canvas_factory = lambda: MockCanvas()
    yield
    for activity in list(actstack._ACTIVITY_STACK):
        activity.onDestroy()
    actstack._reset()


@pytest.fixture
def store(tmp_path, monkeypatch):
    saved = ics_credentials.SavedCredentials(str(tmp_path / 'credentials'))
    monkeypatch.setattr(ics_credentials, 'SavedCredentials', lambda: saved)
    return saved


CAPTURED_BLK7 = '1122334455667788'
CAPTURE56_WIEDATA = '00000000000110101101000000000000000011001100011111000011'
CAPTURE56_BLK7 = '01001AD0000CC7C3'


def captured():
    frame = ics_decoder.calculate_wiegand26_parity(165, 1551)
    pacs = '06' + (frame << 6).to_bytes(4, 'big').hex().upper()
    text = ('$A_CARD_START$\r\nBit#:26\r\nPACS#:{}\r\n'
            'Blk7#:1122334455667788\r\n$A_CARD_STOP$\r\n').format(pacs)
    return ics_decoder.parse_block(text)


def validated_capture():
    frame = ics_decoder.calculate_wiegand26_parity(165, 1551)
    return ics_decoder.parse_block(
        '$A_CARD_START$\nBit#:26\nFC#:165\nID#:1551\nwiedata#:{}\n$A_CARD_STOP$'.format(
            format(frame, '026b'))
    )


def captured_lines():
    return [line + b'\r\n' for line in captured()['raw_response_text'].encode().splitlines()]


def framed(body):
    return '$A_CARD_START$\n' + body + '\n$A_CARD_STOP$'


def capture56(wiedata=CAPTURE56_WIEDATA, fc=858, card_id=418785,
                hex_value='001ad0000cc7c3', blk7=CAPTURE56_BLK7, include_wiedata=True,
                include_reported=True, include_hex=True, include_blk7=True):
    lines = ['Bit#:56']
    if include_reported:
        lines.append('FC#:{}'.format(fc))
        lines.append('ID#:{}'.format(card_id))
    if include_hex:
        lines.append('Hex#:{}'.format(hex_value))
    if include_blk7:
        lines.append('Blk7#:{}'.format(blk7))
    if include_wiedata:
        lines.append('wiedata#:{}'.format(wiedata))
    return ics_decoder.parse_block(framed('\n'.join(lines)))


def nikola_capture(blk7='0000000006c804c9', hex_value='2006c804c9'):
    return ics_decoder.parse_block(framed(
        'Bit#:26\nFC#:100\nID#:612\nHex#:{}\nBlk7#:{}\n'
        'wiedata#:10110010000000010011001001'.format(hex_value, blk7)))


def table_capture(bit_length, fc_slice, id_slice, fc, card_id):
    if bit_length == 26:
        wiedata = format(ics_decoder.calculate_wiegand26_parity(fc, card_id), '026b')
    else:
        bits = ['0'] * bit_length
        for bounds, value in ((fc_slice, fc), (id_slice, card_id)):
            width = bounds[1] - bounds[0]
            for offset, digit in enumerate(format(value, '0{}b'.format(width))):
                bits[bounds[0] + offset] = digit
        wiedata = ''.join(bits)
    raw_value = int(wiedata, 2)
    hex_length = ((bit_length + 7) // 8) * 2
    body = ('Bit#:{}\nFC#:{}\nID#:{}\nwiedata#:{}\nHex#:{}\nBlk7#:{}'.format(
        bit_length, fc, card_id, wiedata,
        format(raw_value, '0{}X'.format(hex_length)),
        format(raw_value | (1 << bit_length), '016X')))
    return ics_decoder.parse_block(framed(body))


def canvas_texts(activity):
    return activity.getCanvas().get_all_text()


class ScriptedSerial:
    is_open = True

    def __init__(self, transactions):
        self.transactions = iter(transactions)
        self.lines = iter(())
        self.commands = []

    def write(self, command):
        assert command == b'RD\r\n'
        self.commands.append(command)
        self.lines = iter(next(self.transactions))

    def readline(self):
        return next(self.lines, b'')

    def close(self):
        self.is_open = False


def start():
    return actstack.start_activity(ICSDecoderActivity)


def test_h10301_parses_known_identity_and_keeps_source():
    result = captured()
    assert result['status'] == 'decoded'
    assert result['format'] == 'H10301 (26-bit)'
    assert (result['fc'], result['id']) == (165, 1551)
    assert result['bit_length'] == 26
    assert base64.b64decode(result['raw_response_b64']).decode() == result['raw_response_text']
    assert result['derived_legacy']['blk7'] == CAPTURED_BLK7
    assert result['raw_fields']['blk7'] == CAPTURED_BLK7


def test_capture56_decodes_avigilon():
    result = capture56()
    assert result['status'] == 'decoded'
    assert result['format'] == 'Avigilon (56-bit)'
    assert (result['fc'], result['id']) == (858, 418785)
    assert result['hex'] == '001ad0000cc7c3'
    assert result['derived_legacy']['blk7'] == CAPTURE56_BLK7
    assert ics_credentials.legacy_block(result) == CAPTURE56_BLK7
    assert not ics_credentials.validated_h10301(result)
    assert ics_credentials.can_write(result)


def test_nikola_clean_record_decodes_h10301():
    result = nikola_capture()
    assert result['status'] == 'decoded'
    assert result['format'] == 'H10301 (26-bit)'
    assert (result['fc'], result['id']) == (100, 612)
    assert result['hex'] == '2006c804c9'
    assert ics_credentials.legacy_block(result) == '0000000006C804C9'
    assert ics_credentials.validated_h10301(result)
    assert ics_credentials.can_write(result)


@pytest.mark.parametrize('bit_length,format_name,fc_slice,id_slice,fc,card_id', [
    (26, 'H10301 (26-bit)', (1, 9), (9, 25), 165, 1551),
    (34, 'Kantech/Corporate 1000 (34-bit)', (1, 17), (17, 33), 5000, 45678),
    (35, 'Corporate 1000 (35-bit)', (1, 14), (14, 34), 2345, 765432),
    (37, 'Corporate 1000 (37-bit)', (1, 18), (18, 36), 70000, 234567),
    (48, 'Corporate 1000 (48-bit)', (2, 24), (24, 47), 123456, 7654321),
    (56, 'Avigilon (56-bit)', (1, 21), (21, 55), 858, 418785),
])
def test_format_table_decodes_wiegand_slices(bit_length, format_name, fc_slice,
                                             id_slice, fc, card_id):
    result = table_capture(bit_length, fc_slice, id_slice, fc, card_id)
    assert result['status'] == 'decoded'
    assert result['format'] == format_name
    assert result['bit_length'] == bit_length
    assert (result['fc'], result['id']) == (fc, card_id)
    assert ics_credentials.legacy_block(result) == result['blk7']
    assert ics_credentials.can_write(result)


def test_missing_wiedata_does_not_decode_but_preserves_legacy():
    result = capture56(include_wiedata=False)
    assert result['status'] == 'unsupported'
    assert result['format'] == 'Unknown/Unsupported'
    assert 'fc' not in result and 'id' not in result
    assert ics_credentials.legacy_block(result) == CAPTURE56_BLK7


def test_wiedata_length_must_equal_bit_length():
    result = capture56(wiedata=CAPTURE56_WIEDATA[:-1])
    assert result['status'] == 'unsupported'
    assert 'fc' not in result and 'id' not in result
    assert ics_credentials.legacy_block(result) == CAPTURE56_BLK7


def test_reported_fc_mismatch_does_not_decode():
    result = capture56(fc=857)
    assert result['status'] == 'unsupported'
    assert 'fc' not in result and 'id' not in result
    assert ics_credentials.legacy_block(result) == CAPTURE56_BLK7


def test_reported_id_mismatch_does_not_decode():
    result = capture56(card_id=418786)
    assert result['status'] == 'unsupported'
    assert 'fc' not in result and 'id' not in result
    assert ics_credentials.legacy_block(result) == CAPTURE56_BLK7


def test_wiedata_slices_decode_without_reported_identity():
    result = capture56(include_reported=False)
    assert result['status'] == 'decoded'
    assert (result['fc'], result['id']) == (858, 418785)


def test_hex_missing_or_mismatched_never_gates_decode():
    missing = capture56(include_hex=False)
    assert missing['status'] == 'decoded'
    mismatched = capture56(hex_value='ffffffffffffff')
    assert mismatched['status'] == 'decoded'
    assert mismatched['format'] == 'Avigilon (56-bit)'
    assert mismatched['hex'] == 'ffffffffffffff'


def test_blk7_missing_decodes_without_legacy():
    result = capture56(include_blk7=False)
    assert result['status'] == 'decoded'
    assert (result['fc'], result['id']) == (858, 418785)
    assert 'blk7' not in result and 'derived_legacy' not in result
    assert ics_credentials.legacy_block(result) is None
    assert not ics_credentials.can_write(result)


def test_blk7_sentinel_mismatch_decodes_and_keeps_legacy_evidence():
    mismatched_blk7 = CAPTURE56_BLK7[:-1] + '4'
    result = capture56(blk7=mismatched_blk7)
    assert result['status'] == 'decoded'
    assert (result['fc'], result['id']) == (858, 418785)
    assert result['blk7'] == mismatched_blk7
    assert result['derived_legacy']['blk7'] == mismatched_blk7
    assert ics_credentials.legacy_block(result) == mismatched_blk7
    assert not ics_credentials.validated_h10301(result)
    assert ics_credentials.can_write(result)


def test_zero_blk7_decodes_without_hf_write():
    result = capture56(blk7='0000000000000000')
    assert result['status'] == 'decoded'
    assert (result['fc'], result['id']) == (858, 418785)
    assert 'blk7' not in result and 'derived_legacy' not in result
    assert ics_credentials.legacy_block(result) is None
    assert not ics_credentials.can_write(result)


def test_unlisted_bit_length_is_unknown_and_preserves_reported_and_legacy():
    result = ics_decoder.parse_block(framed(
        'Bit#:40\nFC#:12\nID#:34\nwiedata#:{}\nBlk7#:1122334455667788'.format('0' * 39 + '1')))
    assert result['status'] == 'unsupported'
    assert result['format'] == 'Unknown 40-bit'
    assert result['reported_fc'] == '12' and result['reported_id'] == '34'
    assert 'fc' not in result and 'id' not in result
    assert result['blk7'] == '1122334455667788'
    assert result['derived_legacy']['blk7'] == '1122334455667788'
    assert ics_credentials.legacy_block(result) == '1122334455667788'
    assert not ics_credentials.validated_h10301(result)
    assert ics_credentials.can_write(result)


def test_write_eligibility_requires_validated_wiegand_or_decoder_reported_blk7():
    direct = validated_capture()
    assert ics_credentials.validated_h10301(direct)
    assert ics_credentials.can_write(direct)
    fallback = captured()
    assert fallback['status'] == 'decoded'
    assert not ics_credentials.validated_h10301(fallback)
    assert ics_credentials.legacy_block(fallback) == CAPTURED_BLK7
    assert ics_credentials.can_write(fallback)
    without_legacy = dict(fallback)
    without_legacy.pop('derived_legacy')
    without_legacy.pop('blk7')
    assert not ics_credentials.can_write(without_legacy)
    forged = dict(direct, raw_fields={'fc': '165', 'id': '1551'})
    assert not ics_credentials.can_write(forged)
    unsupported = dict(direct, status='unsupported')
    assert not ics_credentials.can_write(unsupported)
    changed_source = dict(direct, raw_response_text='changed')
    assert not ics_credentials.can_write(changed_source)
    changed_identity = dict(direct, fc=12)
    assert not ics_credentials.can_write(changed_identity)
    arbitrary_block = dict(fallback, derived_legacy={'blk7': '1122334455667788'},
                           raw_fields={'blk7': '1122334455667788'})
    assert ics_credentials.legacy_block(arbitrary_block) is None
    assert not ics_credentials.can_write(arbitrary_block)
    changed_legacy = dict(fallback, derived_legacy={'blk7': '1122334455667788',
                                                    'source': 'decoder_reported'},
                          raw_response_text='changed')
    assert not ics_credentials.can_write(changed_legacy)


def test_write_result_screen_offers_verify_after_success(store, monkeypatch):
    activity = start()
    activity._source_data = captured()
    activity._write_blocked_reason = None
    activity._verify_success = None
    activity._last_write_ok = False
    activity._render_result_state()
    texts = canvas_texts(activity)
    assert activity._state == activity.STATE_RESULT
    assert 'Write failed' in texts
    assert 'Verify' not in texts and 'Write' in texts
    assert activity._m2_active
    assert 'Save' in texts and activity._menu is None
    assert activity._menu_actions == []
    activity._last_write_ok = True
    activity._render_result_state()
    texts = canvas_texts(activity)
    assert 'Write OK' in texts and 'Verify' in texts
    assert activity._m2_active
    calls = []
    monkeypatch.setattr(activity, '_do_verify', lambda: calls.append('verify'))
    activity.onKeyEvent(KEY_M2)
    assert calls == ['verify']
    activity.onKeyEvent(KEY_M1)
    assert activity._state == activity.STATE_DECODED


@pytest.mark.parametrize('origin', ['decoded', 'saved_actions'])
def test_write_again_back_preserves_original_entry_context(store, monkeypatch, origin):
    activity = start()
    activity._source_data = captured()
    if origin == 'saved_actions':
        activity._selected_record = store.save(captured(), 'Synthetic saved')
        activity._show_saved_actions()
        expected = activity.STATE_SAVED_ACTIONS
    else:
        activity._show_decoded()
        expected = activity.STATE_DECODED
    monkeypatch.setattr(activity, '_start_target_poll', lambda: None)
    activity._start_write()
    assert activity._write_origin == expected
    activity._last_write_ok = True
    activity._write_blocked_reason = None
    activity._verify_success = None
    activity._render_result_state()
    assert activity._state == activity.STATE_RESULT
    activity._last_write_ok = False
    activity._render_result_state()
    activity.onKeyEvent(KEY_M2)
    assert activity._state == activity.STATE_WAIT_BLANK
    assert activity._write_origin == expected
    activity.onKeyEvent(KEY_M1)
    assert activity._state == expected


def test_long_format_keeps_sio_without_inventing_identity_or_legacy():
    text = ('$A_CARD_START$\nBit#:56\nSIO#:061B7D0040\n'
            'FC#:0\nID#:0\nBlk7#:0000000000000000\n$A_CARD_STOP$')
    result = ics_decoder.parse_block(text)
    assert result['status'] == 'unsupported'
    assert result['format'] == 'Unknown/Unsupported'
    assert result['bit_length'] == 56
    assert result['sio_pacs'] == '061B7D0040'
    assert result['reported_fc'] == '0'
    assert 'fc' not in result and 'id' not in result and 'blk7' not in result
    assert base64.b64decode(result['raw_response_b64']).decode() == text
    assert not ics_credentials.can_write(result)


def test_binary_and_malformed_raw_responses_survive():
    raw = b'$A_CARD_START$\nBit#:56\nSIO#:\xff\x00\n$A_CARD_STOP$'
    result = ics_decoder.parse_block(raw.decode('utf-8', errors='replace'), raw)
    assert result['status'] == 'unsupported'
    assert base64.b64decode(result['raw_response_b64']) == raw
    malformed = ics_decoder.parse_block('OK\n$A_CARD_START$\nSIO#:AABB')
    assert malformed['status'] == 'malformed'
    assert malformed['raw_response_text'].endswith('AABB')


def test_read_card_distinguishes_no_card_from_unsupported_capture():
    class Serial:
        is_open = True

        def __init__(self, lines):
            self.lines = iter(lines)

        def write(self, command):
            assert command == b'RD\r\n'

        def readline(self):
            return next(self.lines, b'')

    assert ics_decoder.read_card(Serial([b'OK\r\n', b'??\r\n'])) is None
    result = ics_decoder.read_card(Serial([
        b'$A_CARD_START$\r\n', b'Bit#:56\r\n', b'SIO#:AABB\r\n', b'$A_CARD_STOP$\r\n',
    ]))
    assert result['status'] == 'unsupported'
    assert result['sio_pacs'] == 'AABB'


@pytest.mark.parametrize('status', [b'\x00OK\r\n', b'\x00??\r\n'])
def test_status_only_reply_is_not_a_malformed_credential(status):
    serial = ScriptedSerial([[status]])
    assert ics_decoder.read_card(serial) is None
    assert serial.commands == [b'RD\r\n']


def test_credential_present_before_read_decodes_after_status_reply():
    serial = ScriptedSerial([[b'\x00??\r\n'] + captured_lines()])
    result = ics_decoder.read_card(serial)
    assert result['status'] == 'decoded'
    assert (result['fc'], result['id']) == (165, 1551)


def test_credential_presented_after_read_begins_decodes_on_retry():
    serial = ScriptedSerial([[b'\x00??\r\n'], [b'\x00OK\r\n'] + captured_lines()])
    assert ics_decoder.read_card(serial) is None
    result = ics_decoder.read_card(serial)
    assert result['status'] == 'decoded'
    assert (result['fc'], result['id']) == (165, 1551)
    assert len(serial.commands) == 2


def test_orphan_stop_does_not_preempt_valid_credential_frame():
    serial = ScriptedSerial([[b'\x00$A_CARD_STOP$\r\n', b'\x00OK\r\n'] + captured_lines()])
    result = ics_decoder.read_card(serial)
    assert result['status'] == 'decoded'
    assert (result['fc'], result['id']) == (165, 1551)


def test_incomplete_credential_frame_remains_malformed():
    serial = ScriptedSerial([[b'\x00OK\r\n', b'$A_CARD_START$\r\n', b'Bit#:26\r\n']])
    result = ics_decoder.read_card(serial)
    assert result['status'] == 'malformed'
    assert '$A_CARD_START$' in result['raw_response_text']


def test_embedded_or_nested_markers_do_not_complete_a_credential():
    serial = ScriptedSerial([[
        b'$A_CARD_START$\r\n', b'SIO#:$A_CARD_STOP$\r\n',
        b'$A_CARD_START$\r\n', b'Bit#:26\r\n', b'$A_CARD_STOP$\r\n',
    ]])
    result = ics_decoder.read_card(serial)
    assert result['status'] == 'malformed'
    assert not ics_credentials.can_write(result)


def test_framed_unsupported_credential_remains_raw():
    serial = ScriptedSerial([[
        b'\x00OK\r\n', b'$A_CARD_START$\r\n', b'Bit#:56\r\n',
        b'SIO#:AABB\r\n', b'$A_CARD_STOP$\r\n',
    ]])
    result = ics_decoder.read_card(serial)
    assert result['status'] == 'unsupported'
    assert result['sio_pacs'] == 'AABB'
    assert base64.b64decode(result['raw_response_b64']).startswith(b'\x00OK')


def test_save_reload_preserves_full_capture_and_duplicate_identity(store):
    capture = captured()
    first = store.save(capture, 'Front gate')
    second = store.save(capture, 'Spare')
    assert first['id'] != second['id']
    assert first['source']['sio_pacs'] == capture['sio_pacs']
    assert first['source']['raw_response_b64'] == capture['raw_response_b64']
    assert first['decoded']['fc'] == 165
    assert first['derived_legacy']['blk7'] == CAPTURED_BLK7
    reloaded = type(store)(store.directory).all()
    assert {record['id'] for record in reloaded} == {first['id'], second['id']}
    assert all(record['capture'] == capture for record in reloaded)


def test_unsupported_capture_persists_without_write_data(store):
    capture = ics_decoder.parse_block('$A_CARD_START$\nBit#:56\nSIO#:AABB\n$A_CARD_STOP$')
    record = store.save(capture, 'Long format')
    assert record['decoded']['format'] == 'Unknown/Unsupported'
    assert record['source']['sio_pacs'] == 'AABB'
    assert not ics_credentials.can_write(record['capture'])


def test_unsupported_live_and_saved_capture_have_no_write_action(store, monkeypatch):
    capture = ics_decoder.parse_block(
        '$A_CARD_START$\nBit#:56\nSIO_CONTAINER#:85050102030405\n$A_CARD_STOP$'
    )
    activity = start()
    calls = []
    monkeypatch.setattr(activity, '_start_target_poll', lambda: calls.append('poll'))
    activity._source_data = capture
    activity._show_decoded()
    texts = canvas_texts(activity)
    assert 'Write: Save only' in texts
    assert 'Save' in texts and 'View Details' not in texts
    assert activity._menu is None and not activity._m2_active
    activity.onKeyEvent(KEY_M2)
    assert activity._state == activity.STATE_DECODED and calls == []
    record = store.save(capture, 'Raw capture')
    activity._selected_record = record
    activity._show_saved_actions()
    texts = canvas_texts(activity)
    assert activity._state == activity.STATE_SAVED_ACTIONS
    assert 'Raw capture' in texts
    assert 'Write: Save only' in texts
    assert 'Delete' in texts and 'View Details' not in texts
    assert activity._menu is None and not activity._m2_active
    activity.onKeyEvent(KEY_M2)
    assert activity._state == activity.STATE_SAVED_ACTIONS and calls == []


def test_malformed_saved_file_does_not_hide_valid_credentials(store):
    valid = store.save(captured(), 'Office')
    (Path(store.directory) / 'malformed.json').write_text('[]')
    assert [record['id'] for record in store.all()] == [valid['id']]


def test_result_screen_never_starts_target_poll_until_m2_write(store, monkeypatch):
    activity = start()
    assert activity._state == activity.STATE_HOME
    calls = []
    monkeypatch.setattr(activity, '_start_target_poll', lambda: calls.append('poll'))
    activity._source_data = captured()
    activity._show_decoded()
    assert activity._state == activity.STATE_DECODED and calls == []
    original = json.dumps(activity._source_data, sort_keys=True)
    for key in (KEY_UP, KEY_DOWN, KEY_LEFT, KEY_RIGHT):
        activity.onKeyEvent(key)
        assert activity._state == activity.STATE_DECODED and calls == []
        assert json.dumps(activity._source_data, sort_keys=True) == original
    activity.onKeyEvent(KEY_M1)
    assert activity._state == activity.STATE_HOME and calls == []


def test_live_read_callback_stops_on_results_without_blank_poll(store, monkeypatch, activity_workers):
    activity = start()
    activity._state = activity.STATE_READING
    activity._ser = ScriptedSerial([])
    monkeypatch.setattr(ics_decoder, 'read_card', lambda serial: captured())
    calls = []
    monkeypatch.setattr(activity, '_start_target_poll', lambda: calls.append('poll'))
    activity._poll_decoder()
    activity_workers[-1].run()
    activity.getCanvas().advance(50)
    assert activity._state == activity.STATE_DECODED
    assert activity._source_data['fc'] == 165
    assert calls == []


def test_incompatible_target_cannot_start_writer(store, monkeypatch):
    activity = start()
    capture = validated_capture()
    activity._source_data = capture
    activity._show_decoded()
    monkeypatch.setattr(activity, '_start_target_poll', lambda: None)
    jobs = []
    monkeypatch.setattr(activity, 'startBGTask', lambda job: jobs.append(job))
    activity.onKeyEvent(KEY_M2)
    activity._target_type = activity.TARGET_HF_ICLASS
    activity.onKeyEvent(KEY_OK)
    assert activity._state == activity.STATE_WAIT_BLANK and jobs == []
    activity._target_type = activity.TARGET_LF_T5577
    activity.onKeyEvent(KEY_OK)
    assert activity._state == activity.STATE_WRITING and len(jobs) == 1


def test_write_selection_is_only_transition_to_blank_poll(store, monkeypatch):
    activity = start()
    activity._source_data = captured()
    activity._show_decoded()
    calls = []
    monkeypatch.setattr(activity, '_start_target_poll', lambda: calls.append('poll'))
    activity.onKeyEvent(KEY_M2)
    assert activity._state == activity.STATE_WAIT_BLANK and calls == ['poll']
    activity.onKeyEvent(KEY_M1)
    assert activity._state == activity.STATE_DECODED
    assert activity._target_poll_timer is None


def test_saved_selection_does_not_write_and_delete_needs_confirmation(store, monkeypatch):
    record = store.save(captured(), 'Office')
    activity = start()
    calls = []
    monkeypatch.setattr(activity, '_start_target_poll', lambda: calls.append('poll'))
    activity._show_saved()
    activity.onKeyEvent(KEY_OK)
    assert activity._state == activity.STATE_SAVED_ACTIONS and calls == []
    assert 'Office' in canvas_texts(activity)
    assert 'Delete' in canvas_texts(activity)
    activity.onKeyEvent(KEY_OK)
    assert activity._state == activity.STATE_DELETE
    assert store.all()[0]['id'] == record['id']
    activity.onKeyEvent(KEY_M1)
    assert len(store.all()) == 1
    activity.onKeyEvent(KEY_OK)
    activity.onKeyEvent(KEY_M2)
    assert store.all() == []


def test_save_name_and_back_cancel_keep_workflow_clean(store):
    activity = start()
    activity._source_data = captured()
    activity._show_decoded()
    activity.onKeyEvent(KEY_OK)
    assert activity._state == activity.STATE_NAMING
    activity.onKeyEvent(KEY_M1)
    assert store.all() == []
    activity.onKeyEvent(KEY_OK)
    activity.onKeyEvent(KEY_M2)
    assert len(store.all()) == 1
    assert activity._state == activity.STATE_DECODED
    activity.onKeyEvent(KEY_PWR)
    activity.onKeyEvent(KEY_PWR)
    assert activity._state == activity.STATE_HOME


def test_read_back_ignores_late_decoder(store):
    activity = start()
    activity._state = activity.STATE_READING
    activity._ser = type('Port', (), {'close': lambda self: None})()
    activity.onKeyEvent(KEY_M1)
    assert activity._state == activity.STATE_HOME

    class LatePort:
        closed = False

        def close(self):
            self.closed = True

    late = LatePort()
    activity._on_decoder_found(late, activity._read_generation)
    assert late.closed and activity._state == activity.STATE_HOME


def test_menu_icon_is_asset_47():
    from PIL import Image
    root = Path(__file__).parents[3]
    menu = json.loads((root / 'src/screens/main_menu.json').read_text())
    assert '"label": "ICS Decoder", "icon": "47"' in json.dumps(menu)
    assert (root / 'res/img/47.png').is_file()
    with Image.open(root / 'res/img/47.png') as icon:
        assert icon.size == (20, 20)
        assert icon.mode == 'RGBA'
        assert icon.getchannel('A').getextrema() == (0, 255)
        assert icon.getbbox() == (2, 2, 18, 18)
    assert MainActivity()._getActivityClass('iclass_se') is ICSDecoderActivity


def test_landing_highlight_follows_all_rows_on_layered_canvas(store):
    actstack._canvas_factory = lambda: LayerCanvas()
    activity = start()
    canvas = activity.getCanvas()
    assert activity._menu._items == ['Read Credential', 'Saved Credentials', 'Back']
    assert activity._menu_actions == ['read', 'saved', 'back']
    for target in (0, 1, 2, 0):
        if target:
            activity.onKeyEvent(KEY_DOWN)
        elif activity._menu.selection() == 2:
            activity.onKeyEvent(KEY_DOWN)
        assert activity._menu.selection() == target
        background = canvas.find_withtag('_ics_bg_clear')[0]
        selected = canvas.find_withtag(activity._menu._tag_bg)
        assert len(selected) == 1
        assert list(canvas._items).index(selected[0]) > list(canvas._items).index(background)
        assert canvas.coords(selected[0])[1] == 40 + target * 40
        texts = canvas.find_withtag(activity._menu._tag_text)
        for row, item in enumerate(texts):
            assert canvas.itemcget(item, 'fill') == 'black'
    activity.onKeyEvent(KEY_UP)
    assert activity._menu.selection() == 2


def test_capture56_result_screen_rows_and_keys(store, monkeypatch):
    activity = start()
    activity._source_data = capture56()
    activity._show_decoded()
    texts = canvas_texts(activity)
    assert activity._state == activity.STATE_DECODED
    assert 'ICS Decoder' in texts
    assert 'Avigilon: 56bit' in texts
    assert 'FC: 858 ID: 418785' in texts
    assert 'Blk7: {}'.format(CAPTURE56_BLK7) in texts
    assert 'Write: HF legacy' in texts
    assert 'Save' in texts and 'View Details' not in texts
    assert activity._menu is None and activity._m2_active
    calls = []
    monkeypatch.setattr(activity, '_start_target_poll', lambda: calls.append('poll'))
    activity.onKeyEvent(KEY_M2)
    assert activity._state == activity.STATE_WAIT_BLANK and calls == ['poll']
    activity.onKeyEvent(KEY_M1)
    assert activity._state == activity.STATE_DECODED
    activity.onKeyEvent(KEY_OK)
    assert activity._state == activity.STATE_NAMING
    activity.onKeyEvent(KEY_M1)
    assert activity._state == activity.STATE_DECODED
    activity.onKeyEvent(KEY_M1)
    assert activity._state == activity.STATE_HOME


def test_capture56_saved_credential_screen_rows_and_keys(store, monkeypatch):
    record = store.save(capture56(), 'Front gate')
    activity = start()
    calls = []
    monkeypatch.setattr(activity, '_start_target_poll', lambda: calls.append('poll'))
    activity._selected_record = record
    activity._show_saved_actions()
    texts = canvas_texts(activity)
    assert activity._state == activity.STATE_SAVED_ACTIONS
    assert 'Front gate' in texts
    assert 'Avigilon: 56bit' in texts
    assert 'FC: 858 ID: 418785' in texts
    assert 'Blk7: {}'.format(CAPTURE56_BLK7) in texts
    assert 'Write: HF legacy' in texts
    assert 'Delete' in texts and 'View Details' not in texts
    assert activity._menu is None and activity._m2_active
    activity.onKeyEvent(KEY_OK)
    assert activity._state == activity.STATE_DELETE and calls == []
    activity.onKeyEvent(KEY_M1)
    assert activity._state == activity.STATE_SAVED_ACTIONS
    assert len(store.all()) == 1
    activity.onKeyEvent(KEY_M2)
    assert activity._state == activity.STATE_WAIT_BLANK and calls == ['poll']
    activity.onKeyEvent(KEY_M1)
    assert activity._state == activity.STATE_SAVED_ACTIONS


@pytest.mark.parametrize('confirmed,actual', [
    ('hf_iclass', 'lf_t5577'),
    ('lf_t5577', 'hf_iclass'),
    ('hf_iclass', None),
    ('hf_iclass', 'unsupported'),
])
def test_final_write_recheck_rejects_changed_missing_or_unknown_target(store, monkeypatch, confirmed, actual, activity_workers):
    activity = start()
    activity._source_data = captured()
    activity._target_type = confirmed
    calls = []
    monkeypatch.setattr(ics_decoder, 'detect_target', lambda: actual)
    monkeypatch.setattr(ics_decoder, 'write_to_card', lambda *args: calls.append('hf'))
    monkeypatch.setattr(ics_decoder, 'write_to_t5577', lambda *args: calls.append('lf'))
    activity._do_write()
    activity_workers[-1].run()
    activity.getCanvas().advance(50)
    assert calls == []
    assert activity._last_write_ok is False
    assert activity._state == activity.STATE_RESULT
    assert activity._write_blocked_reason == 'target_not_compatible'


@pytest.mark.parametrize('target', ['hf_iclass', 'lf_t5577'])
def test_final_write_recheck_rejects_unsupported_source(store, monkeypatch, target, activity_workers):
    activity = start()
    activity._source_data = {'format': 'Unknown/Unsupported', 'status': 'unsupported',
                             'bit_length': 56, 'fc': 165, 'id': 1551}
    activity._target_type = target
    calls = []
    monkeypatch.setattr(ics_decoder, 'detect_target', lambda: target)
    monkeypatch.setattr(ics_decoder, 'write_to_card', lambda *args: calls.append('hf'))
    monkeypatch.setattr(ics_decoder, 'write_to_t5577', lambda *args: calls.append('lf'))
    activity._do_write()
    activity_workers[-1].run()
    activity.getCanvas().advance(50)
    assert calls == []
    assert activity._last_write_ok is False
    assert activity._write_blocked_reason == 'target_not_compatible'


@pytest.mark.parametrize('target,writer', [('hf_iclass', 'hf'), ('lf_t5577', 'lf')])
def test_final_write_recheck_dispatches_only_confirmed_compatible_target(store, monkeypatch, target, writer, activity_workers):
    activity = start()
    activity._source_data = captured() if target == 'hf_iclass' else validated_capture()
    activity._target_type = target
    calls = []
    monkeypatch.setattr(ics_decoder, 'detect_target', lambda: target)
    monkeypatch.setattr(ics_decoder, 'write_to_card', lambda *args: calls.append('hf') or True)
    monkeypatch.setattr(ics_decoder, 'write_to_t5577', lambda *args: calls.append('lf') or True)
    activity._do_write()
    activity_workers[-1].run()
    activity.getCanvas().advance(50)
    assert calls == [writer]
    assert activity._last_write_ok is True
    assert activity._state == activity.STATE_RESULT


def test_verify_cannot_switch_to_another_target_family(store, monkeypatch, activity_workers):
    activity = start()
    activity._source_data = captured()
    activity._target_type = 'hf_iclass'
    calls = []
    monkeypatch.setattr(ics_decoder, 'detect_target', lambda: 'lf_t5577')
    monkeypatch.setattr(ics_decoder, 'verify_target_card', lambda *args: calls.append(args))
    activity._do_verify()
    activity_workers[-1].run()
    activity.getCanvas().advance(50)
    assert not calls
    assert activity._verify_success is False
    assert activity._target_type == 'hf_iclass'
    assert activity._verify_msg == 'Target changed'


@pytest.mark.parametrize('source', [None, 'valid'])
def test_early_write_failure_waits_for_tk_callback(store, monkeypatch, source, activity_workers):
    activity = start()
    activity._source_data = captured() if source else None
    monkeypatch.setattr(ics_decoder, 'detect_target', lambda: None)
    activity._do_write()
    activity_workers[-1].run()
    assert activity._state == activity.STATE_WRITING
    activity.getCanvas().advance(50)
    assert activity._state == activity.STATE_RESULT


def test_late_completions_cannot_redraw_destroyed_activity(store):
    activity = start()
    activity.onDestroy()
    activity._on_write_done()
    activity._on_verify_done()
    assert activity._state == activity.STATE_DESTROYED


@pytest.mark.parametrize('text', [
    '$A_CARD_STOP$\nBit#:26\nFC#:12\nID#:34\n$A_CARD_START$',
    '$A_CARD_START$\nBit#:26\nFC#:12\nID#:34',
    'Bit#:26\nFC#:12\nID#:34\n$A_CARD_STOP$',
])
def test_incomplete_or_reversed_frames_preserve_raw_without_decoding(text):
    capture = ics_decoder.parse_block(text)
    assert capture['status'] == 'malformed'
    assert base64.b64decode(capture['raw_response_b64']).decode() == text
    assert 'fc' not in capture and 'id' not in capture
    assert not ics_credentials.can_write(capture)


def test_invalid_h10301_parity_is_not_decoded_or_writeable():
    invalid_frame = ics_decoder.calculate_wiegand26_parity(12, 34) ^ 1
    pacs = '06' + (invalid_frame << 6).to_bytes(4, 'big').hex()
    capture = ics_decoder.parse_block(
        '$A_CARD_START$\nBit#:26\nPACS#:' + pacs + '\n$A_CARD_STOP$'
    )
    assert capture['status'] == 'unsupported'
    assert capture['sio_pacs'] == pacs
    assert 'fc' not in capture and 'id' not in capture
    assert not ics_credentials.can_write(capture)


@pytest.mark.parametrize('fields', [
    'Bit#:26',
    'Bit#:26\nFC#:256\nID#:34',
    'Bit#:26\nFC#:12\nID#:65536',
    'Bit#:26\nFC#:0\nID#:0',
    'PACS#:0011223344',
])
def test_missing_or_out_of_range_h10301_evidence_does_not_fabricate_identity(fields):
    capture = ics_decoder.parse_block('$A_CARD_START$\n' + fields + '\n$A_CARD_STOP$')
    assert capture['format'] == 'Unknown/Unsupported'
    assert 'fc' not in capture and 'id' not in capture
    assert not ics_credentials.can_write(capture)


@pytest.mark.parametrize('field,value', [('name', None), ('name', []), ('saved_at', 1), ('saved_at', {})])
def test_corrupt_saved_metadata_does_not_hide_valid_records(store, field, value):
    valid = store.save(captured(), 'Synthetic valid')
    corrupt = store.save(captured(), 'Synthetic corrupt')
    corrupt[field] = value
    (Path(store.directory) / (corrupt['id'] + '.json')).write_text(json.dumps(corrupt))
    assert [record['id'] for record in store.all()] == [valid['id']]


@pytest.mark.parametrize('status', ['malformed', 'decoder_error'])
def test_failed_capture_cannot_write_even_with_apparently_valid_fields(status):
    capture = captured()
    capture['status'] = status
    assert ics_credentials.legacy_block(capture) is None
    assert not ics_credentials.can_write(capture)


def test_tlv_declared_length_must_match_payload():
    frame = ics_decoder.calculate_wiegand26_parity(12, 34)
    payload = bytes([6]) + (frame << 6).to_bytes(4, 'big')
    valid = bytes([0x85, len(payload)]) + payload
    assert ics_decoder.parse_sio_pacs(valid.hex(), bit_length=26)['valid']
    for malformed in (bytes([0x85, len(payload) + 1]) + payload,
                      bytes([0x85, len(payload) - 1]) + payload,
                      valid + b'\x00'):
        assert not ics_decoder.parse_sio_pacs(malformed.hex(), bit_length=26)['valid']


def test_old_decoder_detection_cannot_claim_restarted_read(store, monkeypatch):
    import threading
    jobs = []

    class DeferredThread:
        def __init__(self, target, args, daemon):
            self.target = target
            self.args = args

        def start(self):
            jobs.append((self.target, self.args))

    class Port:
        closed = False

        def close(self):
            self.closed = True

    monkeypatch.setattr(threading, 'Thread', DeferredThread)
    activity = start()
    activity._start_read()
    first_generation = activity._read_generation
    activity._back()
    activity._start_read()
    assert activity._read_generation != first_generation
    assert activity._state == activity.STATE_DETECTING
    current = Port()
    opened = []

    def detect(**kwargs):
        opened.append(current)
        return current

    monkeypatch.setattr(ics_decoder, 'detect_decoder', detect)
    jobs[0][0](*jobs[0][1])
    assert opened == []  # cancelled before discovery; never open a stale session
    assert activity._state == activity.STATE_DETECTING
    assert activity._ser is None
    jobs[1][0](*jobs[1][1])
    assert opened == [current]
    assert not current.closed
    activity.getCanvas().advance(50)
    assert activity._state == activity.STATE_READING
    assert activity._ser is current
    activity._on_decoder_found(None, first_generation)
    assert activity._ser is current
    assert activity._state == activity.STATE_READING


def test_cancel_then_retry_does_not_reuse_previous_serial_response(store, monkeypatch, activity_workers):
    activity = start()
    old = ScriptedSerial([[b'\x00??\r\n'], captured_lines()])
    activity._state = activity.STATE_READING
    activity._ser = old
    monkeypatch.setattr(activity, '_start_poll', lambda: None)
    activity._poll_decoder()
    activity_workers[-1].run()
    activity.getCanvas().advance(50)
    assert activity._state == activity.STATE_READING
    activity._back()
    assert not old.is_open
    activity._start_read()
    current = ScriptedSerial([[b'\x00OK\r\n'] + captured_lines()])
    activity._on_decoder_found(current, activity._read_generation)
    assert activity._ser is current
    activity._poll_decoder()
    activity_workers[-1].run()
    activity.getCanvas().advance(50)
    assert activity._state == activity.STATE_DECODED
    assert (activity._source_data['fc'], activity._source_data['id']) == (165, 1551)
    assert len(old.commands) == 1
    assert len(current.commands) == 1


@pytest.mark.parametrize('bit_length', [26, 56, None])
def test_source_container_remains_raw_without_credential_provenance(bit_length):
    frame = ics_decoder.calculate_wiegand26_parity(12, 34)
    payload = bytes([6]) + (frame << 6).to_bytes(4, 'big')
    container = (bytes([0x85, len(payload)]) + payload).hex()
    bit_field = '' if bit_length is None else 'Bit#:{}\n'.format(bit_length)
    capture = ics_decoder.parse_block(
        '$A_CARD_START$\n' + bit_field + 'SIO_CONTAINER#:' + container + '\n$A_CARD_STOP$'
    )
    assert capture['status'] == 'unsupported'
    assert capture['sio_container'] == container
    assert 'fc' not in capture and 'id' not in capture
    assert not ics_credentials.can_write(capture)


def test_reported_identity_decodes_from_slices_but_parity_gates_lf_write():
    frame = ics_decoder.calculate_wiegand26_parity(12, 34)
    prefix = '$A_CARD_START$\nBit#:26\nFC#:12\nID#:34\nwiedata#:{}\n$A_CARD_STOP$'
    valid = ics_decoder.parse_block(prefix.format(format(frame, '026b')))
    invalid = ics_decoder.parse_block(prefix.format(format(frame ^ 1, '026b')))
    assert valid['status'] == 'decoded'
    assert (valid['fc'], valid['id']) == (12, 34)
    assert ics_credentials.validated_h10301(valid)
    assert invalid['status'] == 'decoded'
    assert (invalid['fc'], invalid['id']) == (12, 34)
    assert not ics_credentials.validated_h10301(invalid)
    assert not ics_credentials.can_write(invalid)


@pytest.mark.parametrize('line', [b'\x00OK\r\n', b'noise\r\n'])
def test_continuous_decoder_input_is_bounded(line):
    class NoisySerial:
        is_open = True
        timeout = 1.2
        calls = 0

        def write(self, command):
            assert command == b'RD\r\n'

        def readline(self):
            self.calls += 1
            return line

    serial = NoisySerial()
    result = ics_decoder.read_card(serial)
    assert serial.calls <= 65536 // len(line) + 1
    if line.startswith(b'\x00OK'):
        assert result is None
    else:
        assert result['status'] == 'malformed'


def test_continuous_status_input_respects_serial_timeout_budget(monkeypatch):
    from types import SimpleNamespace
    ticks = iter(index / 10 for index in range(1000))
    monkeypatch.setattr(ics_decoder, 'time', SimpleNamespace(monotonic=lambda: next(ticks)))

    class StatusSerial:
        is_open = True
        timeout = 1.2
        calls = 0

        def write(self, command):
            assert command == b'RD\r\n'

        def readline(self):
            self.calls += 1
            return b'\x00OK\r\n'

    serial = StatusSerial()
    assert ics_decoder.read_card(serial) is None
    assert 45 <= serial.calls <= 50


def test_cancelled_background_read_cannot_claim_retried_session(store, monkeypatch, activity_workers):
    activity = start()
    old = ScriptedSerial([[b'\x00OK\r\n'] + captured_lines()])
    activity._state = activity.STATE_READING
    activity._ser = old
    activity._poll_decoder()
    assert activity._read_in_flight
    activity._back()
    assert not old.is_open

    current = ScriptedSerial([[b'\x00OK\r\n'] + captured_lines()])
    activity._ser = current
    activity._state = activity.STATE_READING
    activity._poll_decoder()
    assert len(activity_workers) == 2
    activity_workers[0].run()
    activity.getCanvas().advance(50)
    assert activity._state == activity.STATE_READING
    assert activity._source_data is None
    assert old.commands == []  # Work cancelled before launch must not send RD.
    activity_workers[1].run()
    activity.getCanvas().advance(50)
    assert activity._state == activity.STATE_DECODED
    assert activity._source_data['fc'] == 165
