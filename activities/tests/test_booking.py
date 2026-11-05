"""Integration tests for booking, the waiting list and notifications."""
from unittest import mock

from django.core import mail
from django.test import TestCase

from activities.models import Activity, Enrolment
from activities.services import booking

from .helpers import confirmed, make_activity, make_staff, make_student, waitlisted


class BookingRulesTests(TestCase):
    def test_booking_a_free_activity_is_confirmed(self):
        activity = make_activity(capacity=2)
        student = make_student('ann')

        enrolment = booking.book(student, activity.pk)

        self.assertEqual(enrolment.status, Enrolment.Status.CONFIRMED)
        self.assertEqual(enrolment.source, Enrolment.Source.SELF)
        self.assertIsNotNone(enrolment.confirmed_at)
        self.assertEqual(Activity.objects.get(pk=activity.pk).seats_taken, 1)

    def test_full_activity_puts_student_on_the_waiting_list(self):
        activity = make_activity(capacity=1)
        booking.book(make_student('first'), activity.pk)

        late = booking.book(make_student('late'), activity.pk)

        self.assertEqual(late.status, Enrolment.Status.WAITLISTED)
        self.assertEqual(late.waitlist_position, 1)
        self.assertEqual(Activity.objects.get(pk=activity.pk).seats_taken, 1)

    def test_waiting_list_is_first_come_first_served(self):
        activity = make_activity(capacity=1)
        holder = booking.book(make_student('holder'), activity.pk)
        second = booking.book(make_student('second'), activity.pk)
        third = booking.book(make_student('third'), activity.pk)
        self.assertEqual((second.waitlist_position, third.waitlist_position), (1, 2))

        booking.cancel(holder.pk)

        self.assertEqual(Enrolment.objects.get(pk=second.pk).status, Enrolment.Status.CONFIRMED)
        self.assertEqual(Enrolment.objects.get(pk=third.pk).status, Enrolment.Status.WAITLISTED)

    def test_unknown_activity_raises_does_not_exist(self):
        with self.assertRaises(Activity.DoesNotExist):
            booking.book(make_student('lost'), 999_999)

    def test_closed_activity_is_refused(self):
        activity = make_activity(is_open=False)
        with self.assertRaises(booking.ActivityClosed):
            booking.book(make_student('keen'), activity.pk)

    def test_year_group_outside_the_range_is_refused(self):
        activity = make_activity(min_year=10, max_year=12)
        with self.assertRaisesMessage(booking.NotEligible, 'years 10 to 12'):
            booking.book(make_student('young', year_group=8), activity.pk)

    def test_year_group_on_the_boundary_is_accepted(self):
        activity = make_activity(min_year=10, max_year=12)
        self.assertEqual(booking.book(make_student('edge', year_group=10), activity.pk).status, 'confirmed')
        self.assertEqual(booking.book(make_student('edge2', year_group=12), activity.pk).status, 'confirmed')

    def test_student_without_a_year_group_is_asked_to_set_one(self):
        activity = make_activity()
        student = make_student('blank')
        student.studentprofile.year_group = None
        student.studentprofile.save()
        with self.assertRaisesMessage(booking.NotEligible, 'year group'):
            booking.book(student, activity.pk)

    def test_staff_cannot_book_as_students(self):
        with self.assertRaisesMessage(booking.NotEligible, 'Only students'):
            booking.book(make_staff(), make_activity().pk)

    def test_cannot_join_the_same_activity_twice(self):
        activity = make_activity(capacity=3)
        student = make_student('twice')
        booking.book(student, activity.pk)
        with self.assertRaises(booking.AlreadyEnrolled):
            booking.book(student, activity.pk)

    def test_overlapping_confirmed_activity_is_refused(self):
        first = make_activity(name='Chess', start=(15, 0), end=(16, 0))
        clash = make_activity(name='Robotics', start=(15, 30), end=(16, 30))
        student = make_student('busy')
        booking.book(student, first.pk)
        with self.assertRaises(booking.TimeClash):
            booking.book(student, clash.pk)

    def test_back_to_back_activities_do_not_clash(self):
        first = make_activity(name='Chess', start=(15, 0), end=(16, 0))
        next_one = make_activity(name='Robotics', start=(16, 0), end=(17, 0))
        student = make_student('organised')
        booking.book(student, first.pk)
        self.assertEqual(booking.book(student, next_one.pk).status, 'confirmed')

    def test_can_rejoin_after_cancelling(self):
        activity = make_activity(capacity=1)
        student = make_student('flip')
        first = booking.book(student, activity.pk)
        booking.cancel(first.pk, student=student)
        again = booking.book(student, activity.pk)
        self.assertEqual(again.status, 'confirmed')
        self.assertEqual(booking.audit_seats(), [])


