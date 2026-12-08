#!/usr/bin/env bash
# Render runs this file on every deploy. It stops at the first error.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input