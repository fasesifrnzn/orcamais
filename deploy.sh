#!/bin/sh
set -eu

# Execute na pasta que contém este arquivo e docker-compose.yml.
# Não remove volumes, não recria banco e não altera o arquivo .env.
if [ ! -f ".env" ]; then
  echo "ERRO: arquivo .env não encontrado. O deploy foi interrompido para evitar uso de configurações padrão." >&2
  exit 1
fi

echo "[DEPLOY] Validando configuração do Docker Compose..."
docker compose config --quiet

echo "[DEPLOY] Reconstruindo a imagem do ORÇA+..."
docker compose build app

echo "[DEPLOY] Recriando somente o serviço da aplicação (banco e volumes preservados)..."
docker compose up -d --no-deps --force-recreate app

echo "[DEPLOY] Acompanhando inicialização e migrações..."
docker logs --tail 100 -f orcamais-app
