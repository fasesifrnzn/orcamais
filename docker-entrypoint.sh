#!/bin/sh
set -eu

echo "Inicializando schema do ORÇA+..."
python -m database.create_db

echo "Iniciando aplicação..."
exec gunicorn --bind 0.0.0.0:5001 --workers 2 --timeout 120 run:app
