"""Race-safe booking, cancellation and automatic waiting list promotion.

Why this is safe under concurrency
----------------------------------
The upstream room booking reads existing bookings, decides there is room, and
only then writes. Two requests can both read "one place left" and both write.

Here the capacity decision and the write are one statement::

    UPDATE activity SET seats_taken = seats_taken + 1
    WHERE id = %s AND seats_taken < capacity

The database applies it atomically, so exactly one concurrent caller sees
"1 row updated" for the last place. A CHECK constraint on the table is a second
line of defence, and a partial unique index stops one student holding the same
activity twice. Booking and cancelling run inside ``transaction.atomic()``;
with SQLite the blocks start as ``BEGIN IMMEDIATE`` (see settings) and on
PostgreSQL the student row is locked with ``SELECT ... FOR UPDATE``, so
operations for one student are serialised and cannot create a timetable clash.
"""
from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from ..models import Activity, Enrolment
from . import notify


class BookingError(Exception):
    """Base class. ``code`` and ``http_status`` let the API explain the refusal."""

    code = 'booking_error'
    http_status = 400
    default_message = 'The booking could not be made.'

    def __init__(self, message=None):
        super().__init__(message or self.default_message)


class ActivityClosed(BookingError):
    code = 'activity_closed'
    http_status = 409
    default_message = 'This activity is not open for booking.'


class NotEligible(BookingError):
    code = 'not_eligible'
    http_status = 403
    default_message = 'You are not eligible for this activity.'


class AlreadyEnrolled(BookingError):
    code = 'already_enrolled'
    http_status = 409
    default_message = 'You already have a place or a waiting list position on this activity.'


class TimeClash(BookingError):
    code = 'time_clash'
    http_status = 409
    default_message = 'This activity clashes with another one you are attending.'


def lock_student(student) -> None:
    """Serialise operations per student on databases that support row locks."""
    User.objects.select_for_update().filter(pk=student.pk).first()


def claim_seat(activity_id: int) -> bool:
    """Atomically take one place. True only if a place really was free."""
    return bool(
        Activity.objects.filter(pk=activity_id, seats_taken__lt=F('capacity')).update(
            seats_taken=F('seats_taken') + 1
        )
    )


def release_seat(activity_id: int) -> None:
    Activity.objects.filter(pk=activity_id, seats_taken__gt=0).update(seats_taken=F('seats_taken') - 1)


def check_eligibility(student, activity: Activity) -> None:
    if not activity.is_open:
        raise ActivityClosed()
    profile = getattr(student, 'studentprofile', None)
    if profile is None:
        raise NotEligible('Only students can book activities.')
    if profile.year_group is None:
        raise NotEligible('Add your year group to your profile before booking.')
    if not activity.accepts_year(profile.year_group):
        raise NotEligible(
            f'This activity is for years {activity.min_year} to {activity.max_year}; '
            f'you are in year {profile.year_group}.'
        )


def clashing_enrolments(student, activity: Activity):
    """Confirmed enrolments of ``student`` that overlap ``activity`` in time."""
    return Enrolment.objects.filter(
        student=student,
        status=Enrolment.Status.CONFIRMED,
        activity__day=activity.day,
        activity__start_time__lt=activity.end_time,
        activity__end_time__gt=activity.start_time,
    ).exclude(activity=activity)


def book(student, activity_id: int) -> Enrolment:
    """Join an activity. The result is CONFIRMED, or WAITLISTED when full.

    Raises ``Activity.DoesNotExist`` for an unknown id and a ``BookingError``
    subclass when the rules refuse the booking.
    """
    try:
        with transaction.atomic():
            lock_student(student)
            activity = Activity.objects.get(pk=activity_id)
            check_eligibility(student, activity)
            if Enrolment.objects.filter(activity=activity, student=student).exclude(
                status=Enrolment.Status.CANCELLED
            ).exists():
                raise AlreadyEnrolled()
            if clashing_enrolments(student, activity).exists():
                raise TimeClash()
            enrolment = Enrolment.objects.create(
                activity=activity, student=student, status=Enrolment.Status.WAITLISTED
            )
            # Everyone joins the queue first, then seats are handed out in
            # queue order. That keeps first-come-first-served fair even when a
            # place has just been freed.
            fill_seats(activity.pk, fresh_enrolment_id=enrolment.pk)
    except IntegrityError as exc:  # lost a race for the unique index
        raise AlreadyEnrolled() from exc
    enrolment = Enrolment.objects.select_related('activity', 'student').get(pk=enrolment.pk)
    notify.booking_result(enrolment)
    return enrolment


