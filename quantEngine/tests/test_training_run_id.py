from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from entry_ai import train


def test_run_id_uses_requested_ist_format_and_prefix():
    with patch.object(train, 'datetime') as clock:
        clock.now.return_value = datetime(2026, 10, 29, 9, 7, 3, tzinfo=ZoneInfo('Asia/Kolkata'))
        assert train.generate_run_id() == 'model_2026-10-29_(09.07.03)'
        clock.now.assert_called_with(ZoneInfo('Asia/Kolkata'))
        assert train.generate_run_id('custom') == 'custom_2026-10-29_(09.07.03)'


def test_same_second_launch_cannot_reuse_an_existing_run(tmp_path, monkeypatch):
    monkeypatch.setattr(train, 'ROOT', tmp_path)
    monkeypatch.setattr(train, 'generate_run_id', lambda: 'model_2026-10-29_(09.07.03)')
    monkeypatch.setattr('sys.argv', ['entry_ai.train'])
    existing = tmp_path/'artifacts/entry_ai/model_2026-10-29_(09.07.03)'
    existing.mkdir(parents=True)
    marker = existing/'preserved.txt'
    marker.write_text('existing run')
    with pytest.raises(FileExistsError):
        train.main()
    assert marker.read_text() == 'existing run'
