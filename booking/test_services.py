"""Tests for the atomic room booking check, including real concurrent requests."""
from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase, TransactionTestCase

from booking.models import Booking
from booking.services import conflicting_bookings, save_if_free
from classroom.models import Block, Classroom
from CLASSROOMS.testing import run_concurrently


def make_room():
    return Classroom.objects.create(name='Room', block=Block.objects.create(name='Block'), capacity=30)


def draft(user, room, start=10, end=11, day=date(2030, 5, 6)):
    return Booking(user=user, classroom=room, date=day, start_time=time(start), end_time=time(end))


class ConflictTests(TestCase):
    def setUp(self):
        self.user = User.objects.create(username='u', is_staff=True)
        self.room = make_room()

    def test_overlap_is_detected_but_touching_is_not(self):
        save_if_free(draft(self.user, self.room, 10, 11), status='approved')
        self.assertTrue(conflicting_bookings(draft(self.user, self.room, 10, 12)).exists())
        self.assertTrue(conflicting_bookings(draft(self.user, self.room, 9, 11)).exists())
        self.assertFalse(conflicting_bookings(draft(self.user, self.room, 11, 12)).exists())
        self.assertFalse(conflicting_bookings(draft(self.user, self.room, 8, 10)).exists())

    def test_other_rooms_and_other_days_do_not_conflict(self):
        save_if_free(draft(self.user, self.room, 10, 11), status='approved')
        other_room = Classroom.objects.create(name='Other', block=self.room.block, capacity=20)
        self.assertFalse(conflicting_bookings(draft(self.user, other_room, 10, 11)).exists())
        self.assertFalse(conflicting_bookings(draft(self.user, self.room, 10, 11, date(2030, 5, 7))).exists())

    def test_save_if_free_saves_and_returns_true(self):
        booking = draft(self.user, self.room)
        self.assertTrue(save_if_free(booking, status='approved'))
        self.assertEqual(Booking.objects.get().status, 'approved')

    def test_save_if_free_refuses_a_taken_slot(self):
        save_if_free(draft(self.user, self.room), status='approved')
        self.assertFalse(save_if_free(draft(self.user, self.room, 10, 12), status='approved'))
        self.assertEqual(Booking.objects.count(), 1)

    def test_a_booking_never_conflicts_with_itself(self):
        booking = draft(self.user, self.room)
        save_if_free(booking, status='approved')
        self.assertFalse(conflicting_bookings(booking).exists())

    def test_status_is_left_alone_when_not_given(self):
        booking = draft(self.user, self.room)
        save_if_free(booking)
        self.assertEqual(Booking.objects.get().status, 'pending')


class RoomBookingConcurrencyTests(TransactionTestCase):
    def test_simultaneous_requests_cannot_double_book_a_room(self):
        room = make_room()
        users = [User.objects.create(username=f'staff{i}', is_staff=True) for i in range(12)]

        results, errors = run_concurrently(
            [lambda u=u: save_if_free(draft(u, room), status='approved') for u in users]
        )

        self.assertEqual(errors, [])
        self.assertEqual(results.count(True), 1)
        self.assertEqual(results.count(False), 11)
        self.assertEqual(Booking.objects.filter(status='approved').count(), 1)
