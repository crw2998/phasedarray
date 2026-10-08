"""Atomic compressed JSON checkpoints for the large matched capture populations."""
import gzip
import io
import json
from pathlib import Path


def read(path):
    path = Path(path)
    opener = gzip.open if path.suffix == '.gz' else open
    with opener(path, 'rt') as handle:
        return json.load(handle)


def write(path, value):
    path = Path(path)
    temporary = path.with_name(path.name+'.pending')
    with temporary.open('wb') as raw:
        with gzip.GzipFile(fileobj=raw,mode='wb',filename='',mtime=0,compresslevel=1) as compressed:
            with io.TextIOWrapper(compressed,encoding='utf-8') as handle:
                json.dump(value, handle, separators=(',', ':'), allow_nan=False)
                handle.write('\n')
    temporary.replace(path)
