# Added functionality

This document describes each substantive enhancement made to the upstream
[Rakshak-D/CLASSROOMS](https://github.com/Rakshak-D/CLASSROOMS) project (commit `0711f4b`).
Each section states the limitation in the original, what was built, how it works, where
the code lives, and how it is tested.

## 1. Activity domain model

**Limitation.** The original books *rooms* by time slot. It has no concept of an activity
with a limited number of places, an age range or a waiting list.

**Built.** `activities/models.py`

| Model | Purpose |
|---|---|
| `Activity` | A weekly session: day, time, optional classroom, `capacity`, `seats_taken`, year-group range, open flag |
| `Enrolment` | A student's place: `confirmed`, `waitlisted` or `cancelled`, and how it was obtained (`self`, `waitlist`, `allocation`) |
| `Preference` | A student's ranked wish (rank 1 is the favourite), used by the allocator |
| `AllocationRun` | Audit record of every allocation: method, solver status, coverage, first-choice rate, runtime |

`StudentProfile` gains `year_group` (1 to 13). A year group is stored instead of a date of
birth so eligibility can be checked while holding as little personal data about children as
possible.

The rules are enforced **by the database**, not only by Python:

- `CHECK (seats_taken <= capacity)` makes overbooking impossible even if application code has a bug;
- `CHECK (capacity >= 1)`, `CHECK (end_time > start_time)`, `CHECK (min_year <= max_year)`;
- a partial unique index allows one *live* enrolment per student and activity (cancelled rows are history);
- a student can rank an activity once and use each rank once.

## 2. Race-safe booking

**Limitation.** The upstream booking views read existing bookings to decide whether a room
is free, then write, as two separate steps. Two simultaneous requests can both read "free"
and both write.

**Built.** `activities/services/booking.py` and `booking/services.py`

Capacity is claimed with a single statement that the database applies atomically:

```sql
UPDATE activity SET seats_taken = seats_taken + 1
WHERE id = %s AND seats_taken < capacity
```

Exactly one concurrent caller sees "1 row updated" for the last place. Everything runs in
`transaction.atomic()`. On SQLite the project settings use `transaction_mode: IMMEDIATE`, so
concurrent writers queue for the lock instead of failing with "database is locked"; on
PostgreSQL the student row (and the classroom row for room bookings) is locked with
`SELECT ... FOR UPDATE`.

Rules checked on every booking: the activity is open, the user is a student with a year
group, the year group is in range, the student has no live enrolment on it, and it does not
overlap a confirmed activity.

**Evidence.** `benchmarks/bench_booking_race.py` releases many threads at one slot:

| Scenario | Original logic | Fixed code |
|---|---|---|
| Room: 16 requests, 1 slot | double-booked in 40 of 40 trials (worst: 16 approved) | 0 of 40 (always 1) |
| Activity: 25 students, 5 places | overbooked in 40 of 40 trials (worst: 25 confirmed) | 0 of 40 (always 5), counters match |

## 3. Waiting list with automatic promotion

Booking joins the queue first and seats are then handed out in queue order by one function
(`fill_seats`), so first-come-first-served is preserved even when a place has just been
freed. Cancelling a confirmed place releases the seat and promotes the next eligible student
in the same transaction. A waiting student who now clashes with a confirmed activity is
skipped, not dropped. Raising capacity (in the admin or through `set_capacity`) promotes the
queue immediately. `audit_seats()` and `manage.py audit_seats` verify the counter against
the confirmed enrolments.

## 4. Preference-based allocation

**Built.** `activities/services/allocation.py` (pure algorithm) and `allocate.py` (database).

When demand exceeds capacity, handing places to whoever clicked first is neither fair nor
efficient. Students rank up to five activities; staff run an allocation. Two methods, so
the improvement is measurable:

- **`fcfs`**: students are served in the order they submitted wishes (the baseline).
- **`optimal`**: one constraint problem solved with Google OR-Tools CP-SAT. Constraints:
  an activity never exceeds its free places; a student gets at most N activities; a student
  never gets two overlapping activities. Objective (lexicographic): first maximise the
  number of students who get at least one place, then maximise total preference score.

Wishes that are ineligible, already held or clashing with a confirmed place are dropped
before solving. Students nobody can place join the waiting list for their favourite
activity. A run can be a **preview** (default; nothing changes) or applied, and every run is
recorded. If the solver ever fails to produce a solution it falls back to first-come-first-served and says so in the status.

Performance note: with a single worker CP-SAT does not use the LP relaxation by default, and a
200-student problem was still unsolved after 20 seconds. Setting `linearization_level = 2`
proves optimality in about 0.2 seconds while keeping results reproducible.

## 5. Recommendations (AI)

`activities/services/recommend.py`. Item-based collaborative filtering: two activities are
similar when many of the same students join both (cosine similarity of their columns in the
student by activity matrix). A student is suggested the activities most similar to ones
they already attend, restricted to activities they can actually join (open, eligible, no
clash, not already held). Each suggestion lists the activities that caused it. Students with
no history receive the most popular activities. Evaluated by leave-one-out against a
popularity baseline.

## 6. Demand forecasting (AI)

`activities/services/forecast.py`. The series is "new booking requests per week" per
activity. Naive, moving average, simple exponential smoothing and damped-trend models
compete; the lowest rolling one-step error wins, and the naive error is always shown beside
it. Histories shorter than six weeks are flagged low confidence and never trigger advice.
The staff page flags activities whose expected requests exceed free places so an extra
session can be opened before the waiting list forms.

## 7. Integrations

- **Email** (`services/notify.py`): confirmation, waiting list position, and promotion
  notices. Uses Django's mail framework (console backend in development; set
  `EMAIL_BACKEND` for real delivery). A mail failure is logged and never breaks a booking.
