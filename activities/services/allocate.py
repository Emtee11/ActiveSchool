"""Connects the pure allocation algorithm to the database.

``build_problem`` turns stored wishes into plain specs, taking account of what
each student is already attending. ``run`` solves it, records an
``AllocationRun`` for the audit trail, and (unless it is a dry run) applies the
result using the same atomic seat-claiming as ordinary bookings.
"""
from collections import defaultdict

from django.db import IntegrityError, transaction
from django.utils import timezone

from ..models import Activity, AllocationRun, Enrolment, Preference
from . import allocation, notify
from .booking import BookingError, check_eligibility, claim_seat

DEFAULT_MAX_ACTIVITIES = 2


def _eligible(student, activity) -> bool:
    try:
        check_eligibility(student, activity)
    except BookingError:
        return False
    return True


def _load_wishes():
    """Ranked wishes per student, the id of each student's first wish, and the users."""
    wishes, first_wish_id, students = defaultdict(list), {}, {}
    for pref in Preference.objects.select_related('student__studentprofile').order_by('student_id', 'rank'):
        wishes[pref.student_id].append(pref.activity_id)
        first_wish_id.setdefault(pref.student_id, pref.pk)
        students[pref.student_id] = pref.student
    return wishes, first_wish_id, students


def _load_existing_places(student_ids):
    """Activities each student already holds (live) and is confirmed on."""
    live, confirmed = defaultdict(set), defaultdict(list)
    rows = Enrolment.objects.filter(student_id__in=student_ids).exclude(
        status=Enrolment.Status.CANCELLED
    ).select_related('activity')
    for enrolment in rows:
        live[enrolment.student_id].add(enrolment.activity_id)
        if enrolment.status == Enrolment.Status.CONFIRMED:
            confirmed[enrolment.student_id].append(enrolment.activity)
    return live, confirmed


def _usable_wishes(student, wished_ids, open_activities, held_ids, confirmed_activities):
    """Keep a wish only if the student could really take it."""
    usable = []
    for activity_id in wished_ids:
        activity = open_activities.get(activity_id)
        if activity is None or activity_id in held_ids:
            continue
        if not _eligible(student, activity):
            continue
        if any(activity.overlaps(held) for held in confirmed_activities):
            continue
        usable.append(activity_id)
    return usable


def build_problem(max_activities: int = DEFAULT_MAX_ACTIVITIES):
    """Return ``(students, activities)`` as plain specs.

    A wish is dropped when the student is ineligible, already holds that
    activity, or it would clash with something they are confirmed on.
    ``slots`` is what is left of the student's allowance after existing places.
    """
    open_activities = {a.pk: a for a in Activity.objects.filter(is_open=True) if a.free_seats > 0}
    specs = {
        pk: allocation.ActivitySpec(pk, a.free_seats, a.day, a.start_time, a.end_time)
        for pk, a in open_activities.items()
    }
    wishes, first_wish_id, students = _load_wishes()
    live, confirmed = _load_existing_places(students)

    result = []
    for student_id in sorted(wishes, key=first_wish_id.get):  # order wishes were first submitted
        slots = max_activities - len(confirmed[student_id])
        if slots <= 0:
            continue
        usable = _usable_wishes(students[student_id], wishes[student_id], open_activities,
                                live[student_id], confirmed[student_id])
        if usable:
            result.append(allocation.StudentSpec(student_id, tuple(usable), slots))
    return result, specs


def _apply(result: allocation.Allocation, students) -> list:
    """Write the allocation. Returns the new enrolments (for notifications)."""
    created = []
    now = timezone.now()
    with transaction.atomic():
        for student_id, activity_ids in result.assignments.items():
            for activity_id in activity_ids:
                got_seat = claim_seat(activity_id)  # same atomic rule as a normal booking
                status = Enrolment.Status.CONFIRMED if got_seat else Enrolment.Status.WAITLISTED
                created.extend(_create(student_id, activity_id, status, now))
        # Students nobody could place join the waiting list for their favourite
        # activity so they are first in line if a place opens.
        for student in students:
            if student.id not in result.assignments and student.preferences:
                created.extend(_create(student.id, student.preferences[0], Enrolment.Status.WAITLISTED, now))
    return created


def _create(student_id, activity_id, status, now):
    try:
        with transaction.atomic():
            enrolment = Enrolment.objects.create(
                student_id=student_id,
                activity_id=activity_id,
                status=status,
                source=Enrolment.Source.ALLOCATION,
                confirmed_at=now if status == Enrolment.Status.CONFIRMED else None,
            )
    except IntegrityError:  # the student joined this activity while we were solving
        return []
    return [enrolment]


def run(method: str = AllocationRun.Method.OPTIMAL, max_activities: int = DEFAULT_MAX_ACTIVITIES,
        apply: bool = False, user=None, time_limit: float = 10.0):
    """Solve the allocation. Returns ``(run_record, stats)``."""
    students, activities = build_problem(max_activities)
    if method == AllocationRun.Method.FCFS:
        result = allocation.allocate_fcfs(students, activities)
    else:
        result = allocation.allocate_optimal(students, activities, time_limit=time_limit)
    stats = allocation.summarise(result, students)

    created = []
    if apply:
        created = _apply(result, students)
    record = AllocationRun.objects.create(
        created_by=user if getattr(user, 'pk', None) else None,
        method=method,
        solver_status=stats['solver_status'],
        applied=apply,
        students_considered=stats['students_considered'],
        students_assigned=stats['students_assigned'],
        places_assigned=stats['places_assigned'],
        first_choice_rate=stats['first_choice_rate'],
        mean_rank=stats['mean_rank'],
        satisfaction_percent=stats['satisfaction_percent'],
        runtime_ms=stats['runtime_ms'],
    )
    for enrolment in created:
        enrolment.refresh_from_db()
        notify.booking_result(enrolment)
    return record, stats
