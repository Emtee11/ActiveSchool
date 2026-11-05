"""Small builders shared by the activities tests (no external factory library)."""
from datetime import time

from django.contrib.auth.models import User

from activities.models import Activity, Enrolment
from CLASSROOMS.testing import run_concurrently  # noqa: F401  (re-exported for the tests)


def make_student(username, year_group=9, email=''):
    # No password: hashing is deliberately slow and these tests use force_login.
    user = User.objects.create(username=username, email=email)
    profile = user.studentprofile  # created by the accounts signal
    profile.year_group = year_group
    profile.save()
    return user


def make_staff(username='teacher'):
    return User.objects.create(username=username, is_staff=True)


def make_activity(name='Chess club', day='Monday', start=(15, 30), end=(16, 30), capacity=2, **extra):
    return Activity.objects.create(
        name=name,
        day=day,
        start_time=time(*start),
        end_time=time(*end),
        capacity=capacity,
        **extra,
    )


def confirmed(activity):
    return Enrolment.objects.filter(activity=activity, status=Enrolment.Status.CONFIRMED)


def waitlisted(activity):
    return Enrolment.objects.filter(activity=activity, status=Enrolment.Status.WAITLISTED)
