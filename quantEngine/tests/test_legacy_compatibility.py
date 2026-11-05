import hashlib
from zipfile import ZipFile

import pytest

from entry_ai.raw_events.common import atomic_json
from entry_ai.raw_events.compatibility import assert_identity, verify_source_archive


def test_legacy_archive_requires_exact_original_source(tmp_path):
    path = tmp_path/'original.zip'
    source = b'original production bytes\n'
    with ZipFile(path, 'w') as archive:
        archive.writestr('entry_ai/raw_events/workflow.py', source)
    expected = {'entry_ai\\raw_events\\workflow.py': hashlib.sha256(source).hexdigest()}
    verify_source_archive(path, expected)
    with pytest.raises(ValueError, match='differs'):
        verify_source_archive(path, {next(iter(expected)): '0'*64})
    with pytest.raises(ValueError, match='missing'):
        verify_source_archive(path, {})
    with pytest.raises(ValueError, match='Invalid'):
        verify_source_archive(path, {'entry_ai/../../outside.py': '0'*64})


def test_compatibility_preserves_predictions_models_and_original_freeze(tmp_path):
    original, target = tmp_path/'old', tmp_path/'new'
    original.mkdir(); target.mkdir()
    for directory in (original, target):
        (directory/'stage2.json').write_bytes(b'unchanged model')
        (directory/'selection_predictions.csv').write_bytes(b'unchanged predictions')
    (original/'freeze.json').write_bytes(b'original freeze')
    from entry_ai.artifacts import digest
    atomic_json(target/'compatibility.json', dict(original_freeze_sha256=digest(original/'freeze.json'),
        identical_files={n: digest(original/n) for n in ('stage2.json', 'selection_predictions.csv')}))
    assert_identity(original, target)
    (target/'selection_predictions.csv').write_bytes(b'altered predictions')
    with pytest.raises(ValueError, match='behavior evidence'):
        assert_identity(original, target)
