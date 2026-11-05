"""Integration tests for the JSON API: every endpoint, success and failure paths."""
from django.urls import reverse
from rest_framework.test import APITestCase

from activities.models import Activity, AllocationRun, Enrolment, Preference
from activities.services import booking

from .helpers import make_activity, make_staff, make_student


class ApiBase(APITestCase):
    def as_user(self, user):
        self.client.force_authenticate(user)
        return user

    def url(self, name, *args):
        return reverse(f'activities:{name}', args=args)


class AccessControlTests(ApiBase):
    def test_every_endpoint_rejects_anonymous_users(self):
        activity = make_activity()
        targets = [
            ('get', self.url('api-activities')),
            ('get', self.url('api-availability')),
            ('post', self.url('api-book', activity.pk)),
            ('get', self.url('api-my-enrolments')),
            ('get', self.url('api-calendar')),
            ('post', self.url('api-cancel', 1)),
            ('get', self.url('api-preferences')),
            ('get', self.url('api-recommendations')),
            ('post', self.url('api-allocate')),
            ('get', self.url('api-forecast')),
        ]
        for method, url in targets:
            response = getattr(self.client, method)(url)
            self.assertIn(response.status_code, (401, 403), url)

    def test_staff_only_endpoints_reject_students(self):
        self.as_user(make_student('pupil'))
        self.assertEqual(self.client.post(self.url('api-allocate'), {}, format='json').status_code, 403)
        self.assertEqual(self.client.get(self.url('api-forecast')).status_code, 403)


class ListingTests(ApiBase):
    def setUp(self):
        self.as_user(make_student('pupil'))
        self.monday = make_activity(name='Chess', day='Monday', capacity=3)
        self.tuesday = make_activity(name='Art', day='Tuesday', capacity=2)

    def test_list_shows_places_and_waiting_list(self):
        booking.book(make_student('a'), self.tuesday.pk)
        booking.book(make_student('b'), self.tuesday.pk)
        booking.book(make_student('c'), self.tuesday.pk)  # waits
        rows = {r['name']: r for r in self.client.get(self.url('api-activities')).json()}
        self.assertEqual(rows['Art']['free_seats'], 0)
        self.assertEqual(rows['Art']['waitlist_length'], 1)
        self.assertEqual(rows['Chess']['free_seats'], 3)
        self.assertEqual(rows['Chess']['waitlist_length'], 0)

    def test_list_can_be_filtered_by_day(self):
        names = [r['name'] for r in self.client.get(self.url('api-activities'), {'day': 'tuesday'}).json()]
        self.assertEqual(names, ['Art'])

    def test_availability_is_compact_and_only_lists_open_activities(self):
        make_activity(name='Closed', is_open=False)
        rows = self.client.get(self.url('api-availability')).json()
        self.assertEqual(len(rows), 2)
        self.assertEqual(set(rows[0]), {'id', 'capacity', 'free_seats', 'waitlist_length'})

    def test_listing_runs_one_query_however_many_activities_exist(self):
        """Regression guard against N+1 queries: places and waiting list come from one JOIN."""
        with self.assertNumQueries(1):
            self.client.get(self.url('api-activities'))
        for i in range(8):
            make_activity(name=f'Extra {i}')
        with self.assertNumQueries(1):
            self.assertEqual(len(self.client.get(self.url('api-activities')).json()), 10)


