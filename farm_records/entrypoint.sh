#!/bin/sh
# Runs on every start. Every step is safe to repeat.
set -e
python manage.py migrate --noinput
python manage.py createcachetable
python manage.py setup_groups
python manage.py load_standards
python manage.py create_admin            # only if BOOTSTRAP_ADMIN_EMAIL is set and that account is missing
python manage.py create_owner            # only if BOOTSTRAP_OWNER_PHONE is set and no owner exists yet
exec gunicorn config.wsgi --bind 0.0.0.0:${PORT:-8000} --workers 2 --timeout 60 --access-logfile -
