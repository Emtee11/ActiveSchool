#!/usr/bin/env python
"""Benchmark: does simultaneous booking ever hand out more than is available?

    python benchmarks/bench_booking_race.py [--trials 40] [--out docs/metrics/booking_race_benchmark.json]

Each trial releases many threads at the same instant (a barrier) at one slot and
counts how many succeed. Two scenarios, each run with the upstream pattern and
with the fixed code:

* room booking : one room, one time slot, many staff requesting it
* activity     : one activity with limited places, many students requesting it

The "original" functions below copy the upstream pattern exactly: read to decide
whether there is room, then write, as two separate steps with nothing joining them.
A real file database is used (a temporary SQLite file) so connections genuinely
interleave.
"""
import argparse
import json
import os
import sys
import tempfile
import threading
import time as clock
from datetime import date, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'CLASSROOMS.settings')

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.db import connection, connections  # noqa: E402

DB_FILE = Path(tempfile.mkdtemp()) / 'bench.sqlite3'
settings.DATABASES['default']['NAME'] = str(DB_FILE)
connections.databases['default']['NAME'] = str(DB_FILE)

from django.contrib.auth.models import User  # noqa: E402

from activities.models import Activity, Enrolment  # noqa: E402
from activities.services import booking  # noqa: E402
from booking.models import Booking  # noqa: E402
from booking.services import save_if_free  # noqa: E402
from classroom.models import Block, Classroom  # noqa: E402

THREADS_ROOM = 16
THREADS_ACTIVITY = 25
ACTIVITY_CAPACITY = 5


def race(jobs):
    """Run callables in threads released together. Returns (results, errors, seconds)."""
    barrier = threading.Barrier(len(jobs))
    results, errors, guard = [], [], threading.Lock()

    def worker(job):
        try:
            barrier.wait(timeout=60)
            outcome = job()
            with guard:
                results.append(outcome)
        except Exception as exc:  # recorded and reported, never hidden
            with guard:
                errors.append(f'{type(exc).__name__}: {exc}')
        finally:
            connection.close()

    started = clock.perf_counter()
    threads = [threading.Thread(target=worker, args=(job,)) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results, errors, clock.perf_counter() - started


# --- the upstream pattern: decide by reading, then write -----------------

def original_room_booking(user, room, day):
    candidate = Booking(user=user, classroom=room, date=day, start_time=time(10), end_time=time(11))
    taken = Booking.objects.filter(classroom=room, date=day, start_time__lt=candidate.end_time,
                                   end_time__gt=candidate.start_time, status='approved')
    if taken.exists():
        return False
    candidate.status = 'approved'
    candidate.save()
    return True


def original_style_activity_booking(student, activity_id):
    activity = Activity.objects.get(pk=activity_id)
    confirmed = Enrolment.objects.filter(activity=activity, status='confirmed').count()
    status = 'confirmed' if confirmed < activity.capacity else 'waitlisted'
    Enrolment.objects.create(activity=activity, student=student, status=status)
    return status


# --- scenarios ------------------------------------------------------------

def summarise(label, trials, worst, bad, errors, seconds, allowed):
    return {
        'method': label,
        'trials': trials,
        'trials_with_overbooking': bad,
        'overbooking_rate_percent': round(100.0 * bad / trials, 1),
        'allowed_per_slot': allowed,
        'worst_case_taken': worst,
        'errors': len(errors),
        'error_examples': sorted(set(errors))[:3],
        'seconds_total': round(seconds, 2),
    }


def room_scenario(trials, fixed):
    room = Classroom.objects.create(name=f'Room {"fixed" if fixed else "original"}',
                                    block=Block.objects.get_or_create(name='Bench')[0], capacity=30)
    users = [User.objects.get_or_create(username=f'bench_staff{i}', defaults={'is_staff': True})[0]
             for i in range(THREADS_ROOM)]
    worst = bad = 0
    all_errors, elapsed = [], 0.0
    for trial in range(trials):
        day = date(2031, 1, 1) + timedelta(days=trial + (1000 if fixed else 0))
        if fixed:
            jobs = [lambda u=u: save_if_free(
                Booking(user=u, classroom=room, date=day, start_time=time(10), end_time=time(11)),
                status='approved') for u in users]
        else:
            jobs = [lambda u=u: original_room_booking(u, room, day) for u in users]
        _, errors, seconds = race(jobs)
        all_errors += errors
        elapsed += seconds
        approved = Booking.objects.filter(classroom=room, date=day, status='approved').count()
        worst = max(worst, approved)
        bad += approved > 1
    return summarise('fixed (atomic check and save)' if fixed else 'original (check, then save)',
                     trials, worst, bad, all_errors, elapsed, 1)


def activity_scenario(trials, fixed):
    # Separate students per method: the original code ignores clashes, so its bookings
    # would otherwise (correctly) block the fixed code from booking the same slots.
    pool = 'fixed' if fixed else 'original'
    students = [User.objects.get_or_create(username=f'bench_{pool}_student{i}')[0]
                for i in range(THREADS_ACTIVITY)]
    for student in students:
        student.studentprofile.year_group = 9
        student.studentprofile.save()
    worst = bad = counter_drift = 0
    all_errors, elapsed = [], 0.0
    weekdays = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']
    for trial in range(trials):
        # A different weekly slot per trial: the same students are reused, and the
        # system rightly refuses to put one student on two overlapping activities.
        hour = 6 + trial // len(weekdays)
        activity = Activity.objects.create(
            name=f'Bench {"fixed" if fixed else "original"} {trial}', day=weekdays[trial % len(weekdays)],
            start_time=time(hour), end_time=time(hour + 1), capacity=ACTIVITY_CAPACITY)
        if fixed:
            jobs = [lambda s=s: booking.book(s, activity.pk) for s in students]
        else:
            jobs = [lambda s=s: original_style_activity_booking(s, activity.pk) for s in students]
        _, errors, seconds = race(jobs)
        all_errors += errors
        elapsed += seconds
        confirmed = Enrolment.objects.filter(activity=activity, status='confirmed').count()
        worst = max(worst, confirmed)
        bad += confirmed > ACTIVITY_CAPACITY
        counter_drift += Activity.objects.get(pk=activity.pk).seats_taken != confirmed
    result = summarise('fixed (atomic seat claim)' if fixed else 'original (count, then insert)',
                       trials, worst, bad, all_errors, elapsed, ACTIVITY_CAPACITY)
    if fixed:
        result['counter_mismatches'] = counter_drift
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--trials', type=int, default=40)
    parser.add_argument('--out')
    args = parser.parse_args()

    call_command('migrate', verbosity=0, interactive=False)
    report = {
        'threads': {'room': THREADS_ROOM, 'activity': THREADS_ACTIVITY},
        'database': 'SQLite file, BEGIN IMMEDIATE transactions (project settings)',
        'room_booking': [room_scenario(args.trials, fixed=False), room_scenario(args.trials, fixed=True)],
        'activity_places': [activity_scenario(args.trials, fixed=False),
                            activity_scenario(args.trials, fixed=True)],
    }
    text = json.dumps(report, indent=2)
    print(text)
    if args.out:
        Path(args.out).write_text(text + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
