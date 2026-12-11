import hashlib
import json
from datetime import datetime
from sqlalchemy import inspect, text
from app import db
from app.models import Categoria, FaturaCadastro

def ensure_schema():
    """Cria tabelas novas e acrescenta colunas novas sem apagar dados existentes."""
    db.create_all()

    # 0.5.151: metadados de renovação, reajuste, empenho da fatura e valores de referência.
    insp_150 = inspect(db.engine)
    if insp_150.has_table("categorias"):
        cols = {c["name"] for c in insp_150.get_columns("categorias")}
        # Estes campos precisam existir antes de qualquer consulta ORM a Categoria.
        # db.create_all() não altera tabelas que já existem em bancos legados.
        with db.engine.begin() as conn:
            if "mes_renovacao" not in cols:
                conn.execute(text("ALTER TABLE categorias ADD COLUMN mes_renovacao INTEGER NULL"))
                print("[MIGRAÇÃO 0.5.154] categorias.mes_renovacao: criada.", flush=True)
            else:
                print("[MIGRAÇÃO 0.5.154] categorias.mes_renovacao: já existe.", flush=True)
            if "reajuste_percentual" not in cols:
                conn.execute(text("ALTER TABLE categorias ADD COLUMN reajuste_percentual DECIMAL(7,3) NOT NULL DEFAULT 5.000"))
                print("[MIGRAÇÃO 0.5.154] categorias.reajuste_percentual: criada com padrão de 5%.", flush=True)
            else:
                print("[MIGRAÇÃO 0.5.154] categorias.reajuste_percentual: já existe.", flush=True)
        # Confere com nova inspeção para não depender de cache de metadados.
        cols_finais_categoria = {c["name"] for c in inspect(db.engine).get_columns("categorias")}
        ausentes_categoria = {"mes_renovacao", "reajuste_percentual"} - cols_finais_categoria
        if ausentes_categoria:
            raise RuntimeError(
                "Migração de categorias incompleta; colunas ausentes: "
                + ", ".join(sorted(ausentes_categoria))
            )
    if insp_150.has_table("faturas"):
        cols = {c["name"] for c in insp_150.get_columns("faturas")}
        if "empenho_codigo" not in cols:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE faturas ADD COLUMN empenho_codigo VARCHAR(150) NULL"))
                conn.execute(text("CREATE INDEX ix_faturas_empenho_codigo ON faturas (empenho_codigo)"))

    # 0.5.143: MIGRAÇÃO CRÍTICA ANTES DE QUALQUER CONSULTA ORM.
    # FaturaCadastro já declara estas colunas no model. Em tabelas existentes,
    # db.create_all() não altera a estrutura; portanto, qualquer SELECT ORM
    # anterior à migração falha com MySQL 1054 (Unknown column).
    # Este bloco precisa permanecer imediatamente após db.create_all().
    inspector_baixa = inspect(db.engine)
    if inspector_baixa.has_table("faturas"):
        cols_baixa = {c["name"] for c in inspector_baixa.get_columns("faturas")}
        additions_baixa = {
            "pagamento_manual": "BOOLEAN NOT NULL DEFAULT 0",
            "pagamento_manual_em": "DATETIME NULL",
            "pagamento_manual_por": "VARCHAR(200) NULL",
        }
        with db.engine.begin() as conn:
            for name, definition in additions_baixa.items():
                if name not in cols_baixa:
                    conn.execute(text(f"ALTER TABLE faturas ADD COLUMN {name} {definition}"))
                    print(f"[MIGRAÇÃO 0.5.143] faturas.{name}: criada antes das consultas ORM.", flush=True)
                else:
                    print(f"[MIGRAÇÃO 0.5.143] faturas.{name}: já existe.", flush=True)

        # Confirma a estrutura usando uma nova inspeção, sem depender do cache.
        colunas_finais = {c["name"] for c in inspect(db.engine).get_columns("faturas")}
        ausentes = set(additions_baixa) - colunas_finais
        if ausentes:
            raise RuntimeError(
                "Migração 0.5.143 incompleta; colunas ausentes em faturas: "
                + ", ".join(sorted(ausentes))
            )

    # 0.5.131: executar a migração antes de qualquer consulta ORM a Categoria.
    # Em bases existentes, create_all() não adiciona colunas a tabelas já criadas.
    inspector_ct_meta = inspect(db.engine)
    if inspector_ct_meta.has_table("categorias"):
        ct_meta_cols = {c["name"] for c in inspector_ct_meta.get_columns("categorias")}
        with db.engine.begin() as conn:
            if "numero_contrato" not in ct_meta_cols:
                conn.execute(text("ALTER TABLE categorias ADD COLUMN numero_contrato VARCHAR(100) NULL"))
            if "tipo_contrato" not in ct_meta_cols:
                conn.execute(text("ALTER TABLE categorias ADD COLUMN tipo_contrato VARCHAR(50) NULL"))

    # 0.5.127: normalização relacional do módulo de faturas/processos.
    # A tabela categorias passa a concentrar o código do contrato; faturas
    # armazena somente categoria_id. As tabelas antigas são mantidas como
    # legado de segurança, mas deixam de ser utilizadas pela aplicação.
    inspector_norm = inspect(db.engine)
    tabelas = set(inspector_norm.get_table_names())
    if "contratos_gerenciais" in tabelas:
        with db.engine.connect() as conn:
            legado_categorias = conn.execute(text("SELECT id, ug, gestao, codigo, descricao, cor FROM contratos_gerenciais ORDER BY id")).mappings().all()
        for old in legado_categorias:
            codigo = str(old.get("codigo") or "").strip()
            if not codigo:
                continue
            atual = Categoria.query.filter_by(ug=str(old.get("ug") or ""), gestao=str(old.get("gestao") or ""), codigo=codigo).first()
            if not atual:
                # Preserva o ID legado sempre que estiver livre, para manter
                # vínculos de fornecedores existentes durante a migração.
                conflito = Categoria.query.get(old.get("id"))
                atual = Categoria(id=old.get("id") if not conflito else None,
                    ug=str(old.get("ug") or ""), gestao=str(old.get("gestao") or ""),
                    codigo=codigo, descricao=old.get("descricao"), cor=old.get("cor"))
                db.session.add(atual)
        db.session.flush()

    if "faturas_cadastro" in tabelas:
        with db.engine.connect() as conn:
            legado_faturas = conn.execute(text("SELECT * FROM faturas_cadastro ORDER BY id")).mappings().all()
        for old in legado_faturas:
            if FaturaCadastro.query.get(old.get("id")):
                continue
            codigo = str(old.get("contrato") or "").strip()
            categoria = None
            if codigo:
                categoria = Categoria.query.filter_by(ug=str(old.get("ug") or ""), gestao=str(old.get("gestao") or ""), codigo=codigo).first()
                if not categoria:
                    categoria = Categoria(ug=str(old.get("ug") or ""), gestao=str(old.get("gestao") or ""), codigo=codigo, cor=old.get("cor_contrato"))
                    db.session.add(categoria)
                    db.session.flush()
            pagamentos = old.get("pagamentos") or []
            if isinstance(pagamentos, str):
                try:
                    pagamentos = json.loads(pagamentos)
                except Exception:
                    pagamentos = []
            db.session.add(FaturaCadastro(
                id=old.get("id"), ug=str(old.get("ug") or ""), gestao=str(old.get("gestao") or ""),
                processo=old.get("processo") or "", categoria=categoria,
                fornecedor=old.get("fornecedor") or "", descricao=old.get("descricao"),
                mes=int(old.get("mes") or 1), ano=int(old.get("ano") or 2026),
                valor=old.get("valor") or 0, pagamentos=pagamentos,
                data_pagamento_siafi=old.get("data_pagamento_siafi"),
                suap_autorizado_em=old.get("suap_autorizado_em"), suap_autorizado_por=old.get("suap_autorizado_por"),
                siafi_documento_pagamento=old.get("siafi_documento_pagamento"), siafi_pago_em=old.get("siafi_pago_em"),
                origem=old.get("origem") or "manual", chave_importacao=old.get("chave_importacao"),
                criado_em=old.get("criado_em") or datetime.utcnow(), atualizado_em=old.get("atualizado_em") or datetime.utcnow()))
        db.session.commit()

    # Atualiza a FK dos vínculos de fornecedores para apontar para categorias.
    # A estrutura antiga permanece preservada para auditoria/rollback.
    inspector_vinc = inspect(db.engine)
    if inspector_vinc.has_table("vinculos_fornecedor_contrato"):
        fks = inspector_vinc.get_foreign_keys("vinculos_fornecedor_contrato")
        fk_legada = [fk for fk in fks if fk.get("constrained_columns") == ["contrato_id"] and fk.get("referred_table") == "contratos_gerenciais"]
        fk_categoria = [fk for fk in fks if fk.get("constrained_columns") == ["contrato_id"] and fk.get("referred_table") == "categorias"]
        if db.engine.dialect.name == "mysql" and (fk_legada or not fk_categoria):
            with db.engine.begin() as conn:
                for fk in fk_legada:
                    if fk.get("name"):
                        conn.execute(text(f"ALTER TABLE vinculos_fornecedor_contrato DROP FOREIGN KEY `{fk['name']}`"))
                if not fk_categoria:
                    conn.execute(text("ALTER TABLE vinculos_fornecedor_contrato ADD CONSTRAINT fk_vinculo_categoria FOREIGN KEY (contrato_id) REFERENCES categorias(id) ON DELETE CASCADE"))

    # 0.5.85: data do pagamento no SIAFI informada na fatura.
    inspector_fat = inspect(db.engine)
    if inspector_fat.has_table("faturas_cadastro"):
        cols_fat = {c["name"] for c in inspector_fat.get_columns("faturas_cadastro")}
        if "data_pagamento_siafi" not in cols_fat:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE faturas_cadastro ADD COLUMN data_pagamento_siafi DATE NULL"))

    # 0.5.113: fluxo de autorização SUAP e confirmação de pagamento SIAFI.
    inspector_proc = inspect(db.engine)
    if inspector_proc.has_table("faturas_cadastro"):
        proc_cols = {c["name"] for c in inspector_proc.get_columns("faturas_cadastro")}
        proc_additions = {
            "suap_autorizado_em": "DATETIME NULL",
            "suap_autorizado_por": "VARCHAR(200) NULL",
            "siafi_documento_pagamento": "VARCHAR(100) NULL",
            "siafi_pago_em": "DATETIME NULL",
            "cor_contrato": "VARCHAR(7) NULL",
        }
        with db.engine.begin() as conn:
            for name, definition in proc_additions.items():
                if name not in proc_cols:
                    conn.execute(text(f"ALTER TABLE faturas_cadastro ADD COLUMN {name} {definition}"))

    # 0.5.118: cor visual do contrato gerencial, configurada centralmente.
    inspector_ct = inspect(db.engine)
    if inspector_ct.has_table("contratos_gerenciais"):
        ct_cols = {c["name"] for c in inspector_ct.get_columns("contratos_gerenciais")}
        if "cor" not in ct_cols:
            with db.engine.begin() as conn:
                conn.execute(text("ALTER TABLE contratos_gerenciais ADD COLUMN cor VARCHAR(7) NULL"))

    # 0.5.27: execução mensal oficial do Portal (Dados Abertos).

    # Evolução do cadastro de orçamento: uma dotação passa a ser registrada
    # por campus + categoria/ação + ano. O saldo inicial de RP é opcional.
    inspector_orc = inspect(db.engine)
    if inspector_orc.has_table("orcamentos"):
        orc_cols = {c["name"]: c for c in inspector_orc.get_columns("orcamentos")}
        with db.engine.begin() as conn:
            additions_orc = {
                "categoria": "VARCHAR(400) NULL",
                "valor": "DECIMAL(18,2) NULL",
            }
            for name, definition in additions_orc.items():
                if name not in orc_cols:
                    conn.execute(text(f"ALTER TABLE orcamentos ADD COLUMN {name} {definition}"))
            # Migração segura de bases antigas: o valor da dotação atualizada
            # vira o valor da categoria genérica, apenas para preservar o dado.
            conn.execute(text("UPDATE orcamentos SET categoria = COALESCE(NULLIF(categoria,''),'Não categorizado'), valor = COALESCE(valor,dotacao_atualizada,dotacao_inicial,0)"))
            # Permite mais de uma categoria no mesmo campus/ano.
            uniques = inspect(db.engine).get_unique_constraints("orcamentos")
            for u in uniques:
                if u.get("name") == "uq_orcamento_ug_gestao_ano":
                    try:
                        conn.execute(text("ALTER TABLE orcamentos DROP INDEX uq_orcamento_ug_gestao_ano"))
                    except Exception:
                        pass
            try:
                conn.execute(text("ALTER TABLE orcamentos MODIFY COLUMN categoria VARCHAR(400) NOT NULL"))
                conn.execute(text("ALTER TABLE orcamentos MODIFY COLUMN valor DECIMAL(18,2) NOT NULL DEFAULT 0"))
                conn.execute(text("ALTER TABLE orcamentos MODIFY COLUMN saldo_rp_inicial DECIMAL(18,2) NULL"))
            except Exception:
                pass
            indexes = inspect(db.engine).get_indexes("orcamentos")
            uniques2 = inspect(db.engine).get_unique_constraints("orcamentos")
            if not any(i.get("name") == "uq_orcamento_ug_gestao_ano_categoria" for i in indexes) and not any(u.get("name") == "uq_orcamento_ug_gestao_ano_categoria" for u in uniques2):
                try:
                    conn.execute(text("CREATE UNIQUE INDEX uq_orcamento_ug_gestao_ano_categoria ON orcamentos (ug, gestao, ano, categoria)"))
                except Exception:
                    pass
    # Auditoria: mantém o ciclo de verificação das divergências do Portal separado
    # da operação normal do sistema.
    inspector_conf = inspect(db.engine)
    if inspector_conf.has_table("conferencias_portal"):
        conf_cols = {c["name"] for c in inspector_conf.get_columns("conferencias_portal")}
        with db.engine.begin() as conn:
            conf_additions = {
                "status_verificacao": "VARCHAR(20) NOT NULL DEFAULT 'PENDENTE'",
                "verificado_em": "DATETIME NULL",
                "observacao_verificacao": "TEXT NULL",
            }
            for name, definition in conf_additions.items():
                if name not in conf_cols:
                    conn.execute(text(f"ALTER TABLE conferencias_portal ADD COLUMN {name} {definition}"))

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


        # Fase 1: preserva o valor recebido da API e o diagnóstico quando
        # quantidade x valorUnitario indicar que o valorTotal retornado é
        # claramente inconsistente. O valor usado na execução pode ser uma
        # aproximação calculada, mas o raw_json permanece intacto.
        if inspector.has_table("empenhos_movimentos"):
            mov_cols = {c["name"] for c in inspect(db.engine).get_columns("empenhos_movimentos")}
            mov_additions = {
                "valor_api": "DECIMAL(18,2) NULL",
                "valor_calculado": "DECIMAL(18,4) NULL",
                "divergente": "BOOLEAN NOT NULL DEFAULT FALSE",
                "valor_aproximado": "BOOLEAN NOT NULL DEFAULT FALSE",
            }
            for name, definition in mov_additions.items():
                if name not in mov_cols:
                    conn.execute(text(f"ALTER TABLE empenhos_movimentos ADD COLUMN {name} {definition}"))

        # Fases 2 e 3: cada linha do endpoint de empenhos impactados precisa
        # ser preservada. Versões anteriores usavam UNIQUE(documento,fase,empenho)
        # e podiam colapsar itens/subitens distintos. A chave SHA-256 do payload
        # torna a persistência idempotente sem perder linhas distintas.
        if inspector.has_table("empenhos_impactados"):
            impacto_cols = {c["name"] for c in inspect(db.engine).get_columns("empenhos_impactados")}
            if "chave" not in impacto_cols:
                conn.execute(text("ALTER TABLE empenhos_impactados ADD COLUMN chave VARCHAR(64) NULL"))
                rows = conn.execute(text("SELECT id, codigo_documento, fase, empenho_codigo, raw_json FROM empenhos_impactados ORDER BY id")).mappings().all()
                usados = set()
                for row in rows:
                    raw = row.get("raw_json")
                    try:
                        raw_txt = json.dumps(raw, ensure_ascii=False, sort_keys=True, default=str)
                    except Exception:
                        raw_txt = str(raw)
                    material = json.dumps({
                        "codigo_documento": row.get("codigo_documento"),
                        "fase": row.get("fase"),
                        "empenho_codigo": row.get("empenho_codigo"),
                        "raw": raw_txt,
                    }, ensure_ascii=False, sort_keys=True, default=str)
                    chave = hashlib.sha256(material.encode("utf-8")).hexdigest()
                    if chave in usados:
                        chave = hashlib.sha256((material + "|id=" + str(row.get("id"))).encode("utf-8")).hexdigest()
                    usados.add(chave)
                    conn.execute(text("UPDATE empenhos_impactados SET chave=:chave WHERE id=:id"), {"chave": chave, "id": row.get("id")})

            # Reconsulta o índice/constraints depois da alteração de coluna.
            uniques = inspect(db.engine).get_unique_constraints("empenhos_impactados")
            if any(u.get("name") == "uq_documento_fase_empenho" for u in uniques):
                conn.execute(text("ALTER TABLE empenhos_impactados DROP INDEX uq_documento_fase_empenho"))
            cols_now = {c["name"]: c for c in inspect(db.engine).get_columns("empenhos_impactados")}
            if "chave" in cols_now and cols_now["chave"].get("nullable", True):
                conn.execute(text("ALTER TABLE empenhos_impactados MODIFY COLUMN chave VARCHAR(64) NOT NULL"))
            indexes = inspect(db.engine).get_indexes("empenhos_impactados")
            if not any(i.get("name") == "uq_empenhos_impactados_chave" for i in indexes):
                conn.execute(text("CREATE UNIQUE INDEX uq_empenhos_impactados_chave ON empenhos_impactados (chave)"))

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
