#!/bin/sh
set -eu

echo "Inicializando ORÇA+..."
python -m database.create_db

echo "Iniciando aplicação..."
exec gunicorn --bind 0.0.0.0:5000 --workers 2 --timeout 120 run:app
