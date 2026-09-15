from sqlalchemy import inspect, text
from app import db

def ensure_schema():
    """Cria tabelas novas e acrescenta colunas novas sem apagar dados existentes."""
    db.create_all()
    inspector = inspect(db.engine)
    cols = {c["name"] for c in inspector.get_columns("documentos")}
    additions = {
        "tipo_despesa": "VARCHAR(120) NULL",
        "natureza_despesa": "VARCHAR(255) NULL",
        "contrato": "VARCHAR(150) NULL",
        "tipo_fornecedor": "VARCHAR(80) NULL",
        "processo": "VARCHAR(150) NULL",
        "categoria_gerencial": "VARCHAR(80) NULL",
    }
    with db.engine.begin() as conn:
        for name, definition in additions.items():
            if name not in cols:
                conn.execute(text(f"ALTER TABLE documentos ADD COLUMN {name} {definition}"))

        # Campos descritivos retornados pela API podem exceder os limites
        # antigos do schema (ex.: modalidade de aplicação 91).
        # Mantemos margem para descrições oficiais sem truncamento.
        widen = {
            "grupo_despesa": "VARCHAR(200) NULL",
            "elemento_despesa": "VARCHAR(200) NULL",
            "modalidade_aplicacao": "VARCHAR(300) NULL",
            "plano_orcamentario": "VARCHAR(400) NULL",
            "acao": "VARCHAR(400) NULL",
            "funcao": "VARCHAR(200) NULL",
            "subfuncao": "VARCHAR(200) NULL",
            "natureza_despesa": "VARCHAR(300) NULL",
            "processo": "VARCHAR(200) NULL",
        }
        for name, definition in widen.items():
            if name in cols:
                conn.execute(text(f"ALTER TABLE documentos MODIFY COLUMN {name} {definition}"))

        # Valores específicos dos empenhos impactados.
        if inspector.has_table("empenhos_impactados"):
            impacto_cols = {c["name"] for c in inspect(db.engine).get_columns("empenhos_impactados")}
            impacto_additions = {
                "valor_liquidado": "DECIMAL(18,2) NOT NULL DEFAULT 0",
                "valor_pago": "DECIMAL(18,2) NOT NULL DEFAULT 0",
                "valor_rp_pago": "DECIMAL(18,2) NOT NULL DEFAULT 0",
            }
            for name, definition in impacto_additions.items():
                if name not in impacto_cols:
                    conn.execute(text(f"ALTER TABLE empenhos_impactados ADD COLUMN {name} {definition}"))

        # Evolução do controle diário: permite distinguir um dia realmente
        # processado de um dia que foi marcado sem retornar documentos.
        if inspector.has_table("dias_importados"):
            dia_cols = {c["name"] for c in inspect(db.engine).get_columns("dias_importados")}
            dia_additions = {
                "documentos": "INT NOT NULL DEFAULT 0",
                "impactos": "INT NOT NULL DEFAULT 0",
                "verificado_em": "DATETIME NULL",
            }
            for name, definition in dia_additions.items():
                if name not in dia_cols:
                    conn.execute(text(f"ALTER TABLE dias_importados ADD COLUMN {name} {definition}"))
            conn.execute(text("UPDATE dias_importados SET verificado_em = COALESCE(verificado_em, criado_em, NOW()) WHERE verificado_em IS NULL"))