class BookingApiTests(ApiBase):
    def setUp(self):
        self.student = self.as_user(make_student('pupil'))
        self.activity = make_activity(capacity=1)

    def test_book_returns_a_confirmed_enrolment(self):
        response = self.client.post(self.url('api-book', self.activity.pk))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['status'], 'confirmed')
        self.assertEqual(response.json()['activity']['name'], 'Chess club')

    def test_booking_a_full_activity_returns_the_queue_position(self):
        booking.book(make_student('first'), self.activity.pk)
        response = self.client.post(self.url('api-book', self.activity.pk))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()['status'], 'waitlisted')
        self.assertEqual(response.json()['waitlist_position'], 1)

    def test_each_refusal_has_a_code_and_the_right_status(self):
        cases = [
            (make_activity(name='Senior', min_year=12, max_year=13), 403, 'not_eligible'),
            (make_activity(name='Shut', is_open=False), 409, 'activity_closed'),
        ]
        for activity, status, code in cases:
            response = self.client.post(self.url('api-book', activity.pk))
            self.assertEqual((response.status_code, response.json()['error']), (status, code))

    def test_duplicate_booking_is_a_conflict(self):
        self.client.post(self.url('api-book', self.activity.pk))
        response = self.client.post(self.url('api-book', self.activity.pk))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error'], 'already_enrolled')

    def test_time_clash_is_a_conflict(self):
        clash = make_activity(name='Robotics', start=(16, 0), end=(17, 0))
        self.client.post(self.url('api-book', self.activity.pk))
        response = self.client.post(self.url('api-book', clash.pk))
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['error'], 'time_clash')

    def test_unknown_activity_is_a_404(self):
        response = self.client.post(self.url('api-book', 999_999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()['error'], 'not_found')

    def test_get_is_not_allowed_on_book(self):
        self.assertEqual(self.client.get(self.url('api-book', self.activity.pk)).status_code, 405)

    def test_my_enrolments_lists_live_places_only(self):
        enrolment = booking.book(self.student, self.activity.pk)
        other = make_activity(name='Art', day='Tuesday')
        booking.cancel(booking.book(self.student, other.pk).pk)
        rows = self.client.get(self.url('api-my-enrolments')).json()
        self.assertEqual([r['id'] for r in rows], [enrolment.pk])

    def test_cancel_frees_the_place_and_reports_promotions(self):
        mine = booking.book(self.student, self.activity.pk)
        booking.book(make_student('waiter'), self.activity.pk)
        response = self.client.post(self.url('api-cancel', mine.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['status'], 'cancelled')
        self.assertEqual(response.json()['promoted_count'], 1)

    def test_cancelling_someone_elses_place_is_a_404(self):
        theirs = booking.book(make_student('other'), self.activity.pk)
        self.assertEqual(self.client.post(self.url('api-cancel', theirs.pk)).status_code, 404)
        self.assertEqual(Enrolment.objects.get(pk=theirs.pk).status, 'confirmed')


class CalendarApiTests(ApiBase):
    def setUp(self):
        self.student = self.as_user(make_student('pupil'))
        booking.book(self.student, make_activity(name='Chess', capacity=3).pk)

    def test_calendar_is_a_downloadable_ics_file(self):
        response = self.client.get(self.url('api-calendar'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/calendar'))
        self.assertIn('attachment', response['Content-Disposition'])
        self.assertIn('SUMMARY:Chess', response.content.decode())

    def test_waiting_list_places_are_not_in_the_calendar(self):
        full = make_activity(name='Full', capacity=1, day='Tuesday')
        booking.book(make_student('holder'), full.pk)
        booking.book(self.student, full.pk)  # waits
        self.assertNotIn('SUMMARY:Full', self.client.get(self.url('api-calendar')).content.decode())

    def test_weeks_parameter_is_validated_and_clamped(self):
        self.assertEqual(self.client.get(self.url('api-calendar'), {'weeks': 'abc'}).status_code, 400)
        self.assertIn('COUNT=52', self.client.get(self.url('api-calendar'), {'weeks': 999}).content.decode())
        self.assertIn('COUNT=1;', self.client.get(self.url('api-calendar'), {'weeks': 0}).content.decode())


class PreferenceApiTests(ApiBase):
    def setUp(self):
        self.student = self.as_user(make_student('pupil'))
        self.a, self.b, self.c = (make_activity(name=n, day=d) for n, d in
                                  (('A', 'Monday'), ('B', 'Tuesday'), ('C', 'Wednesday')))

    def put(self, ids):
        return self.client.put(self.url('api-preferences'), {'activity_ids': ids}, format='json')

    def test_ranking_is_saved_in_order(self):
        response = self.put([self.c.pk, self.a.pk])
        self.assertEqual(response.status_code, 200)
        self.assertEqual([(w['rank'], w['name']) for w in response.json()], [(1, 'C'), (2, 'A')])

    def test_a_new_ranking_replaces_the_old_one(self):
        self.put([self.a.pk, self.b.pk])
        self.put([self.c.pk])
        self.assertEqual(list(Preference.objects.filter(student=self.student).values_list('activity__name', flat=True)),
                         ['C'])

    def test_get_returns_the_current_ranking(self):
        self.put([self.b.pk])
        self.assertEqual(self.client.get(self.url('api-preferences')).json()[0]['name'], 'B')

    def test_invalid_rankings_are_rejected_and_change_nothing(self):
        self.put([self.a.pk])
        closed = make_activity(name='Closed', is_open=False)
        bad = [
            [self.a.pk, self.a.pk],                                   # repeated
            [self.a.pk, self.b.pk, self.c.pk] + [make_activity(name=f'x{i}').pk for i in range(3)],  # too many
            [999_999],                                                # unknown
            [closed.pk],                                              # closed
            'not a list',
            ['1', '2'],                                               # wrong type
        ]
        for payload in bad:
            self.assertEqual(self.put(payload).status_code, 400, payload)
        self.assertEqual(Preference.objects.filter(student=self.student).count(), 1)

    def test_an_empty_list_clears_the_ranking(self):
        self.put([self.a.pk])
        self.assertEqual(self.put([]).json(), [])


class RecommendationApiTests(ApiBase):
    def test_returns_suggestions_with_reasons(self):
        chess = make_activity(name='Chess', capacity=9)
        go = make_activity(name='Go', day='Tuesday', capacity=9)
        me, friend = make_student('me'), make_student('friend')
        booking.book(me, chess.pk)
        booking.book(friend, chess.pk)
        booking.book(friend, go.pk)
        self.as_user(me)
        [item] = self.client.get(self.url('api-recommendations')).json()
        self.assertEqual(item['activity']['name'], 'Go')
        self.assertEqual(item['because'], ['Chess'])

    def test_k_is_validated(self):
        self.as_user(make_student('me'))
        self.assertEqual(self.client.get(self.url('api-recommendations'), {'k': 'x'}).status_code, 400)


class StaffApiTests(ApiBase):
    def setUp(self):
        self.as_user(make_staff())
        self.art = make_activity(name='Art', capacity=2)
        self.alice = make_student('alice')
        Preference.objects.create(student=self.alice, activity=self.art, rank=1)

    def allocate(self, **payload):
        return self.client.post(self.url('api-allocate'), payload, format='json')

    def test_allocation_defaults_to_a_preview(self):
        response = self.allocate()
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()['applied'])
        self.assertEqual(Enrolment.objects.count(), 0)
        self.assertEqual(response.json()['stats']['students_assigned'], 1)

    def test_apply_true_creates_the_places(self):
        response = self.allocate(apply=True)
        self.assertTrue(response.json()['applied'])
        self.assertEqual(Enrolment.objects.filter(student=self.alice, status='confirmed').count(), 1)

    def test_a_form_posted_false_string_is_not_treated_as_true(self):
        for value in ('false', 'False', '0', ''):
            response = self.client.post(self.url('api-allocate'), {'apply': value}, format='multipart')
            self.assertFalse(response.json()['applied'], value)
        self.assertEqual(Enrolment.objects.count(), 0)

    def test_a_form_posted_true_string_is_applied(self):
        response = self.client.post(self.url('api-allocate'), {'apply': 'true'}, format='multipart')
        self.assertTrue(response.json()['applied'])

    def test_invalid_parameters_are_rejected(self):
        self.assertEqual(self.allocate(method='magic').json()['error'], 'invalid_method')
        for bad in (0, 6, 'x', None):
            self.assertEqual(self.allocate(max_activities=bad).json()['error'], 'invalid_max_activities', bad)

    def test_fcfs_method_is_available(self):
        self.assertEqual(self.allocate(method='fcfs').json()['stats']['solver_status'], 'FCFS')
        self.assertEqual(AllocationRun.objects.get().method, 'fcfs')

    def test_forecast_lists_every_open_activity(self):
        make_activity(name='Closed', is_open=False)
        rows = self.client.get(self.url('api-forecast')).json()
        self.assertEqual([r['activity'] for r in rows], ['Art'])
        self.assertTrue(rows[0]['low_confidence'])  # no history yet
        self.assertEqual(Activity.objects.count(), 2)

    def test_forecast_weeks_are_validated(self):
        self.assertEqual(self.client.get(self.url('api-forecast'), {'weeks': 'x'}).status_code, 400)
