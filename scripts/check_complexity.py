#!/usr/bin/env python
"""Fail when any production function exceeds a cyclomatic complexity limit.

Used as a CI quality gate. The worst function in the upstream project scores 14,
so the default limit of 15 stops complexity from growing beyond what the
project already tolerated.

Usage:
    python scripts/check_complexity.py [--max 15] [project_dir]
"""
import argparse
import sys
from pathlib import Path

from radon.complexity import cc_visit

from collect_metrics import is_test_file, python_files


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project_dir', nargs='?', default='.')
    parser.add_argument('--max', type=int, default=15, dest='limit')
    args = parser.parse_args()
    root = Path(args.project_dir).resolve()

    offenders = []
    for path in python_files(root):
        if is_test_file(path):
            continue
        for block in cc_visit(path.read_text(encoding='utf-8')):
            if block.complexity > args.limit:
                offenders.append((block.complexity, path.relative_to(root).as_posix(), block.name))

    if offenders:
        for score, name, func in sorted(offenders, reverse=True):
            print(f'FAIL  CC {score:>3}  {name}:{func}')
        print(f'{len(offenders)} function(s) exceed the limit of {args.limit}.')
        return 1
    print(f'OK  no production function exceeds cyclomatic complexity {args.limit}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
