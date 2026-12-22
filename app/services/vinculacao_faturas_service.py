"""Conciliação automática de pagamentos SIAFI com faturas pelo número do processo."""
import re
from datetime import date
from app import db
from app.models import Documento, EmpenhoImpactado, FaturaCadastro

FASE_PAGAMENTO = 3


def _digitos(valor):
    return re.sub(r"\D", "", str(valor or ""))


def _valor_pagamento(codigo):
    impactos = EmpenhoImpactado.query.filter_by(
        codigo_documento=str(codigo), fase=FASE_PAGAMENTO
    ).all()
    return sum(float(i.valor_pago or 0) + float(i.valor_rp_pago or 0) for i in impactos)


def atualizar_vinculacoes(ug, gestao, ano=None):
    """Vincula apenas correspondências únicas e seguras; nunca sobrescreve vínculo existente."""
    q = FaturaCadastro.query.filter_by(ug=str(ug), gestao=str(gestao))
    if ano is not None:
        q = q.filter(FaturaCadastro.ano == int(ano))
    faturas = q.order_by(FaturaCadastro.ano, FaturaCadastro.mes, FaturaCadastro.id).all()
    if not faturas:
        return {"faturas_verificadas": 0, "vinculos_criados": 0, "ja_vinculados": 0,
                "sem_correspondencia": 0, "conflitos": 0, "valor_vinculado": 0.0}

    docs = Documento.query.filter(
        Documento.ug == str(ug), Documento.gestao == str(gestao),
        Documento.fase == FASE_PAGAMENTO, Documento.descricao.isnot(None)
    ).all()
    donos = {}
    for f in FaturaCadastro.query.filter_by(ug=str(ug), gestao=str(gestao)).all():
        for codigo in (f.pagamentos or []):
            donos.setdefault(str(codigo), []).append(f.id)

    por_processo = {}
    for f in faturas:
        processo = _digitos(f.processo)
        if len(processo) >= 8:
            por_processo.setdefault(processo, []).append(f)

    stats = {"faturas_verificadas": len(faturas), "vinculos_criados": 0,
             "ja_vinculados": 0, "sem_correspondencia": 0, "conflitos": 0,
             "valor_vinculado": 0.0}
    docs_candidatos = []
    for doc in docs:
        descricao = _digitos(doc.descricao)
        if descricao:
            docs_candidatos.append((doc, descricao))

    for processo, grupo_faturas in por_processo.items():
        candidatas_docs = [(doc, desc) for doc, desc in docs_candidatos if processo in desc]
        for doc, _ in candidatas_docs:
            codigo = str(doc.codigo)
            if codigo in donos:
                stats["ja_vinculados"] += 1
                continue
            # A associação automática só ocorre quando o processo identifica uma única
            # fatura elegível. Processos repetidos em competências diferentes exigem revisão.
            elegiveis = []
            for f in grupo_faturas:
                inicio = date(int(f.ano), int(f.mes), 1)
                if doc.data_emissao and doc.data_emissao < inicio and not (
                    f.data_pagamento_siafi and doc.data_emissao == f.data_pagamento_siafi
                ):
                    continue
                elegiveis.append(f)
            if len(elegiveis) != 1:
                if elegiveis:
                    stats["conflitos"] += 1
                continue
            fatura = elegiveis[0]
            valor = _valor_pagamento(codigo)
            if valor <= 0:
                continue
            atual = [str(x) for x in (fatura.pagamentos or [])]
            total_atual = sum(_valor_pagamento(x) for x in atual)
            if total_atual + valor > float(fatura.valor or 0) + 0.02:
                stats["conflitos"] += 1
                continue
            fatura.pagamentos = atual + [codigo]
            automaticos = [str(x) for x in (fatura.pagamentos_automaticos or [])]
            if codigo not in automaticos:
                fatura.pagamentos_automaticos = automaticos + [codigo]
            donos[codigo] = [fatura.id]
            stats["vinculos_criados"] += 1
            stats["valor_vinculado"] += valor

    db.session.commit()
    stats["valor_vinculado"] = round(stats["valor_vinculado"], 2)
    return stats
