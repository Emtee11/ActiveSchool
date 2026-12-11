"""WSGI entry point for the CLASSROOMS project."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'CLASSROOMS.settings')

application = get_wsgi_application()
