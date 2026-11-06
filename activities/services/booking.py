from django.contrib.auth.models import User
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from ..models import Activity, Enrolment
from . import notify


class BookingError(Exception):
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
    # row lock on PostgreSQL; SQLite relies on BEGIN IMMEDIATE
    User.objects.select_for_update().filter(pk=student.pk).first()


def claim_seat(activity_id: int) -> bool:
    # a single atomic UPDATE, so only one caller can take the last place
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
    return Enrolment.objects.filter(
        student=student,
        status=Enrolment.Status.CONFIRMED,
        activity__day=activity.day,
        activity__start_time__lt=activity.end_time,
        activity__end_time__gt=activity.start_time,
    ).exclude(activity=activity)


def book(student, activity_id: int) -> Enrolment:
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
            # join the queue, then hand out seats in queue order
            fill_seats(activity.pk, fresh_enrolment_id=enrolment.pk)
    except IntegrityError as exc:
        # lost a race for the unique index
        raise AlreadyEnrolled() from exc
    enrolment = Enrolment.objects.select_related('activity', 'student').get(pk=enrolment.pk)
    notify.booking_result(enrolment)
    return enrolment


def fill_seats(activity_id: int, fresh_enrolment_id=None) -> list:
    promoted = []
    with transaction.atomic():
        activity = Activity.objects.get(pk=activity_id)
        if activity.free_seats == 0:
            return promoted
        # oldest waiting student first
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
            if not updated:
                release_seat(activity_id)
                continue
            promoted.append(enrolment)
    return promoted


def cancel(enrolment_id: int, student=None):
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
    problems = []
    for activity in Activity.objects.all():
        confirmed = activity.enrolments.filter(status=Enrolment.Status.CONFIRMED).count()
        if confirmed != activity.seats_taken or confirmed > activity.capacity:
            problems.append((activity.pk, activity.name, activity.seats_taken, confirmed, activity.capacity))
    return problems
