#!/usr/bin/env python
"""Collect the software metrics used for the before/after comparison (Task 8).

Usage:
    python scripts/collect_metrics.py <project_dir> [--out metrics.json]

The same script is run against the untouched upstream code and against the
enhanced code, so both sets of numbers come from an identical method:

* test outcome        : parsed from ``manage.py test`` output
* statement coverage  : coverage.py, production code only (tests/migrations omitted)
* cyclomatic complexity, maintainability index, SLOC : radon (production code only)
"""
import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from pathlib import Path

from radon.complexity import cc_visit
from radon.metrics import mi_visit
from radon.raw import analyze

SKIP_DIRS = {
    '.venv', 'venv', 'migrations', 'static', 'templates', 'staticfiles',
    'media', '__pycache__', '.git', 'scripts', 'benchmarks', 'docs', '.github',
}


def is_test_file(path: Path) -> bool:
    return path.name in ('tests.py', 'testing.py') or path.name.startswith('test_') or 'tests' in path.parts


def python_files(root: Path):
    for path in sorted(root.rglob('*.py')):
        rel = path.relative_to(root)
        if any(part in SKIP_DIRS for part in rel.parts[:-1]):
            continue
        if path.name in ('manage.py', '__init__.py'):
            continue
        yield path


def static_metrics(root: Path) -> dict:
    prod_sloc = test_sloc = 0
    complexities, mi_values, files = [], [], 0
    worst = []
    for path in python_files(root):
        source = path.read_text(encoding='utf-8')
        raw = analyze(source)
        if is_test_file(path):
            test_sloc += raw.sloc
            continue
        files += 1
        prod_sloc += raw.sloc
        mi_values.append(mi_visit(source, multi=True))
        for block in cc_visit(source):
            complexities.append(block.complexity)
            worst.append((block.complexity, f"{path.relative_to(root).as_posix()}:{block.name}"))
    worst.sort(reverse=True)
    return {
        'production_files': files,
        'production_sloc': prod_sloc,
        'test_sloc': test_sloc,
        'cc_blocks': len(complexities),
        'cc_average': round(statistics.mean(complexities), 2) if complexities else 0,
        'cc_max': max(complexities) if complexities else 0,
        'cc_blocks_above_10': sum(1 for c in complexities if c > 10),
        'mi_average': round(statistics.mean(mi_values), 2) if mi_values else 0,
        'mi_minimum': round(min(mi_values), 2) if mi_values else 0,
        'most_complex': [f"{name} (CC {score})" for score, name in worst[:5]],
    }


def run(cmd, cwd, env=None):
    merged = dict(os.environ, PYTHONIOENCODING='utf-8')
    if env:
        merged.update(env)
    return subprocess.run(cmd, cwd=cwd, env=merged, capture_output=True, text=True)


def dynamic_metrics(root: Path) -> dict:
    data_file = root / '.coverage.metrics'
    env = {'COVERAGE_FILE': str(data_file)}
    omit = '*/migrations/*,*/tests.py,*/tests/*,*/test_*.py,*/testing.py,manage.py,scripts/*,benchmarks/*,.venv/*'
    result = run(
        [sys.executable, '-m', 'coverage', 'run', f'--source={root}', f'--omit={omit}',
         'manage.py', 'test', '--noinput'],
        cwd=root, env=env,
    )
    output = result.stderr + result.stdout
    ran = re.search(r'Ran (\d+) tests? in ([\d.]+)s', output)
    failures = re.search(r'failures=(\d+)', output)
    errors = re.search(r'errors=(\d+)', output)
    total = int(ran.group(1)) if ran else 0
    n_fail = int(failures.group(1)) if failures else 0
    n_err = int(errors.group(1)) if errors else 0

    cov_json = root / '.coverage.metrics.json'
    run([sys.executable, '-m', 'coverage', 'json', '-o', str(cov_json)], cwd=root, env=env)
    coverage_pct = None
    if cov_json.exists():
        coverage_pct = round(json.loads(cov_json.read_text())['totals']['percent_covered'], 2)
        cov_json.unlink()
    if data_file.exists():
        data_file.unlink()
    return {
        'tests_run': total,
        'tests_failed': n_fail,
        'tests_errored': n_err,
        'tests_passed': total - n_fail - n_err,
        'test_seconds': float(ran.group(2)) if ran else None,
        'coverage_percent': coverage_pct,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project_dir')
    parser.add_argument('--out')
    args = parser.parse_args()
    root = Path(args.project_dir).resolve()

    report = {'project_dir': str(root)}
    report.update(static_metrics(root))
    report.update(dynamic_metrics(root))
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text, encoding='utf-8')


if __name__ == '__main__':
    main()
