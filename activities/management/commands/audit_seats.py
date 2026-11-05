"""Check that every activity's seat counter matches its confirmed enrolments.

    python manage.py audit_seats

Exits with an error if any activity is out of step, so it can run in a scheduled
job or CI step. The counter is maintained by atomic updates and should never drift.
"""
from django.core.management.base import BaseCommand, CommandError

from activities.services import booking


class Command(BaseCommand):
    help = 'Verify seat counters against confirmed enrolments.'

    def handle(self, *args, **options):
        problems = booking.audit_seats()
        if not problems:
            self.stdout.write(self.style.SUCCESS('All seat counters match their confirmed enrolments.'))
            return
        for pk, name, counter, confirmed, capacity in problems:
            self.stderr.write(f'#{pk} {name}: counter {counter}, confirmed {confirmed}, capacity {capacity}')
        raise CommandError(f'{len(problems)} activity counter(s) are out of step.')
