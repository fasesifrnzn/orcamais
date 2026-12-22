-- ORÇA+ 0.5.196 — índices para otimização da tela de faturas (MySQL/MariaDB)
-- A migração migrate_startup.py cria estes índices automaticamente e de forma idempotente.
-- Este arquivo é uma alternativa manual: execute apenas os CREATE INDEX que ainda não existirem.
-- Confira antes com SHOW INDEX FROM <tabela>.

CREATE INDEX ix_documentos_ug_gestao_fase_data
    ON documentos (ug, gestao, fase, data_emissao);

CREATE INDEX ix_empenhos_impactados_documento_fase
    ON empenhos_impactados (codigo_documento, fase);

CREATE INDEX ix_faturas_ug_gestao_ano
    ON faturas (ug, gestao, ano);
