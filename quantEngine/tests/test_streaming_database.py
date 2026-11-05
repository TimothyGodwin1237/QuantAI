from unittest.mock import MagicMock, patch
import pandas as pd
import pytest

from entry_ai.raw_events.streaming_runtime import OptionReader
from entry_ai.raw_events.workflow_data import stamp


def test_worker_reuses_pool_but_starts_a_fresh_read_only_transaction_per_request():
    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    reader = OptionReader()
    def result(query, conn, *, params):
        assert conn is connection
        assert params['cutoff'] - params['start'] == pd.Timedelta(minutes=1)
        return pd.DataFrame({'timestamp': [params['start']]})
    with patch('entry_ai.raw_events.streaming_runtime.get_engine', return_value=engine) as create:
        with patch('entry_ai.raw_events.streaming_runtime.pd.read_sql', side_effect=result):
            for minute in (0, 1):
                start = stamp('2025-07-01 10:00') + pd.Timedelta(minutes=minute)
                reader(start, start+pd.Timedelta(minutes=1))
        assert create.call_count == 1
    assert engine.connect.call_count == connection.begin.call_count == 2
    commands = [str(c.args[0]) for c in connection.execute.call_args_list]
    assert commands == ['SET TRANSACTION READ ONLY', "SET LOCAL statement_timeout='300s'"] * 2
    reader.close(); reader.close()
    engine.dispose.assert_called_once()


def test_invalid_query_bounds_do_not_create_a_connection():
    reader = OptionReader()
    with patch('entry_ai.raw_events.streaming_runtime.get_engine') as create:
        with pytest.raises(ValueError, match='bounds'):
            reader(stamp('2027-01-01'), stamp('2027-01-02'))
        create.assert_not_called()
