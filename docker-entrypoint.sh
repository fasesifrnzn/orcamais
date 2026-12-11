#!/bin/sh
set -eu

echo "Inicializando schema do ORÇA+..."
python -m database.create_db

echo "Verificando migrações críticas do banco..."
python -m database.migrate_startup

echo "Iniciando aplicação..."
exec gunicorn --bind 0.0.0.0:5000 --workers 1 --timeout 120 run:app
