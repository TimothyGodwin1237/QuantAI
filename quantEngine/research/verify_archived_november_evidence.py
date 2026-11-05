"""Check sealed research receipts against preserved original source and outputs.

This is an integrity check, not a rerun or re-approval of historical models
against changed production code. Full original audit receipts remain untouched.
"""
import hashlib
from pathlib import Path
from zipfile import ZipFile
from tqdm.auto import tqdm

from entry_ai.artifacts import ROOT, digest
from entry_ai.raw_events.common import read, atomic_json


def main():
    print('Archived research integrity check started.')
    archive_path=ROOT/'research/directional_recovery_20261029/production_before.zip'
    receipts=[ROOT/'research/directional_recovery_20261029/independent_audit_with_weights.json',
              ROOT/'research/option_surface_20261104/independent_verification.json',
              ROOT/'research/candle_quality_20261104/comparison/independent_verification.json']
    records=[]
    with ZipFile(archive_path) as archive:
        for path in tqdm(receipts,desc='Checking sealed research evidence',unit='receipt'):
            record=read(path)
            if record['verification_passed'] is not True or not record['checks'] or not all(record['checks'].values()):
                raise AssertionError('Research audit incomplete')
            archived=0
            for name, expected in record['evidence_sha256'].items():
                normalized=name.replace('\\','/')
                if normalized.startswith('entry_ai/'):
                    actual=hashlib.sha256(archive.read(normalized)).hexdigest();archived+=1
                else:
                    actual=digest(ROOT/name)
                if actual!=expected:raise AssertionError(f'Sealed research evidence differs: {name}')
            records.append(dict(receipt=str(path.relative_to(ROOT)),sha256=digest(path),
                                evidence_files=len(record['evidence_sha256']),archived_source_files=archived))
    atomic_json(ROOT/'research/november_archived_integrity.json',dict(verification_passed=True,
        source_archive_sha256=digest(archive_path),receipts=records,
        scope='Historical completed audit evidence checked using original archived production source; no refits or 2026 access.'))
    print('Archived research integrity check complete.')


if __name__=='__main__':main()
