from io import StringIO

from django.contrib.auth.models import User
from django.core.management import CommandError, call_command
from django.test import TestCase

from activities.models import Activity, AllocationRun, Enrolment, Preference
from activities.services import booking
from booking.models import Booking as RoomBooking
from timetable.models import Timetable

from .helpers import make_activity, make_student


def run(*args):
    out, err = StringIO(), StringIO()
    call_command(*args, stdout=out, stderr=err)
    return out.getvalue(), err.getvalue()


class SeedDemoTests(TestCase):
    def test_creates_a_consistent_synthetic_school(self):
        out, _ = run('seed_demo', '--students', '30', '--seed', '2')
        self.assertIn('Synthetic demo data created', out)
        self.assertEqual(Activity.objects.count(), 12)
        self.assertEqual(User.objects.filter(username__startswith='demo_student').count(), 30)
        self.assertTrue(User.objects.get(username='demo_teacher').is_staff)
        self.assertTrue(User.objects.get(username='demo_admin').is_superuser)
        self.assertEqual(Timetable.objects.count(), 12)
        self.assertTrue(RoomBooking.objects.filter(status='approved').exists())
        self.assertTrue(Preference.objects.exists())
        self.assertTrue(Enrolment.objects.filter(status='confirmed').exists())
        self.assertTrue(Enrolment.objects.filter(status='cancelled').exists())
        self.assertEqual(booking.audit_seats(), [])

    def test_demo_students_have_a_year_group_in_range(self):
        run('seed_demo', '--students', '20')
        years = set(User.objects.filter(username__startswith='demo_student')
                    .values_list('studentprofile__year_group', flat=True))
        self.assertTrue(years <= set(range(7, 12)))

    def test_refuses_to_overwrite_without_reset(self):
        run('seed_demo', '--students', '12')
        with self.assertRaisesMessage(CommandError, '--reset'):
            run('seed_demo', '--students', '12')

    def test_reset_replaces_the_demo_data_without_duplicates(self):
        run('seed_demo', '--students', '12')
        run('seed_demo', '--students', '12', '--reset')
        self.assertEqual(Activity.objects.count(), 12)
        self.assertEqual(User.objects.filter(username__startswith='demo_student').count(), 12)

    def test_reset_leaves_real_users_alone(self):
        real = User.objects.create(username='head_teacher')
        run('seed_demo', '--students', '12')
        run('seed_demo', '--students', '12', '--reset')
        self.assertTrue(User.objects.filter(pk=real.pk).exists())

    def test_too_few_students_is_refused(self):
        with self.assertRaises(CommandError):
            run('seed_demo', '--students', '3')

    def test_same_seed_gives_the_same_data(self):
        run('seed_demo', '--students', '20', '--seed', '7')
        first = sorted(Preference.objects.values_list('student__username', 'activity__name', 'rank'))
        run('seed_demo', '--students', '20', '--seed', '7', '--reset')
        self.assertEqual(first, sorted(Preference.objects.values_list('student__username', 'activity__name', 'rank')))


class AllocateCommandTests(TestCase):
    def setUp(self):
        run('seed_demo', '--students', '30')

    def test_default_is_a_preview(self):
        before = Enrolment.objects.count()
        out, _ = run('allocate_activities')
        self.assertIn('PREVIEW (nothing changed)', out)
        self.assertEqual(Enrolment.objects.count(), before)
        self.assertEqual(AllocationRun.objects.count(), 1)

    def test_apply_creates_places_and_keeps_the_counters_honest(self):
        before = Enrolment.objects.count()
        out, _ = run('allocate_activities', '--apply')
        self.assertIn('APPLIED', out)
        self.assertGreater(Enrolment.objects.count(), before)
        self.assertEqual(booking.audit_seats(), [])

    def test_both_methods_report_the_same_metrics(self):
        for method in ('fcfs', 'optimal'):
            out, _ = run('allocate_activities', '--method', method)
            for key in ('students_considered', 'coverage_percent', 'first_choice_rate', 'runtime_ms'):
                self.assertIn(key, out)

    def test_invalid_slot_count_is_refused(self):
        with self.assertRaises(CommandError):
            run('allocate_activities', '--max-activities', '9')


class AuditCommandTests(TestCase):
    def test_reports_success_when_counters_match(self):
        booking.book(make_student('a'), make_activity().pk)
        out, _ = run('audit_seats')
        self.assertIn('All seat counters match', out)

    def test_fails_loudly_when_a_counter_has_drifted(self):
        activity = make_activity(capacity=3)
        booking.book(make_student('a'), activity.pk)
        Activity.objects.filter(pk=activity.pk).update(seats_taken=3)
        with self.assertRaisesMessage(CommandError, 'out of step'):
            run('audit_seats')
