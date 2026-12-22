"""Migrações que precisam ocorrer antes da factory Flask/ORM ser carregada.

A factory create_app() executa ensure_schema(), que pode consultar Faturas.
Por isso, colunas usadas pelo modelo ORM devem existir antes de importar app.
"""
import os
from sqlalchemy import create_engine, inspect, text
from dotenv import load_dotenv

load_dotenv()

def main():
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL não configurada; deploy interrompido.")
    engine = create_engine(url, pool_pre_ping=True)
    try:
        inspector = inspect(engine)
        if not inspector.has_table("faturas"):
            print("[PRÉ-MIGRAÇÃO] Tabela faturas ainda não existe; será criada pelo schema ORM.", flush=True)
            return
        cols = {c["name"] for c in inspector.get_columns("faturas")}
        if "pagamentos_automaticos" in cols:
            print("[PRÉ-MIGRAÇÃO] faturas.pagamentos_automaticos já existe.", flush=True)
            return
        with engine.begin() as conn:
            conn.execute(text(
                "ALTER TABLE faturas ADD COLUMN pagamentos_automaticos JSON NULL"
            ))
        cols_final = {c["name"] for c in inspect(engine).get_columns("faturas")}
        if "pagamentos_automaticos" not in cols_final:
            raise RuntimeError("Falha ao confirmar faturas.pagamentos_automaticos.")
        print("[PRÉ-MIGRAÇÃO] faturas.pagamentos_automaticos criada com sucesso.", flush=True)
    finally:
        engine.dispose()

if __name__ == "__main__":
    main()
