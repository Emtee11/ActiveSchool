# ActiveSchool: Intelligent Extracurricular Booking Platform

ActiveSchool turns an existing open source room-booking application into a platform where
students book places on extracurricular activities, and staff stay in charge of who gets in.

It is an **enhanced fork** of [Rakshak-D/CLASSROOMS](https://github.com/Rakshak-D/CLASSROOMS)
(Django, MIT licence). The upstream project books rooms; this fork adds the activity
domain, a booking engine that is safe under simultaneous requests, preference-based
allocation, a waiting list, two small AI components and a quality pipeline.
Two of the additions were already on the upstream project's own roadmap
("Calendar Sync" and "AI-powered Booking Suggestions").

> Built for the CN7021 Advanced Software Engineering group project. See
> [docs/LEGAL_ETHICS.md](docs/LEGAL_ETHICS.md) for licensing, data protection and the
> statement on AI-assisted development.

## What was added

| Area | What it does | Evidence |
|---|---|---|
| **Race-safe booking** | Capacity is claimed with one atomic conditional `UPDATE`; database CHECK constraints refuse overbooking even if code is wrong. Room bookings use an atomic check-and-save. | 16 simultaneous requests for one room slot: original logic double-booked in **40 of 40** trials, fixed code in **0 of 40**. 25 students for 5 places: original **40 of 40**, fixed **0 of 40**. |
| **Waiting list** | Students join a first-come queue when an activity is full; a cancellation promotes the next student automatically and emails them. | Unit, integration and concurrency tests. |
| **Allocation engine** | Assigns places from ranked student choices with Google OR-Tools CP-SAT (capacity, per-student limit, no timetable clashes; fairness first, then preferences). First-come-first-served is kept as the baseline. | 200 students, 2 places each: covered **92.9% to 100%**, first choice **54.4% to 80.5%**. Proven optimal in under 0.3 s. |
| **Recommendations** | Item-based collaborative filtering, with the activities that caused each suggestion. | Hit rate **76.8%** against **38.5%** for "most popular". |
| **Demand forecast** | Picks the best of several simple models by rolling backtest and flags activities likely to fill. | **13.7%** lower error than "same as last week"; better on 48 of 60 series. |
| **Integrations** | Email notifications, iCalendar (`.ics`) export, JSON API, live availability feed. | API and page tests. |
| **Engineering quality** | Pinned dependencies, committed migrations, GitHub Actions CI, lint, complexity gate, 232 tests. | Tests **8 to 232**, coverage **57% to 90%**. |
| **Upstream defects fixed** | The booking page and the events API returned HTTP 500; fresh clones could not run at all. | Crawl of every page: **5 crashes to 0**. |

The AI results were measured on **synthetic** data (see
[docs/METRICS.md](docs/METRICS.md)); they show the methods work when real structure exists,
not how they would score at a particular school.

## Quick start

Developed and tested on Python 3.12.

```bash
git clone <your-fork-url> activeschool
cd activeschool
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python manage.py migrate
python manage.py seed_demo       # synthetic students, activities, past demand
python manage.py runserver
```

Open <http://127.0.0.1:8000/login/> and sign in with a demo account
(password `activeschool-demo`, demo data only):

| Account | Role | Where to go |
|---|---|---|
| `demo_student001` | Student (year 9) | `/activities/`, `/activities/mine/` |
| `demo_teacher` | Staff | `/activities/manage/` (forecast and allocation) |
| `demo_admin` | Administrator | `/admin-dashboard/` (charts), `/admin/` |

The Django admin (`/admin/`) and the upstream admin dashboard (`/admin-dashboard/`) need a
superuser; `demo_admin` is one. You can also create your own with `python manage.py createsuperuser`.

Try the allocation from the command line (a preview changes nothing):

```bash
python manage.py allocate_activities --method fcfs      # first come, first served
python manage.py allocate_activities --method optimal   # constraint solver
python manage.py allocate_activities --apply            # create the bookings
python manage.py audit_seats                            # verify the seat counters
```

## Pages and API

| Path | Who | Purpose |
|---|---|---|
| `/activities/` | any user | browse activities, book or join the waiting list, live place counts |
| `/activities/mine/` | student | my places, my ranked choices, calendar download |
| `/activities/manage/` | staff | demand forecast, run or preview an allocation |
| `/activities/api/activities/` | any user | activities with places and waiting list length |
| `/activities/api/availability/` | any user | compact live counts (polled by the page) |
| `POST /activities/api/activities/<id>/book/` | student | book (201 confirmed or waitlisted; 403, 404 or 409 with an error code) |
| `POST /activities/api/enrolments/<id>/cancel/` | student | leave; reports promotions |
| `GET /activities/api/enrolments/mine/` | student | my live places |
| `GET /activities/api/enrolments/mine/calendar.ics` | student | iCalendar file, `?weeks=` 1 to 52 |
| `GET/PUT /activities/api/preferences/` | student | ranked choices (at most 5) |
| `GET /activities/api/recommendations/` | student | suggestions with reasons, `?k=` |
| `POST /activities/api/allocate/` | staff | `method`, `max_activities`, `apply` (default is a preview) |
| `GET /activities/api/forecast/` | staff | demand forecast per activity |

The original room booking pages (`/booking/`, `/timetable/`, `/classrooms/`,
`/admin-dashboard/`, `/public/`) are unchanged apart from the fixes listed above.

## Quality checks

```bash
python manage.py test                                   # 232 tests
coverage run manage.py test && coverage report          # coverage
ruff check .                                            # lint
python scripts/check_complexity.py --max 15             # complexity gate
python scripts/smoke_pages.py .                         # request every page as 3 roles
python scripts/collect_metrics.py .                     # tests, coverage, complexity, maintainability
python scripts/cocomo.py                                # COCOMO estimate
python benchmarks/bench_booking_race.py                 # simultaneous booking, original vs fixed
python benchmarks/bench_allocation.py                   # allocation, FCFS vs optimised
python benchmarks/bench_ai.py                           # recommendations and forecast
```

GitHub Actions (`.github/workflows/ci.yml`) runs lint, system checks, a migrations check,
the tests with an 85% coverage gate, the complexity gate and the metrics report on every
push and pull request.

## Repository layout

```
activities/            NEW  models, services, API, pages, commands, tests
  services/            booking.py (race-safe booking, waiting list)
                       allocation.py (pure algorithm), allocate.py (database glue)
                       recommend.py, forecast.py, ical.py, notify.py
  management/commands/ seed_demo, allocate_activities, audit_seats
  tests/               unit, integration, system, regression and concurrency tests
benchmarks/            NEW  reproducible before/after measurements
booking/services.py    NEW  atomic room booking
docs/                  features, architecture, testing, metrics, COCOMO, limitations, legal
scripts/               metrics, complexity gate, page crawler, COCOMO
accounts/ booking/ classroom/ timetable/ admin_dashboard/ public_views/   upstream apps
```

## Documentation

- [docs/FEATURES.md](docs/FEATURES.md): each added feature, how it works and where it lives
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): diagrams (components, data model, sequences)
- [docs/TESTING.md](docs/TESTING.md): strategy, levels, defects found and fixed
- [docs/METRICS.md](docs/METRICS.md): before and after measurements and benchmarks
- [docs/COCOMO.md](docs/COCOMO.md): effort and cost estimate
- [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md): what is not done or not verified
- [docs/LEGAL_ETHICS.md](docs/LEGAL_ETHICS.md): licences, data protection, AI statement

## Licence and attribution

MIT. The original work is Copyright (c) 2025 Rakshak D and its licence notice is kept in
[LICENSE](LICENSE); the enhancements are released under the same licence.