class CancellationTests(TestCase):
    def test_cancelling_a_confirmed_place_frees_it(self):
        activity = make_activity(capacity=2)
        student = make_student('leaver')
        enrolment = booking.book(student, activity.pk)

        cancelled, promoted = booking.cancel(enrolment.pk, student=student)

        self.assertEqual(cancelled.status, Enrolment.Status.CANCELLED)
        self.assertIsNotNone(cancelled.cancelled_at)
        self.assertEqual(promoted, [])
        self.assertEqual(Activity.objects.get(pk=activity.pk).seats_taken, 0)

    def test_cancelling_a_waiting_place_does_not_touch_the_counter(self):
        activity = make_activity(capacity=1)
        booking.book(make_student('holder'), activity.pk)
        waiting = booking.book(make_student('waiter'), activity.pk)

        booking.cancel(waiting.pk)

        self.assertEqual(Activity.objects.get(pk=activity.pk).seats_taken, 1)
        self.assertEqual(booking.audit_seats(), [])

    def test_cancelling_twice_is_harmless(self):
        activity = make_activity(capacity=1)
        student = make_student('careful')
        enrolment = booking.book(student, activity.pk)
        booking.cancel(enrolment.pk, student=student)
        booking.cancel(enrolment.pk, student=student)
        self.assertEqual(Activity.objects.get(pk=activity.pk).seats_taken, 0)

    def test_student_cannot_cancel_someone_elses_place(self):
        activity = make_activity()
        owner = make_student('owner')
        enrolment = booking.book(owner, activity.pk)
        with self.assertRaises(Enrolment.DoesNotExist):
            booking.cancel(enrolment.pk, student=make_student('intruder'))
        self.assertEqual(Enrolment.objects.get(pk=enrolment.pk).status, 'confirmed')

    def test_promotion_skips_a_student_who_now_clashes(self):
        chess = make_activity(name='Chess', capacity=1, start=(15, 0), end=(16, 0))
        robotics = make_activity(name='Robotics', capacity=5, start=(15, 30), end=(16, 30))
        holder, clasher, patient = make_student('holder'), make_student('clasher'), make_student('patient')
        held = booking.book(holder, chess.pk)
        waiting_clasher = booking.book(clasher, chess.pk)   # waits: Chess is full
        booking.book(patient, chess.pk)                      # waits behind the clasher
        booking.book(clasher, robotics.pk)                   # now confirmed on an overlapping activity

        booking.cancel(held.pk)

        self.assertEqual(Enrolment.objects.get(pk=waiting_clasher.pk).status, 'waitlisted')
        self.assertTrue(confirmed(chess).filter(student=patient).exists())

    def test_promoted_student_is_marked_as_promoted_from_the_waiting_list(self):
        activity = make_activity(capacity=1)
        holder = booking.book(make_student('holder'), activity.pk)
        waiter = booking.book(make_student('waiter'), activity.pk)

        _, promoted = booking.cancel(holder.pk)

        self.assertEqual([e.pk for e in promoted], [waiter.pk])
        self.assertEqual(Enrolment.objects.get(pk=waiter.pk).source, Enrolment.Source.WAITLIST)


class CapacityTests(TestCase):
    def test_raising_capacity_promotes_the_waiting_list(self):
        activity = make_activity(capacity=1)
        booking.book(make_student('one'), activity.pk)
        booking.book(make_student('two'), activity.pk)
        booking.book(make_student('three'), activity.pk)

        promoted = booking.set_capacity(activity, 3)

        self.assertEqual(len(promoted), 2)
        self.assertEqual(confirmed(activity).count(), 3)
        self.assertEqual(waitlisted(activity).count(), 0)
        self.assertEqual(booking.audit_seats(), [])

    def test_capacity_cannot_drop_below_places_taken(self):
        activity = make_activity(capacity=3)
        for name in ('a', 'b', 'c'):
            booking.book(make_student(name), activity.pk)
        with self.assertRaisesMessage(booking.BookingError, '3 places are already taken'):
            booking.set_capacity(activity, 2)
        self.assertEqual(Activity.objects.get(pk=activity.pk).capacity, 3)

    def test_capacity_must_be_positive(self):
        with self.assertRaises(booking.BookingError):
            booking.set_capacity(make_activity(), 0)


class AuditTests(TestCase):
    def test_audit_is_clean_after_normal_use(self):
        activity = make_activity(capacity=2)
        for name in ('a', 'b', 'c'):
            booking.book(make_student(name), activity.pk)
        self.assertEqual(booking.audit_seats(), [])

    def test_audit_detects_a_drifted_counter(self):
        activity = make_activity(capacity=3)
        booking.book(make_student('a'), activity.pk)
        Activity.objects.filter(pk=activity.pk).update(seats_taken=3)
        problems = booking.audit_seats()
        self.assertEqual(len(problems), 1)
        self.assertEqual(problems[0][:4], (activity.pk, activity.name, 3, 1))


class NotificationTests(TestCase):
    def test_confirmation_email_is_sent(self):
        activity = make_activity(name='Chess club')
        booking.book(make_student('mailed', email='mailed@example.com'), activity.pk)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('confirmed', mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].to, ['mailed@example.com'])

    def test_waiting_list_email_says_which_place_in_the_queue(self):
        activity = make_activity(capacity=1)
        booking.book(make_student('holder', email='h@example.com'), activity.pk)
        mail.outbox.clear()
        booking.book(make_student('waiter', email='w@example.com'), activity.pk)
        self.assertIn('waiting list', mail.outbox[0].subject)
        self.assertIn('number 1', mail.outbox[0].body)

    def test_promotion_email_is_sent_when_a_place_opens(self):
        activity = make_activity(capacity=1)
        holder = booking.book(make_student('holder', email='h@example.com'), activity.pk)
        booking.book(make_student('waiter', email='w@example.com'), activity.pk)
        mail.outbox.clear()
        booking.cancel(holder.pk)
        self.assertEqual([m.to for m in mail.outbox], [['w@example.com']])
        self.assertIn('A place opened', mail.outbox[0].subject)

    def test_students_without_an_email_address_are_skipped_quietly(self):
        booking.book(make_student('noemail'), make_activity().pk)
        self.assertEqual(mail.outbox, [])

    def test_a_broken_mail_server_never_breaks_a_booking(self):
        activity = make_activity()
        with mock.patch('activities.services.notify.send_mail', side_effect=OSError('smtp down')):
            with self.assertLogs('activities.services.notify', level='ERROR'):
                enrolment = booking.book(make_student('unlucky', email='u@example.com'), activity.pk)
        self.assertEqual(enrolment.status, 'confirmed')