- **Calendar** (`services/ical.py`): RFC 5545 export with weekly recurrence, escaping and
  75-octet line folding. `GET /activities/api/enrolments/mine/calendar.ics`.
- **JSON API** (`activities/api.py`): every action above, with machine-readable error codes.
- **Live availability**: the activity page polls `/activities/api/availability/` every five
  seconds, so a place disappears from the page as it is taken. Polling was chosen over
  WebSockets because it needs no extra infrastructure and still gives near-real-time
  counts.

## 8. Fixes to the upstream project

| Defect in the original | Effect | Fix |
|---|---|---|
| `.gitignore` excluded all migrations | A fresh clone had no tables: 7 of 8 tests errored | Migrations committed; CI checks they are current |
| Unpinned `Django>=4.2` | Resolved to Django 6.1 on a clean install | Exact pins; Django 5.2 LTS (4.2 reached end of life in April 2026) |
| `BookingForm` did not accept `user=` | `/booking/create/` returned **HTTP 500** for every user | Form accepts `user` |
| `EventSerializer` listed a field the model lacks | `/admin-dashboard/api/events/` returned **HTTP 500** once an event existed | Field removed |
| `created_by` writable and required in the serializer | Event creation API returned 400 for every normal request | Read-only |
| Booking form accepted end before start | Impossible bookings could be saved | Validation added |
| Check-then-write room booking | Double booking under simultaneous requests | `booking/services.save_if_free` |
| `datetime.now()` against a timezone-aware field | Runtime warning | `timezone.now()` |
| Two failing tests, ten lint findings | Red build | Repaired (one unused-looking import is a needed side effect and is kept) |

## 9. Quality engineering

Pinned dependencies, committed migrations, GitHub Actions CI, ruff lint, a cyclomatic
complexity gate, a coverage gate, a page crawler that requests every page as three roles,
and reproducible benchmarks. See [TESTING.md](TESTING.md) and [METRICS.md](METRICS.md).
