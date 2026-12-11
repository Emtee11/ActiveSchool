#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
export DJANGO_DEBUG=True DJANGO_ALLOWED_HOSTS='*'
PORT="${1:-8123}"
PY=python3; command -v python3.12 >/dev/null && PY=python3.12
[ -d .venv ] || $PY -m venv .venv || { echo "Could not create the virtual environment"; exit 1; }
VPY=.venv/bin/python
$VPY -c "import django, rest_framework, ortools" 2>/dev/null || $VPY -m pip install --disable-pip-version-check -r requirements.txt || exit 1
first=0; [ -f db.sqlite3 ] || first=1
$VPY manage.py migrate || exit 1
[ $first = 1 ] && $VPY manage.py seed_demo
echo; echo "Open http://127.0.0.1:$PORT/  (use http, not https)"
echo "Log in as demo_admin, demo_teacher or demo_student001, password: activeschool-demo"; echo
$VPY manage.py runserver 127.0.0.1:$PORT
