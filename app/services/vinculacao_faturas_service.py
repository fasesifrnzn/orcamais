"""Conciliação automática de pagamentos SIAFI com faturas.

Prioriza o número exato do processo. Como complemento, reconhece recolhimentos
tributários (ISS/INSS/IR etc.) que mencionem explicitamente a mesma NF de um
pagamento principal já associado a uma única fatura.
"""
import re
from datetime import date
from decimal import Decimal
from app import db
from app.models import Documento, EmpenhoImpactado, FaturaCadastro

FASE_PAGAMENTO = 3


def _digitos(valor):
    return re.sub(r"\D", "", str(valor or ""))


def _valor_pagamento(codigo, documento=None):
    """Retorna o valor utilizável para conciliação de um documento de pagamento.

    Os impactos do empenho são a fonte preferencial. Em alguns documentos de
    recolhimento (por exemplo, DR de ISS), porém, a API não fornece impactos ou
    os fornece zerados, embora o documento SIAFI tenha valor próprio. Nesses
    casos usa-se Documento.valor como fallback para a conciliação, sem alterar
    os impactos financeiros nem afirmar que houve pagamento confirmado por NE.
    """
    impactos = EmpenhoImpactado.query.filter_by(
        codigo_documento=str(codigo), fase=FASE_PAGAMENTO
    ).all()
    total_impactos = sum(
        (Decimal(str(i.valor_pago or 0)) + Decimal(str(i.valor_rp_pago or 0)) for i in impactos),
        Decimal("0.00"),
    )
    if total_impactos > 0:
        return total_impactos
    if documento is None:
        documento = Documento.query.filter_by(codigo=str(codigo), fase=FASE_PAGAMENTO).first()
    valor_documento = Decimal(str((documento.valor if documento else 0) or 0))
    return valor_documento if valor_documento > 0 else total_impactos


def _numeros_nf(descricao):
    """Extrai números de NF/instrumento somente quando precedidos por rótulo explícito."""
    texto = str(descricao or "")
    encontrados = set()
    # Formato de pagamento principal: "INSTR.(S) DE COBRANCA(S) NUM.(S): 1286, 1362, 1287".
    # Captura a lista inteira antes dos campos seguintes (CONTRATO/PROC.), e não
    # somente o primeiro instrumento de cobrança mencionado na descrição.
    for bloco in re.finditer(
        r"\bINSTR.{0,100}?\bNUM.{0,20}?\s*[:#-]\s*(.*?)(?=\bCONTRATO\b|\bPROC(?:ESSO)?\.?\s*(?:\(S\))?\s*(?:NUM)?|$)",
        texto, re.I | re.S
    ):
        for numero in re.findall(r"(?<!\d)\d{1,20}(?!\d)", bloco.group(1)):
            encontrados.add(numero.lstrip("0") or "0")
    # Compatibilidade com descrições antigas sem separador explícito após NUM.
    if not encontrados:
        for m in re.finditer(r"\bINSTR.{0,100}?\bNUM.{0,20}?(\d{1,20})(?!\d)", texto, re.I):
            encontrados.add(m.group(1).lstrip("0") or "0")
    # Formatos fiscais: "NF 1437", "N.F. nº 1437", "NOTA FISCAL 1437".
    padroes = (
        r"\bN\s*\.?\s*F\s*\.?\s*(?:E\s*)?(?:DE\s+SERVI[ÇC]OS\s*)?(?:N[º°.]?\s*)?[:\-]?\s*(\d{1,20})\b",
        r"\bNOTA\s+FISCAL\s*(?:ELETR[ÔO]NICA\s*)?(?:N[º°.]?\s*)?[:\-]?\s*(\d{1,20})\b",
    )
    for padrao in padroes:
        encontrados.update(m.group(1).lstrip("0") or "0" for m in re.finditer(padrao, texto, re.I))
    return encontrados


def _eh_recolhimento_fiscal(descricao):
    texto = str(descricao or "").upper()
    return any(t in texto for t in ("ISS", "INSS", "IRRF", "RECOLHIMENTO", "RETENCAO", "RETENÇÃO", "TRIBUTO"))


