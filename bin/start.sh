#!/bin/sh
# Bring the database up to date, then serve. WEB_CONCURRENCY sets the number of workers.
set -e
python manage.py migrate --noinput
exec gunicorn config.wsgi --bind "0.0.0.0:${PORT:-8000}" --threads 4
