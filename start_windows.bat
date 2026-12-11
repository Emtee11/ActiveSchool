@echo off
setlocal
cd /d "%~dp0"
set DJANGO_DEBUG=True
set DJANGO_ALLOWED_HOSTS=*
set PORT=8123
if not "%~1"=="" set PORT=%~1

set PYCMD=
py -3.12 --version >nul 2>nul && set PYCMD=py -3.12
if not defined PYCMD ( py -3 --version >nul 2>nul && set PYCMD=py -3 )
if not defined PYCMD ( python --version >nul 2>nul && set PYCMD=python )
if not defined PYCMD (
  echo Python was not found. Install Python 3.12 from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause & exit /b 1
)

if not exist .venv\Scripts\python.exe (
  echo Creating virtual environment...
  %PYCMD% -m venv .venv || ( echo Could not create the virtual environment. & pause & exit /b 1 )
)
set VPY=.venv\Scripts\python.exe

%VPY% -c "import django, rest_framework, ortools" >nul 2>nul || (
  echo Installing packages, this needs internet the first time...
  %VPY% -m pip install --disable-pip-version-check -r requirements.txt || ( echo Package install failed. & pause & exit /b 1 )
)

set FIRSTRUN=0
if not exist db.sqlite3 set FIRSTRUN=1
%VPY% manage.py migrate || ( echo Migration failed. & pause & exit /b 1 )
if "%FIRSTRUN%"=="1" %VPY% manage.py seed_demo

echo.
echo Open  http://127.0.0.1:%PORT%/   (use http, not https)
echo Log in as demo_admin, demo_teacher or demo_student001, password: activeschool-demo
echo Press Ctrl+C to stop.
echo.
start "" http://127.0.0.1:%PORT%/
%VPY% manage.py runserver 127.0.0.1:%PORT%
pause
