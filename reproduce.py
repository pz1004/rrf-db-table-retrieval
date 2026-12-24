"""Check a clean release, recompute Tables 2–5 and test all fusion decisions."""
import argparse
import csv
import hashlib
from pathlib import Path
import subprocess
import sys

BASE = Path(__file__).resolve().parent


def run(script, *args):
    print(f'\n--- {script} ---', flush=True)
    subprocess.run([sys.executable, '-B', str(BASE / script), *args], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--quick', action='store_true',
                        help='Check outcomes, tables and statistics without reranking.')
    parser.add_argument('--inputs', type=Path,
                        help='Also rebuild the selection from 36 local source files.')
    args = parser.parse_args()
    if not __debug__:
        parser.error('Use Python without -O')
    with (BASE / 'checksums.csv').open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            path = BASE / row['filename']
            with path.open('rb') as data:
                digest = hashlib.file_digest(data, 'sha256').hexdigest()
            if digest != row['sha256']:
                raise ValueError(f'Checksum mismatch in {path.name}')
    print('Release checksums verified.')
    run('selection/verify.py')
    if args.inputs:
        run('selection/rebuild.py', str(args.inputs.resolve()))
    run('fusion/check.py')
    if not args.quick:
        run('fusion/fusion.py')
    run('fusion/tables.py')
    run('holm.py')
    print('\nAll requested checks passed.')


if __name__ == '__main__':
    main()
