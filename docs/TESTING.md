# Testing

## Strategy

The upstream project shipped 8 tests, almost all of them single-object model checks, and
a fresh clone could not run them at all (migrations were ignored by git). The strategy
here is to test at every level the brief names, and to test the property the enhancement
exists to guarantee, correctness under simultaneous requests, with real threads rather
than only reasoning about it.

| Level | What it proves | Where |
|---|---|---|
| **Unit** | One function or model in isolation: constraints, the allocation algorithm, similarity, forecasting models, calendar escaping | `activities/tests/test_models.py`, `test_allocation.py` (pure), `test_ai.py`, `test_ical.py` |
| **Integration** | Services working with the database, the API, emails, management commands | `activities/tests/test_booking.py`, `test_allocation.py` (service), `test_api.py`, `test_commands.py`, `booking/test_services.py` |
| **System** | A whole workflow through the website as real users; every page of the site as three roles | `activities/tests/test_pages.py` (including `EndToEndScenarioTests`), `CLASSROOMS/test_smoke.py` |
| **Regression** | A specific defect that was found and fixed cannot return | `activities/tests/test_regression.py`, `booking/test_views.py`, `accounts/test_events_api.py`, repaired upstream tests |
| **Concurrency** | Simultaneous requests never overbook, double-book or lose an update | `activities/tests/test_concurrency.py`, `booking/test_services.py` (`RoomBookingConcurrencyTests`) |

Property-style testing is used for the allocator: for 24 random cohorts (12 seeds, one and
two places per student) the test asserts that both methods obey every rule (capacity,
per-student limit, no clashes, only wished-for activities) and that the solver never covers
fewer students than first-come-first-served and is never less satisfied when coverage is equal.

## Results

| | Upstream | Enhanced |
|---|---|---|
| Tests | 8 | **232** |
| Passing on a fresh clone | **0 of 8** (7 errors, 1 failure) | **232 of 232** |
| Statement coverage | 55.1% (57.1% once migrations are generated) | **89.9%** |
| Coverage of the new `activities` package | n/a | **97% to 100% per file** |
| Pages that crash (see crawl below) | 5 of 162 requests | **0 of 213** |

Tests per file: `test_api` 34, `test_ai` 29, `test_booking` 29, `test_allocation` 26,
`test_pages` 23, `test_models` 20, `test_commands` 13, `test_ical` 12, `booking/test_views` 10,
`test_regression` 7, `booking/test_services` 7, `test_concurrency` 5, and 17 across the
remaining modules (events API, accounts, the other upstream apps and the smoke test).

Lowest coverage is in upstream code that this work did not change: `admin_dashboard/views.py`
(65%, the CSV and Excel upload paths), `accounts/views.py` (78%), `booking/views.py` (76%).

## How to run

```bash
python manage.py test                       # everything
python manage.py test activities            # the new app only
python manage.py test activities.tests.test_concurrency
coverage run manage.py test && coverage report
python scripts/smoke_pages.py .             # crawl every page as student, teacher and admin
```

Concurrency tests use a temporary on-disk SQLite database. Django's default in-memory
SQLite database uses shared-cache mode, which raises table-level "locked" errors that ignore
the timeout, so `settings.py` points the test database at a per-process temporary file.

## Defects found

Found by the baseline run, the page crawl, code review and the new tests.

| # | Defect | How found | Resolution | Regression test |
|---|---|---|---|---|
| 1 | Migrations excluded by `.gitignore`; a fresh clone has no tables | Running the untouched clone: 7 of 8 tests errored | Migrations committed | `test_every_model_change_has_a_committed_migration`, CI check |
| 2 | Unpinned `Django>=4.2` resolves to Django 6.1 | Clean install | Pinned to 5.2 LTS | CI installs the pins |
| 3 | `test_timetable_str` failing | Baseline run | Fixture used strings where times were needed | `test_timetable_str_after_database_round_trip` |
| 4 | `test_student_portal_access` asserts 200 on a login-protected page | Baseline run | Assert redirect for anonymous, 200 when logged in | `PublicViewsTests` |
| 5 | `/booking/create/` returns HTTP 500 for every user | Page crawl | Form accepts `user` | `booking/test_views.py` |
| 6 | `/admin-dashboard/api/events/` returns HTTP 500 once an event exists | Page crawl | Serializer listed a missing field | `accounts/test_events_api.py` |
| 7 | Event creation API returns 400 for every normal request | New API test | `created_by` made read-only | `test_admin_can_create_an_event_through_the_api` |
| 8 | Room booking can be double booked by simultaneous requests | Code review; benchmark: 40 of 40 trials | Atomic check and save | `RoomBookingConcurrencyTests` |
| 9 | Booking form accepts end time before start time | New view test | Form validation | `test_end_time_must_be_after_start_time` |
| 10 | Naive `datetime.now()` against a timezone-aware field | Test warning | `timezone.now()` | smoke test |

Defects introduced and caught while building the new feature (kept as regression tests):

| # | Defect | Caught by | Test |
|---|---|---|---|
| A | Admin `save()` rewrote `seats_taken` from a stale form, which could sell a place twice | Review | `AdminLostUpdateTests` |
| B | `bool('false')` is `True`, so a form-posted `apply=false` would have applied an allocation | Review | `test_a_form_posted_false_string_is_not_treated_as_true` |
| C | Solver hit its time limit on single-place problems | Benchmark (status `FEASIBLE`, 30 s) | `RandomisedPropertyTests` asserts `OPTIMAL` |
| D | My own code exceeded the complexity gate (three functions above 15) | CI gate run locally | Refactored; behaviour proven unchanged by identical benchmark output |

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and every pull request:
install pinned dependencies, `ruff check`, `manage.py check`, a migrations-up-to-date
check, tests under coverage with an 85% gate, the complexity gate (no function above
cyclomatic complexity 15; the upstream worst was 14) and a metrics report uploaded as an
artefact. Every command was run locally exactly as the workflow runs it. **The workflow has
not yet been executed on GitHub**, because the repository has not been pushed.
