"""System tests: the whole stack through the website, as a student and as staff."""
from django.contrib.messages import get_messages
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from activities.models import Activity, AllocationRun, Enrolment, Preference
from activities.services import booking

from .helpers import make_activity, make_staff, make_student


def texts(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


class PageAccessTests(TestCase):
    def test_pages_redirect_anonymous_visitors_to_login(self):
        for name in ('list', 'mine', 'manage'):
            response = self.client.get(reverse(f'activities:{name}'))
            self.assertEqual(response.status_code, 302, name)
            self.assertTrue(response['Location'].startswith('/login/'), name)

    def test_action_pages_only_accept_post(self):
        self.client.force_login(make_student('pupil'))
        activity = make_activity()
        for url in (reverse('activities:book', args=[activity.pk]),
                    reverse('activities:cancel', args=[1]),
                    reverse('activities:save-preferences')):
            self.assertEqual(self.client.get(url).status_code, 405, url)
        # A student is turned away from the staff-only action before the method matters.
        self.assertEqual(self.client.get(reverse('activities:allocate')).status_code, 302)
        self.client.force_login(make_staff())
        self.assertEqual(self.client.get(reverse('activities:allocate')).status_code, 405)


class StudentPageTests(TestCase):
    def setUp(self):
        self.student = make_student('pupil', year_group=9)
        self.client.force_login(self.student)
        self.chess = make_activity(name='Chess', capacity=1)
        self.art = make_activity(name='Art', day='Tuesday', capacity=5, min_year=10, max_year=13)

    def test_list_shows_activities_with_places_and_a_book_button(self):
        response = self.client.get(reverse('activities:list'))
        self.assertContains(response, 'Chess')
        self.assertContains(response, '1 of 1')
        self.assertContains(response, 'Book')
        self.assertContains(response, 'data-availability-url')  # live polling hook

    def test_a_full_activity_offers_the_waiting_list(self):
        booking.book(make_student('first'), self.chess.pk)
        self.assertContains(self.client.get(reverse('activities:list')), 'Join waiting list')

    def test_booking_through_the_page_confirms_the_place(self):
        response = self.client.post(reverse('activities:book', args=[self.chess.pk]), follow=True)
        self.assertRedirects(response, reverse('activities:list'))
        self.assertIn('You have a place on Chess.', texts(response))
        self.assertContains(response, 'Confirmed')

    def test_booking_a_full_activity_explains_the_queue(self):
        booking.book(make_student('first'), self.chess.pk)
        response = self.client.post(reverse('activities:book', args=[self.chess.pk]), follow=True)
        self.assertIn('Chess is full. You are number 1 on the waiting list.', texts(response))
        self.assertContains(response, 'Waiting list, number 1')

    def test_a_refusal_is_explained_to_the_student(self):
        response = self.client.post(reverse('activities:book', args=[self.art.pk]), follow=True)
        self.assertTrue(any('years 10 to 13' in m for m in texts(response)))
        self.assertFalse(Enrolment.objects.exists())

    def test_unknown_activity_gives_a_friendly_message(self):
        response = self.client.post(reverse('activities:book', args=[999_999]), follow=True)
        self.assertIn('That activity does not exist.', texts(response))

    def test_leaving_an_activity_frees_the_place_for_the_next_student(self):
        mine = booking.book(self.student, self.chess.pk)
        waiter = booking.book(make_student('waiter'), self.chess.pk)
        response = self.client.post(reverse('activities:cancel', args=[mine.pk]), follow=True)
        self.assertRedirects(response, reverse('activities:mine'))
        self.assertIn('You have left Chess.', texts(response))
        self.assertIn('1 waiting student(s) were given the freed place.', texts(response))
        self.assertEqual(Enrolment.objects.get(pk=waiter.pk).status, 'confirmed')

    def test_cannot_leave_someone_elses_place(self):
        theirs = booking.book(make_student('other'), self.chess.pk)
        response = self.client.post(reverse('activities:cancel', args=[theirs.pk]), follow=True)
        self.assertIn('That enrolment does not exist.', texts(response))
        self.assertEqual(Enrolment.objects.get(pk=theirs.pk).status, 'confirmed')

    def test_my_activities_lists_places_and_the_choice_form(self):
        booking.book(self.student, self.chess.pk)
        response = self.client.get(reverse('activities:mine'))
        self.assertContains(response, 'Chess')
        self.assertContains(response, 'rank_5')  # five ranked choices
        self.assertContains(response, 'calendar.ics')  # the "add to my calendar" link

    def test_choices_are_saved_in_rank_order(self):
        response = self.client.post(reverse('activities:save-preferences'),
                                    {'rank_1': self.art.pk, 'rank_2': self.chess.pk}, follow=True)
        self.assertIn('Your choices have been saved.', texts(response))
        ranked = list(Preference.objects.filter(student=self.student).values_list('rank', 'activity__name'))
        self.assertEqual(ranked, [(1, 'Art'), (2, 'Chess')])
        self.assertContains(response, 'selected')

    def test_repeating_an_activity_in_the_choices_is_rejected(self):
        response = self.client.post(reverse('activities:save-preferences'),
                                    {'rank_1': self.chess.pk, 'rank_2': self.chess.pk}, follow=True)
        self.assertIn('Each activity can only appear once.', texts(response))
        self.assertFalse(Preference.objects.exists())

    def test_suggestions_appear_when_similar_students_chose_more(self):
        go = make_activity(name='Go', day='Wednesday', capacity=9)
        friend = make_student('friend')
        booking.book(self.student, self.chess.pk)
        booking.book(friend, make_activity(name='Chess2', capacity=9, day='Friday').pk)
        booking.book(friend, go.pk)
        response = self.client.get(reverse('activities:list'))
        self.assertContains(response, 'Suggested for you')

    def test_year_group_can_be_set_on_the_profile_page(self):
        response = self.client.post(reverse('accounts:profile'), {'role': 'undergrad', 'year_group': '11'})
        self.assertEqual(response.status_code, 302)
        self.student.studentprofile.refresh_from_db()
        self.assertEqual(self.student.studentprofile.year_group, 11)

    def test_year_group_outside_1_to_13_is_rejected(self):
        self.client.post(reverse('accounts:profile'), {'role': 'undergrad', 'year_group': '14'})
        self.student.studentprofile.refresh_from_db()
        self.assertEqual(self.student.studentprofile.year_group, 9)


class StaffPageTests(TestCase):
    def setUp(self):
        self.staff = make_staff()
        self.client.force_login(self.staff)
        self.art = make_activity(name='Art', capacity=3)
        self.alice = make_student('alice')
        Preference.objects.create(student=self.alice, activity=self.art, rank=1)

    def test_manage_page_shows_forecast_and_runs(self):
        response = self.client.get(reverse('activities:manage'))
        self.assertContains(response, 'Demand forecast')
        self.assertContains(response, 'Art')
        self.assertContains(response, 'Not enough history yet')
        self.assertContains(response, '1 student(s) have submitted choices')

    def test_students_cannot_open_the_manage_page(self):
        self.client.force_login(self.alice)
        self.assertEqual(self.client.get(reverse('activities:manage')).status_code, 302)

    def test_staff_do_not_see_booking_buttons(self):
        self.assertNotContains(self.client.get(reverse('activities:list')), 'Join waiting list')
        self.assertNotContains(self.client.get(reverse('activities:list')), 'Your place')

    def test_allocation_preview_changes_nothing(self):
        response = self.client.post(reverse('activities:allocate'), {'method': 'optimal', 'max_activities': '2'},
                                    follow=True)
        self.assertTrue(any('Previewed (nothing changed)' in m for m in texts(response)))
        self.assertEqual(Enrolment.objects.count(), 0)
        self.assertContains(response, 'Preview')

    def test_allocation_can_be_applied_with_the_checkbox(self):
        response = self.client.post(reverse('activities:allocate'),
                                    {'method': 'optimal', 'max_activities': '2', 'apply': 'on'}, follow=True)
        self.assertTrue(any(m.startswith('Applied') for m in texts(response)))
        self.assertEqual(Enrolment.objects.filter(student=self.alice, status='confirmed').count(), 1)
        self.assertTrue(AllocationRun.objects.get().applied)

    def test_invalid_allocation_input_is_explained(self):
        bad_method = self.client.post(reverse('activities:allocate'), {'method': 'magic'}, follow=True)
        self.assertIn('Unknown allocation method.', texts(bad_method))
        for bad in ('0', '9', 'x'):
            response = self.client.post(reverse('activities:allocate'),
                                        {'method': 'optimal', 'max_activities': bad}, follow=True)
            self.assertIn('Places per student must be from 1 to 5.', texts(response), bad)
        self.assertEqual(AllocationRun.objects.count(), 0)


class EndToEndScenarioTests(TestCase):
    """A whole term in miniature, driven only through the website."""

    def test_a_term_of_booking_waiting_and_promotion(self):
        club = make_activity(name='Robotics', capacity=2, day='Wednesday')
        names = ['ann', 'ben', 'cat']
        students = {n: make_student(n, email=f'{n}@example.com') for n in names}
        browsers = {}
        for name, user in students.items():
            browser = self.client_class()
            browser.force_login(user)
            browsers[name] = browser

        # Three students go for two places.
        for name in names:
            browsers[name].post(reverse('activities:book', args=[club.pk]))
        self.assertEqual(Enrolment.objects.get(student=students['ann']).status, 'confirmed')
        self.assertEqual(Enrolment.objects.get(student=students['ben']).status, 'confirmed')
        self.assertEqual(Enrolment.objects.get(student=students['cat']).status, 'waitlisted')
        self.assertEqual(Activity.objects.get(pk=club.pk).seats_taken, 2)

        # The live availability feed shows the activity is full with one student waiting.
        feed = browsers['cat'].get(reverse('activities:api-availability')).json()
        self.assertEqual(feed, [{'id': club.pk, 'capacity': 2, 'free_seats': 0, 'waitlist_length': 1}])

        # Ann leaves; Cat is promoted and told by email.
        mail.outbox.clear()
        ann_place = Enrolment.objects.get(student=students['ann'])
        browsers['ann'].post(reverse('activities:cancel', args=[ann_place.pk]))
        self.assertEqual(Enrolment.objects.get(student=students['cat']).status, 'confirmed')
        self.assertEqual([m.to for m in mail.outbox], [['cat@example.com']])

        # Cat can now put the activity in her calendar; Ann's place is gone from hers.
        self.assertIn('SUMMARY:Robotics', browsers['cat'].get(reverse('activities:api-calendar')).content.decode())
        self.assertNotIn('SUMMARY:Robotics', browsers['ann'].get(reverse('activities:api-calendar')).content.decode())

        # Throughout, the counter agrees with the confirmed places.
        self.assertEqual(booking.audit_seats(), [])
        self.assertEqual(Activity.objects.get(pk=club.pk).seats_taken, 2)