def fill_seats(activity_id: int, fresh_enrolment_id=None) -> list:
    """Promote waiting students, oldest first, while places remain.

    Returns the enrolments that were promoted. A waiting student whose
    timetable now clashes with a confirmed activity is skipped, not dropped.
    """
    promoted = []
    with transaction.atomic():
        activity = Activity.objects.get(pk=activity_id)
        if activity.free_seats == 0:
            return promoted
        waiting = Enrolment.objects.filter(
            activity_id=activity_id, status=Enrolment.Status.WAITLISTED
        ).select_related('student', 'activity').order_by('created_at', 'id')
        for enrolment in waiting:
            if clashing_enrolments(enrolment.student, activity).exists():
                continue
            if not claim_seat(activity_id):
                break
            source = enrolment.source if enrolment.pk == fresh_enrolment_id else Enrolment.Source.WAITLIST
            updated = Enrolment.objects.filter(pk=enrolment.pk, status=Enrolment.Status.WAITLISTED).update(
                status=Enrolment.Status.CONFIRMED, source=source, confirmed_at=timezone.now()
            )
            if not updated:  # another worker promoted this student first
                release_seat(activity_id)
                continue
            promoted.append(enrolment)
    return promoted


def cancel(enrolment_id: int, student=None):
    """Cancel an enrolment and promote the next waiting student.

    Returns ``(enrolment, promoted_enrolments)``. Cancelling twice is harmless.
    Pass ``student`` to make sure a student can only cancel their own place.
    """
    with transaction.atomic():
        lookup = {'pk': enrolment_id}
        if student is not None:
            lock_student(student)
            lookup['student'] = student
        enrolment = Enrolment.objects.select_related('activity', 'student').get(**lookup)
        if enrolment.status == Enrolment.Status.CANCELLED:
            return enrolment, []
        was_confirmed = enrolment.status == Enrolment.Status.CONFIRMED
        enrolment.status = Enrolment.Status.CANCELLED
        enrolment.cancelled_at = timezone.now()
        enrolment.save(update_fields=['status', 'cancelled_at'])
        promoted = []
        if was_confirmed:
            release_seat(enrolment.activity_id)
            promoted = fill_seats(enrolment.activity_id)
    notify.promoted(promoted)
    return enrolment, promoted


def set_capacity(activity: Activity, capacity: int) -> list:
    """Change capacity, refusing to go below taken places, and promote the queue."""
    if capacity < 1:
        raise BookingError('Capacity must be at least 1.')
    with transaction.atomic():
        activity = Activity.objects.get(pk=activity.pk)
        if capacity < activity.seats_taken:
            raise BookingError(f'{activity.seats_taken} places are already taken.')
        Activity.objects.filter(pk=activity.pk).update(capacity=capacity)
        promoted = fill_seats(activity.pk)
    notify.promoted(promoted)
    return promoted


def audit_seats() -> list:
    """Find activities whose counter disagrees with their confirmed enrolments.

    The counter is maintained by atomic updates so this should always return an
    empty list; it exists as a safety net and is exercised by the test suite.
    """
    problems = []
    for activity in Activity.objects.all():
        confirmed = activity.enrolments.filter(status=Enrolment.Status.CONFIRMED).count()
        if confirmed != activity.seats_taken or confirmed > activity.capacity:
            problems.append((activity.pk, activity.name, activity.seats_taken, confirmed, activity.capacity))
    return problems
