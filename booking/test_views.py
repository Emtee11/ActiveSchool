"""Regression tests for the room booking page.

Before the fix, GET and POST on /booking/create/ both returned HTTP 500 for every
user, because the view passed ``user=`` to a form that did not accept it.
"""
from datetime import date, time

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from booking.models import Booking
from classroom.models import Block, Classroom


class BookingPageTests(TestCase):
    def setUp(self):
        self.student = User.objects.create(username='pupil')
        self.teacher = User.objects.create(username='teacher', is_staff=True)
        self.room = Classroom.objects.create(name='R1', block=Block.objects.create(name='B'), capacity=30)
        self.url = reverse('booking:booking-create')

    def payload(self, start='10:00', end='11:00', day='2030-05-06'):
        return {'classroom': self.room.pk, 'date': day, 'start_time': start, 'end_time': end}

    def test_page_loads_for_a_student_and_a_teacher(self):
        for user in (self.student, self.teacher):
            self.client.force_login(user)
            self.assertEqual(self.client.get(self.url).status_code, 200, user.username)

    def test_page_requires_login(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_student_booking_is_pending(self):
        self.client.force_login(self.student)
        response = self.client.post(self.url, self.payload())
        self.assertRedirects(response, reverse('booking:booking-list'))
        self.assertEqual(Booking.objects.get().status, 'pending')

    def test_teacher_booking_is_approved_automatically(self):
        self.client.force_login(self.teacher)
        self.client.post(self.url, self.payload())
        self.assertEqual(Booking.objects.get().status, 'approved')

    def test_overlapping_approved_booking_is_refused(self):
        Booking.objects.create(user=self.teacher, classroom=self.room, date=date(2030, 5, 6),
                               start_time=time(10), end_time=time(11), status='approved')
        self.client.force_login(self.teacher)
        response = self.client.post(self.url, self.payload(start='10:30', end='11:30'), follow=True)
        self.assertContains(response, 'already booked')
        self.assertEqual(Booking.objects.count(), 1)

    def test_back_to_back_bookings_are_allowed(self):
        Booking.objects.create(user=self.teacher, classroom=self.room, date=date(2030, 5, 6),
                               start_time=time(9), end_time=time(10), status='approved')
        self.client.force_login(self.teacher)
        self.client.post(self.url, self.payload(start='10:00', end='11:00'))
        self.assertEqual(Booking.objects.count(), 2)

    def test_a_pending_booking_does_not_block_the_room(self):
        Booking.objects.create(user=self.student, classroom=self.room, date=date(2030, 5, 6),
                               start_time=time(10), end_time=time(11), status='pending')
        self.client.force_login(self.teacher)
        self.client.post(self.url, self.payload())
        self.assertEqual(Booking.objects.count(), 2)

    def test_end_time_must_be_after_start_time(self):
        self.client.force_login(self.student)
        response = self.client.post(self.url, self.payload(start='14:00', end='09:00'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Booking.objects.count(), 0)
        self.assertIn('end_time', response.context['form'].errors)

    def test_same_end_and_start_time_is_refused(self):
        self.client.force_login(self.student)
        self.client.post(self.url, self.payload(start='10:00', end='10:00'))
        self.assertEqual(Booking.objects.count(), 0)

    def test_teacher_dashboard_booking_page_still_works(self):
        TeacherUser = User.objects.create(username='t2', is_staff=True)
        self.client.force_login(TeacherUser)
        self.assertEqual(self.client.get(reverse('accounts:booking-create')).status_code, 200)
        self.client.post(reverse('accounts:booking-create'), self.payload())
        self.assertEqual(Booking.objects.count(), 1)
