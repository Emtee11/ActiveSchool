#!/usr/bin/env python
"""Request every GET page of a Django project as each user role and report crashes.

    python scripts/smoke_pages.py <project_dir> [--out results.json]

A page "crashes" when it answers with a 5xx status. Redirects, 403 and 404 are
fine: they mean the page handled the request. The crawl runs against a throwaway
test database, so it is safe to point at any copy of the project. It is run on
the untouched upstream code and on the enhanced code so the defect counts are
measured the same way, and ``crawl`` is reused by the project's own test suite.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

SKIP_PREFIXES = ('admin/', 'static/', 'media/')
PARAMETER = re.compile(r'<[^>]+>')


def url_paths(patterns=None, prefix=''):
    """Yield concrete GET paths from the URLconf, filling any <parameter> with 1."""
    from django.urls import URLPattern, URLResolver, get_resolver

    for pattern in patterns if patterns is not None else get_resolver().url_patterns:
        route = str(pattern.pattern)
        if route.startswith('^') or '(?P' in route:  # regex routes (Django internals)
            continue
        path = prefix + PARAMETER.sub('1', route)
        if path.startswith(SKIP_PREFIXES):
            continue
        if isinstance(pattern, URLResolver):
            yield from url_paths(pattern.url_patterns, path)
        elif isinstance(pattern, URLPattern):
            yield '/' + path


def crawl(clients: dict) -> list:
    """``clients`` maps a role name to a logged-in test client. Returns result rows."""
    rows = []
    for path in sorted(set(url_paths())):
        for role, client in clients.items():
            response = client.get(path)
            rows.append({'role': role, 'path': path, 'status': response.status_code})
    return rows


def crashes(rows) -> list:
    return [r for r in rows if r['status'] >= 500]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('project_dir')
    parser.add_argument('--out')
    args = parser.parse_args()
    root = Path(args.project_dir).resolve()
    out = Path(args.out).resolve() if args.out else None  # before chdir, or it lands in the project
    os.chdir(root)
    sys.path.insert(0, str(root))
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'CLASSROOMS.settings')

    import django
    django.setup()
    from django.test import Client
    from django.test.runner import DiscoverRunner
    from django.test.utils import setup_test_environment

    setup_test_environment()
    runner = DiscoverRunner(verbosity=0, interactive=False)
    old = runner.setup_databases()
    try:
        from datetime import date, time

        from django.contrib.auth.models import User

        from accounts.models import Event
        from booking.models import Booking
        from classroom.models import Block, Classroom
        from timetable.models import Timetable

        student = User.objects.create_user('smoke_student', password='x')
        teacher = User.objects.create_user('smoke_teacher', password='x', is_staff=True)
        admin = User.objects.create_superuser('smoke_admin', password='x')
        block = Block.objects.create(name='Smoke block')
        room = Classroom.objects.create(name='Smoke room', block=block, capacity=30)
        Timetable.objects.create(classroom=room, teacher=teacher, day='Monday',
                                 start_time=time(9), end_time=time(10), subject_name='Smoke')
        Booking.objects.create(user=student, classroom=room, date=date.today(),
                               start_time=time(11), end_time=time(12))
        Event.objects.create(title='Smoke', start_date='2030-01-01T10:00:00Z',
                             end_date='2030-01-01T11:00:00Z', created_by=admin)
        clients = {}
        for role, user in (('student', student), ('teacher', teacher), ('admin', admin)):
            client = Client(raise_request_exception=False)
            client.force_login(user)
            clients[role] = client
        rows = crawl(clients)
    finally:
        runner.teardown_databases(old)

    broken = crashes(rows)
    print(f'{len(rows)} requests ({len({r["path"] for r in rows})} pages x {len(clients)} roles), '
          f'{len(broken)} crashed with a 5xx error')
    for row in broken:
        print(f'  CRASH {row["status"]}  {row["role"]:<8} {row["path"]}')
    if out:
        summary = {'requests': len(rows), 'pages': len({r['path'] for r in rows}),
                   'crashes': len(broken), 'crashed': broken}
        out.write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
