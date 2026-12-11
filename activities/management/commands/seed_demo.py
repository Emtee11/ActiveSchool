from datetime import datetime, time, timedelta

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test.utils import override_settings
from django.utils import timezone

from activities import synthetic
from activities.models import Activity, AllocationRun, Enrolment, Preference
from activities.services import booking
from booking.models import Booking as RoomBooking
from classroom.models import Block, Classroom
from timetable.models import Timetable

DEMO_PASSWORD = 'activeschool-demo'
HISTORY_WEEKS = 20
ACTIVITY_COUNT = 12


class Command(BaseCommand):
    help = 'Create synthetic demo students, activities, past demand and choices.'

    def add_arguments(self, parser):
        parser.add_argument('--students', type=int, default=60)
        parser.add_argument('--seed', type=int, default=1)
        parser.add_argument('--reset', action='store_true',
                            help='Delete existing activities and demo_ users first.')

    def handle(self, *args, **options):
        if options['students'] < 10:
            raise CommandError('Use at least 10 students.')
        if Activity.objects.exists() and not options['reset']:
            raise CommandError('Activities already exist. Run with --reset to replace the demo data.')
        with override_settings(EMAIL_BACKEND='django.core.mail.backends.dummy.EmailBackend'):
            with transaction.atomic():
                if options['reset']:
                    self.reset()
                summary = self.build(options['students'], options['seed'])
        for line in summary:
            self.stdout.write(line)

    def reset(self):
        Activity.objects.all().delete()
        AllocationRun.objects.all().delete()
        User.objects.filter(username__startswith='demo_').delete()

    def create_accounts(self, student_count):
        password = make_password(DEMO_PASSWORD)
        teacher = User.objects.create(username='demo_teacher', password=password, is_staff=True,
                                      email='teacher@activeschool.local')
        User.objects.create(username='demo_admin', password=password, is_staff=True, is_superuser=True,
                            email='admin@activeschool.local')
        students = []
        for number in range(1, student_count + 1):
            user = User.objects.create(username=f'demo_student{number:03d}', password=password,
                                       email=f'student{number:03d}@activeschool.local')
            user.studentprofile.year_group = 7 + (number * 7) % 5
            user.studentprofile.save()
            students.append(user)
        return teacher, students

    def create_activities(self, teacher, capacity):
        block, _ = Block.objects.get_or_create(name='Activities Wing')
        rooms = [Classroom.objects.get_or_create(name=f'Activity Room {n}', block=block,
                                                 defaults={'capacity': 30})[0] for n in (1, 2, 3)]
        activities = []
        for index, (name, category) in enumerate(synthetic.CATALOGUE[:ACTIVITY_COUNT]):
            day, start, end = synthetic.timetable_slot(index)
            restricted = name in ('Orchestra', 'Jazz band', 'Robotics')
            activities.append(Activity.objects.create(
                name=name, description=f'Weekly {category} activity (synthetic demo data).',
                organiser=teacher, classroom=rooms[index % len(rooms)], day=day,
                start_time=start, end_time=end, capacity=capacity,
                min_year=9 if restricted else 7, max_year=11,
            ))
        return activities

    def create_timetable_and_room_bookings(self, teacher, activities):
        for activity in activities:
            Timetable.objects.create(classroom=activity.classroom, teacher=teacher, day=activity.day,
                                     start_time=activity.start_time, end_time=activity.end_time,
                                     subject_name=activity.name)
        rooms = sorted({activity.classroom for activity in activities}, key=lambda room: room.name)
        today = timezone.localdate()
        for offset in range(1, 7):
            RoomBooking.objects.create(user=teacher, classroom=rooms[offset % len(rooms)],
                                       date=today + timedelta(days=offset), start_time=time(13, 0),
                                       end_time=time(14, 0), status='approved')

    def place_students(self, students, activities, seed):
        cohort, _ = synthetic.make_allocation_problem(len(students), seed=seed, n_activities=ACTIVITY_COUNT,
                                                      slots=2)
        wishes = {spec.id: spec.preferences for spec in cohort}
        already_booked = int(len(students) * 0.3)
        booked = 0
        for number, student in enumerate(students, start=1):
            if number > already_booked:
                Preference.objects.bulk_create(
                    Preference(student=student, activity=activities[a - 1], rank=rank)
                    for rank, a in enumerate(wishes[number], start=1)
                )
                continue
            for activity_index in wishes[number][:2]:
                try:
                    booking.book(student, activities[activity_index - 1].pk)
                    booked += 1
                except booking.BookingError:
                    continue
        return booked, already_booked

    def build(self, student_count, seed):
        teacher, students = self.create_accounts(student_count)
        capacity = max(6, round(student_count * 2 * 0.8 / ACTIVITY_COUNT))
        activities = self.create_activities(teacher, capacity)
        self.create_timetable_and_room_bookings(teacher, activities)
        self.create_history(activities, students, seed)
        booked, already_booked = self.place_students(students, activities, seed)
        return [
            self.style.SUCCESS('Synthetic demo data created (not real student data).'),
            f'  {student_count} students, {len(activities)} activities (capacity {capacity} each), '
            f'{HISTORY_WEEKS} weeks of past demand.',
            f'  {booked} live bookings from {already_booked} students; '
            f'{student_count - already_booked} students have submitted ranked choices.',
            f'  Log in as demo_admin, demo_teacher or demo_student001 with password "{DEMO_PASSWORD}".',
            '  Try: python manage.py allocate_activities --method optimal',
        ]

    def create_history(self, activities, students, seed):
        today = timezone.localdate()
        this_monday = today - timedelta(days=today.weekday())
        for index, activity in enumerate(activities):
            series = synthetic.make_weekly_series(HISTORY_WEEKS, seed=seed * 100 + index)
            for week, count in enumerate(series):
                monday = this_monday - timedelta(weeks=HISTORY_WEEKS - week)
                stamp = timezone.make_aware(datetime.combine(monday + timedelta(days=2), time(12, 0)))
                rows = Enrolment.objects.bulk_create(
                    Enrolment(activity=activity, student=students[(week * 7 + n) % len(students)],
                              status=Enrolment.Status.CANCELLED, cancelled_at=stamp)
                    for n in range(count)
                )
                Enrolment.objects.filter(pk__in=[r.pk for r in rows]).update(created_at=stamp)
