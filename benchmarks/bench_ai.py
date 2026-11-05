#!/usr/bin/env python
"""Benchmark: recommendation hit rate and forecast accuracy against baselines.

    python benchmarks/bench_ai.py [--out docs/metrics/ai_benchmark.json]

Both evaluations use SYNTHETIC data with planted structure (see
activities/synthetic.py), so they show whether the methods can recover real
structure when it exists, not how they would score at a particular school.

Recommendations: leave one joined activity out per student and check it appears
in their top 3, against a "suggest the most popular activities" baseline.

Forecasting: for each series, the model is chosen using only the first part of
the history and then judged on the weeks that follow, against "same as last
week". Choosing and judging on different weeks avoids flattering the model.
"""
import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from activities.services import forecast, recommend  # noqa: E402
from activities.synthetic import make_history, make_weekly_series  # noqa: E402

SEEDS = range(5)
STUDENTS = 300
SERIES_COUNT = 60
WEEKS = 52
TRAIN_WEEKS = 36


def evaluate_recommendations():
    results = [
        recommend.evaluate_leave_one_out(make_history(STUDENTS, seed=seed), k=3, seed=seed)
        for seed in SEEDS
    ]
    return {
        'students_per_run': STUDENTS,
        'runs': len(results),
        'k': 3,
        'model_hit_rate_percent': round(statistics.mean(r['model_hit_rate'] for r in results), 2),
        'popularity_hit_rate_percent': round(statistics.mean(r['popularity_hit_rate'] for r in results), 2),
    }


def evaluate_forecasts():
    model_maes, naive_maes, wins = [], [], 0
    chosen = {}
    for seed in range(SERIES_COUNT):
        series = make_weekly_series(WEEKS, seed=seed)
        name, model, _, _ = forecast.select_model(series[:TRAIN_WEEKS])
        model_mae = forecast.one_step_mae(model, series, start=TRAIN_WEEKS)
        naive_mae = forecast.one_step_mae(forecast.naive, series, start=TRAIN_WEEKS)
        model_maes.append(model_mae)
        naive_maes.append(naive_mae)
        wins += model_mae < naive_mae
        family = name.split(' (')[0]
        chosen[family] = chosen.get(family, 0) + 1
    return {
        'series': SERIES_COUNT,
        'weeks': WEEKS,
        'train_weeks': TRAIN_WEEKS,
        'test_weeks': WEEKS - TRAIN_WEEKS,
        'model_mae': round(statistics.mean(model_maes), 3),
        'naive_mae': round(statistics.mean(naive_maes), 3),
        'error_reduction_percent': round(100 * (1 - statistics.mean(model_maes) / statistics.mean(naive_maes)), 2),
        'series_where_model_beats_naive': wins,
        'models_chosen': dict(sorted(chosen.items())),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out')
    args = parser.parse_args()
    report = {
        'data': 'synthetic (activities/synthetic.py)',
        'recommendations': evaluate_recommendations(),
        'forecasting': evaluate_forecasts(),
    }
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
