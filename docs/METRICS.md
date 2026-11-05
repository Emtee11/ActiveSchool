# Software metrics and evaluation

Every figure here is produced by a script in this repository, run identically on the
untouched upstream code (commit `0711f4b`) and on the enhanced code. Raw output is in
`docs/metrics/*.json`.

## Code and quality metrics

`python scripts/collect_metrics.py <dir>` (tests, coverage via coverage.py, complexity and
maintainability via radon; production code only, tests and migrations excluded).

| Metric | Upstream | Enhanced | Change |
|---|---|---|---|
| Production source lines (SLOC) | 1,263 | 2,756 | +1,493 |
| Test source lines | 82 | 1,698 | +1,616 |
| Tests | 8 | 232 | +224 |
| Tests passing (upstream with migrations generated locally) | 6 of 8 | 232 of 232 | |
| Tests passing on a fresh clone | 0 of 8 | 232 of 232 | |
| Statement coverage | 57.1% | 89.9% | +32.8 points |
| Mean cyclomatic complexity per function | 2.50 | 2.94 | +0.44 |
| Highest cyclomatic complexity | 14 | 14 | none |
| Functions with complexity above 10 | 2 | 3 | +1 |
| Mean maintainability index (higher is better) | 88.2 | 81.4 | -6.9 |

**Honest reading.** Testing and reliability improved a great deal. Complexity and
maintainability moved slightly the wrong way: the new code is denser than the small upstream
code, and the maintainability index penalises file length. The worst function and the worst
file in the project are both still upstream code (`admin_dashboard/views.py`, MI 24.9,
complexity 14). A complexity gate (limit 15) now stops the figure from drifting up.

## Reliability: pages that crash

`python scripts/smoke_pages.py <dir>` requests every GET page as a student, a teacher and
an admin (against a database that contains a record of every kind).

| | Pages | Requests | HTTP 5xx |
|---|---|---|---|
| Upstream | 54 | 162 | **5** (`/booking/create/` x3 roles, `/admin-dashboard/api/events/` x2 roles) |
| Enhanced | 71 | 213 | **0** |

## Concurrency: does simultaneous booking ever overbook?

`python benchmarks/bench_booking_race.py` releases many threads at the same instant at one
slot, 40 trials each, on a real SQLite file. The "original" functions copy the upstream
pattern: read to decide there is room, then write.

| Scenario | Method | Trials with overbooking | Worst case | Allowed |
|---|---|---|---|---|
| Room, 16 simultaneous requests | original | **40 of 40** | 16 approved | 1 |
| | fixed | **0 of 40** | 1 | 1 |
| Activity, 25 students for 5 places | original | **40 of 40** | 25 confirmed | 5 |
| | fixed | **0 of 40** | 5 | 5 |

The fixed code returned no errors, kept every seat counter equal to its confirmed
enrolments, and was not slower (room: 10.5 s against 9.9 s for 640 requests; activity
19.5 s against 23.1 s for 1,000 requests).

## Allocation: first come, first served against the constraint solver

`python benchmarks/bench_allocation.py`. Synthetic cohorts, 5 random seeds per row, means
shown. Demand is skewed so a few activities are oversubscribed; capacity is spread evenly.
"Satisfaction" is the share of the best possible preference score.

| Cohort | Method | Students placed | Got first choice | Mean rank | Satisfaction | Time |
|---|---|---|---|---|---|---|
| 100 students, 1 place | first come, first served | 91.2% | 56.6% | 1.69 | 78.6% | 0.07 ms |
| | solver | **96.0%** | 61.4% | 1.51 | 86.1% | 59 ms |
| 200 students, 1 place | first come, first served | 87.7% | 50.5% | 1.79 | 73.9% | 0.2 ms |
| | solver | 88.0% | 61.3% | 1.37 | 81.5% | 100 ms |
| 400 students, 1 place | first come, first served | 87.8% | 52.3% | 1.74 | 74.7% | 0.2 ms |
| | solver | 88.0% | 63.3% | 1.34 | 82.0% | 250 ms |
| 200 students, 2 places | first come, first served | 92.9% | 54.4% | 2.31 | 69.3% | 0.2 ms |
| | solver | **100%** | **80.5%** | 1.94 | 79.4% | 75 ms |

All 20 solver runs were proven `OPTIMAL`. Where capacity is the limit (200 and 400
students, 88.0%) coverage cannot rise, and the gain is in who gets their first choice. On
the seeded demo database (42 students with choices) the solver placed **42 of 42** where
first-come-first-served placed **34**, and raised first-choice from 35.7% to 61.9%.

The solver is slower in absolute terms but still well under a third of a second at 400
students, which is acceptable for a task staff run once per term.

## AI components

`python benchmarks/bench_ai.py`. **Synthetic data with planted structure.**

| Component | Test | Result |
|---|---|---|
| Recommendations | Leave one joined activity out per student; is it in the top 3? (300 students, 5 runs) | **76.8%** against **38.5%** for suggesting the most popular activities |
| Forecast | Model chosen on weeks 1 to 36, judged on weeks 37 to 52 (60 series) | Mean absolute error **4.98** against **5.77** for "same as last week": **13.7% lower**, better on **48 of 60** series |

**These numbers are an upper-bound illustration, not a claim about a real school.** The
generators give students a favourite category and give demand a trend and term-start peaks,
which is exactly what the models are built to find. Evaluating on real booking history is
future work (see [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)).

## Reproducing

```bash
python scripts/collect_metrics.py .
python scripts/smoke_pages.py .
python benchmarks/bench_booking_race.py --trials 40
python benchmarks/bench_allocation.py
python benchmarks/bench_ai.py
```

Timings depend on the machine; the quality figures are deterministic (fixed seeds, a
single-worker reproducible solver). Baseline measurements were taken from a clean export of
upstream commit `0711f4b`: `docs/metrics/baseline_pristine.json` (as cloned) and
`baseline_with_migrations.json` (with locally generated migrations, the fairest comparison
for code quality).