def atualizar_vinculacoes(ug, gestao, ano=None):
    """Vincula correspondências seguras por processo e por NF complementar.

    Nunca move ou sobrescreve pagamentos já associados a outra fatura. A
    vinculação complementar por NF exige: documento tributário explícito,
    número de NF também identificado em pagamento âncora já vinculado e
    correspondência única desse número de NF no conjunto de faturas do campus.
    """
    q = FaturaCadastro.query.filter_by(ug=str(ug), gestao=str(gestao))
    if ano is not None:
        q = q.filter(FaturaCadastro.ano == int(ano))
    faturas = q.order_by(FaturaCadastro.ano, FaturaCadastro.mes, FaturaCadastro.id).all()
    if not faturas:
        return {"faturas_verificadas": 0, "vinculos_criados": 0, "vinculos_por_nota_fiscal": 0,
                "ja_vinculados": 0, "sem_correspondencia": 0, "conflitos": 0, "valor_vinculado": 0.0}

    todas_faturas = FaturaCadastro.query.filter_by(ug=str(ug), gestao=str(gestao)).all()
    docs = Documento.query.filter(
        Documento.ug == str(ug), Documento.gestao == str(gestao),
        Documento.fase == FASE_PAGAMENTO, Documento.descricao.isnot(None)
    ).all()
    docs_por_codigo = {str(d.codigo): d for d in docs}
    donos = {}
    for f in todas_faturas:
        for codigo in (f.pagamentos or []):
            donos.setdefault(str(codigo), []).append(f.id)

    stats = {"faturas_verificadas": len(faturas), "vinculos_criados": 0,
             "vinculos_por_nota_fiscal": 0, "ja_vinculados": 0,
             "sem_correspondencia": 0, "conflitos": 0, "valor_vinculado": 0.0}

    # Etapa 1: processo administrativo exato (regra já existente).
    por_processo = {}
    for f in faturas:
        processo = _digitos(f.processo)
        if len(processo) >= 8:
            por_processo.setdefault(processo, []).append(f)

    docs_candidatos = [
        (doc, _digitos(f"{doc.descricao or ''} {doc.processo or ''}"))
        for doc in docs
        if _digitos(f"{doc.descricao or ''} {doc.processo or ''}")
    ]
    for processo, grupo_faturas in por_processo.items():
        candidatas_docs = [(doc, desc) for doc, desc in docs_candidatos if processo in desc]
        for doc, _ in candidatas_docs:
            codigo = str(doc.codigo)
            if codigo in donos:
                stats["ja_vinculados"] += 1
                continue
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
            valor = _valor_pagamento(codigo, doc)
            if valor <= 0:
                continue
            atual = [str(x) for x in (fatura.pagamentos or [])]
            total_atual = sum((_valor_pagamento(x, docs_por_codigo.get(str(x))) for x in atual), Decimal("0.00"))
            if total_atual + valor > Decimal(str(fatura.valor or 0)) + Decimal("0.02"):
                stats["conflitos"] += 1
                continue
            fatura.pagamentos = atual + [codigo]
            automaticos = [str(x) for x in (fatura.pagamentos_automaticos or [])]
            if codigo not in automaticos:
                fatura.pagamentos_automaticos = automaticos + [codigo]
            donos[codigo] = [fatura.id]
            stats["vinculos_criados"] += 1
            stats["valor_vinculado"] += float(valor)

    # Etapa 2: pagamentos tributários complementares da mesma nota fiscal.
    # As âncoras são documentos já vinculados (manual ou automaticamente).
    # Números longos de NF-e (inclusive 13 dígitos) são preservados integralmente;
    # não truncar o identificador para os últimos 10/12 dígitos.
    nf_para_faturas = {}
    nf_datas_ancora = {}
    for f in todas_faturas:
        for codigo in (f.pagamentos or []):
            doc = docs_por_codigo.get(str(codigo))
            if not doc:
                continue
            for nf in _numeros_nf(doc.descricao):
                nf_para_faturas.setdefault(nf, set()).add(f.id)
                if doc.data_emissao:
                    nf_datas_ancora.setdefault((nf, f.id), []).append(doc.data_emissao)

    faturas_por_id = {f.id: f for f in todas_faturas}
    for doc in docs:
        codigo = str(doc.codigo)
        if codigo in donos:
            continue
        descricao = str(doc.descricao or "")
        if not _eh_recolhimento_fiscal(descricao):
            continue
        nfs = _numeros_nf(descricao)
        if not nfs:
            continue
        candidatas_ids = set()
        for nf in nfs:
            candidatas_ids.update(nf_para_faturas.get(nf, set()))
        if len(candidatas_ids) != 1:
            if candidatas_ids:
                stats["conflitos"] += 1
            continue
        fatura = faturas_por_id[next(iter(candidatas_ids))]
        # Restringe o recolhimento à mesma competência/ano ou janela curta posterior.
        if doc.data_emissao:
            datas_ancora = [d for nf in nfs for d in nf_datas_ancora.get((nf, fatura.id), [])]
            # O recolhimento deve ocorrer próximo ao pagamento principal da mesma NF.
            if not datas_ancora or min(abs((doc.data_emissao - d).days) for d in datas_ancora) > 90:
                continue
        valor = _valor_pagamento(codigo, doc)
        if valor <= 0:
            continue
        atual = [str(x) for x in (fatura.pagamentos or [])]
        total_atual = sum((_valor_pagamento(x, docs_por_codigo.get(str(x))) for x in atual), Decimal("0.00"))
        if total_atual + valor > Decimal(str(fatura.valor or 0)) + Decimal("0.02"):
            stats["conflitos"] += 1
            continue
        fatura.pagamentos = atual + [codigo]
        automaticos = [str(x) for x in (fatura.pagamentos_automaticos or [])]
        if codigo not in automaticos:
            fatura.pagamentos_automaticos = automaticos + [codigo]
        donos[codigo] = [fatura.id]
        stats["vinculos_criados"] += 1
        stats["vinculos_por_nota_fiscal"] += 1
        stats["valor_vinculado"] += float(valor)

    db.session.commit()
    stats["valor_vinculado"] = round(stats["valor_vinculado"], 2)
    return stats
