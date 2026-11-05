"""Reverify an unchanged legacy model under version-aware production sources.

The original run is read-only. No models are fit and no policy is selected.
A fresh independent verification is mandatory before the new copy is published.
"""
import argparse
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import shutil
from zipfile import ZipFile

from entry_ai.artifacts import ROOT, digest
from .common import atomic_json, check_hashes, read
from .preprocessing import LEGACY, resolve_version


def verify_source_archive(path, expected):
    if not expected:
        raise ValueError('Original source provenance is missing')
    with ZipFile(path) as archive:
        for name, checksum in expected.items():
            member = name.replace('\\', '/')
            if not member.startswith('entry_ai/') or '..' in member.split('/'):
                raise ValueError('Invalid archived source path')
            if hashlib.sha256(archive.read(member)).hexdigest() != checksum:
                raise ValueError(f'Original source archive differs: {name}')


def assert_identity(original, target):
    """Every learned/input/output byte must survive the compatibility transfer."""
    record = read(target/'compatibility.json')
    for name, checksum in record['identical_files'].items():
        if digest(original/name) != checksum or digest(target/name) != checksum:
            raise ValueError(f'Compatibility transfer changed model behavior evidence: {name}')
    if digest(original/'freeze.json') != record['original_freeze_sha256']:
        raise ValueError('Original model freeze changed')


def prepare(original, target, source_archive):
    from .workflow import source_hashes
    base = ROOT/'artifacts/entry_ai'
    original, target = Path(original).resolve(), Path(target).resolve()
    if not original.is_relative_to(base) or not target.is_relative_to(base) or original == target:
        raise ValueError('Distinct original and new directories under artifacts/entry_ai are required')
    if target.exists():
        raise FileExistsError('Preserve existing output; use --resume for a prepared compatibility run')
    frozen, inputs = read(original/'freeze.json'), read(original/'inputs.json')
    receipt = read(original/'verification.json')
    if frozen['status'] != 'frozen' or not receipt['verification_passed'] or not receipt['checks'] or not all(receipt['checks'].values()):
        raise ValueError('A fully verified original is required')
    check_hashes(original, frozen['hashes'])
    check_hashes(ROOT, receipt['artifact_sha256'])
    verify_source_archive(source_archive, inputs['source_hashes'])
    dataset = original/'inputs'
    if (ROOT/inputs['dataset_directory']).resolve() != dataset or digest(dataset/'dataset.json') != inputs['dataset_sha256']:
        raise ValueError('Original dataset provenance differs')
    metadata = read(dataset/'dataset.json')
    if resolve_version(metadata) != LEGACY or metadata['prefix_directory'] is not None:
        raise ValueError('This command preserves legacy development runs only')
    check_hashes(dataset, metadata['files'])
    check_hashes(ROOT, read(original/'fit.json')['source_hashes'])
    names = list(frozen['hashes'])
    if any(Path(name).name != name for name in names):
        raise ValueError('Unexpected frozen artifact path')
    if set(metadata['files']) != {'market.joblib'}:
        raise ValueError('Unsupported compact input snapshot')
    identity = {name: digest(original/name) for name in names if name != 'inputs.json'}
    identity.update({f'inputs/{name}': digest(dataset/name) for name in ('dataset.json', 'market.joblib')})
    target.mkdir(parents=True, exist_ok=False)
    for name in names:
        shutil.copy2(original/name, target/name)
    (target/'inputs').mkdir()
    for name in ('dataset.json', 'market.joblib'):
        shutil.copy2(dataset/name, target/'inputs'/name)
    shutil.copy2(source_archive, target/'original_source.zip')
    shutil.copy2(original/'verification.json', target/'original_verification.json')
    inputs.update(dataset_directory=str((target/'inputs').relative_to(ROOT)), source_hashes=source_hashes())
    atomic_json(target/'inputs.json', inputs)
    atomic_json(target/'compatibility.json', dict(
        purpose='Byte-identical legacy model and outcomes, independently reverified against versioned production sources.',
        original_run=str(original.relative_to(ROOT)), original_freeze_sha256=digest(original/'freeze.json'),
        original_source_hashes=read(original/'inputs.json')['source_hashes'], identical_files=identity,
        preprocessing_version=LEGACY, model_refit=False, policy_reselected=False, test_2026_accessed=False,
        created_at_utc=datetime.now(timezone.utc).isoformat()))
    names += ['compatibility.json', 'original_source.zip', 'original_verification.json']
    atomic_json(target/'freeze.json', dict(status='frozen', frozen_at_utc=datetime.now(timezone.utc).isoformat(),
        development_stop_exclusive=frozen['development_stop_exclusive'], hashes={name: digest(target/name) for name in names}))
    assert_identity(original, target)
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original', type=Path)
    parser.add_argument('target', type=Path)
    parser.add_argument('--source-archive', type=Path)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    if not args.resume and args.source_archive is None:
        parser.error('--source-archive is required for a new compatibility run')
    print('Legacy compatibility verification started.', flush=True)
    target = args.target.resolve()
    if not args.resume:
        prepare(args.original, target, args.source_archive)
    from .workflow_verify import verify
    from .workflow import publish
    assert_identity(args.original.resolve(), target)
    receipt = verify(target)
    assert_identity(args.original.resolve(), target)
    publish(target, receipt)
    print(f'Legacy compatibility verification complete: {target}', flush=True)


if __name__ == '__main__':
    main()
