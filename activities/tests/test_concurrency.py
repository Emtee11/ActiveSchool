"""Concurrency tests: the behaviour the upstream check-then-write logic cannot give."""
from django.test import TransactionTestCase

from activities.models import Activity, Enrolment
from activities.services import booking

from .helpers import confirmed, make_activity, make_student, run_concurrently, waitlisted


class BookingConcurrencyTests(TransactionTestCase):
    def test_last_place_is_never_double_booked(self):
        activity = make_activity(capacity=1)
        students = [make_student(f'racer{i}') for i in range(12)]

        results, errors = run_concurrently([lambda s=s: booking.book(s, activity.pk) for s in students])

        self.assertEqual(errors, [])
        self.assertEqual(len(results), 12)
        self.assertEqual(confirmed(activity).count(), 1)
        self.assertEqual(waitlisted(activity).count(), 11)
        self.assertEqual(Activity.objects.get(pk=activity.pk).seats_taken, 1)

    def test_many_students_fill_exactly_the_capacity(self):
        activity = make_activity(capacity=5)
        students = [make_student(f'crowd{i}') for i in range(25)]

        _, errors = run_concurrently([lambda s=s: booking.book(s, activity.pk) for s in students])

        self.assertEqual(errors, [])
        self.assertEqual(confirmed(activity).count(), 5)
        self.assertEqual(waitlisted(activity).count(), 20)
        self.assertEqual(booking.audit_seats(), [])

    def test_same_student_double_click_creates_one_enrolment(self):
        activity = make_activity(capacity=3)
        student = make_student('impatient')

        results, errors = run_concurrently([lambda: booking.book(student, activity.pk) for _ in range(6)])

        self.assertEqual(len(results), 1)
        self.assertTrue(all(isinstance(e, booking.AlreadyEnrolled) for e in errors))
        self.assertEqual(Enrolment.objects.filter(student=student).count(), 1)

    def test_concurrent_cancellations_promote_each_waiting_student_once(self):
        activity = make_activity(capacity=3)
        holders = [make_student(f'holder{i}') for i in range(3)]
        waiting = [make_student(f'waiting{i}') for i in range(3)]
        for student in holders + waiting:
            booking.book(student, activity.pk)
        self.assertEqual(waitlisted(activity).count(), 3)

        enrolments = list(confirmed(activity))
        _, errors = run_concurrently([lambda e=e: booking.cancel(e.pk) for e in enrolments])

        self.assertEqual(errors, [])
        self.assertEqual(confirmed(activity).count(), 3)
        self.assertEqual(waitlisted(activity).count(), 0)
        self.assertEqual(Activity.objects.get(pk=activity.pk).seats_taken, 3)
        self.assertEqual(booking.audit_seats(), [])

    def test_one_student_cannot_be_confirmed_on_two_overlapping_activities(self):
        first = make_activity(name='Chess', capacity=5, start=(15, 0), end=(16, 0))
        second = make_activity(name='Robotics', capacity=5, start=(15, 30), end=(16, 30))
        student = make_student('overbooked')

        results, errors = run_concurrently(
            [lambda: booking.book(student, first.pk), lambda: booking.book(student, second.pk)]
        )

        self.assertEqual(len(results) + len(errors), 2)
        self.assertEqual(Enrolment.objects.filter(student=student, status=Enrolment.Status.CONFIRMED).count(), 1)
