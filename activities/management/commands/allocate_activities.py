"""Allocate activity places from students' ranked choices.

    python manage.py allocate_activities [--method optimal|fcfs] [--max-activities 2] [--apply]

Without --apply this is a preview and changes nothing, so the two methods can be
compared on the same data before anything is committed.
"""
from django.core.management.base import BaseCommand, CommandError

from activities.models import AllocationRun
from activities.services import allocate


class Command(BaseCommand):
    help = 'Preview or apply an allocation of places from student choices.'

    def add_arguments(self, parser):
        parser.add_argument('--method', choices=AllocationRun.Method.values, default='optimal')
        parser.add_argument('--max-activities', type=int, default=allocate.DEFAULT_MAX_ACTIVITIES)
        parser.add_argument('--apply', action='store_true', help='Create the bookings (default is a preview).')

    def handle(self, *args, **options):
        if not 1 <= options['max_activities'] <= 5:
            raise CommandError('--max-activities must be from 1 to 5.')
        record, stats = allocate.run(options['method'], options['max_activities'], apply=options['apply'])
        self.stdout.write(f'{"APPLIED" if record.applied else "PREVIEW (nothing changed)"}: '
                          f'{record.get_method_display()}')
        for key in ('students_considered', 'students_assigned', 'unassigned_students', 'coverage_percent',
                    'places_assigned', 'first_choice_rate', 'mean_rank', 'satisfaction_percent',
                    'solver_status', 'runtime_ms'):
            self.stdout.write(f'  {key:<22} {stats[key]}')
