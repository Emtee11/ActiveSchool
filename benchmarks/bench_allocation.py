#!/usr/bin/env python
"""Benchmark: optimised allocation versus first come, first served.

    python benchmarks/bench_allocation.py [--out docs/metrics/allocation_benchmark.json]

Runs several cohort sizes over several random seeds on SYNTHETIC data (see
activities/synthetic.py) and reports the mean of each metric per method.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from activities.services import allocation  # noqa: E402
from activities.synthetic import make_allocation_problem  # noqa: E402

SCENARIOS = [  # (students, slots per student)
    (100, 1),
    (200, 1),
    (400, 1),
    (200, 2),
]
SEEDS = range(5)
METRICS = ['coverage_percent', 'first_choice_rate', 'mean_rank', 'satisfaction_percent', 'runtime_ms']


def run_scenario(students_count, slots):
    rows = {'fcfs': [], 'optimal': []}
    statuses = []
    for seed in SEEDS:
        students, activities = make_allocation_problem(students_count, seed=seed, slots=slots)
        fcfs = allocation.allocate_fcfs(students, activities)
        optimal = allocation.allocate_optimal(students, activities, time_limit=10.0)
        rows['fcfs'].append(allocation.summarise(fcfs, students))
        rows['optimal'].append(allocation.summarise(optimal, students))
        statuses.append(optimal.status)
    summary = {}
    for method, results in rows.items():
        summary[method] = {m: round(statistics.mean(r[m] for r in results if r[m] is not None), 2) for m in METRICS}
        summary[method]['max_runtime_ms'] = round(max(r['runtime_ms'] for r in results), 2)
    summary['optimal_statuses'] = {s: statuses.count(s) for s in sorted(set(statuses))}
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out')
    args = parser.parse_args()

    report = {'seeds': len(SEEDS), 'data': 'synthetic (activities/synthetic.py)', 'scenarios': {}}
    print(f'{"students":>8} {"slots":>5} | {"method":<8} {"covered%":>9} {"1st-choice%":>12} '
          f'{"mean rank":>10} {"satisf.%":>9} {"ms (mean)":>10}')
    for students_count, slots in SCENARIOS:
        summary = run_scenario(students_count, slots)
        report['scenarios'][f'{students_count} students, {slots} place(s) each'] = summary
        for method in ('fcfs', 'optimal'):
            s = summary[method]
            print(f'{students_count:>8} {slots:>5} | {method:<8} {s["coverage_percent"]:>9} '
                  f'{s["first_choice_rate"]:>12} {s["mean_rank"]:>10} {s["satisfaction_percent"]:>9} '
                  f'{s["runtime_ms"]:>10}')
        print(f'{"":>14}solver status over seeds: {summary["optimal_statuses"]}')
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
