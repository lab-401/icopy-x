"""Ensure the v1.2.0 release cannot accidentally revert to upstream RF inputs."""
import importlib.util
from pathlib import Path
import sys
from unittest.mock import patch

import pytest


TOOLS = Path(__file__).resolve().parents[2] / 'tools'
spec = importlib.util.spec_from_file_location('pm3_validated', TOOLS / 'pm3_validated.py')
pm3 = importlib.util.module_from_spec(spec)
with patch.object(sys, 'path', [str(TOOLS)] + sys.path):
    spec.loader.exec_module(pm3)


def test_release_and_pull_request_select_same_revision():
    metadata = dict(pm3_firmware_version=pm3.TAG, source_commit=pm3.COMMIT)
    assert pm3.select(metadata, 'v1.2.0')
    assert pm3.select(metadata, '')
    with pytest.raises(ValueError, match='revision'):
        pm3.select(dict(metadata, source_commit='0' * 40), 'v1.2.0')


def test_other_revisions_allowed_for_drift_but_never_for_120():
    metadata = dict(pm3_firmware_version='v4.other', source_commit='1' * 40)
    assert not pm3.select(metadata, '')
    with pytest.raises(ValueError, match='requires'):
        pm3.select(metadata, 'v1.2.0')


def test_damaged_archive_rejected_before_extracting_or_writing(tmp_path):
    with pytest.raises(ValueError, match='archive hash'):
        pm3.stage(tmp_path, b'wrong content')
    assert not list(tmp_path.iterdir())
