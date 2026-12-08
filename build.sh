#!/usr/bin/env bash
# Build para Render. Se puede ejecutar localmente con: bash build.sh
set -o errexit
set -o pipefail

pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --noinput
python manage.py migrate --noinput

# Crea el superusuario desde DJANGO_SUPERUSER_* si está configurado.
# Es idempotente: si ya existe, no lo duplica ni cambia su contraseña.
python manage.py bootstrap_superuser
