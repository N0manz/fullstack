#!/bin/sh
set -eu

if [ "$#" -gt 0 ]; then
    exec "$@"
fi

python manage.py migrate --noinput
python manage.py seed_reference_data
python manage.py collectstatic --noinput
python manage.py check --deploy
exec gunicorn config.wsgi:application --config deploy/gunicorn.conf.py
