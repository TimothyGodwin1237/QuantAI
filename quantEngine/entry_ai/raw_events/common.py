import json
from pathlib import Path
from entry_ai.artifacts import ROOT, digest, save_json

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))

def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    save_json(temporary, value)
    temporary.replace(path)

def check_hashes(base, mapping):
    for name, expected in mapping.items():
        if digest(Path(base) / name) != expected:
            raise ValueError(f'Changed artifact: {name}')
