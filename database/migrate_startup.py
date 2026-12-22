"""Migrações críticas executadas no entrypoint antes de iniciar o Gunicorn.

Este módulo não depende da factory Flask nem de consultas ORM: conecta-se
 diretamente ao DATABASE_URL e garante que as colunas da baixa manual existam.
"""
import os
from sqlalchemy import create_engine, inspect, text


MIGRACOES = {
    "pagamento_manual": "BOOLEAN NOT NULL DEFAULT 0",
    "pagamento_manual_em": "DATETIME NULL",
    "pagamento_manual_por": "VARCHAR(200) NULL",
    "pagamentos_automaticos": "JSON NULL",
}


def main():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise RuntimeError("DATABASE_URL não configurada; migração de faturas cancelada.")

    engine = create_engine(database_url, pool_pre_ping=True)
    try:
        inspector = inspect(engine)
        if not inspector.has_table("faturas"):
            raise RuntimeError(
                "A tabela 'faturas' não existe após a criação do schema. "
                "A aplicação não será iniciada para evitar erro de estrutura."
            )

        with engine.begin() as conn:
            for nome, definicao in MIGRACOES.items():
                colunas_atuais = {
                    coluna["name"]
                    for coluna in inspect(conn).get_columns("faturas")
                }
                if nome in colunas_atuais:
                    print(f"[MIGRAÇÃO] faturas.{nome}: já existe.", flush=True)
                    continue

                conn.execute(
                    text(f"ALTER TABLE faturas ADD COLUMN {nome} {definicao}")
                )
                print(f"[MIGRAÇÃO] faturas.{nome}: criada.", flush=True)

        # 0.5.151: campos novos de contrato e fatura. As tabelas relacionais
        # são criadas por database.create_db a partir dos modelos ORM.
        with engine.begin() as conn:
            if inspect(conn).has_table("categorias"):
                cols_cat = {c["name"] for c in inspect(conn).get_columns("categorias")}
                if "mes_renovacao" not in cols_cat:
                    conn.execute(text("ALTER TABLE categorias ADD COLUMN mes_renovacao INTEGER NULL"))
                    print("[MIGRAÇÃO] categorias.mes_renovacao: criada.", flush=True)
                if "reajuste_percentual" not in cols_cat:
                    conn.execute(text("ALTER TABLE categorias ADD COLUMN reajuste_percentual DECIMAL(7,3) NOT NULL DEFAULT 5.000"))
                    print("[MIGRAÇÃO] categorias.reajuste_percentual: criada (padrão 5%).", flush=True)
            cols_fat = {c["name"] for c in inspect(conn).get_columns("faturas")}
            if "empenho_codigo" not in cols_fat:
                conn.execute(text("ALTER TABLE faturas ADD COLUMN empenho_codigo VARCHAR(150) NULL"))
                print("[MIGRAÇÃO] faturas.empenho_codigo: criada.", flush=True)

        # 0.5.159: catálogo de tipos de contrato configuráveis por campus/gestão.
        with engine.begin() as conn:
            if not inspect(conn).has_table("tipos_contrato"):
                conn.execute(text("""CREATE TABLE tipos_contrato (
                    id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                    ug VARCHAR(30) NOT NULL DEFAULT '',
                    gestao VARCHAR(30) NOT NULL DEFAULT '',
                    nome VARCHAR(80) NOT NULL,
                    criado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT uq_tipo_contrato_campus_nome UNIQUE (ug, gestao, nome)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
                print("[MIGRAÇÃO 0.5.159] tabela tipos_contrato criada.", flush=True)
            else:
                print("[MIGRAÇÃO 0.5.159] tabela tipos_contrato já existe.", flush=True)

        # 0.5.200: ordem dos tipos e disponibilidade anual dos contratos.
        with engine.begin() as conn:
            if inspect(conn).has_table("tipos_contrato"):
                cols_tipos = {c["name"] for c in inspect(conn).get_columns("tipos_contrato")}
                if "ordem" not in cols_tipos:
                    conn.execute(text("ALTER TABLE tipos_contrato ADD COLUMN ordem INT NOT NULL DEFAULT 0"))
                    print("[MIGRAÇÃO 0.5.200] tipos_contrato.ordem criada.", flush=True)
                    conn.execute(text("UPDATE tipos_contrato t SET ordem = (SELECT pos FROM (SELECT id, ROW_NUMBER() OVER (PARTITION BY ug, gestao ORDER BY nome) AS pos FROM tipos_contrato) ordenados WHERE ordenados.id=t.id)"))
            conn.execute(text("""CREATE TABLE IF NOT EXISTS contratos_exercicios (
                id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                contrato_id INT NOT NULL,
                exercicio INT NOT NULL,
                ativo BOOLEAN NOT NULL DEFAULT TRUE,
                atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                CONSTRAINT uq_contrato_exercicio UNIQUE (contrato_id, exercicio),
                CONSTRAINT fk_contratos_exercicios_categoria FOREIGN KEY (contrato_id) REFERENCES categorias(id) ON DELETE CASCADE,
                INDEX ix_contratos_exercicios_exercicio (exercicio)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
            print("[MIGRAÇÃO 0.5.200] vigência anual dos contratos verificada.", flush=True)

        # 0.5.163: armazenamento server-side do token OAuth, sempre cifrado.
        with engine.begin() as conn:
            conn.execute(text("""CREATE TABLE IF NOT EXISTS suap_tokens (
                username VARCHAR(150) NOT NULL PRIMARY KEY,
                token_cifrado TEXT NOT NULL,
                expira_em DATETIME NULL,
                atualizado_em DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4"""))
            print("[MIGRAÇÃO 0.5.163] armazenamento seguro de token SUAP verificado.", flush=True)

        # 0.5.196: índices compostos para a listagem de faturas e associação
        # de documentos/impactos. Criação idempotente: não duplica índices existentes.
        indices_otimizacao = {
            "documentos": {
                "ix_documentos_ug_gestao_fase_data": ["ug", "gestao", "fase", "data_emissao"],
            },
            "empenhos_impactados": {
                "ix_empenhos_impactados_documento_fase": ["codigo_documento", "fase"],
            },
            "faturas": {
                "ix_faturas_ug_gestao_ano": ["ug", "gestao", "ano"],
            },
        }
        with engine.begin() as conn:
            insp_indices = inspect(conn)
            for tabela, indices in indices_otimizacao.items():
                if not insp_indices.has_table(tabela):
                    print(f"[ÍNDICES 0.5.196] tabela {tabela} não encontrada; ignorada.", flush=True)
                    continue
                colunas_tabela = {c["name"] for c in insp_indices.get_columns(tabela)}
                indices_existentes = {i["name"] for i in insp_indices.get_indexes(tabela)}
                for nome, colunas in indices.items():
                    if nome in indices_existentes:
                        print(f"[ÍNDICES 0.5.196] {tabela}.{nome}: já existe.", flush=True)
                        continue
                    ausentes = set(colunas) - colunas_tabela
                    if ausentes:
                        print(f"[ÍNDICES 0.5.196] {tabela}.{nome}: colunas ausentes {sorted(ausentes)}; ignorado.", flush=True)
                        continue
                    colunas_sql = ", ".join(f"`{col}`" for col in colunas)
                    conn.execute(text(f"CREATE INDEX `{nome}` ON `{tabela}` ({colunas_sql})"))
                    print(f"[ÍNDICES 0.5.196] criado {tabela}.{nome} ({', '.join(colunas)}).", flush=True)
                    # Atualiza o inspector após cada DDL para refletir o estado real.
                    insp_indices = inspect(conn)

        # Verificação final independente do cache do inspector anterior.
        insp_final = inspect(engine)
        colunas_finais_faturas = {c["name"] for c in insp_final.get_columns("faturas")}
        obrigatorias_faturas = set(MIGRACOES) | {"empenho_codigo"}
        ausentes_faturas = obrigatorias_faturas - colunas_finais_faturas
        if ausentes_faturas:
            raise RuntimeError(
                "Migração incompleta; colunas ausentes em faturas: "
                + ", ".join(sorted(ausentes_faturas))
            )

        colunas_finais_categorias = {c["name"] for c in insp_final.get_columns("categorias")}
        obrigatorias_categorias = {"mes_renovacao", "reajuste_percentual"}
        ausentes_categorias = obrigatorias_categorias - colunas_finais_categorias
        if ausentes_categorias:
            raise RuntimeError(
                "Migração incompleta; colunas ausentes em categorias: "
                + ", ".join(sorted(ausentes_categorias))
            )
        print("[MIGRAÇÃO] Estrutura de faturas e categorias verificada com sucesso.", flush=True)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
