#!/usr/bin/env python
import argparse
import sys
from pathlib import Path

from radon.complexity import cc_visit

from collect_metrics import is_test_file, python_files


DESCRIPTION = 'Fail when any production function is more complex than the limit.'


def main() -> int:
    parser = argparse.ArgumentParser(description=DESCRIPTION)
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
