#!/usr/bin/env bash
# Build para Render. Se puede ejecutar localmente con: bash build.sh
set -o errexit
set -o pipefail

pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --noinput
python manage.py migrate --noinput
