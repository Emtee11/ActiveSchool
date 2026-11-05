# Known limitations and what has not been verified

Listed plainly so nobody is misled about the state of the work.

## Not verified

1. **The GitHub Actions workflow has never run on GitHub.** The repository has not been
   pushed. Every step was run locally with the same commands, and the YAML parses, but a
   first run on GitHub may surface environment differences (for example action versions).
2. **PostgreSQL is untested.** Safety on SQLite comes from `BEGIN IMMEDIATE` transactions and
   the atomic `UPDATE`. On PostgreSQL the code relies on the same atomic `UPDATE` (which is
   database independent) plus `SELECT ... FOR UPDATE` on the student and classroom rows. That
   path was reasoned about but never executed, because no PostgreSQL server was available.
   The seat guarantee does not depend on the row locks; the one-student, overlapping-activity
   guarantee and the room-booking guarantee do.
3. **The Mermaid diagrams in `docs/ARCHITECTURE.md` were not render-checked.** The syntax is
   standard and was reviewed, but a rendering test could not be completed. Check them on
   GitHub before exporting images for the report.
4. **No browser walkthrough of the new pages.** The templates are covered by the page tests
   (rendering, content, forms, messages) and by the crawler, and the polling JavaScript is
   small, but it was never exercised in a real browser.
5. **Accessibility has not been audited** (keyboard use, screen reader labels, contrast).
6. **Email delivery was only tested against Django's in-memory backend**, never a real
   mail server.

## Design limitations

7. **AI results come from synthetic data.** The recommendation and forecast figures show the
   methods can recover structure that was planted on purpose. They say nothing about how
   they would perform on a real school's data. The forecasting also needs at least six
   weeks of history per activity before it will give advice.
8. **Live availability uses polling every five seconds, not WebSockets.** A place can
   look free for up to five seconds after it is taken; booking itself is always checked
   atomically, so the worst case is a polite refusal.
9. **Allocation is a single run, not an ongoing process.** Students who nobody can place
   join the waiting list for their favourite activity only.
10. **Year group is the only eligibility rule** besides the open flag and timetable clashes.
    Prerequisites, gender-specific sessions and fees are not modelled.
11. **Room booking and activity places are separate systems.** An activity can name a
    classroom, but activities do not reserve the room against the room-booking calendar.
12. **Concurrency was tested with threads, not separate processes.** The benchmarks and
    tests run threads in one process against one SQLite file. The guarantees come from the
    database (atomic `UPDATE`, CHECK constraints, the write lock), which separate server
    processes share, so they should hold, but multi-process behaviour was not measured.

## Upstream issues left as they were

13. `admin_dashboard/views.py` has the highest complexity (a function at 14) and the lowest
    maintainability index (24.9), and its CSV and Excel upload paths are under-tested (65%
    file coverage). It was not refactored because that is outside the enhancement.
14. `BookingForm` accepts a `user` argument (the crash fix) but still does **no
    role-based classroom filtering**, although the view's docstring describes it. The
    original never worked, so the intended behaviour is unknown.
15. The upstream README described features and dependencies that do not exist (PostgreSQL and
    Node.js requirements, `/api/docs/`, PDF export, bcrypt, django-csp). It was replaced.
16. Security: with the shipped defaults `manage.py check --deploy` reports 6 warnings
    (a development `SECRET_KEY`, `DEBUG` on, non-secure cookies). With `DJANGO_DEBUG=False`,
    a real `DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS` it reports only two optional
    warnings: HSTS include-subdomains and preload, which were left off deliberately because
    they affect other subdomains and are hard to undo.

## Metrics that got worse

Mean cyclomatic complexity rose from 2.50 to 2.94, functions above complexity 10 went from 2
to 3, and mean maintainability dipped from 88.2 to 81.4 (see [METRICS.md](METRICS.md)). The new
code is denser than the upstream code. A complexity gate now prevents further growth.

## Not provided

Docker files (no Docker was available to test them), a WebSocket layer, payment
integration, and a per-student real-data evaluation of the AI features.
