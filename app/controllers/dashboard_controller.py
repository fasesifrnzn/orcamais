import json
import os
import hashlib
from decimal import Decimal
from datetime import date, datetime
from zoneinfo import ZoneInfo
from types import SimpleNamespace
import calendar
import re
from flask import Blueprint, jsonify, render_template, request, current_app, session, redirect, url_for
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from app import db
from app.models import Documento, EmpenhoImpactado, Orcamento, EmpenhoMovimento, ExecucaoPortalMensal, Categoria, ContratoGerencial, VinculoFornecedorContrato, ContratoEmpenho, ContratoValorReferencia, FaturaCadastro, AlteracaoRubrica, TipoContrato, ContratoExercicio
from app.services.execucao_service import ExecucaoService

dashboard_bp = Blueprint("dashboard", __name__)
with open("config/unidades_gestoras.json", encoding="utf-8") as f: UNIDADES=json.load(f)
with open("config/fonte_dados.json", encoding="utf-8") as f: FONTE_DADOS=json.load(f)
FASE_EMPENHO,FASE_LIQUIDACAO,FASE_PAGAMENTO=1,2,3

def campus_selecionado():
    slug=request.args.get("campus","natal-zona-norte"); return next((u for u in UNIDADES if u["slug"]==slug and u.get("ug")),None)
def money(v): return float(v or 0)

def _valores_pagamento_documento(documento, impactos):
    """Retorna valores coerentes para exibição/alocação de um pagamento SIAFI.

    Impactos positivos são a fonte do valor efetivamente pago. Se não houver
    impacto ou se todos os impactos estiverem zerados, usa-se o valor do
    documento como referência operacional, identificando explicitamente a
    origem para não confundi-lo com impacto financeiro confirmado.
    """
    impactos = list(impactos or [])
    pago_exercicio = sum(money(i.valor_pago) for i in impactos)
    pago_rp = sum(money(i.valor_rp_pago) for i in impactos)
    total_impactos = pago_exercicio + pago_rp
    valor_documento = money(getattr(documento, "valor", 0))
    usa_valor_documento = total_impactos <= 0.005 and valor_documento > 0
    if usa_valor_documento:
        pago_exercicio = valor_documento
        pago_rp = 0.0
    return {
        "valor_exercicio": round(pago_exercicio, 2),
        "valor_rp": round(pago_rp, 2),
        "total": round(pago_exercicio + pago_rp, 2),
        "valor_documento": round(valor_documento, 2),
        "valor_por_referencia_documento": usa_valor_documento,
        "valor_confirmado_impactos": round(total_impactos, 2),
    }

def _extrair_processo_fatura(documento):
    """Extrai processo primeiro dos campos estruturados e depois da descrição/JSON."""
    direto = str(getattr(documento, "processo", "") or "").strip()
    if direto:
        return direto, "campo estruturado"
    descricao = str(getattr(documento, "descricao", "") or "")
    padrao_ifrn = r"\b\d{5}\.\d{6}\.\d{4}-\d{2}\b"
    m = re.search(padrao_ifrn, descricao)
    if m:
        return m.group(0), "descrição SIAFI"
    raw = getattr(documento, "raw_json", None)
    if isinstance(raw, str):
        try: raw = json.loads(raw)
        except (TypeError, ValueError): raw = {}
    chaves = {"processo", "numeroprocesso", "processoadministrativo", "numeroprocessoadministrativo"}
    def percorrer(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                chave = re.sub(r"[^a-z]", "", str(k).lower())
                if chave in chaves and isinstance(v, (str, int)):
                    mm = re.search(padrao_ifrn, str(v)) or re.search(r"\b[0-9]{5,}(?:[./-][0-9A-Za-z.-]+)*\b", str(v))
                    if mm: return mm.group(0)
                achado = percorrer(v)
                if achado: return achado
        elif isinstance(obj, list):
            for item in obj:
                achado = percorrer(item)
                if achado: return achado
        return ""
    achado = percorrer(raw)
    if achado:
        return achado, "campo estruturado do SIAFI"
    m = re.search(r"(?:processo(?:\s+administrativo)?|proc\.?|n[uú]mero\s+do\s+processo)\s*[:#\-]?\s*([0-9]{5,}(?:[./-][0-9A-Za-z.-]+)*)", descricao, re.I)
    if m:
        return m.group(1).rstrip(".,;"), "descrição SIAFI"
    return "", "não localizado"

def _normalizar_nome_fornecedor(valor):
    """Normaliza nomes para comparação segura de fornecedores, preservando o texto original na tela."""
    import unicodedata
    texto = unicodedata.normalize("NFKD", str(valor or "")).encode("ascii", "ignore").decode("ascii").upper()
    return re.sub(r"[^A-Z0-9]", "", texto)

def _fornecedor_compativel(nome_fatura, nome_documento, codigo_fatura="", codigo_documento=""):
    """Compara fornecedor por código, nome normalizado ou sigla inequívoca; nunca aceita vazio como correspondência."""
    cf, cd = _normalizar_nome_fornecedor(codigo_fatura), _normalizar_nome_fornecedor(codigo_documento)
    if cf and cd and cf == cd:
        return True
    nf, nd = _normalizar_nome_fornecedor(nome_fatura), _normalizar_nome_fornecedor(nome_documento)
    if not nf or not nd:
        return False
    if nf == nd or (len(nf) >= 6 and (nf in nd or nd in nf)):
        return True
    # Siglas como CAERN são aceitas somente quando correspondem às iniciais do nome completo.
    if len(nf) >= 3 and len(nf) <= 8 and nf.isalpha():
        palavras = [x for x in re.findall(r"[A-Z]+", str(nome_documento or "").upper()) if x not in {"DE", "DA", "DO", "DAS", "DOS", "E", "LTDA", "SA", "S/A", "EPP"}]
        sigla = "".join(x[0] for x in palavras)
        if nf == sigla or nf in sigla:
            return True
    return False

def _extrair_recurso(raw):
    """Extrai a fonte/recurso do JSON bruto do documento sem falhar com dados incompletos."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raw = {}
    if not isinstance(raw, dict):
        return "Não identificado"
    for k in ("fonteRecurso", "fonte_recurso", "codigoFonte", "fonte", "recurso", "codigoFonteRecurso"):
        v = raw.get(k)
        if isinstance(v, dict):
            v = v.get("codigo") or v.get("descricao") or v.get("nome")
        elif isinstance(v, list):
            v = next((item for item in v if item not in (None, "", [])), None)
            if isinstance(v, dict):
                v = v.get("codigo") or v.get("descricao") or v.get("nome")
        if v not in (None, "", []):
            return str(v)
    return "Não identificado"
def codigo_empenho_exibicao(codigo):
    """Converte o código completo SIAFI (UG+gestão+ano+tipo+número) para 2026NE000003."""
    if not codigo:
        return ""
    codigo = str(codigo).strip()
    # Formato completo: 158368264352026NE000003 -> 2026NE000003
    if len(codigo) > 11 and codigo[11:15].isdigit():
        return codigo[11:]
    return codigo
def simplificar_acao(texto, limite=32):
    t = str(texto or "Não informado").strip() or "Não informado"
    if len(t) <= limite:
        return t
    partes = re.split(r"\s*[-–—:]\s*", t, maxsplit=1)
    if len(partes) == 2:
        codigo, desc = partes
        disponivel = max(10, limite - len(codigo) - 3)
        return f"{codigo} - {desc[:disponivel].rstrip()}…"
    return t[:limite-1].rstrip() + "…"

def periodo_mes(mes):
    ano,m=map(int,mes.split("-")); return date(ano,m,1),date(ano,m,calendar.monthrange(ano,m)[1])

def _execucao_rows_por_periodo(ug, gestao, inicio_mes, fim_mes):
    """Retorna a única base de execução usada por todas as telas.

    Primeiro usa ``execucao_portal_mensal``. Quando essa tabela ainda não
    contém fechamento utilizável (bases importadas antes da criação da tabela
    ou cargas incompletas), recompõe o fechamento com as mesmas regras usadas
    pelo ``ExecucaoService.resumo``: movimentos de empenho e impactos de
    liquidação/pagamento. O fallback é apenas de leitura; não grava dados.

    O ponto importante é que NENHUMA tela pode escolher uma fonte diferente.
    """
    ug = str(ug)
    gestao = str(gestao)
    inicio_mes = str(inicio_mes)
    fim_mes = str(fim_mes)

    meses = []
    ano, mes = map(int, inicio_mes.split('-'))
    fim_ano, fim_num = map(int, fim_mes.split('-'))
    while (ano, mes) <= (fim_ano, fim_num):
        meses.append(f"{ano:04d}-{mes:02d}")
        mes += 1
        if mes == 13:
            mes = 1
            ano += 1

    q = ExecucaoPortalMensal.query.filter(
        ExecucaoPortalMensal.ug == ug,
        ExecucaoPortalMensal.mes >= inicio_mes,
        ExecucaoPortalMensal.mes <= fim_mes,
    )

    def soma_significativa(rows):
        return sum(
            abs(Decimal(r.empenhado or 0)) + abs(Decimal(r.liquidado or 0))
            + abs(Decimal(r.pago or 0)) + abs(Decimal(r.rp_pago or 0))
            for r in rows
        )

    rows = []
    for competencia in meses:
        todos = q.filter(ExecucaoPortalMensal.mes == competencia).all()
        exatos = [r for r in todos if str(r.gestao or '').strip() == gestao]
        if exatos and soma_significativa(exatos) > Decimal('0.00'):
            rows.extend(exatos)
            continue

        legados = [r for r in todos if not str(r.gestao or '').strip()]
        if legados and soma_significativa(legados) > Decimal('0.00'):
            rows.extend(legados)
            continue

        grupos = {}
        for r in todos:
            g = str(r.gestao or '').strip()
            if not g or g == gestao:
                continue
            grupos.setdefault(g, []).append(r)
        candidatos = [(g, rs) for g, rs in grupos.items() if soma_significativa(rs) > Decimal('0.00')]
        if len(candidatos) == 1:
            rows.extend(candidatos[0][1])
        elif exatos:
            rows.extend(exatos)
        elif legados:
            rows.extend(legados)

    # Se houver fechamento oficial utilizável, ele é a fonte canônica.
    if rows and soma_significativa(rows) > Decimal('0.00'):
        return rows

    # Fallback compatível com o resumo do dashboard para bases antigas.
    try:
        inicio = date(*map(int, inicio_mes.split('-')), 1)
        ano_f, mes_f = map(int, fim_mes.split('-'))
        fim = date(ano_f, mes_f, calendar.monthrange(ano_f, mes_f)[1])
    except Exception:
        return rows

    # Mapa dos NEs do exercício, para atribuir cada movimento/impacto à ação.
    empenhos = Documento.query.filter(
        Documento.ug == ug,
        Documento.gestao == gestao,
        Documento.fase == FASE_EMPENHO,
    ).all()
    por_codigo = {str(d.codigo): d for d in empenhos if d.codigo}
    por_numero = {str(d.numero_documento): d for d in empenhos if d.numero_documento}

    def localizar(codigo):
        c = str(codigo or '')
        return por_codigo.get(c) or por_numero.get(c)

    acumulado = {}

    def item(mes_ref, acao):
        chave = (mes_ref, str(acao or 'Não informado').strip() or 'Não informado')
        if chave not in acumulado:
            acumulado[chave] = {
                'empenhado': Decimal('0'), 'liquidado': Decimal('0'),
                'pago': Decimal('0'), 'rp_pago': Decimal('0')
            }
        return acumulado[chave]

    movimentos = EmpenhoMovimento.query.filter(
        EmpenhoMovimento.ug == ug,
        EmpenhoMovimento.gestao == gestao,
        EmpenhoMovimento.data_operacao >= inicio,
        EmpenhoMovimento.data_operacao <= fim,
    ).all()
    for mov in movimentos:
        emp = localizar(mov.empenho_codigo) or localizar(mov.numero_documento)
        if not emp or not mov.data_operacao:
            continue
        op = str(mov.operacao or '').upper()
        if op in ('INCLUSAO', 'EMISSAO', 'REFORCO', 'INCLUSAO/REFORCO') or 'REFORCO' in op:
            sinal = Decimal('1')
        elif any(t in op for t in ('ANUL', 'CANCEL', 'ESTORNO', 'REDUCAO', 'REDUÇÃO')):
            sinal = Decimal('-1')
        else:
            continue
        item(mov.data_operacao.strftime('%Y-%m'), emp.acao)['empenhado'] += Decimal(mov.valor or 0) * sinal

    # Liquidações: o impacto identifica o NE; a ação vem do empenho.
    docs_liq = Documento.query.filter(
        Documento.ug == ug, Documento.gestao == gestao,
        Documento.fase == FASE_LIQUIDACAO,
        Documento.data_emissao >= inicio, Documento.data_emissao <= fim,
    ).all()
    for doc in docs_liq:
        if not doc.data_emissao:
            continue
        for imp in doc.impactos:
            emp = localizar(imp.empenho_codigo)
            if emp:
                item(doc.data_emissao.strftime('%Y-%m'), emp.acao)['liquidado'] += Decimal(imp.valor_liquidado or 0)

    docs_pag = Documento.query.filter(
        Documento.ug == ug, Documento.gestao == gestao,
        Documento.fase == FASE_PAGAMENTO,
        Documento.data_emissao >= inicio, Documento.data_emissao <= fim,
    ).all()
    for doc in docs_pag:
        if not doc.data_emissao:
            continue
        for imp in doc.impactos:
            emp = localizar(imp.empenho_codigo)
            if emp:
                ref = item(doc.data_emissao.strftime('%Y-%m'), emp.acao)
                ref['pago'] += Decimal(imp.valor_pago or 0)
                ref['rp_pago'] += Decimal(imp.valor_rp_pago or 0)

    return [
        SimpleNamespace(
            ug=ug, gestao=gestao, mes=mes_ref, acao=acao,
            empenhado=vals['empenhado'], liquidado=vals['liquidado'],
            pago=vals['pago'], rp_pago=vals['rp_pago']
        )
        for (mes_ref, acao), vals in sorted(acumulado.items())
    ]

def periodo_query(ano=2026):
    """Lê filtros de período do dashboard sem consultar fontes externas."""
    ini_raw=request.args.get("inicio")
    fim_raw=request.args.get("fim")
    if not ini_raw and not fim_raw:
        return date(ano,1,1), date(ano,12,31)
    try:
        def parse(v):
            for fmt in ("%d/%m/%Y","%Y-%m-%d"):
                try:return datetime.strptime(v,fmt).date()
                except ValueError:pass
            raise ValueError
        ini=parse(ini_raw) if ini_raw else date(ano,1,1)
        fim=parse(fim_raw) if fim_raw else date(ano,12,31)
        if fim<ini: raise ValueError
        return ini,fim
    except ValueError:
        raise ValueError("Período inválido. Use DD/MM/AAAA.")
def impactos_por_documentos(documentos, fase):
    """Carrega impactos em lote para evitar uma consulta SQL por documento."""
    codigos = [str(d.codigo) for d in documentos if getattr(d, "codigo", None) is not None]
    if not codigos:
        return {}
    resultado = {}
    # Divide em lotes para respeitar limites de parâmetros de bancos SQL.
    for inicio in range(0, len(codigos), 500):
        lote = codigos[inicio:inicio + 500]
        itens = EmpenhoImpactado.query.filter(
            EmpenhoImpactado.fase == fase,
            EmpenhoImpactado.codigo_documento.in_(lote),
        ).all()
        for item in itens:
            resultado.setdefault(str(item.codigo_documento), []).append(item)
    return resultado


def impactos_por_empenho(ug, fase, ano, campo=None):
    """Agrupa impactos por NE usando o código resumido retornado pela API."""
    if campo is None:
        campo = EmpenhoImpactado.valor_liquidado if fase == 2 else EmpenhoImpactado.valor_pago
    q = db.session.query(
        EmpenhoImpactado.empenho_codigo,
        func.coalesce(func.sum(campo), 0)
    ).join(
        Documento,
        (Documento.codigo == EmpenhoImpactado.codigo_documento) &
        (Documento.fase == EmpenhoImpactado.fase)
    ).filter(
        Documento.ug == str(ug),
        EmpenhoImpactado.fase == fase,
        Documento.data_emissao >= date(ano, 1, 1),
        Documento.data_emissao <= date(ano, 12, 31),
    )
    return {str(k): money(v) for k, v in q.group_by(EmpenhoImpactado.empenho_codigo).all()}


def localizar_empenho(codigo):
    """Localiza um NE tanto pelo código SIAFI completo quanto pelo resumido."""
    if not codigo:
        return None
    codigo = str(codigo).strip()
    emp = Documento.query.filter_by(codigo=codigo, fase=1).first()
    if emp:
        return emp
    return Documento.query.filter_by(numero_documento=codigo, fase=1).first()

@dashboard_bp.get("/auditoria")
def auditoria():
    from flask import redirect
    return redirect("/importacao")

@dashboard_bp.get("/api/auditoria")
def api_auditoria():
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    from app.models import Importacao, ConferenciaPortal
    ug, gestao = str(c["ug"]), str(c["gestao"])
    importacoes = Importacao.query.filter_by(ug=ug, gestao=gestao).order_by(Importacao.criado_em.desc()).limit(20).all()
    conferencias = ConferenciaPortal.query.filter_by(ug=ug, gestao=gestao).order_by(ConferenciaPortal.consultado_em.desc()).limit(100).all()
    divergencias = []
    for x in conferencias:
        diffs = {
            "empenhado": float(x.empenhado_api or 0) - float(x.empenhado_portal or 0),
            "liquidado": float(x.liquidado_api or 0) - float(x.liquidado_portal or 0),
            "pago": float(x.pago_api or 0) - float(x.pago_portal or 0),
            "rp": float(x.rp_api or 0) - float(x.rp_portal or 0),
        }
        if any(abs(v) > 0.01 for v in diffs.values()):
            divergencias.append({
                "id": x.id, "mes": x.mes, "status": x.status_verificacao or "PENDENTE",
                "consultado_em": x.consultado_em.strftime("%d/%m/%Y %H:%M") if x.consultado_em else "—",
                "dif": diffs,
                "origens": {"empenhado": x.origem_empenhado, "liquidado": x.origem_liquidado, "pago": x.origem_pago, "rp": x.origem_rp},
                "observacao": x.observacao_verificacao or "",
            })
    return jsonify({
        "campus": c["nome"], "ug": ug, "gestao": gestao,
        "importacoes": [{
            "id": i.id, "inicio": i.inicio.strftime("%d/%m/%Y"), "fim": i.fim.strftime("%d/%m/%Y"),
            "status": i.status, "documentos": i.documentos, "impactos": i.impactos,
            "criado_em": i.criado_em.strftime("%d/%m/%Y %H:%M") if i.criado_em else "—",
            "erro": i.erro or ""
        } for i in importacoes],
        "divergencias": divergencias,
        "resumo": {
            "importacoes": Importacao.query.filter_by(ug=ug, gestao=gestao).count(),
            "divergencias_pendentes": sum(1 for d in divergencias if d["status"] == "PENDENTE"),
            "divergencias_verificadas": sum(1 for d in divergencias if d["status"] == "VERIFICADA"),
        }
    })

@dashboard_bp.post("/api/auditoria/divergencia/<int:divergencia_id>/status")
def atualizar_status_divergencia(divergencia_id):
    from datetime import datetime
    from app.models import ConferenciaPortal
    x = ConferenciaPortal.query.get_or_404(divergencia_id)
    status = str((request.get_json(silent=True) or {}).get("status", "PENDENTE")).upper()
    if status not in ("PENDENTE", "VERIFICADA"):
        return jsonify({"erro": "Status inválido."}), 400
    x.status_verificacao = status
    x.verificado_em = datetime.utcnow() if status == "VERIFICADA" else None
    x.observacao_verificacao = str((request.get_json(silent=True) or {}).get("observacao", "")).strip() or None
    db.session.commit()
    return jsonify({"ok": True, "id": x.id, "status": x.status_verificacao})

@dashboard_bp.get("/")
def index(): return render_template("dashboard/index.html",unidades=UNIDADES)
@dashboard_bp.get("/api/health")
def health(): return jsonify({"status":"ok","framework":"Flask","orm":"SQLAlchemy"})
@dashboard_bp.get("/api/diagnostico-api-tres-fases")
def diagnostico_api_tres_fases():
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus sem UG própria para consulta individual."}), 400
    inicio = request.args.get("inicio", "01/01/2026")
    try:
        data = datetime.strptime(inicio, "%d/%m/%Y").date()
    except ValueError:
        return jsonify({"erro": "Data inicial inválida. Use DD/MM/AAAA."}), 400
    try:
        resultado = ExecucaoService(c["ug"], c["gestao"]).diagnostico_tres_fases(data)
        # Acrescenta a situação correspondente no banco para o mesmo dia.
        banco = {}
        for fase in (1, 2, 3):
            docs = Documento.query.filter(
                Documento.ug == str(c["ug"]),
                Documento.gestao == str(c["gestao"]),
                Documento.fase == fase,
                Documento.data_emissao == data,
            ).all()
            banco[str(fase)] = {
                "documentos": len(docs),
                "valor_documentos": sum(money(d.valor) for d in docs),
            }
            if fase in (2, 3):
                impactos = EmpenhoImpactado.query.join(
                    Documento,
                    (Documento.codigo == EmpenhoImpactado.codigo_documento) &
                    (Documento.fase == EmpenhoImpactado.fase)
                ).filter(
                    Documento.ug == str(c["ug"]),
                    Documento.gestao == str(c["gestao"]),
                    Documento.fase == fase,
                    Documento.data_emissao == data,
                ).all()
                banco[str(fase)]["impactos"] = len(impactos)
                banco[str(fase)]["valor_impactos"] = sum(money(i.valor) for i in impactos)
        resultado["banco"] = banco
        resultado["observacao"] = (
            "Diagnóstico somente leitura. A API é consultada diretamente nas três fases "
            "e os resultados são comparados com os registros existentes no MySQL. "
            "Nenhum dado é gravado ou alterado."
        )
        return jsonify(resultado)
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500

@dashboard_bp.get("/api/fonte-atualizacao")
def fonte_atualizacao():
    """Retorna a situação real da última importação do Portal.

    As datas não podem ficar fixas em config/fonte_dados.json: depois de uma
    nova importação elas precisam refletir o que efetivamente está persistido
    no MySQL. A competência é obtida da tabela alimentada pelos Dados Abertos.
    """
    from app.models import Importacao, ExecucaoPortalMensal

    c = campus_selecionado()
    if not c:
        return jsonify({
            "fonte": "Portal da Transparência do Governo Federal",
            "dados_atualizados_ate": "não informado",
            "consultado_em": "—",
            "status": "campus_invalido",
        })

    ug, gestao = str(c["ug"]), str(c["gestao"])
    ultima_importacao = (
        Importacao.query
        .filter_by(ug=ug, gestao=gestao, status="concluida")
        .order_by(Importacao.atualizado_em.desc())
        .first()
    )

    ultima_competencia = (
        ExecucaoPortalMensal.query
        .filter_by(ug=ug, gestao=gestao)
        .order_by(ExecucaoPortalMensal.mes.desc())
        .first()
    )

    if ultima_competencia and ultima_competencia.mes:
        try:
            ano, mes = ultima_competencia.mes.split("-")
            dados_ate = f"{mes}/{ano}"
        except ValueError:
            dados_ate = ultima_competencia.mes
    elif ultima_importacao and ultima_importacao.ultimo_dia_processado:
        dados_ate = ultima_importacao.ultimo_dia_processado.strftime("%m/%Y")
    else:
        dados_ate = "não informado"

    consultado = "—"
    if ultima_importacao and ultima_importacao.atualizado_em:
        consultado = ultima_importacao.atualizado_em.strftime("%d/%m/%Y %H:%M")

    # A data de atualização é extraída do HTML oficial, não inferida da competência importada.
    from app.services.portal_data_atualizacao_service import ler_status_portal, consultar_data_portal
    portal_status = ler_status_portal()
    if not portal_status or os.getenv("PORTAL_DATA_ATUALIZACAO_REFRESH_ON_VIEW", "0").lower() in ("1", "true", "sim", "yes"):
        try:
            portal_status = consultar_data_portal(ug=ug)
        except Exception as exc:
            current_app.logger.warning("Não foi possível consultar data de atualização do Portal: %s", exc)
    return jsonify({
        "fonte": "Portal da Transparência do Governo Federal",
        "dados_atualizados_ate": portal_status.get("data_atualizacao_portal_br", dados_ate),
        "data_atualizacao_portal": portal_status.get("data_atualizacao_portal_br", "não consultada"),
        "consultado_em": portal_status.get("consultado_em", consultado),
        "consultado_em": consultado,
        "status": "ok" if ultima_importacao else "sem_importacao",
        "origem": "Dados Abertos / execução da despesa",
        "observacao": "A competência exibida corresponde ao último mês efetivamente importado e persistido no MySQL."
    })

@dashboard_bp.get("/api/divergencias-empenho")
def divergencias_empenho():
    c = campus_selecionado()
    if not c:
        return jsonify({"erro":"Campus sem UG própria para consulta individual."}), 400
    rows = EmpenhoMovimento.query.filter(
        EmpenhoMovimento.ug == str(c["ug"]),
        EmpenhoMovimento.gestao == str(c["gestao"]),
        EmpenhoMovimento.divergente.is_(True),
    ).order_by(EmpenhoMovimento.data_operacao.desc(), EmpenhoMovimento.empenho_codigo).all()
    return jsonify({"quantidade": len(rows), "empenhos": [
        {"empenho": codigo_empenho_exibicao(r.empenho_codigo), "data": r.data_operacao.strftime("%d/%m/%Y"), "operacao": r.operacao, "valor_api": money(r.valor_api), "valor_calculado": float(r.valor_calculado or 0), "valor_utilizado": money(r.valor)}
        for r in rows
    ]})

@dashboard_bp.get("/api/resumo")
def resumo():
    c=campus_selecionado()
    if not c:return jsonify({"erro":"Campus sem UG própria para consulta individual."}),400
    try:
        ini,fim=periodo_query(2026)
    except ValueError as exc:
        return jsonify({"erro":str(exc)}),400
    return jsonify(ExecucaoService(c["ug"],c["gestao"]).resumo(ini,fim))

@dashboard_bp.get("/api/documentos")
def documentos():
    """Detalha um mês sem trocar o conceito do valor exibido no fechamento.

    O total usado pela interface é SEMPRE o fechamento oficial persistido em
    ExecucaoPortalMensal. As linhas abaixo são o detalhamento disponível no
    banco para auditoria e podem ter uma cobertura diferente da consolidação
    mensal do Portal. Nunca usamos o total das linhas como se fosse o
    fechamento oficial.
    """
    c = campus_selecionado()
    fase = int(request.args.get("fase", 1))
    mes = request.args.get("mes", "2026-01")
    rp_only = request.args.get("rp", "0") == "1"
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    try:
        ini, fim = periodo_mes(mes)
    except Exception:
        return jsonify({"erro": "Mês inválido. Use AAAA-MM."}), 400
    if fase not in (1, 2, 3):
        return jsonify({"erro": "Fase inválida."}), 400

    # Fechamento oficial: única fonte dos números agregados apresentados no
    # dashboard e nesta janela. Isto evita que uma página use fluxo de
    # movimentos enquanto outra usa estoque/documentos.
    exec_rows = _execucao_rows_por_periodo(c["ug"], c["gestao"], mes, mes)
    campo_total = "empenhado" if fase == 1 else "liquidado" if fase == 2 else ("rp_pago" if rp_only else "pago")
    total_portal = sum((Decimal(getattr(r, campo_total) or 0) for r in exec_rows), Decimal("0"))

    out = []

    if fase == 1:
        movimentos = EmpenhoMovimento.query.filter(
            EmpenhoMovimento.ug == str(c["ug"]),
            EmpenhoMovimento.gestao == str(c["gestao"]),
            EmpenhoMovimento.data_operacao >= ini,
            EmpenhoMovimento.data_operacao <= fim,
        ).order_by(EmpenhoMovimento.data_operacao, EmpenhoMovimento.empenho_codigo).all()

        consolidados = {}
        for movimento in movimentos:
            op = str(movimento.operacao or "").upper()
            if op in ("INCLUSAO", "EMISSAO", "REFORCO", "INCLUSAO/REFORCO") or "REFORCO" in op:
                sinal = 1
            elif any(t in op for t in ("ANUL", "CANCEL", "ESTORNO", "REDUCAO", "REDUÇÃO")):
                sinal = -1
            else:
                continue
            codigo = str(movimento.empenho_codigo or "")
            if not codigo:
                continue
            item = consolidados.setdefault(codigo, {"data": movimento.data_operacao, "valor": Decimal("0"), "movimentos": []})
            item["valor"] += Decimal(movimento.valor or 0) * sinal
            item["movimentos"].append(movimento)
            if movimento.data_operacao < item["data"]:
                item["data"] = movimento.data_operacao

        for codigo, item in consolidados.items():
            valor = item["valor"].quantize(Decimal("0.01"))
            if abs(valor) < Decimal("0.005"):
                continue
            emp = localizar_empenho(codigo)
            out.append({
                "data": item["data"].strftime("%d/%m/%Y"),
                "empenho": codigo_empenho_exibicao(codigo),
                "fornecedor": (emp.favorecido_nome if emp else "") or (emp.favorecido if emp else "") or "",
                "valor": float(valor),
                "contrato": (emp.contrato if emp else "") or "",
                "descricao": (emp.descricao if emp else "") or "",
                "divergencia": any(bool(getattr(m, "divergente", False)) for m in item["movimentos"]),
            })
        out.sort(key=lambda x: (x["data"], x["empenho"]))

    else:
        # Liquidação/pagamento continuam vindo dos documentos e impactos
        # oficiais já persistidos, sempre com UG + Gestão + fase + competência.
        docs = Documento.query.filter(
            Documento.ug == str(c["ug"]),
            Documento.gestao == str(c["gestao"]),
            Documento.fase == fase,
            Documento.data_emissao >= ini,
            Documento.data_emissao <= fim,
        ).order_by(Documento.data_emissao, Documento.codigo).all()

        for d in docs:
            for imp in d.impactos:
                emp = localizar_empenho(imp.empenho_codigo)
                valor = Decimal("0")
                if fase == 2:
                    valor = Decimal(imp.valor_liquidado or 0)
                elif rp_only:
                    valor = Decimal(imp.valor_rp_pago or 0)
                else:
                    valor = Decimal(imp.valor_pago or 0)
                if abs(valor) < Decimal("0.005"):
                    continue
                out.append({
                    "data": d.data_emissao.strftime("%d/%m/%Y") if d.data_emissao else "",
                    "empenho": codigo_empenho_exibicao(emp.codigo if emp else imp.empenho_codigo),
                    "fornecedor": (emp.favorecido_nome if emp else d.favorecido_nome) or (emp.favorecido if emp else d.favorecido) or "",
                    "valor": float(valor),
                    "contrato": (emp.contrato if emp else d.contrato) or "",
                    "descricao": d.descricao or "",
                })

    total_detalhamento = sum((Decimal(str(x["valor"])) for x in out), Decimal("0"))
    diferenca = total_detalhamento - total_portal
    return jsonify({
        "campus": c["nome"],
        "mes": mes,
        "fase": fase,
        "documentos": out,
        # `total` é o valor que deve ser usado para reconciliação da interface.
        # O total das linhas fica explicitamente separado para auditoria.
        "total": float(total_portal),
        "total_portal": float(total_portal),
        "total_detalhamento": float(total_detalhamento),
        "diferenca_portal": float(diferenca),
        "reconciliado": abs(diferenca) <= Decimal("0.01"),
        "fonte_fechamento": "ExecucaoPortalMensal",
    })

@dashboard_bp.get("/api/acoes")
def acoes():
    c=campus_selecionado(); ano=int(request.args.get("ano",2026))
    if not c:return jsonify({"erro":"Campus inválido."}),400
    rows_exec = _execucao_rows_por_periodo(c["ug"], c["gestao"], f"{ano:04d}-01", f"{ano:04d}-12")
    acumulado = {}
    for r in rows_exec:
        acumulado[str(r.acao or "Não informado").strip() or "Não informado"] = acumulado.get(str(r.acao or "Não informado").strip() or "Não informado", Decimal("0")) + Decimal(r.empenhado or 0)
    rows=sorted(acumulado.items(), key=lambda x:x[1], reverse=True)
    out=[]
    for acao,valor in rows:
        texto=str(acao or "Não informado").strip() or "Não informado"
        out.append({"acao":texto,"acao_curta":simplificar_acao(texto),"valor":money(valor)})
    return jsonify(out)

@dashboard_bp.get("/api/naturezas")
def naturezas():
    c=campus_selecionado();ano=int(request.args.get("ano",2026))
    if not c:return jsonify({"erro":"Campus inválido."}),400
    rows=db.session.query(Documento.grupo_despesa,Documento.elemento_despesa,func.sum(Documento.valor)).filter(Documento.ug==str(c["ug"]),Documento.fase==1,Documento.data_emissao>=date(ano,1,1),Documento.data_emissao<=date(ano,12,31)).group_by(Documento.grupo_despesa,Documento.elemento_despesa).order_by(func.sum(Documento.valor).desc()).all()
    return jsonify([{"grupo":a or "Não informado","elemento":b or "Não informado","valor":money(v)} for a,b,v in rows])


@dashboard_bp.get("/execucao-orcamento")
def execucao_orcamento():
    return render_template("dashboard/execucao_orcamento.html", unidades=UNIDADES)

@dashboard_bp.get("/api/execucao-orcamento")
def api_execucao_orcamento():
    """Execução consolidada usando exatamente o mesmo fechamento do dashboard."""
    c = campus_selecionado()
    if not c: return jsonify({"erro":"Campus inválido."}),400
    ano=int(request.args.get("ano",2026))
    orcamentos=Orcamento.query.filter_by(ug=str(c["ug"]),gestao=str(c["gestao"]),ano=ano).all()
    alteracoes=AlteracaoRubrica.query.filter_by(ug=str(c["ug"]),gestao=str(c["gestao"]),ano=ano).all()
    # A coluna Orçamento representa a dotação cadastrada já ajustada pelas
    # transferências internas e pelas centralizações para a Reitoria.
    orc_por_cat={str(o.categoria or "").strip():Decimal(str(o.valor or 0)) for o in orcamentos}
    for alt in alteracoes:
        origem=str(alt.rubrica_origem or "").strip()
        destino=str(alt.rubrica_destino or "").strip()
        valor=Decimal(str(alt.valor or 0))
        orc_por_cat[origem]=orc_por_cat.get(origem,Decimal("0"))-valor
        if alt.tipo != "centralizacao_reitoria":
            orc_por_cat[destino]=orc_por_cat.get(destino,Decimal("0"))+valor
    # Nunca mostrar dotação negativa por efeito de arredondamento/dados legados.
    orc_por_cat={k:max(Decimal("0"),v) for k,v in orc_por_cat.items()}

    # Fonte dos indicadores: soma dos documentos importados da API, por fase.
    # Não usar ExecucaoPortalMensal nem EmpenhoImpactado para somar valores,
    # pois isso mistura fechamento mensal/impactos com o valor dos documentos.
    inicio, fim = date(ano, 1, 1), date(ano, 12, 31)
    documentos = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase.in_([FASE_EMPENHO, FASE_LIQUIDACAO, FASE_PAGAMENTO]),
        Documento.data_emissao >= inicio,
        Documento.data_emissao <= fim,
    ).order_by(Documento.data_emissao, Documento.codigo).all()

    docs_empenho = [d for d in documentos if int(d.fase) == FASE_EMPENHO]
    emp_por_codigo = {str(d.codigo): d for d in docs_empenho if d.codigo}
    emp_por_numero = {str(d.numero_documento): d for d in docs_empenho if d.numero_documento}

    impactos = EmpenhoImpactado.query.join(
        Documento,
        (Documento.codigo == EmpenhoImpactado.codigo_documento) &
        (Documento.fase == EmpenhoImpactado.fase)
    ).filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase.in_([FASE_LIQUIDACAO, FASE_PAGAMENTO]),
        Documento.data_emissao >= inicio, Documento.data_emissao <= fim,
    ).all()
    acoes_por_documento = {}
    liquidado_por_documento = {}
    # Na API do SIAFI, o documento de liquidação pode vir sem valor no campo
    # principal; o valor liquidado está nos itens de empenho impactados.
    # Somamos esses itens uma única vez por chave de registro da API.
    impactos_vistos = set()
    for imp in impactos:
        chave_impacto = str(imp.chave or imp.id)
        if chave_impacto in impactos_vistos:
            continue
        impactos_vistos.add(chave_impacto)
        chave_doc = (str(imp.codigo_documento), int(imp.fase))
        emp = emp_por_codigo.get(str(imp.empenho_codigo)) or emp_por_numero.get(str(imp.empenho_codigo))
        if emp and str(emp.acao or "").strip():
            acoes_por_documento.setdefault(chave_doc, set()).add(str(emp.acao).strip())
        if int(imp.fase) == FASE_LIQUIDACAO:
            liquidado_por_documento[chave_doc] = liquidado_por_documento.get(chave_doc, Decimal("0")) + Decimal(str(imp.valor_liquidado or 0))

    acumulado = {}
    totais_documentos = {
        FASE_EMPENHO: Decimal("0"), FASE_LIQUIDACAO: Decimal("0"), FASE_PAGAMENTO: Decimal("0")
    }
    identidades = {FASE_EMPENHO: set(), FASE_LIQUIDACAO: set(), FASE_PAGAMENTO: set()}
    for doc in documentos:
        fase = int(doc.fase)
        identidade = str(doc.codigo or doc.numero_documento or "").strip()
        if not identidade or identidade in identidades[fase]:
            continue
        identidades[fase].add(identidade)
        valor = Decimal(str(doc.valor or 0))
        if fase == FASE_LIQUIDACAO:
            # Preferir a soma dos itens de liquidação retornados pela API;
            # usar o valor do documento como fallback se não houver impactos.
            valor_impactos = liquidado_por_documento.get((str(doc.codigo), fase), Decimal("0"))
            if valor_impactos > 0:
                valor = valor_impactos
        totais_documentos[fase] += valor

        acao = str(doc.acao or "").strip()
        if not acao and fase in (FASE_LIQUIDACAO, FASE_PAGAMENTO):
            relacionadas = acoes_por_documento.get((str(doc.codigo), fase), set())
            if len(relacionadas) == 1:
                acao = next(iter(relacionadas))
        acao = acao or "Não informado"
        item = acumulado.setdefault(acao, {
            "empenhado": Decimal("0"), "liquidado": Decimal("0"), "pago": Decimal("0")
        })
        if fase == FASE_EMPENHO:
            item["empenhado"] += valor
        elif fase == FASE_LIQUIDACAO:
            item["liquidado"] += valor
        elif fase == FASE_PAGAMENTO:
            item["pago"] += valor

    dados=[]
    for cat,item in acumulado.items():
        o_decimal=orc_por_cat.get(cat)
        o=float(o_decimal) if o_decimal is not None else None
        e,l,p=money(item["empenhado"]),money(item["liquidado"]),money(item["pago"])
        dados.append({"categoria":cat,"acao_curta":simplificar_acao(cat),"orcamento":o,"empenhado":e,"liquidado":l,"pago":p,
            "perc_empenhado":(e/o*100) if o else None,"perc_liquidado":(l/o*100) if o else None,
            "perc_pago":(p/o*100) if o else None,"saldo_empenhar":(o-e) if o is not None else None})
    for cat,o_decimal in orc_por_cat.items():
        if not any(d["categoria"]==cat for d in dados):
            o=float(o_decimal)
            dados.append({"categoria":cat,"acao_curta":simplificar_acao(cat),"orcamento":o,"empenhado":0,"liquidado":0,"pago":0,
                "perc_empenhado":0,"perc_liquidado":0,"perc_pago":0,"saldo_empenhar":o})
    dados.sort(key=lambda d:(-(d["orcamento"] or 0),str(d["categoria"]).lower()))
    return jsonify({"campus":c["nome"],"ano":ano,"data_corte":"soma dos documentos da API importados no banco",
        "observacao":"Empenhado, liquidado e pago são somas dos documentos únicos importados por fase. Os impactos servem somente para relacionar liquidações/pagamentos à ação do empenho; não são somados aos totais.",
        "categorias":dados,"globais":{"orcamento_conhecido":float(sum(orc_por_cat.values(), Decimal("0"))),
        "quantidade_categorias_com_orcamento":len(orc_por_cat),
        "empenhado_nas_categorias_com_orcamento":sum(d["empenhado"] for d in dados if d["orcamento"] is not None),
        "falta_empenhar_nas_categorias_com_orcamento":sum(max(0,d["saldo_empenhar"]) for d in dados if d["saldo_empenhar"] is not None),
        "empenhado_total_identificado":float(totais_documentos[FASE_EMPENHO]),
        "liquidado_total_identificado":float(totais_documentos[FASE_LIQUIDACAO]),
        "pago_total_identificado":float(totais_documentos[FASE_PAGAMENTO]),
        "documentos_empenho":len(identidades[FASE_EMPENHO]),
        "documentos_liquidacao":len(identidades[FASE_LIQUIDACAO]),
        "documentos_pagamento":len(identidades[FASE_PAGAMENTO])}})


@dashboard_bp.get("/api/execucao-orcamento/ranking")
def api_execucao_orcamento_ranking():
    """Ranking multicampi usando o mesmo cálculo oficial do endpoint individual."""
    try:
        ano=int(request.args.get("ano",date.today().year))
        linhas=[]
        for unidade in UNIDADES:
            if not unidade.get("ug") or not unidade.get("ativo",True): continue
            try:
                with current_app.test_request_context(f"/api/execucao-orcamento?campus={unidade['slug']}&ano={ano}"):
                    resposta=api_execucao_orcamento()
                    dados=resposta[0].get_json() if isinstance(resposta,tuple) else resposta.get_json()
                if not dados or "globais" not in dados: raise ValueError((dados or {}).get("erro","Sem dados"))
                g=dados["globais"];orc=float(g.get("orcamento_conhecido") or 0)
                emp=float(g.get("empenhado_total_identificado") or 0)
                liq=float(g.get("liquidado_total_identificado") or 0)
                pago=float(g.get("pago_total_identificado") or 0)
                linhas.append({"campus":unidade["nome"],"slug":unidade["slug"],"orcamento":orc,
                    "empenhado":emp,"liquidado":liq,"pago":pago,
                    "perc_empenhado":emp/orc*100 if orc else None,
                    "perc_liquidado":liq/orc*100 if orc else None,
                    "perc_pago":pago/orc*100 if orc else None,"status":"ok"})
            except Exception as exc:
                linhas.append({"campus":unidade["nome"],"slug":unidade["slug"],"status":"sem_dados","erro":str(exc)})
        return jsonify({"ano":ano,"campi":linhas,"observacao":"Percentuais calculados sobre a dotação cadastrada no módulo Orçamento. Valores de execução seguem a mesma regra de documentos únicos por fase do dashboard individual."})
    except Exception as exc:
        return jsonify({"erro":str(exc)}),400

@dashboard_bp.get("/api/execucao-orcamento/documentos")
def api_execucao_orcamento_documentos():
    """Lista os documentos que compõem o indicador selecionado na execução."""
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    try:
        ano = int(request.args.get("ano", 2026))
    except (TypeError, ValueError):
        return jsonify({"erro": "Ano inválido."}), 400
    fase_txt = (request.args.get("fase") or "").strip().lower()
    fases = {"empenhado": FASE_EMPENHO, "liquidado": FASE_LIQUIDACAO, "pago": FASE_PAGAMENTO}
    if fase_txt not in fases:
        return jsonify({"erro": "Fase inválida."}), 400
    fase = fases[fase_txt]
    categoria = (request.args.get("categoria") or "").strip()
    inicio, fim = date(ano, 1, 1), date(ano, 12, 31)
    docs = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == fase, Documento.data_emissao >= inicio,
        Documento.data_emissao <= fim,
    ).order_by(Documento.data_emissao.desc(), Documento.numero_documento.desc()).all()

    docs_empenho = Documento.query.filter_by(
        ug=str(c["ug"]), gestao=str(c["gestao"]), fase=FASE_EMPENHO
    ).all()
    emp_map = {}
    for emp in docs_empenho:
        if emp.codigo: emp_map[str(emp.codigo)] = emp
        if emp.numero_documento: emp_map[str(emp.numero_documento)] = emp

    impactos = EmpenhoImpactado.query.join(
        Documento,
        (Documento.codigo == EmpenhoImpactado.codigo_documento) &
        (Documento.fase == EmpenhoImpactado.fase)
    ).filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == fase, Documento.data_emissao >= inicio,
        Documento.data_emissao <= fim,
    ).all()
    impactos_por_doc = {}
    impactos_vistos = set()
    for imp in impactos:
        unique = str(imp.chave or imp.id)
        if unique in impactos_vistos:
            continue
        impactos_vistos.add(unique)
        impactos_por_doc.setdefault(str(imp.codigo_documento), []).append(imp)

    linhas = []
    vistos = set()
    total = Decimal("0")
    for doc in docs:
        identidade = str(doc.codigo or doc.numero_documento or "").strip()
        if not identidade or identidade in vistos:
            continue
        vistos.add(identidade)
        imps = impactos_por_doc.get(str(doc.codigo), [])
        acoes = {str(emp_map.get(str(imp.empenho_codigo)).acao or "").strip()
                 for imp in imps if emp_map.get(str(imp.empenho_codigo)) and str(emp_map.get(str(imp.empenho_codigo)).acao or "").strip()}
        acao_doc = str(doc.acao or "").strip()
        acao = acao_doc or (next(iter(acoes)) if len(acoes) == 1 else "Não informado")
        if categoria and acao != categoria:
            continue
        valor_documento = Decimal(str(doc.valor or 0))
        if fase == FASE_LIQUIDACAO:
            valor_itens = sum((Decimal(str(imp.valor_liquidado or 0)) for imp in imps), Decimal("0"))
            valor = valor_itens if valor_itens > 0 else valor_documento
        else:
            valor = valor_documento
        total += valor
        linhas.append({
            "codigo": str(doc.codigo or ""),
            "documento": str(doc.numero_documento or doc.codigo or "—"),
            "data": doc.data_emissao.strftime("%d/%m/%Y") if doc.data_emissao else "—",
            "fornecedor": str(doc.favorecido_nome or doc.favorecido or "Não informado"),
            "descricao": str(doc.descricao or ""),
            "acao": acao,
            "valor_documento": float(valor_documento),
            "valor_considerado": float(valor),
            "fonte_valor": "itens de liquidação da API" if fase == FASE_LIQUIDACAO and valor != valor_documento else "documento importado da API",
        })
    return jsonify({
        "campus": c["nome"], "ano": ano, "fase": fase_txt, "categoria": categoria,
        "documentos": linhas, "quantidade": len(linhas), "total": float(total),
        "observacao": "Pago pode superar a liquidação do exercício quando inclui pagamentos de Restos a Pagar de exercícios anteriores."
    })


@dashboard_bp.get("/api/execucao-orcamento/empenhos")
def api_execucao_orcamento_empenhos():
    """Detalha a ação pelo mesmo conceito do fechamento anual: fluxo de empenho.

    A tabela de execução é fluxo mensal. Portanto, o clique na ação não pode
    somar o valor vigente dos NEs em Documento, pois isso mistura estoque atual
    com execução do exercício. O detalhe abaixo soma os movimentos de inclusão,
    reforço, anulação, cancelamento, estorno e redução ocorridos no ano.
    """
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    ano = int(request.args.get("ano", 2026))
    categoria = (request.args.get("categoria") or "").strip()
    if not categoria:
        return jsonify({"erro": "Categoria (Ação) não informada."}), 400

    inicio = date(ano, 1, 1)
    fim = date(ano, 12, 31)

    docs = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
        Documento.acao == categoria,
    ).all()
    docs_por_codigo = {str(d.codigo): d for d in docs}
    docs_por_resumido = {str(d.numero_documento): d for d in docs if d.numero_documento}

    def numero_ne_exibicao(doc, codigo_fallback="", ano_ref=None):
        """Exibe o NE no padrão AAAANExxxxxx, mesmo quando a API armazenou só o sufixo."""
        candidatos = [
            str(getattr(doc, "numero_documento", "") or "").strip(),
            str(getattr(doc, "codigo", "") or "").strip(),
            str(codigo_fallback or "").strip(),
        ]
        # Preferir um identificador que já contenha o padrão AAAANE.
        for candidato in candidatos:
            match = re.search(r"(\\d{4}NE\\d+)", candidato.upper())
            if match:
                return match.group(1)
            # Código SIAFI completo: UG + gestão + AAAANE + sequência.
            convertido = codigo_empenho_exibicao(candidato)
            if re.match(r"^\\d{4}NE\\d+$", convertido.upper()):
                return convertido.upper()
        # Em algumas importações, numero_documento/empenho_codigo veio apenas
        # como número sequencial (ex.: 9). Reconstruir o padrão oficial.
        for candidato in candidatos:
            if candidato.isdigit():
                ano_ne = str(ano_ref or ano)
                return f"{ano_ne}NE{int(candidato):06d}"
        return candidatos[0] or candidatos[1] or candidatos[2]

    def sinal_operacao(op):
        texto = str(op or "").upper()
        if texto in ("INCLUSAO", "EMISSAO", "REFORCO", "INCLUSAO/REFORCO") or "REFORCO" in texto:
            return 1
        if any(t in texto for t in ("ANUL", "CANCEL", "ESTORNO", "REDUCAO", "REDUÇÃO")):
            return -1
        return 0

    movimentos = EmpenhoMovimento.query.filter(
        EmpenhoMovimento.ug == str(c["ug"]),
        EmpenhoMovimento.gestao == str(c["gestao"]),
        EmpenhoMovimento.data_operacao >= inicio,
        EmpenhoMovimento.data_operacao <= fim,
    ).order_by(EmpenhoMovimento.data_operacao, EmpenhoMovimento.empenho_codigo).all()

    consolidados = {}
    for mov in movimentos:
        codigo = str(mov.empenho_codigo or "")
        emp = docs_por_codigo.get(codigo) or docs_por_resumido.get(codigo)
        if emp is None:
            continue
        sinal = sinal_operacao(mov.operacao)
        if not sinal:
            continue
        item = consolidados.setdefault(codigo, {
            "data": mov.data_operacao, "valor": Decimal("0"), "emp": emp,
            "divergencia": False,
        })
        item["valor"] += Decimal(mov.valor or 0) * sinal
        item["divergencia"] = item["divergencia"] or bool(mov.divergente)
        if mov.data_operacao < item["data"]:
            item["data"] = mov.data_operacao

    empenhos = []
    codigos_incluidos = set()
    for codigo, item in consolidados.items():
        valor = item["valor"].quantize(Decimal("0.01"))
        if abs(valor) < Decimal("0.005"):
            continue
        d = item["emp"]
        codigos_incluidos.add(str(d.codigo))
        empenhos.append({
            "empenho": numero_ne_exibicao(item["emp"], codigo, item["data"].year if item["data"] else ano),
            "data": item["data"].strftime("%d/%m/%Y") if item["data"] else "",
            "fornecedor": d.favorecido_nome or d.favorecido or "Não informado",
            "contrato": d.contrato or "",
            "natureza": d.natureza_despesa or d.elemento_despesa or "Não informado",
            "valor": valor,
            "valor_atual": money(d.valor),
            "divergencia": item["divergencia"],
            "origem_valor": "movimentos do exercício",
        })

    # Complementa a listagem com empenhos emitidos no exercício que não têm
    # movimento correspondente importado/relacionado. Sem esse fallback, a
    # janela mostra apenas NEs com EmpenhoMovimento e omite empenhos válidos.
    # O valor do documento é mostrado como valor vigente; não é somado ao
    # total de fluxo oficial para evitar misturar estoque e execução anual.
    for d in docs:
        codigo = str(d.codigo or "")
        if codigo in codigos_incluidos:
            continue
        if not d.data_emissao or not (inicio <= d.data_emissao <= fim):
            continue
        empenhos.append({
            "empenho": numero_ne_exibicao(d, d.codigo, d.data_emissao.year if d.data_emissao else ano),
            "data": d.data_emissao.strftime("%d/%m/%Y"),
            "fornecedor": d.favorecido_nome or d.favorecido or "Não informado",
            "contrato": d.contrato or "",
            "natureza": d.natureza_despesa or d.elemento_despesa or "Não informado",
            "valor": money(d.valor or 0),
            "valor_atual": money(d.valor or 0),
            "divergencia": True,
            "origem_valor": "documento de empenho; movimento não localizado",
        })

    empenhos.sort(key=lambda x: (x["data"], x["empenho"]))
    total_detalhamento = sum((Decimal(x["valor"]) for x in empenhos), Decimal("0"))

    # Total oficial da mesma ação, no mesmo exercício, usado pela tabela.
    total_portal = sum((Decimal(r.empenhado or 0) for r in _execucao_rows_por_periodo(
        c["ug"], c["gestao"], f"{ano:04d}-01", f"{ano:04d}-12"
    ) if str(r.acao or "").strip() == categoria), Decimal("0"))
    diferenca = total_detalhamento - total_portal

    return jsonify({
        "campus": c["nome"], "ano": ano, "categoria": categoria,
        "categoria_curta": simplificar_acao(categoria),
        "empenhos": empenhos,
        "total": total_portal,
        "total_portal": total_portal,
        "total_detalhamento": total_detalhamento,
        "diferenca_portal": diferenca,
        "reconciliado": abs(diferenca) <= Decimal("0.01"),
        "conceito": "fluxo de execução no exercício",
        "observacao_detalhamento": "A lista inclui empenhos com movimento do exercício e complementa com documentos emitidos no exercício sem movimento localizado. Para estes últimos, valor é o valor vigente do documento, não fluxo anual.",
        "quantidade_empenhos": len(empenhos),
    })



@dashboard_bp.get("/configuracoes/contratos")
def configuracoes_contratos():
    return render_template("dashboard/configuracoes_contratos.html", unidades=UNIDADES)


_PALETA_CORES_CONTRATOS = ['#DCEAFE', '#FCE7D6', '#DDF3E4', '#F3E2F8', '#FFF1C7', '#DDEFF0', '#F8DFE3', '#E6E8FA', '#E8F0D5', '#FCE8D5', '#D9EAF7', '#F4E4D7', '#DDEDEB', '#F1E3EC', '#E7E9D8', '#E2E2F2']

def _cores_contratos_com_padrao(contratos):
    """Aplica cores distintas aos contratos ainda com a cor neutra legada."""
    alterou = False
    contratos_ordenados = sorted(contratos, key=lambda item: (item.codigo or "").casefold())
    for indice, contrato in enumerate(contratos_ordenados):
        if not contrato.cor or str(contrato.cor).lower() == "#e4eee8":
            contrato.cor = _PALETA_CORES_CONTRATOS[indice % len(_PALETA_CORES_CONTRATOS)]
            alterou = True
    if alterou:
        db.session.commit()
    return {item.codigo: (item.cor or _PALETA_CORES_CONTRATOS[i % len(_PALETA_CORES_CONTRATOS)])
            for i, item in enumerate(contratos_ordenados)}

def _sincronizar_empenhos_fornecedores_contrato(c, contrato_id=None, fornecedor_codigo=None):
    """Vincula automaticamente os empenhos importados dos fornecedores associados.

    A comparação considera código do favorecido (com ou sem pontuação) e nome
    normalizado, pois o Portal da Transparência pode devolver o identificador e
    a razão social em formatos diferentes. Vínculos já atribuídos a outro
    contrato são preservados; a restrição única impede duplicidade.
    """
    if not c:
        return 0

    q = VinculoFornecedorContrato.query.filter_by(
        ug=str(c["ug"]), gestao=str(c["gestao"])
    )
    if contrato_id:
        q = q.filter_by(contrato_id=int(contrato_id))
    if fornecedor_codigo:
        q = q.filter_by(fornecedor_codigo=str(fornecedor_codigo))
    fornecedores = q.all()
    if not fornecedores:
        return 0

    documentos = Documento.query.filter_by(
        ug=str(c["ug"]), gestao=str(c["gestao"]), fase=FASE_EMPENHO
    ).all()
    # Carrega uma vez os vínculos existentes para evitar consultas repetidas e
    # para nunca transferir automaticamente um empenho já classificado.
    existentes = {
        str(v.empenho_codigo): v
        for v in ContratoEmpenho.query.filter_by(
            ug=str(c["ug"]), gestao=str(c["gestao"])
        ).all()
    }
    adicionados = 0
    for vinculo in fornecedores:
        for doc in documentos:
            codigo_doc = str(doc.favorecido or "").strip()
            nome_doc = str(doc.favorecido_nome or "").strip()
            if not _fornecedor_compativel(
                vinculo.fornecedor_nome, nome_doc,
                vinculo.fornecedor_codigo, codigo_doc
            ):
                continue

            codigo_empenho = str(doc.codigo)
            existente = existentes.get(codigo_empenho)
            if existente:
                # Não sobrescreve associações manuais nem duplica o mesmo NE.
                continue
            novo = ContratoEmpenho(
                ug=str(c["ug"]), gestao=str(c["gestao"]),
                contrato_id=vinculo.contrato_id,
                empenho_codigo=codigo_empenho,
                fornecedor_codigo=str(vinculo.fornecedor_codigo),
            )
            db.session.add(novo)
            existentes[codigo_empenho] = novo
            adicionados += 1

    if adicionados:
        db.session.commit()
    return adicionados


def _referencia_media_ultimos_12_meses(c, contrato_id, hoje=None):
    """Média dos 12 meses completos anteriores; meses sem lançamento contam como zero."""
    hoje = hoje or date.today()
    indice_inicio = hoje.year * 12 + (hoje.month - 1) - 12
    ano_inicio, mes_zero = divmod(indice_inicio, 12)
    mes_inicio = mes_zero + 1
    chaves = [((ano_inicio + (mes_inicio - 1 + i) // 12), ((mes_inicio - 1 + i) % 12) + 1) for i in range(12)]
    registros = FaturaCadastro.query.filter_by(
        ug=str(c["ug"]), gestao=str(c["gestao"]), categoria_id=contrato_id
    ).filter(FaturaCadastro.ano.in_([a for a, _ in chaves])).all()
    totais = {}
    for reg in registros:
        chave = (int(reg.ano), int(reg.mes))
        if chave in chaves:
            totais[chave] = totais.get(chave, Decimal("0")) + Decimal(str(reg.valor or 0))
    # O denominador é sempre 12, mesmo quando há meses sem lançamento.
    soma = sum((totais.get(chave, Decimal("0")) for chave in chaves), Decimal("0"))
    media = (soma / Decimal("12")).quantize(Decimal("0.01"))
    return media, 12


@dashboard_bp.get("/api/configuracoes/contratos")
def api_configuracoes_contratos():
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    contratos = ContratoGerencial.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(ContratoGerencial.codigo).all()
    _sincronizar_empenhos_fornecedores_contrato(c)
    cores_contratos = _cores_contratos_com_padrao(contratos)
    # Monta o catálogo de fornecedores antes dos vínculos para recuperar o nome
    # mesmo em associações antigas cujo campo fornecedor_nome esteja vazio.
    empenhos = Documento.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), fase=FASE_EMPENHO).all()
    fornecedores = {}
    for d in empenhos:
        codigo = str(d.favorecido or d.favorecido_nome or "").strip()
        nome = str(d.favorecido_nome or d.favorecido or "Não informado").strip()
        if codigo:
            atual = fornecedores.get(codigo)
            # Prioriza o registro que efetivamente contém a razão/nome do favorecido.
            if not atual or (not atual["nome"] and nome) or (atual["nome"] == codigo and nome != codigo):
                fornecedores[codigo] = {"codigo": codigo, "nome": nome}

    vinculos = VinculoFornecedorContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all()
    vinculos_json = []
    for v in vinculos:
        fornecedor = fornecedores.get(str(v.fornecedor_codigo), {})
        nome = str(v.fornecedor_nome or fornecedor.get("nome") or v.fornecedor_codigo).strip()
        vinculos_json.append({
            "id": v.id,
            "fornecedor_codigo": v.fornecedor_codigo,
            "fornecedor_nome": nome,
            "contrato_id": v.contrato_id,
            "contrato_codigo": v.contrato.codigo,
        })

    docs_por_codigo = {str(d.codigo): d for d in empenhos}
    empenhos_json = []
    for v in ContratoEmpenho.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all():
        doc = docs_por_codigo.get(str(v.empenho_codigo))
        if not doc:
            continue
        empenhos_json.append({"id": v.id, "contrato_id": v.contrato_id, "empenho_codigo": str(doc.codigo),
            "numero": str(doc.numero_documento or codigo_empenho_exibicao(doc.codigo)),
            "fornecedor_codigo": str(doc.favorecido or v.fornecedor_codigo or ""),
            "fornecedor_nome": str(doc.favorecido_nome or doc.favorecido or "Não informado"),
            "data": doc.data_emissao.isoformat() if doc.data_emissao else "", "valor": money(doc.valor)})
    referencias = ContratoValorReferencia.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all()
    refs_json = [{"id": r.id, "contrato_id": r.contrato_id, "exercicio": r.exercicio, "criterio": r.criterio,
        "valor": money(r.valor), "meses_considerados": r.meses_considerados} for r in referencias]
    # Padrão automático para contratos sem referência manual: média dos últimos
    # 12 meses completos com lançamentos reais; meses sem fatura não entram no divisor.
    exercicio_atual = date.today().year
    contratos_com_referencia_atual = {int(r.contrato_id) for r in referencias if int(r.exercicio) == exercicio_atual}
    for contrato in contratos:
        if contrato.id in contratos_com_referencia_atual:
            continue
        valor_padrao, meses_padrao = _referencia_media_ultimos_12_meses(c, contrato.id)
        criterio_padrao = "media_12_meses"
        # Se não houver meses suficientes no intervalo móvel dos últimos 12 meses,
        # usa a última fatura real do contrato como fallback para não deixar a
        # projeção anual sem referência (ex.: contratos com execução sazonal).
        if valor_padrao is None or valor_padrao <= 0:
            ultima_fatura = FaturaCadastro.query.filter_by(
                ug=str(c["ug"]), gestao=str(c["gestao"]), categoria_id=contrato.id
            ).filter(FaturaCadastro.valor > 0).order_by(
                FaturaCadastro.ano.desc(), FaturaCadastro.mes.desc(), FaturaCadastro.id.desc()
            ).first()
            if ultima_fatura:
                valor_padrao = Decimal(str(ultima_fatura.valor or 0)).quantize(Decimal("0.01"))
                meses_padrao = 1
                criterio_padrao = "ultima_fatura"
        if valor_padrao is not None and valor_padrao > 0:
            refs_json.append({"id": None, "contrato_id": contrato.id, "exercicio": exercicio_atual,
                "criterio": criterio_padrao, "valor": money(valor_padrao),
                "meses_considerados": meses_padrao, "automatico": True})
    # O catálogo de tipos é persistente e gerenciado explicitamente pelo usuário.
    # Não recriar automaticamente tipos excluídos: isso fazia o item reaparecer
    # sempre que a tela fosse recarregada ou o modal fosse reaberto.
    tipos_cadastrados = TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(TipoContrato.ordem, TipoContrato.nome).all()
    tipos = [x.nome for x in tipos_cadastrados]
    exercicio = request.args.get("ano", type=int)
    vigencias = {}
    if exercicio:
        vigencias = {v.contrato_id: bool(v.ativo) for v in ContratoExercicio.query.join(Categoria, ContratoExercicio.contrato_id == Categoria.id).filter(Categoria.ug == str(c["ug"]), Categoria.gestao == str(c["gestao"]), ContratoExercicio.exercicio == exercicio).all()}
    faturas_no_ano = set()
    if exercicio:
        faturas_no_ano = {x[0] for x in db.session.query(FaturaCadastro.categoria_id).filter(FaturaCadastro.ug == str(c["ug"]), FaturaCadastro.gestao == str(c["gestao"]), FaturaCadastro.ano == exercicio, FaturaCadastro.categoria_id.isnot(None)).distinct().all()}
    contratos_json = [{"id": x.id, "codigo": x.codigo, "descricao": x.descricao,
                       "numero_contrato": x.numero_contrato, "tipo_contrato": x.tipo_contrato,
                       "natureza_despesa": x.natureza_despesa or "",
                       "acao_orcamentaria": x.acao_orcamentaria or "",
                       "mes_renovacao": x.mes_renovacao, "reajuste_percentual": float(x.reajuste_percentual or 5), "cor": cores_contratos.get(x.codigo, "#DCEAFE"),
                       "ativo_exercicio": vigencias.get(x.id, True), "ordem_tipo": next((t.ordem for t in tipos_cadastrados if t.nome == x.tipo_contrato), 0)}
                      for x in contratos if not (request.args.get("filtrar_vigencia") == "1" and exercicio) or vigencias.get(x.id, True) or x.id in faturas_no_ano]
    acoes_orcamentarias = [str(x[0]).strip() for x in db.session.query(Orcamento.categoria).filter(
        Orcamento.ug == str(c["ug"]), Orcamento.gestao == str(c["gestao"]),
        Orcamento.categoria.isnot(None)
    ).distinct().order_by(Orcamento.categoria).all() if str(x[0] or "").strip()]
    return jsonify({
        "acoes_orcamentarias": acoes_orcamentarias,
        "tipos_contrato": tipos,
        "tipos_contrato_detalhes": [{"id": x.id, "nome": x.nome, "ordem": x.ordem} for x in tipos_cadastrados],
        "contratos": contratos_json,
        "vinculos": vinculos_json, "fornecedores": sorted(fornecedores.values(), key=lambda x: x["nome"].casefold()),
        "empenhos": empenhos_json, "referencias": refs_json,
    })


@dashboard_bp.post("/api/configuracoes/tipos-contrato")
def api_criar_tipo_contrato():
    c = campus_selecionado()
    data = request.get_json(silent=True) or {}
    nome = " ".join(str(data.get("nome") or "").strip().split())
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    if not nome:
        return jsonify({"erro": "Informe o nome do novo tipo de contrato."}), 400
    if len(nome) > 80:
        return jsonify({"erro": "O tipo de contrato deve ter até 80 caracteres."}), 400
    existente = TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), nome=nome).first()
    if existente:
        return jsonify({"erro": "Já existe um tipo de contrato com esse nome."}), 409
    ultima_ordem = db.session.query(func.max(TipoContrato.ordem)).filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).scalar() or 0
    existente = TipoContrato(ug=str(c["ug"]), gestao=str(c["gestao"]), nome=nome, ordem=ultima_ordem + 1)
    db.session.add(existente)
    db.session.commit()
    tipos = [x.nome for x in TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(TipoContrato.ordem, TipoContrato.nome).all()]
    detalhes = [{"id": x.id, "nome": x.nome} for x in TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(TipoContrato.ordem, TipoContrato.nome).all()]
    return jsonify({"ok": True, "nome": nome, "tipos_contrato": tipos, "tipos_contrato_detalhes": detalhes}), 201


@dashboard_bp.put("/api/configuracoes/tipos-contrato/<int:tipo_id>")
def api_atualizar_tipo_contrato(tipo_id):
    c = campus_selecionado()
    data = request.get_json(silent=True) or {}
    nome = " ".join(str(data.get("nome") or "").strip().split())
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    if not nome or len(nome) > 80:
        return jsonify({"erro": "Informe um nome com até 80 caracteres."}), 400
    tipo = TipoContrato.query.filter_by(id=tipo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not tipo:
        return jsonify({"erro": "Tipo de contrato não encontrado para este campus."}), 404
    duplicado = TipoContrato.query.filter(TipoContrato.ug == str(c["ug"]), TipoContrato.gestao == str(c["gestao"]), TipoContrato.nome == nome, TipoContrato.id != tipo_id).first()
    if duplicado:
        return jsonify({"erro": "Já existe outro tipo com esse nome."}), 409
    nome_anterior = tipo.nome
    tipo.nome = nome
    # Atualiza os contratos que já utilizavam a classificação renomeada.
    ContratoGerencial.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), tipo_contrato=nome_anterior).update({"tipo_contrato": nome}, synchronize_session=False)
    db.session.commit()
    tipos = [x.nome for x in TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(TipoContrato.ordem, TipoContrato.nome).all()]
    detalhes = [{"id": x.id, "nome": x.nome} for x in TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(TipoContrato.ordem, TipoContrato.nome).all()]
    return jsonify({"ok": True, "nome": nome, "tipos_contrato": tipos, "tipos_contrato_detalhes": detalhes})


@dashboard_bp.delete("/api/configuracoes/tipos-contrato/<int:tipo_id>")
def api_excluir_tipo_contrato(tipo_id):
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    tipo = TipoContrato.query.filter_by(id=tipo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not tipo:
        return jsonify({"erro": "Tipo de contrato não encontrado para este campus."}), 404
    em_uso = ContratoGerencial.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), tipo_contrato=tipo.nome).count()
    if em_uso:
        return jsonify({"erro": f'Não é possível excluir: este tipo está associado a {em_uso} contrato(s). Altere o tipo desses contratos antes de excluir.'}), 409
    db.session.delete(tipo)
    db.session.commit()
    tipos = [x.nome for x in TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(TipoContrato.ordem, TipoContrato.nome).all()]
    detalhes = [{"id": x.id, "nome": x.nome} for x in TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(TipoContrato.ordem, TipoContrato.nome).all()]
    return jsonify({"ok": True, "tipos_contrato": tipos, "tipos_contrato_detalhes": detalhes})


@dashboard_bp.put("/api/configuracoes/tipos-contrato/ordem")
def api_reordenar_tipos_contrato():
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    ids = data.get("ids") or []
    if not c or not isinstance(ids, list): return jsonify({"erro": "Lista de tipos inválida."}), 400
    tipos = TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all()
    mapa = {x.id: x for x in tipos}
    try: ids = [int(x) for x in ids]
    except (TypeError, ValueError): return jsonify({"erro": "Identificadores inválidos."}), 400
    if len(ids) != len(mapa) or set(ids) != set(mapa): return jsonify({"erro": "A ordem deve conter todos os tipos cadastrados exatamente uma vez."}), 400
    for pos, tipo_id in enumerate(ids, 1): mapa[tipo_id].ordem = pos
    db.session.commit()
    ordenados = TipoContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(TipoContrato.ordem, TipoContrato.nome).all()
    return jsonify({"ok": True, "tipos_contrato": [x.nome for x in ordenados], "tipos_contrato_detalhes": [{"id": x.id, "nome": x.nome, "ordem": x.ordem} for x in ordenados]})


@dashboard_bp.put("/api/configuracoes/contratos/<int:contrato_id>/vigencia")
def api_atualizar_vigencia_contrato(contrato_id):
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    contrato = ContratoGerencial.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not contrato: return jsonify({"erro": "Contrato não encontrado."}), 404
    try: exercicio = int(data.get("exercicio"))
    except (TypeError, ValueError): return jsonify({"erro": "Informe um exercício válido."}), 400
    if not 2000 <= exercicio <= 2100: return jsonify({"erro": "Exercício fora do intervalo permitido."}), 400
    ativo = bool(data.get("ativo"))
    if not ativo:
        quantidade_faturas = FaturaCadastro.query.filter_by(
            ug=str(c["ug"]), gestao=str(c["gestao"]), categoria_id=contrato.id, ano=exercicio
        ).count()
        if quantidade_faturas:
            return jsonify({"erro": f"Não é possível desativar em {exercicio}: existem {quantidade_faturas} fatura(s) cadastrada(s) neste contrato."}), 409
    reg = ContratoExercicio.query.filter_by(contrato_id=contrato.id, exercicio=exercicio).first()
    if not reg:
        reg = ContratoExercicio(contrato_id=contrato.id, exercicio=exercicio); db.session.add(reg)
    reg.ativo = ativo; db.session.commit()
    return jsonify({"ok": True, "contrato_id": contrato.id, "exercicio": exercicio, "ativo": ativo})


@dashboard_bp.get("/api/configuracoes/contratos/<int:contrato_id>/exclusao-preview")
def api_preview_exclusao_contrato(contrato_id):
    c = campus_selecionado(); contrato = ContratoGerencial.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not contrato: return jsonify({"erro": "Contrato não encontrado."}), 404
    faturas = FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), categoria_id=contrato.id).order_by(FaturaCadastro.ano.desc(), FaturaCadastro.mes.desc(), FaturaCadastro.id.desc()).all()
    return jsonify({"contrato": contrato.codigo, "quantidade": len(faturas), "faturas": [{"id": f.id, "processo": f.processo, "ano": f.ano, "mes": f.mes, "fornecedor": f.fornecedor, "valor": money(f.valor)} for f in faturas]})


@dashboard_bp.post("/api/configuracoes/contratos/<int:contrato_id>/transferir-e-excluir")
def api_transferir_e_excluir_contrato(contrato_id):
    """Transfere todas as faturas e exclui o contrato de origem em uma única transação."""
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    if not c:
        return jsonify({"erro": "Campus não identificado."}), 400
    try:
        destino_id = int(data.get("destino_id"))
    except (TypeError, ValueError):
        destino_id = 0
    try:
        origem = ContratoGerencial.query.filter_by(
            id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])
        ).with_for_update().first()
        destino = ContratoGerencial.query.filter_by(
            id=destino_id, ug=str(c["ug"]), gestao=str(c["gestao"])
        ).first()
        if not origem or not destino or origem.id == destino.id:
            return jsonify({"erro": "Selecione um contrato de destino válido e diferente do contrato de origem."}), 400

        faturas = FaturaCadastro.query.filter_by(
            ug=str(c["ug"]), gestao=str(c["gestao"]), categoria_id=origem.id
        )
        quantidade = faturas.count()
        transferidas = faturas.update({"categoria_id": destino.id}, synchronize_session=False)

        # Remove metadados dependentes do contrato. Os registros financeiros permanecem preservados.
        VinculoFornecedorContrato.query.filter_by(contrato_id=origem.id).delete(synchronize_session=False)
        ContratoEmpenho.query.filter_by(contrato_id=origem.id).delete(synchronize_session=False)
        ContratoValorReferencia.query.filter_by(contrato_id=origem.id).delete(synchronize_session=False)
        ContratoExercicio.query.filter_by(contrato_id=origem.id).delete(synchronize_session=False)
        db.session.delete(origem)
        db.session.commit()
        return jsonify({"ok": True, "quantidade_transferida": transferidas,
                        "quantidade_analisada": quantidade, "contrato_destino": destino.codigo,
                        "contrato_excluido": True})
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Falha na transferência e exclusão do contrato %s", contrato_id)
        return jsonify({"erro": "Não foi possível concluir a transferência e exclusão. Nenhuma alteração foi confirmada."}), 500


@dashboard_bp.post("/api/configuracoes/contratos/<int:contrato_id>/transferir-faturas")
def api_transferir_faturas_contrato(contrato_id):
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    origem = ContratoGerencial.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    try: destino_id = int(data.get("destino_id"))
    except (TypeError, ValueError): destino_id = 0
    destino = ContratoGerencial.query.filter_by(id=destino_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not origem or not destino or origem.id == destino.id: return jsonify({"erro": "Selecione um contrato de destino diferente do contrato atual."}), 400
    atualizadas = FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), categoria_id=origem.id).update({"categoria_id": destino.id}, synchronize_session=False)
    db.session.commit()
    return jsonify({"ok": True, "quantidade_transferida": atualizadas, "contrato_destino": destino.codigo})


@dashboard_bp.post("/api/configuracoes/contratos")
def api_criar_contrato_gerencial():
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    codigo = str(data.get("codigo") or "").strip(); descricao = str(data.get("descricao") or "").strip()
    numero_contrato = str(data.get("numero_contrato") or "").strip()
    tipo_contrato = str(data.get("tipo_contrato") or "").strip()
    mes_renovacao = data.get("mes_renovacao")
    try: mes_renovacao = int(mes_renovacao) if mes_renovacao not in (None, "") else None
    except (TypeError, ValueError): return jsonify({"erro": "Mês de renovação inválido."}), 400
    if mes_renovacao is not None and not 1 <= mes_renovacao <= 12: return jsonify({"erro": "Mês de renovação deve estar entre janeiro e dezembro."}), 400
    if len(tipo_contrato) > 80:
        return jsonify({"erro": "O tipo de contrato deve ter até 80 caracteres."}), 400
    if not c or not codigo: return jsonify({"erro": "Informe um código de contrato e um campus válido."}), 400
    existente = ContratoGerencial.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), codigo=codigo).first()
    if existente: return jsonify({"erro": "Esse código de contrato já está cadastrado."}), 409
    existentes = ContratoGerencial.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(ContratoGerencial.codigo).all()
    _cores_contratos_com_padrao(existentes)
    usadas = {str(x.cor).lower() for x in existentes if x.cor}
    cor_padrao = next((cor for cor in _PALETA_CORES_CONTRATOS if cor.lower() not in usadas),
                      _PALETA_CORES_CONTRATOS[len(existentes) % len(_PALETA_CORES_CONTRATOS)])
    item = ContratoGerencial(ug=str(c["ug"]), gestao=str(c["gestao"]), codigo=codigo,
        descricao=descricao or None, numero_contrato=numero_contrato or None,
        tipo_contrato=tipo_contrato or None, cor=cor_padrao, mes_renovacao=mes_renovacao,
        reajuste_percentual=Decimal(str(data.get("reajuste_percentual", 5) or 5)))
    db.session.add(item); db.session.commit()
    return jsonify({"ok": True, "id": item.id})


@dashboard_bp.put("/api/configuracoes/contratos/<int:contrato_id>")
def api_atualizar_contrato_gerencial(contrato_id):
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    item = ContratoGerencial.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not item: return jsonify({"erro": "Contrato não encontrado."}), 404
    if "cor" in data:
        cor = str(data.get("cor") or "").strip()
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", cor):
            return jsonify({"erro": "Informe uma cor hexadecimal válida."}), 400
        item.cor = cor
    if "numero_contrato" in data:
        item.numero_contrato = str(data.get("numero_contrato") or "").strip() or None
    if "descricao" in data:
        item.descricao = str(data.get("descricao") or "").strip() or None
    if "mes_renovacao" in data:
        try: mes = int(data.get("mes_renovacao")) if data.get("mes_renovacao") not in (None, "") else None
        except (TypeError, ValueError): return jsonify({"erro": "Mês de renovação inválido."}), 400
        if mes is not None and not 1 <= mes <= 12: return jsonify({"erro": "Mês de renovação deve estar entre janeiro e dezembro."}), 400
        item.mes_renovacao = mes
    if "reajuste_percentual" in data:
        try: reajuste = Decimal(str(data.get("reajuste_percentual") or "5").replace(",", "."))
        except Exception: return jsonify({"erro": "Percentual de reajuste inválido."}), 400
        if not reajuste.is_finite() or reajuste < 0 or reajuste > 100:
            return jsonify({"erro": "O reajuste deve estar entre 0% e 100%."}), 400
        item.reajuste_percentual = reajuste
    if "tipo_contrato" in data:
        tipo = str(data.get("tipo_contrato") or "").strip()
        if len(tipo) > 80:
            return jsonify({"erro": "O tipo de contrato deve ter até 80 caracteres."}), 400
        item.tipo_contrato = tipo or None
    if "acao_orcamentaria" in data:
        acao = str(data.get("acao_orcamentaria") or "").strip()
        if len(acao) > 400:
            return jsonify({"erro": "A ação orçamentária deve ter até 400 caracteres."}), 400
        if acao:
            existe = Orcamento.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), categoria=acao).first()
            if not existe:
                return jsonify({"erro": "Selecione uma ação existente nos orçamentos cadastrados deste campus."}), 400
        item.acao_orcamentaria = acao or None
    db.session.commit()
    return jsonify({"ok": True, "id": item.id, "cor": item.cor,
                    "numero_contrato": item.numero_contrato, "tipo_contrato": item.tipo_contrato,
                    "natureza_despesa": item.natureza_despesa or "", "acao_orcamentaria": item.acao_orcamentaria or "", "mes_renovacao": item.mes_renovacao, "reajuste_percentual": float(item.reajuste_percentual or 5)})


@dashboard_bp.delete("/api/configuracoes/contratos/<int:contrato_id>")
def api_excluir_contrato_gerencial(contrato_id):
    c = campus_selecionado(); item = ContratoGerencial.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not item: return jsonify({"erro": "Contrato não encontrado."}), 404
    quantidade_faturas = FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), categoria_id=item.id).count()
    if quantidade_faturas:
        return jsonify({"erro": f"Este contrato possui {quantidade_faturas} fatura(s) vinculada(s). Consulte a prévia, transfira-as para outro contrato e tente excluir novamente.", "quantidade_faturas": quantidade_faturas}), 409
    VinculoFornecedorContrato.query.filter_by(contrato_id=item.id).delete(synchronize_session=False)
    ContratoEmpenho.query.filter_by(contrato_id=item.id).delete(synchronize_session=False)
    ContratoValorReferencia.query.filter_by(contrato_id=item.id).delete(synchronize_session=False)
    ContratoExercicio.query.filter_by(contrato_id=item.id).delete(synchronize_session=False)
    db.session.delete(item); db.session.commit(); return jsonify({"ok": True})


@dashboard_bp.post("/api/configuracoes/contratos/vinculos")
def api_criar_vinculo_fornecedor_contrato():
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    fornecedor = str(data.get("fornecedor_codigo") or "").strip()
    try: contrato_id = int(data.get("contrato_id"))
    except (TypeError, ValueError): contrato_id = 0
    if not c or not fornecedor or not contrato_id: return jsonify({"erro": "Selecione fornecedor e código de contrato."}), 400
    contrato = ContratoGerencial.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not contrato: return jsonify({"erro": "Código de contrato inválido."}), 404
    emp = Documento.query.filter(Documento.ug==str(c["ug"]), Documento.gestao==str(c["gestao"]), Documento.fase==FASE_EMPENHO, Documento.favorecido==fornecedor).first()
    nome = (emp.favorecido_nome or emp.favorecido) if emp else fornecedor
    existente = VinculoFornecedorContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), fornecedor_codigo=fornecedor, contrato_id=contrato_id).first()
    if existente: return jsonify({"erro": "Esse fornecedor já está associado a esse contrato."}), 409
    db.session.add(VinculoFornecedorContrato(ug=str(c["ug"]), gestao=str(c["gestao"]), fornecedor_codigo=fornecedor, fornecedor_nome=nome, contrato_id=contrato_id)); db.session.commit()
    empenhos_vinculados = _sincronizar_empenhos_fornecedores_contrato(c, contrato_id=contrato_id, fornecedor_codigo=fornecedor)
    return jsonify({"ok": True, "empenhos_vinculados": empenhos_vinculados})


@dashboard_bp.delete("/api/configuracoes/contratos/vinculos/<int:vinculo_id>")
def api_excluir_vinculo_fornecedor_contrato(vinculo_id):
    c = campus_selecionado(); item = VinculoFornecedorContrato.query.filter_by(id=vinculo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not item: return jsonify({"erro": "Vínculo não encontrado."}), 404
    if ContratoEmpenho.query.filter_by(contrato_id=item.contrato_id, fornecedor_codigo=item.fornecedor_codigo).first():
        return jsonify({"erro": "Existem empenhos vinculados a este fornecedor no contrato. Remova primeiro os vínculos dos empenhos."}), 409
    db.session.delete(item); db.session.commit(); return jsonify({"ok": True})


@dashboard_bp.get("/api/configuracoes/contratos/<int:contrato_id>/empenhos-disponiveis")
def api_empenhos_disponiveis_contrato(contrato_id):
    c = campus_selecionado(); fornecedor = str(request.args.get("fornecedor_codigo") or "").strip()
    contrato = Categoria.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not contrato: return jsonify({"erro": "Contrato não encontrado."}), 404
    if not fornecedor: return jsonify({"empenhos": []})
    fornecedor_vinculado = VinculoFornecedorContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), contrato_id=contrato.id, fornecedor_codigo=fornecedor).first()
    if not fornecedor_vinculado: return jsonify({"erro": "Fornecedor não vinculado ao contrato."}), 409
    ja_vinculados = {str(x.empenho_codigo) for x in ContratoEmpenho.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all()}
    docs = Documento.query.filter(Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]), Documento.fase == FASE_EMPENHO,
        or_(Documento.favorecido == fornecedor, Documento.favorecido_nome == fornecedor)).order_by(Documento.data_emissao.desc()).all()
    return jsonify({"empenhos": [{"empenho_codigo": str(d.codigo), "numero": str(d.numero_documento or codigo_empenho_exibicao(d.codigo)),
        "fornecedor_codigo": str(d.favorecido or ""), "fornecedor_nome": str(d.favorecido_nome or d.favorecido or "Não informado"),
        "data": d.data_emissao.isoformat() if d.data_emissao else "", "valor": money(d.valor)} for d in docs if str(d.codigo) not in ja_vinculados]})


@dashboard_bp.post("/api/configuracoes/contratos/empenhos")
def api_vincular_empenho_contrato():
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    try: contrato_id = int(data.get("contrato_id"))
    except (TypeError, ValueError): contrato_id = 0
    codigo = str(data.get("empenho_codigo") or "").strip()
    if not c or not contrato_id or not codigo: return jsonify({"erro": "Selecione o contrato e o empenho."}), 400
    contrato = Categoria.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    doc = Documento.query.filter_by(codigo=codigo, fase=FASE_EMPENHO, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not contrato or not doc: return jsonify({"erro": "Contrato ou empenho não encontrado para este campus."}), 404
    fornecedor = str(doc.favorecido or doc.favorecido_nome or "").strip()
    fornecedores_vinculados = {str(x.fornecedor_codigo) for x in VinculoFornecedorContrato.query.filter_by(contrato_id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).all()}
    if not fornecedores_vinculados or fornecedor not in fornecedores_vinculados:
        return jsonify({"erro": "O fornecedor deste empenho não está vinculado ao contrato. Associe primeiro o fornecedor correto."}), 409
    existente = ContratoEmpenho.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), empenho_codigo=codigo).first()
    if existente:
        if existente.contrato_id == contrato_id:
            return jsonify({"erro": "Este empenho já está vinculado ao contrato."}), 409
        return jsonify({"erro": "Este empenho já está vinculado a outro contrato."}), 409
    db.session.add(ContratoEmpenho(ug=str(c["ug"]), gestao=str(c["gestao"]), contrato_id=contrato_id, empenho_codigo=codigo, fornecedor_codigo=fornecedor))
    db.session.commit()
    return jsonify({"ok": True})


@dashboard_bp.delete("/api/configuracoes/contratos/empenhos/<int:vinculo_id>")
def api_desvincular_empenho_contrato(vinculo_id):
    c = campus_selecionado(); item = ContratoEmpenho.query.filter_by(id=vinculo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not item: return jsonify({"erro": "Vínculo de empenho não encontrado."}), 404
    if FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), empenho_codigo=item.empenho_codigo).first():
        return jsonify({"erro": "Este empenho já foi indicado em uma fatura. Altere a fatura antes de remover o vínculo."}), 409
    db.session.delete(item); db.session.commit(); return jsonify({"ok": True})


@dashboard_bp.post("/api/configuracoes/contratos/<int:contrato_id>/referencias")
def api_salvar_valor_referencia_contrato(contrato_id):
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    contrato = Categoria.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not contrato: return jsonify({"erro": "Contrato não encontrado."}), 404
    try: exercicio = int(data.get("exercicio")); criterio = str(data.get("criterio") or "").strip()
    except (TypeError, ValueError): return jsonify({"erro": "Informe um exercício válido."}), 400
    if not 2000 <= exercicio <= date.today().year + 10: return jsonify({"erro": "Exercício fora do intervalo permitido."}), 400
    if criterio not in {"media_12_meses", "ultima_fatura", "media_exercicio", "fixo"}: return jsonify({"erro": "Critério de referência inválido."}), 400
    meses_considerados = None
    if criterio == "fixo":
        bruto = str(data.get("valor") or "0").replace("R$", "").replace(" ", "")
        if "," in bruto: bruto = bruto.replace(".", "").replace(",", ".")
        try: valor = Decimal(bruto)
        except Exception: return jsonify({"erro": "Informe um valor fixo válido."}), 400
        if not valor.is_finite() or valor < 0: return jsonify({"erro": "O valor fixo não pode ser negativo."}), 400
    else:
        if criterio == "ultima_fatura":
            ultima = FaturaCadastro.query.filter_by(
                ug=str(c["ug"]), gestao=str(c["gestao"]), categoria_id=contrato.id
            ).order_by(FaturaCadastro.ano.desc(), FaturaCadastro.mes.desc(), FaturaCadastro.id.desc()).first()
            if not ultima:
                return jsonify({"erro": "Não há fatura real cadastrada para este contrato."}), 409
            valor = Decimal(str(ultima.valor or 0)).quantize(Decimal("0.01"))
            meses_considerados = 1
        elif criterio == "media_12_meses":
            valor, meses_considerados = _referencia_media_ultimos_12_meses(c, contrato.id)
        else:
            # A referência é cadastrada para o exercício informado, mas usa
            # exclusivamente os meses com valor positivo do exercício anterior.
            exercicio_base = exercicio - 1
            chaves = [(exercicio_base, m) for m in range(1, 13)]
            registros = FaturaCadastro.query.filter_by(
                ug=str(c["ug"]), gestao=str(c["gestao"]), categoria_id=contrato.id,
                ano=exercicio_base
            ).all()
            totais = {}
            for reg in registros:
                chave = (int(reg.ano), int(reg.mes))
                if chave in chaves:
                    totais[chave] = totais.get(chave, Decimal("0")) + Decimal(str(reg.valor or 0))
            valores = [totais[k] for k in chaves if totais.get(k, Decimal("0")) > 0]
            meses_considerados = len(valores)
            if not valores:
                return jsonify({"erro": f"Não há meses com valores registrados em {exercicio_base} para calcular a média."}), 409
            valor = (sum(valores, Decimal("0")) / Decimal(meses_considerados)).quantize(Decimal("0.01"))
    reg = ContratoValorReferencia.query.filter_by(contrato_id=contrato.id, exercicio=exercicio).first()
    if not reg:
        reg = ContratoValorReferencia(ug=str(c["ug"]), gestao=str(c["gestao"]), contrato_id=contrato.id, exercicio=exercicio, criterio=criterio, valor=valor, meses_considerados=meses_considerados)
        db.session.add(reg)
    else:
        reg.criterio=criterio; reg.valor=valor; reg.meses_considerados=meses_considerados
    db.session.commit()
    return jsonify({"ok": True, "exercicio": exercicio, "criterio": criterio, "valor": money(valor), "meses_considerados": meses_considerados})


@dashboard_bp.get("/painel-pagamentos")
def painel_pagamentos():
    """Dashboard analítico de pagamentos, independente da tabela operacional."""
    return render_template("dashboard/painel_pagamentos.html", unidades=UNIDADES, ano_atual=date.today().year)


@dashboard_bp.get("/pagamentos")
def pagamentos_contratos():
    """Painel de pagamentos por contrato e competência, com detalhamento clicável."""
    return render_template("dashboard/pagamentos.html", unidades=UNIDADES, ano_atual=date.today().year)


@dashboard_bp.get("/api/dashboard-pagamentos-orcamento")
def api_dashboard_pagamentos_orcamento():
    """Séries históricas de orçamento, empenhos e pagamentos usando somente dados locais."""
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    try:
        agrupamento = str(request.args.get("agrupamento", "mensal")).lower()
        if agrupamento not in ("mensal", "anual"):
            raise ValueError("Agrupamento inválido.")
        inicio = date.fromisoformat(request.args.get("inicio", f"{date.today().year}-01-01"))
        fim = date.fromisoformat(request.args.get("fim", f"{date.today().year}-12-31"))
        if inicio > fim:
            raise ValueError("A data inicial deve ser anterior à data final.")
    except (TypeError, ValueError):
        return jsonify({"erro": "Informe um período válido e um agrupamento mensal ou anual."}), 400

    origem = str(request.args.get("origem", "siafi")).strip().lower()
    if origem not in ("siafi", "faturas"):
        return jsonify({"erro": "Origem inválida."}), 400
    def lista_filtro(nome):
        valores = request.args.getlist(nome)
        if len(valores) == 1 and "," in valores[0]:
            valores = valores[0].split(",")
        return {str(v).strip().lower() for v in valores if str(v).strip()}
    contratos_filtro = lista_filtro("contrato")
    tipos_filtro = lista_filtro("tipo_orcamento")
    metricas_filtro = lista_filtro("metrica") or {"empenhado", "liquidado", "pago"}
    filtros_multiplos = request.args.get("filtros_multiplos") == "1"

    def tipo_orcamento(texto):
        # A chave do cruzamento passa a ser a ação orçamentária cadastrada,
        # preservando código e descrição exatamente como constam no orçamento.
        return str(texto or '').strip() or 'Não vinculada a uma ação' 

    def periodo(d):
        return d.strftime("%Y-%m") if agrupamento == "mensal" else d.strftime("%Y")

    ug, gestao = str(c["ug"]), str(c["gestao"])

    # A origem Faturas usa exclusivamente os lançamentos cadastrados, sem
    # misturar empenhos/liquidações/pagamentos importados do SIAFI.
    if origem == "faturas":
        registros = FaturaCadastro.query.filter(
            FaturaCadastro.ug == ug, FaturaCadastro.gestao == gestao,
            FaturaCadastro.ano >= inicio.year, FaturaCadastro.ano <= fim.year,
        ).all()
        codigos_empenho = {str(x.empenho_codigo) for x in registros if x.empenho_codigo}
        docs_empenho = Documento.query.filter(
            Documento.ug == ug, Documento.gestao == gestao,
            Documento.fase == FASE_EMPENHO,
            Documento.codigo.in_(codigos_empenho) if codigos_empenho else False,
        ).all() if codigos_empenho else []
        docs_por_codigo = {str(d.codigo): d for d in docs_empenho}
        contratos_cfg = Categoria.query.filter_by(ug=ug, gestao=gestao).all()
        acao_por_contrato = {str(x.codigo).strip(): (str(x.acao_orcamentaria or '').strip() or 'Não vinculada a uma ação') for x in contratos_cfg}
        acoes_disponiveis = set()
        contratos_disponiveis = set()
        acumulado_faturas = {}
        acumulado_por_acao = {}
        orcamentos_acao = {}
        for row in Orcamento.query.filter(Orcamento.ug == ug, Orcamento.gestao == gestao, Orcamento.ano >= inicio.year, Orcamento.ano <= fim.year).all():
            nome_acao = str(row.categoria or '').strip()
            if nome_acao:
                orcamentos_acao[nome_acao] = orcamentos_acao.get(nome_acao, Decimal('0')) + Decimal(str(row.valor or 0))
        def periodo_fatura(ano, mes):
            return f"{ano:04d}-{mes:02d}" if agrupamento == "mensal" else f"{ano:04d}"
        cursor = date(inicio.year, inicio.month, 1)
        periodos_faturas = []
        while cursor <= fim:
            chave = periodo_fatura(cursor.year, cursor.month)
            if chave not in periodos_faturas: periodos_faturas.append(chave)
            cursor = date(cursor.year + (cursor.month == 12), 1 if cursor.month == 12 else cursor.month + 1, 1) if agrupamento == "mensal" else date(cursor.year + 1, 1, 1)
        for fat in registros:
            mes = int(fat.mes or 1)
            try: data_ref = date(int(fat.ano), mes, 1)
            except (TypeError, ValueError): continue
            if data_ref < date(inicio.year, inicio.month, 1) or data_ref > date(fim.year, fim.month, 1): continue
            contrato = str(fat.contrato or "Sem contrato cadastrado").strip()
            doc_emp = docs_por_codigo.get(str(fat.empenho_codigo or ""))
            rubrica = acao_por_contrato.get(contrato) or ((doc_emp.acao if doc_emp else None) or (doc_emp.categoria_gerencial if doc_emp else None) or (doc_emp.plano_orcamentario if doc_emp else None)) or 'Não vinculada a uma ação'
            acao = str(rubrica).strip() or 'Não vinculada a uma ação'
            acoes_disponiveis.add(acao); contratos_disponiveis.add(contrato)
            if (filtros_multiplos and not tipos_filtro) or (tipos_filtro and acao.lower() not in tipos_filtro): continue
            if (filtros_multiplos and not contratos_filtro) or (contratos_filtro and contrato.lower() not in contratos_filtro): continue
            chave = periodo_fatura(int(fat.ano), mes)
            valor_fatura = Decimal(str(fat.valor or 0))
            acumulado_faturas[chave] = acumulado_faturas.get(chave, Decimal("0")) + valor_fatura
            acumulado_por_acao.setdefault(chave, {})[acao] = acumulado_por_acao.setdefault(chave, {}).get(acao, Decimal('0')) + valor_fatura
        dados_faturas = [{"periodo": k, "acoes": {a: {"despesa": round(float(acumulado_por_acao.get(k, {}).get(a, 0)), 2), "orcamento": round(float(orcamentos_acao.get(a, 0)), 2)} for a in acoes_disponiveis}} for k in periodos_faturas]
        total_faturas = round(sum(float(v) for v in acumulado_faturas.values()), 2)
        return jsonify({"campus": c["nome"], "origem": origem, "agrupamento": agrupamento,
            "inicio": inicio.isoformat(), "fim": fim.isoformat(), "periodos": dados_faturas,
            "tipos_orcamento": sorted(acoes_disponiveis), "acoes_orcamentarias": sorted(acoes_disponiveis), "contratos": sorted(contratos_disponiveis),
            "orcamentos_por_acao": {a: round(float(v), 2) for a, v in orcamentos_acao.items()},
            "totais": {"valor_total": total_faturas},
            "nota": "Origem Faturas: despesas agrupadas pela ação orçamentária configurada no contrato. O orçamento é a dotação cadastrada para a mesma ação; valores não classificados permanecem em 'Não vinculada a uma ação'."})

    anos = range(inicio.year, fim.year + 1)
    orc_rows = Orcamento.query.filter(
        Orcamento.ug == ug, Orcamento.gestao == gestao,
        Orcamento.ano >= inicio.year, Orcamento.ano <= fim.year
    ).all()
    alteracoes = AlteracaoRubrica.query.filter(
        AlteracaoRubrica.ug == ug, AlteracaoRubrica.gestao == gestao,
        AlteracaoRubrica.ano >= inicio.year, AlteracaoRubrica.ano <= fim.year
    ).all()
    orc_por_ano_tipo = {}
    for row in orc_rows:
        chave = (int(row.ano), tipo_orcamento(row.categoria))
        orc_por_ano_tipo[chave] = orc_por_ano_tipo.get(chave, Decimal("0")) + Decimal(str(row.valor or 0))
    for alt in alteracoes:
        origem, destino = tipo_orcamento(alt.rubrica_origem), tipo_orcamento(alt.rubrica_destino)
        valor = Decimal(str(alt.valor or 0)); ano = int(alt.ano)
        orc_por_ano_tipo[(ano, origem)] = orc_por_ano_tipo.get((ano, origem), Decimal("0")) - valor
        if alt.tipo != "centralizacao_reitoria":
            orc_por_ano_tipo[(ano, destino)] = orc_por_ano_tipo.get((ano, destino), Decimal("0")) + valor

    empenhos = Documento.query.filter(
        Documento.ug == ug, Documento.gestao == gestao, Documento.fase == FASE_EMPENHO,
        Documento.data_emissao >= inicio, Documento.data_emissao <= fim
    ).all()
    emp_map = {}
    for e in empenhos:
        if e.codigo: emp_map[str(e.codigo)] = e
        if e.numero_documento: emp_map[str(e.numero_documento)] = e

    vinc_emp = ContratoEmpenho.query.filter_by(ug=ug, gestao=gestao).all()
    contrato_por_empenho = {str(v.empenho_codigo): v.contrato_id for v in vinc_emp}
    contratos_cfg = ContratoGerencial.query.filter_by(ug=ug, gestao=gestao).all()
    contratos = {x.id: x.codigo for x in contratos_cfg}
    acao_por_contrato = {str(x.codigo).strip(): (str(x.acao_orcamentaria or '').strip() or 'Não vinculada a uma ação') for x in contratos_cfg}
    vinc_fornec = VinculoFornecedorContrato.query.filter_by(ug=ug, gestao=gestao).all()
    contratos_por_fornecedor = {}
    for v in vinc_fornec:
        contratos_por_fornecedor.setdefault(str(v.fornecedor_codigo), set()).add(v.contrato.codigo)

    def contrato_doc(doc, imp=None):
        cod_emp = str(imp.empenho_codigo) if imp else str(doc.codigo or doc.numero_documento or "")
        id_contrato = contrato_por_empenho.get(cod_emp)
        if id_contrato in contratos:
            return contratos[id_contrato]
        emp = doc if int(doc.fase) == FASE_EMPENHO else emp_map.get(cod_emp)
        fornecedor = str((emp.favorecido if emp else None) or doc.favorecido or "")
        vinculados = contratos_por_fornecedor.get(fornecedor, set())
        if len(vinculados) == 1:
            return next(iter(vinculados))
        return str((emp.contrato if emp else None) or doc.contrato or "Sem contrato cadastrado").strip()

    acumulado = {}
    def garantir(chave):
        return acumulado.setdefault(chave, {"orcamento": Decimal("0"), "empenhado": Decimal("0"), "liquidado": Decimal("0"), "pago": Decimal("0")})

    # Dotação anual por tipo. No agrupamento mensal ela é exibida como referência constante,
    # não como valor mensal novo, evitando somar a dotação doze vezes.
    periodos = []
    cursor = date(inicio.year, inicio.month, 1)
    while cursor <= fim:
        key = periodo(cursor)
        if key not in periodos: periodos.append(key)
        if agrupamento == "mensal":
            cursor = date(cursor.year + (cursor.month == 12), 1 if cursor.month == 12 else cursor.month + 1, 1)
        else:
            cursor = date(cursor.year + 1, 1, 1)
    tipos = sorted({tipo_orcamento(o.categoria) for o in orc_rows} | {tipo_orcamento(a.rubrica_origem) for a in alteracoes} | {"Outros"})
    for key in periodos:
        ano_ref = int(key[:4])
        for tipo in tipos:
            if (filtros_multiplos and not tipos_filtro) or (tipos_filtro and tipo.lower() not in tipos_filtro):
                continue
            # Dotação do exercício associada ao período; anual nos meses do mesmo exercício.
            garantir((key, tipo))["orcamento"] = max(Decimal("0"), orc_por_ano_tipo.get((ano_ref, tipo), Decimal("0")))

    for doc in empenhos:
        if not doc.data_emissao: continue
        contrato = contrato_doc(doc)
        tipo = tipo_orcamento(acao_por_contrato.get(contrato) or doc.acao or doc.categoria_gerencial or doc.plano_orcamentario)
        if (filtros_multiplos and not tipos_filtro) or (tipos_filtro and tipo.lower() not in tipos_filtro): continue
        if (filtros_multiplos and not contratos_filtro) or (contratos_filtro and contrato.lower() not in contratos_filtro): continue
        garantir((periodo(doc.data_emissao), tipo))["empenhado"] += Decimal(str(doc.valor or 0))

    pagamentos = Documento.query.filter(
        Documento.ug == ug, Documento.gestao == gestao,
        Documento.fase.in_([FASE_LIQUIDACAO, FASE_PAGAMENTO]),
        Documento.data_emissao >= inicio, Documento.data_emissao <= fim
    ).all()
    impactos_map = {}
    for fase in (FASE_LIQUIDACAO, FASE_PAGAMENTO):
        impactos_map.update({(fase, k): v for k, v in impactos_por_documentos([d for d in pagamentos if int(d.fase) == fase], fase).items()})
    for doc in pagamentos:
        if not doc.data_emissao: continue
        impactos_doc = impactos_map.get((int(doc.fase), str(doc.codigo)), [])
        for imp in impactos_doc:
            emp = emp_map.get(str(imp.empenho_codigo))
            contrato = contrato_doc(doc, imp)
            tipo = tipo_orcamento(acao_por_contrato.get(contrato) or (emp.acao if emp else None) or doc.acao or (emp.plano_orcamentario if emp else None))
            if (filtros_multiplos and not tipos_filtro) or (tipos_filtro and tipo.lower() not in tipos_filtro): continue
            if (filtros_multiplos and not contratos_filtro) or (contratos_filtro and contrato.lower() not in contratos_filtro): continue
            item = garantir((periodo(doc.data_emissao), tipo))
            if int(doc.fase) == FASE_LIQUIDACAO:
                item["liquidado"] += Decimal(str(imp.valor_liquidado or 0))
            else:
                item["pago"] += Decimal(str(imp.valor_pago or 0)) + Decimal(str(imp.valor_rp_pago or 0))

    dados = []
    for key in periodos:
        linha = {"periodo": key, "tipos": {}}
        for tipo in tipos:
            if tipos_filtro and tipo.lower() not in tipos_filtro: continue
            v = acumulado.get((key, tipo), {})
            linha["tipos"][tipo] = {k: round(float(v.get(k, 0)), 2) for k in ("orcamento", "empenhado", "liquidado", "pago")}
        dados.append(linha)
    totais = {k: round(sum(float(v.get(k, 0)) for v in acumulado.values()), 2) for k in ("empenhado", "liquidado", "pago")}
    # Dotação total é somada uma vez por exercício/tipo, não uma vez por mês.
    totais["orcamento"] = round(sum(float(v) for v in orc_por_ano_tipo.values()), 2)
    return jsonify({"campus": c["nome"], "agrupamento": agrupamento, "inicio": inicio.isoformat(), "fim": fim.isoformat(),
        "origem": origem, "periodos": dados, "tipos_orcamento": tipos, "contratos": sorted(set(contratos.values())), "totais": totais,
        "origem": origem, "nota": "Dados da base local SIAFI. Orçamento é dotação anual atualizada; empenhado vem dos documentos de empenho; liquidado e pago vêm dos impactos dos documentos correspondentes. Contratos seguem vínculo explícito, vínculo único de fornecedor e, por último, campo legado do empenho."})

@dashboard_bp.get("/api/pagamentos-contratos")
def api_pagamentos_contratos():
    c = campus_selecionado()
    try:
        ano = int(request.args.get("ano", date.today().year))
    except (TypeError, ValueError):
        return jsonify({"erro": "Ano inválido."}), 400
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400

    def recurso(raw):
        if isinstance(raw, str):
            try: raw = json.loads(raw)
            except Exception: raw = {}
        raw = raw if isinstance(raw, dict) else {}
        for k in ("fonteRecurso", "fonte_recurso", "codigoFonte", "fonte", "recurso", "codigoFonteRecurso"):
            v = raw.get(k)
            if isinstance(v, dict): v = v.get("codigo") or v.get("descricao") or v.get("nome")
            if v not in (None, "", []): return str(v)
        return "Não identificado"

    docs_empenho = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]), Documento.fase == FASE_EMPENHO
    ).all()
    emp_map = {}
    for e in docs_empenho:
        if e.codigo: emp_map[str(e.codigo)] = e
        if e.numero_documento: emp_map[str(e.numero_documento)] = e

    docs = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_PAGAMENTO,
        Documento.data_emissao >= date(ano, 1, 1), Documento.data_emissao <= date(ano, 12, 31)
    ).order_by(Documento.data_emissao, Documento.numero_documento).all()

    grupos = {}
    total_mes = {str(m): 0.0 for m in range(1, 13)}
    total_ano = 0.0
    sem_impacto = 0
    impactos_docs = impactos_por_documentos(docs, FASE_PAGAMENTO)
    for doc in docs:
        impactos = impactos_docs.get(str(doc.codigo), [])
        if not impactos:
            sem_impacto += 1
            continue
        for imp in impactos:
            emp = emp_map.get(str(imp.empenho_codigo))
            valor_pago = money(imp.valor_pago)
            valor_rp = money(imp.valor_rp_pago)
            total = valor_pago + valor_rp
            if abs(total) < 0.005:
                continue
            contrato = (emp.contrato if emp else None) or doc.contrato or "Sem contrato informado"
            fornecedor = (emp.favorecido_nome or emp.favorecido) if emp else (doc.favorecido_nome or doc.favorecido)
            fornecedor = fornecedor or "Não informado"
            contrato_txt = str(contrato).strip()
            fornecedor_txt = str(fornecedor).strip()
            chave_fornecedor = str((emp.favorecido if emp else None) or (doc.favorecido if doc else "") or fornecedor_txt).strip()
            chave = f"{chave_fornecedor}||{contrato_txt}"
            if chave not in grupos:
                grupos[chave] = {"id": chave, "contrato": contrato_txt if contrato_txt != "Sem contrato informado" else "", "fornecedor": fornecedor_txt, "codigo_fornecedor": chave_fornecedor, "meses": {str(m): 0.0 for m in range(1,13)}, "total_pago": 0.0, "total_ano": 0.0, "total_rp": 0.0, "pagamentos": []}
            g = grupos[chave]
            g["meses"][str(doc.data_emissao.month)] += total
            g["total_pago"] += total
            g["total_ano"] += valor_pago
            g["total_rp"] += valor_rp
            total_mes[str(doc.data_emissao.month)] += total
            total_ano += total
            g["pagamentos"].append({
                "data": doc.data_emissao.strftime("%d/%m/%Y") if doc.data_emissao else "",
                "mes": doc.data_emissao.month if doc.data_emissao else None,
                "documento": str(doc.numero_documento or doc.codigo),
                "codigo": str(doc.codigo),
                "empenho": codigo_empenho_exibicao(imp.empenho_codigo),
                "empenho_codigo": str(imp.empenho_codigo),
                "fornecedor": str(fornecedor), "contrato": chave,
                "descricao": doc.descricao or "", "recurso": recurso(emp.raw_json if emp else doc.raw_json),
                "pago_exercicio": valor_pago, "rp_pago": valor_rp, "total": total,
                "origem": "Ano vigente + RP" if valor_pago and valor_rp else ("RP" if valor_rp else "Ano vigente")
            })

    # Os vínculos gerenciais têm precedência sobre o campo legado do empenho.
    vinculos = VinculoFornecedorContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all()
    por_fornecedor = {}
    for v in vinculos:
        por_fornecedor.setdefault(str(v.fornecedor_codigo), []).append(v.contrato.codigo)
    contratos_agrupados = {}
    for g in grupos.values():
        codigos = por_fornecedor.get(str(g["codigo_fornecedor"]), [])
        codigo_contrato = codigos[0] if len(codigos) == 1 else (g["contrato"] or "Sem contrato cadastrado")
        # Se o fornecedor tiver múltiplos vínculos, não duplicamos os pagamentos; ele fica visível
        # no contrato legado e os vínculos podem ser consultados/ajustados na configuração.
        if codigo_contrato not in contratos_agrupados:
            contratos_agrupados[codigo_contrato] = {"id": codigo_contrato, "contrato": codigo_contrato, "fornecedor": "", "codigo_fornecedor": "", "fornecedores": {}, "meses": {str(m): 0.0 for m in range(1,13)}, "total_pago": 0.0, "total_ano": 0.0, "total_rp": 0.0, "pagamentos": []}
        cg = contratos_agrupados[codigo_contrato]
        nome = g["fornecedor"]
        cg["fornecedores"][str(g["codigo_fornecedor"])] = nome
        for mes, valor in g["meses"].items(): cg["meses"][mes] += valor
        cg["total_pago"] += g["total_pago"]; cg["total_ano"] += g["total_ano"]; cg["total_rp"] += g["total_rp"]
        for p in g["pagamentos"]:
            p["contrato"] = codigo_contrato
            cg["pagamentos"].append(p)
    # Inclui todos os contratos gerenciais cadastrados, mesmo sem pagamentos no exercício.
    # Assim, contratos como ALMOXARIFADO aparecem com valores zerados quando não há movimentação.
    contratos_configurados = ContratoGerencial.query.filter_by(
        ug=str(c["ug"]), gestao=str(c["gestao"])
    ).all()
    for contrato_cfg in contratos_configurados:
        codigo = str(contrato_cfg.codigo or "").strip()
        if not codigo:
            continue
        if codigo not in contratos_agrupados:
            contratos_agrupados[codigo] = {
                "id": codigo, "contrato": codigo, "fornecedor": "",
                "codigo_fornecedor": "", "fornecedores": {},
                "meses": {str(m): 0.0 for m in range(1, 13)},
                "total_pago": 0.0, "total_ano": 0.0, "total_rp": 0.0,
                "pagamentos": []
            }
        linha_cfg = contratos_agrupados[codigo]
        for vinculo in VinculoFornecedorContrato.query.filter_by(
            ug=str(c["ug"]), gestao=str(c["gestao"]), contrato_id=contrato_cfg.id
        ).all():
            nome_vinculado = str(vinculo.fornecedor_nome or vinculo.fornecedor_codigo or "").strip()
            if nome_vinculado:
                linha_cfg["fornecedores"][str(vinculo.fornecedor_codigo)] = nome_vinculado

    linhas = sorted(contratos_agrupados.values(), key=lambda x: x["contrato"].casefold())
    for g in linhas:
        g["fornecedores_lista"] = sorted(set(g["fornecedores"].values()), key=str.casefold)
        g["fornecedor"] = ", ".join(g["fornecedores_lista"])
        g["pagamentos"].sort(key=lambda x: (x["mes"] or 0, x["data"], x["documento"]))
    return jsonify({"ano": ano, "campus": c["nome"], "contratos": linhas,
        "totais": {"total_pago": total_ano, "meses": total_mes, "contratos": len(linhas), "documentos_sem_impacto": sem_impacto},
        "observacao": "Valores classificados a partir de Empenhos Impactados. Documentos sem impacto não são somados para evitar dupla contagem."})


@dashboard_bp.post("/api/pagamentos-contratos/vincular")
def vincular_contrato_pagamentos():
    """Salva o código de contrato gerencial nos empenhos do fornecedor."""
    c = campus_selecionado()
    dados = request.get_json(silent=True) or {}
    fornecedor = str(dados.get("fornecedor") or "").strip()
    contrato = str(dados.get("contrato") or "").strip()
    if not c or not fornecedor:
        return jsonify({"erro": "Fornecedor ou campus inválido."}), 400
    docs = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
    ).all()
    alterados = 0
    for doc in docs:
        cod = str(doc.favorecido or "").strip()
        nome = str(doc.favorecido_nome or doc.favorecido or "").strip()
        if fornecedor in (cod, nome):
            doc.contrato = contrato or None
            alterados += 1
    if not alterados:
        return jsonify({"erro": "Não encontrei empenhos desse fornecedor para vincular o contrato."}), 404
    db.session.commit()
    return jsonify({"ok": True, "documentos_atualizados": alterados, "contrato": contrato})


@dashboard_bp.get("/fornecedores")
def fornecedores():
    return render_template("dashboard/fornecedores.html", unidades=UNIDADES)

@dashboard_bp.get("/api/fornecedores-pagamentos")
def fornecedores_pagamentos():
    """Pagamentos por fornecedor, mês a mês, com classificação de recurso.

    Também calcula RP disponível por fornecedor a partir do saldo de abertura
    do exercício anterior e permite definir quantos meses de consumo devem ser
    preservados como reserva de RP. A página não grava esses parâmetros.
    """
    c = campus_selecionado()
    try:
        ano = int(request.args.get("ano", 2026))
        meses_rp = max(0, min(12, int(request.args.get("meses_rp", 2))))
    except ValueError:
        return jsonify({"erro": "Ano ou quantidade de meses de RP inválidos."}), 400
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400

    inicio_ano = date(ano, 1, 1)
    fim_ano = date(ano, 12, 31)
    ano_anterior = ano - 1

    def recurso_do_documento(doc):
        return _extrair_recurso(doc.raw_json)

    empenhos = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
        Documento.data_emissao >= inicio_ano,
        Documento.data_emissao <= fim_ano,
    ).all()

    por_codigo = {str(e.codigo): e for e in empenhos}
    por_numero = {str(e.numero_documento): e for e in empenhos if e.numero_documento}
    fornecedores = {}

    def chave_fornecedor(codigo, nome):
        codigo = str(codigo or "").strip()
        nome = str(nome or "").strip()
        return f"COD:{codigo}" if codigo else f"NOME:{nome.upper()}"

    def obter_fornecedor(codigo, nome):
        chave = chave_fornecedor(codigo, nome)
        g = fornecedores.get(chave)
        if g is None:
            g = {
                "chave": chave,
                "codigo_fornecedor": str(codigo or ""),
                "fornecedor": str(nome or codigo or "Não informado").strip() or "Não informado",
                "meses": {f"{ano}-{m:02d}": 0.0 for m in range(1, 13)},
                "total_pago": 0.0,
                "rp_pago": 0.0,
                "empenhado_atual": 0.0,
                "saldo_empenho": 0.0,
                "rp_saldo": 0.0,
                "rp_a_deixar": 0.0,
                "saldo_a_empenhar": 0.0,
                "saldo_final": 0.0,
                "media_mensal": 0.0,
                "estimativa_restante": 0.0,
                "estimativa_total_ano": 0.0,
                "empenhos": [],
                "pagamentos": {},
                "recursos": {},
            }
            fornecedores[chave] = g
        return g

    for emp in empenhos:
        g = obter_fornecedor(emp.favorecido, emp.favorecido_nome or emp.favorecido)
        valor_atual = money(emp.valor)
        g["empenhado_atual"] += valor_atual
        recurso = recurso_do_documento(emp)
        r = g["recursos"].setdefault(recurso, {"empenhado": 0.0, "pago": 0.0})
        r["empenhado"] += valor_atual
        g["empenhos"].append({
            "empenho": codigo_empenho_exibicao(emp.codigo),
            "codigo": str(emp.codigo),
            "valor_atual": valor_atual,
            "data": emp.data_emissao.strftime("%d/%m/%Y") if emp.data_emissao else "",
            "descricao": str(emp.descricao or "").strip(),
            "contrato": emp.contrato or "",
            "recurso": recurso,
        })

    pagamentos = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_PAGAMENTO,
        Documento.data_emissao >= inicio_ano,
        Documento.data_emissao <= fim_ano,
    ).all()

    meses_com_dado = set()
    impactos_pagamentos = impactos_por_documentos(pagamentos, FASE_PAGAMENTO)
    for doc in pagamentos:
        impactos = impactos_pagamentos.get(str(doc.codigo), [])
        for imp in impactos:
            if money(imp.valor_pago) > 0:
                meses_com_dado.add(doc.data_emissao.month)

    mes_corte = max(meses_com_dado) if meses_com_dado else 0
    meses_decorridos = mes_corte
    meses_restantes = max(0, 12 - mes_corte) if mes_corte else 0

    # RP de abertura do ano, por fornecedor. O cálculo parte dos empenhos do
    # exercício anterior e desconta apenas os pagamentos classificados como
    # gasto daquele mesmo exercício.
    empenhos_ant = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
        Documento.data_emissao >= date(ano_anterior, 1, 1),
        Documento.data_emissao <= date(ano_anterior, 12, 31),
    ).all()
    ant_codigo = {str(e.codigo): e for e in empenhos_ant}
    ant_numero = {str(e.numero_documento): e for e in empenhos_ant if e.numero_documento}

    for emp in empenhos_ant:
        g = obter_fornecedor(emp.favorecido, emp.favorecido_nome or emp.favorecido)
        g.setdefault("_rp_abertura", 0.0)
        g["_rp_abertura"] += money(emp.valor)
        g.setdefault("_rp_recursos", {})
        recurso_ant = recurso_do_documento(emp)
        g["_rp_recursos"][recurso_ant] = g["_rp_recursos"].get(recurso_ant, 0.0) + money(emp.valor)

    pagamentos_ant = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_PAGAMENTO,
        Documento.data_emissao >= date(ano_anterior, 1, 1),
        Documento.data_emissao <= date(ano_anterior, 12, 31),
    ).all()
    impactos_pagamentos_ant = impactos_por_documentos(pagamentos_ant, FASE_PAGAMENTO)
    for doc in pagamentos_ant:
        impactos = impactos_pagamentos_ant.get(str(doc.codigo), [])
        for imp in impactos:
            emp = ant_codigo.get(str(imp.empenho_codigo)) or ant_numero.get(str(imp.empenho_codigo))
            if not emp:
                continue
            pago = money(imp.valor_pago)
            if not pago:
                continue
            g = obter_fornecedor(emp.favorecido, emp.favorecido_nome or emp.favorecido)
            g["_rp_pago"] = g.get("_rp_pago", 0.0) + pago
            recurso_ant = recurso_do_documento(emp)
            g.setdefault("_rp_recursos_pago", {})
            g["_rp_recursos_pago"][recurso_ant] = g["_rp_recursos_pago"].get(recurso_ant, 0.0) + pago

    for doc in pagamentos:
        if not doc.data_emissao:
            continue
        mes_key = f"{ano}-{doc.data_emissao.month:02d}"
        impactos = impactos_pagamentos.get(str(doc.codigo), [])
        for imp in impactos:
            pago = money(imp.valor_pago)
            rp_pago = money(imp.valor_rp_pago)
            if not pago and not rp_pago:
                continue

            emp = por_codigo.get(str(imp.empenho_codigo)) or por_numero.get(str(imp.empenho_codigo))
            if emp:
                codigo_f = emp.favorecido
                nome_f = emp.favorecido_nome or emp.favorecido
                recurso = recurso_do_documento(emp)
            else:
                codigo_f = doc.favorecido
                nome_f = doc.favorecido_nome or doc.favorecido
                recurso = recurso_do_documento(doc)

            g = obter_fornecedor(codigo_f, nome_f)
            if pago:
                g["meses"][mes_key] += pago
                g["total_pago"] += pago
                rr = g["recursos"].setdefault(recurso, {"empenhado": 0.0, "pago": 0.0})
                rr["pago"] += pago
            if rp_pago:
                g["rp_pago"] += rp_pago

            lista = g["pagamentos"].setdefault(str(doc.data_emissao.month), [])
            lista.append({
                "data": doc.data_emissao.strftime("%d/%m/%Y"),
                "documento": str(doc.numero_documento or doc.codigo),
                "codigo": str(doc.codigo),
                "empenho": codigo_empenho_exibicao(imp.empenho_codigo),
                "contrato": (emp.contrato if emp else doc.contrato) or "",
                "fornecedor": nome_f,
                "descricao": doc.descricao or "",
                "pago": pago,
                "rp_pago": rp_pago,
                "tipo_recurso": recurso,
                "tipo": "RP" if rp_pago and not pago else ("Ano vigente" if pago and not rp_pago else "Ano vigente + RP"),
            })

    for g in fornecedores.values():
        g["media_mensal"] = g["total_pago"] / meses_decorridos if meses_decorridos else 0.0
        g["estimativa_restante"] = g["media_mensal"] * meses_restantes
        g["estimativa_total_ano"] = g["total_pago"] + g["estimativa_restante"]
        g["saldo_empenho"] = g["empenhado_atual"] - g["total_pago"]

        rp_abertura = g.get("_rp_abertura", 0.0)
        rp_pago_ant = g.get("_rp_pago", 0.0)
        g["rp_saldo"] = max(0.0, rp_abertura - rp_pago_ant)

        # Saldo a empenhar: positivo = ainda precisa empenhar; negativo =
        # pode haver saldo a desempenhar considerando a projeção e o RP.
        g["saldo_a_empenhar"] = (
            g["estimativa_restante"] - max(0.0, g["saldo_empenho"]) - g["rp_saldo"]
        )
        # Reserva configurável de RP para os próximos N meses. A reserva não
        # pode superar o RP disponível.
        g["rp_a_deixar"] = min(g["rp_saldo"], g["media_mensal"] * meses_rp)
        # Saldo final após a necessidade projetada e a reserva de RP.
        g["saldo_final"] = (
            g["saldo_empenho"] + g["rp_saldo"] - g["estimativa_restante"] - g["rp_a_deixar"]
        )

        # Converte os recursos em saldos atuais. A alocação é preservada por
        # fonte e permite conferência no rodapé da tabela.
        for recurso, rr in list(g["recursos"].items()):
            rr["saldo"] = rr["empenhado"] - rr["pago"]
        # Consolida o saldo final por tipo de recurso. O RP é mantido por
        # recurso; a projeção usa a média mensal observada daquele recurso.
        recursos_saida = []
        rp_recursos = g.get("_rp_recursos", {})
        rp_pago_recursos = g.get("_rp_recursos_pago", {})
        todos_recursos = set(g["recursos"].keys()) | set(rp_recursos.keys())
        for recurso in sorted(todos_recursos):
            rr = g["recursos"].get(recurso, {"empenhado": 0.0, "pago": 0.0})
            saldo_atual_recurso = rr.get("empenhado", 0.0) - rr.get("pago", 0.0)
            rp_recurso = max(0.0, rp_recursos.get(recurso, 0.0) - rp_pago_recursos.get(recurso, 0.0))
            media_recurso = rr.get("pago", 0.0) / meses_decorridos if meses_decorridos else 0.0
            proj_recurso = media_recurso * meses_restantes
            reserva_recurso = min(rp_recurso, media_recurso * meses_rp)
            saldo_final_recurso = saldo_atual_recurso + rp_recurso - proj_recurso - reserva_recurso
            recursos_saida.append({
                "recurso": recurso,
                "empenhado": rr.get("empenhado", 0.0),
                "pago": rr.get("pago", 0.0),
                "saldo": saldo_atual_recurso,
                "rp_saldo": rp_recurso,
                "projecao_restante": proj_recurso,
                "rp_a_deixar": reserva_recurso,
                "saldo_final": saldo_final_recurso,
            })
        g["recursos"] = recursos_saida
        g["empenhos"].sort(key=lambda x: x["empenho"])
        g["pagamentos"] = {k: v for k, v in g["pagamentos"].items()}
        # Campos internos não precisam ir para o navegador.
        g.pop("_rp_abertura", None)
        g.pop("_rp_pago", None)
        g.pop("_rp_recursos", None)
        g.pop("_rp_recursos_pago", None)

    # Catálogo e vínculos para gestão diretamente na página de fornecedores.
    contratos_campus = ContratoGerencial.query.filter_by(
        ug=str(c["ug"]), gestao=str(c["gestao"])
    ).order_by(ContratoGerencial.codigo).all()
    contratos_json = [{"id": x.id, "codigo": x.codigo, "descricao": x.descricao or ""} for x in contratos_campus]
    vinculos_campus = VinculoFornecedorContrato.query.filter_by(
        ug=str(c["ug"]), gestao=str(c["gestao"])
    ).all()
    vinculos_por_fornecedor = {}
    for v in vinculos_campus:
        vinculos_por_fornecedor.setdefault(str(v.fornecedor_codigo), []).append({
            "id": v.id, "contrato_id": v.contrato_id,
            "codigo": v.contrato.codigo if v.contrato else ""
        })
    for g in fornecedores.values():
        g["contratos_vinculados"] = vinculos_por_fornecedor.get(str(g["codigo_fornecedor"]), [])

    # Exibe apenas fornecedores com pagamento contabilizado no exercício selecionado.
    # A listagem anual deve refletir somente fornecedores com pagamento do
    # exercício selecionado. RP pago no ano é contabilizado separadamente e
    # não deve, isoladamente, fazer aparecer fornecedor com meses/total pago zerados.
    linhas = [g for g in fornecedores.values() if g["total_pago"] > 0]
    linhas = sorted(
        linhas,
        key=lambda x: (x["estimativa_total_ano"], x["total_pago"], x["fornecedor"]),
        reverse=True,
    )

    totais = {
        "total_pago": sum(x["total_pago"] for x in linhas),
        "empenhado_atual": sum(x["empenhado_atual"] for x in linhas),
        "saldo_empenho": sum(x["saldo_empenho"] for x in linhas),
        "rp_pago": sum(x["rp_pago"] for x in linhas),
        "rp_saldo": sum(x["rp_saldo"] for x in linhas),
        "rp_a_deixar": sum(x["rp_a_deixar"] for x in linhas),
        "estimativa_restante": sum(x["estimativa_restante"] for x in linhas),
        "saldo_a_empenhar": sum(x["saldo_a_empenhar"] for x in linhas),
        "saldo_final": sum(x["saldo_final"] for x in linhas),
    }

    recursos_finais = {}
    for g in linhas:
        for r in g["recursos"]:
            recursos_finais.setdefault(r["recurso"], 0.0)
            recursos_finais[r["recurso"]] += r["saldo_final"]

    return jsonify({
        "campus": c["nome"],
        "ano": ano,
        "mes_corte": mes_corte,
        "meses_decorridos": meses_decorridos,
        "meses_restantes": meses_restantes,
        "meses_rp": meses_rp,
        "fornecedores": linhas,
        "contratos": contratos_json,
        "totais": totais,
        "recursos_finais": [
            {"recurso": k, "saldo": v} for k, v in sorted(recursos_finais.items(), key=lambda x: x[0])
        ],
        "observacao_rp": (
            f"RP de abertura de {ano} = empenhos de {ano_anterior} − pagamentos "
            f"vinculados a esses empenhos. A reserva padrão é de {meses_rp} meses "
            "da média mensal e pode ser alterada na tela."
        ),
    })



@dashboard_bp.get("/pagamentos-documentos")
def pagamentos_documentos():
    """Consulta geral de documentos de pagamento e vínculo manual com faturas."""
    return render_template("dashboard/pagamentos_documentos.html", unidades=UNIDADES, ano_atual=date.today().year)


@dashboard_bp.get("/api/pagamentos-documentos")
def api_pagamentos_documentos():
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    ano_vigente = date.today().year
    q = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]), Documento.fase == FASE_PAGAMENTO,
        Documento.data_emissao >= date(ano_vigente, 1, 1), Documento.data_emissao <= date(ano_vigente, 12, 31),
    )
    inicio = (request.args.get("data_inicio") or "").strip()
    fim = (request.args.get("data_fim") or "").strip()
    fornecedor = (request.args.get("fornecedor") or "").strip()
    documento = (request.args.get("documento") or "").strip()
    try:
        if inicio: q = q.filter(Documento.data_emissao >= date.fromisoformat(inicio))
        if fim: q = q.filter(Documento.data_emissao <= date.fromisoformat(fim))
    except ValueError:
        return jsonify({"erro": "Data inválida. Use o formato AAAA-MM-DD."}), 400
    if fornecedor:
        q = q.filter(or_(Documento.favorecido_nome.ilike(f"%{fornecedor}%"), Documento.favorecido.ilike(f"%{fornecedor}%")))
    if documento:
        q = q.filter(or_(Documento.numero_documento.ilike(f"%{documento}%"), Documento.codigo.ilike(f"%{documento}%"), Documento.descricao.ilike(f"%{documento}%")))
    regs = q.order_by(Documento.data_emissao.desc(), Documento.numero_documento.desc()).all()
    faturas = FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).join(Categoria, FaturaCadastro.categoria_id == Categoria.id, isouter=True).order_by(FaturaCadastro.ano.desc(), FaturaCadastro.mes.desc(), Categoria.codigo).all()
    alocacoes = {}
    for fat in faturas:
        for cod in (fat.pagamentos or []):
            alocacoes.setdefault(str(cod), []).append(fat)
    min_valor = request.args.get("valor_min", type=float)
    max_valor = request.args.get("valor_max", type=float)
    linhas = []
    # Mapa dos empenhos para recuperar descrição completa e identificar os
    # documentos de origem dos pagamentos. Este mapa precisa existir neste
    # endpoint; sem ele a rota retorna HTTP 500 e o navegador recebe HTML.
    docs_empenho = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
    ).all()
    emp_map = {}
    for emp_doc in docs_empenho:
        if emp_doc.codigo:
            emp_map[str(emp_doc.codigo)] = emp_doc
        if emp_doc.numero_documento:
            emp_map[str(emp_doc.numero_documento)] = emp_doc

    # Carrega todos os impactos em lote; evita uma consulta SQL por documento de pagamento.
    impactos_regs = impactos_por_documentos(regs, FASE_PAGAMENTO)
    for doc in regs:
        imps = impactos_regs.get(str(doc.codigo), [])
        valores_pagamento = _valores_pagamento_documento(doc, imps)
        valor_exercicio = valores_pagamento["valor_exercicio"]
        valor_rp = valores_pagamento["valor_rp"]
        total = valores_pagamento["total"]
        if valor_exercicio <= 0:
            continue
        if min_valor is not None and total < min_valor: continue
        if max_valor is not None and total > max_valor: continue
        vinculadas = alocacoes.get(str(doc.codigo), [])
        descricoes_empenhos = []
        for impacto in imps:
            emp_ref = emp_map.get(str(impacto.empenho_codigo))
            if emp_ref:
                descricao_emp = (emp_ref.descricao or "").strip()
                identificador_emp = str(emp_ref.numero_documento or emp_ref.codigo or impacto.empenho_codigo)
                if descricao_emp and not any(x["empenho"] == identificador_emp for x in descricoes_empenhos):
                    descricoes_empenhos.append({"empenho": identificador_emp, "descricao": descricao_emp})
        linhas.append({"codigo": str(doc.codigo), "documento": str(doc.numero_documento or doc.codigo),
            "data": doc.data_emissao.isoformat() if doc.data_emissao else "", "fornecedor": doc.favorecido_nome or "SEM INFORMACAO",
            "codigo_fornecedor": doc.favorecido or "", "descricao": doc.descricao or "",
            "descricao_empenho": " | ".join(f'{x["empenho"]}: {x["descricao"]}' for x in descricoes_empenhos),
            "descricoes_empenhos": descricoes_empenhos, "valor": round(total, 2),
            "valor_exercicio": round(valor_exercicio, 2), "valor_rp": round(valor_rp, 2),
            "valor_por_referencia_documento": valores_pagamento["valor_por_referencia_documento"],
            "valor_confirmado_impactos": valores_pagamento["valor_confirmado_impactos"],
            "tipo": "DR" if str(doc.numero_documento or doc.codigo).upper().startswith("DR") else "OB/Outro",
            "vinculado": bool(vinculadas), "contrato": doc.contrato or "", "processo": doc.processo or "",
            "origem_pagamento": doc.origem_pagamento or "", "grupo_despesa": doc.grupo_despesa or "",
            "elemento_despesa": doc.elemento_despesa or "", "modalidade_aplicacao": doc.modalidade_aplicacao or "",
            "plano_orcamentario": doc.plano_orcamentario or "", "acao": doc.acao or "",
            "funcao": doc.funcao or "", "subfuncao": doc.subfuncao or "",
            "tipo_despesa": doc.tipo_despesa or "", "natureza_despesa": doc.natureza_despesa or "",
            "categoria_gerencial": doc.categoria_gerencial or "", "valor_documento": money(doc.valor),
            "impactos": [{"empenho": str(i.empenho_codigo or ""), "valor": money(i.valor),
                "liquidado": money(i.valor_liquidado), "pago": money(i.valor_pago), "rp_pago": money(i.valor_rp_pago)} for i in imps],
            "faturas": [{"id": f.id, "categoria_id": f.categoria_id, "contrato": f.contrato or "(sem contrato)", "mes": f"{f.mes:02d}/{f.ano}", "fornecedor": f.fornecedor or "", "processo": f.processo or "", "valor": money(f.valor)} for f in vinculadas]} )
    fornecedores_por_contrato = {}
    for vinc in VinculoFornecedorContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all():
        codigo_contrato = str(vinc.contrato.codigo if vinc.contrato else "").strip()
        if codigo_contrato:
            fornecedores_por_contrato.setdefault(codigo_contrato, []).append({"nome": str(vinc.fornecedor_nome or vinc.fornecedor_codigo or "").strip(), "codigo": str(vinc.fornecedor_codigo or "").strip()})
    faturas_json = []
    for f in faturas:
        fornecedores_assoc = fornecedores_por_contrato.get(str(f.contrato or "").strip(), [])
        fornecedor_principal = str(f.fornecedor or "").strip()
        nomes_fornecedor = [fornecedor_principal] if fornecedor_principal else [x["nome"] for x in fornecedores_assoc if x["nome"]]
        faturas_json.append({"id": f.id, "categoria_id": f.categoria_id, "contrato": f.contrato or "(sem contrato)", "mes": f"{f.mes:02d}/{f.ano}", "fornecedor": fornecedor_principal, "fornecedores": nomes_fornecedor, "fornecedores_codigos": [x["codigo"] for x in fornecedores_assoc if x["codigo"]], "processo": f.processo or "", "valor": money(f.valor), "pagamentos": f.pagamentos or []})
    return jsonify({"pagamentos": linhas, "total": len(linhas), "faturas": faturas_json, "campus": c["nome"]})



def _suap_config():
    import os
    return {
        "base": os.getenv("SUAP_BASE_URL", "https://suap.ifrn.edu.br").rstrip("/"),
        "client_id": os.getenv("SUAP_CLIENT_ID", "").strip(),
        "redirect_uri": os.getenv("SUAP_REDIRECT_URI", "").strip(),
        "scope": os.getenv("SUAP_SCOPE", "identificacao email documentos_pessoais").strip(),
    }


@dashboard_bp.get("/login")
def login():
    return render_template("login.html", suap=_suap_config())


@dashboard_bp.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("dashboard.login"))


@dashboard_bp.get("/api/suap/status")
def suap_status():
    cfg = _suap_config()
    return jsonify({"configured": bool(cfg["client_id"] and cfg["redirect_uri"]),
                    "client_id": cfg["client_id"], "redirect_uri": cfg["redirect_uri"],
                    "base_url": cfg["base"], "scope": cfg["scope"]})


@dashboard_bp.post("/api/suap/client-login")
def suap_client_login():
    import urllib.request
    import urllib.error
    cfg = _suap_config()
    if not cfg["client_id"] or not cfg["redirect_uri"]:
        return jsonify({"erro": "Login SUAP não configurado. Defina SUAP_CLIENT_ID e SUAP_REDIRECT_URI no ambiente."}), 503
    data = request.get_json(silent=True) or {}
    token = str(data.get("accessToken") or "").strip()
    if not token or len(token) > 4096:
        return jsonify({"erro": "Token SUAP ausente ou inválido."}), 400
    req = urllib.request.Request(
        cfg["base"] + "/api/rh/meus-dados/",
        headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            perfil = json.loads(response.read().decode("utf-8"))
    except Exception:
        current_app.logger.exception("Falha ao validar token SUAP")
        return jsonify({"erro": "Não foi possível validar o usuário no SUAP. Tente entrar novamente."}), 401
    nome = str(perfil.get("nome_usual") or perfil.get("nome") or perfil.get("full_name") or "").strip()
    matricula = str(perfil.get("matricula") or perfil.get("username") or perfil.get("identificacao") or "").strip()
    username = str(perfil.get("username") or perfil.get("login") or matricula).strip()
    if not nome and not username:
        return jsonify({"erro": "O SUAP não retornou uma identificação válida para o usuário."}), 401
    # O token OAuth não vai para o cookie Flask: é criptografado e guardado no MySQL.
    expires_in = data.get("expiresIn")
    try:
        expires_in = max(60, min(int(expires_in or 3600), 86400))
    except (TypeError, ValueError):
        expires_in = 3600
    from datetime import timedelta
    from sqlalchemy import text
    from app.integrations.suap.security import encrypt_token
    identidade = {"nome": nome or username, "matricula": matricula, "username": username}
    try:
        token_cifrado = encrypt_token(token)
    except RuntimeError as exc:
        return jsonify({"erro": str(exc)}), 503
    db.session.execute(text("""INSERT INTO suap_tokens (username, token_cifrado, expira_em, atualizado_em)
        VALUES (:username, :token, DATE_ADD(UTC_TIMESTAMP(), INTERVAL :ttl SECOND), UTC_TIMESTAMP())
        ON DUPLICATE KEY UPDATE token_cifrado=VALUES(token_cifrado), expira_em=VALUES(expira_em), atualizado_em=VALUES(atualizado_em)"""),
        {"username": username, "token": token_cifrado, "ttl": expires_in})
    db.session.commit()
    session.clear()
    session["authenticated"] = True
    session["suap_user"] = identidade
    session.permanent = True
    return jsonify({"ok": True, "usuario": identidade})


def _suap_api_client():
    """Recupera o token OAuth criptografado no banco para o usuário da sessão."""
    from sqlalchemy import text
    from app.integrations.suap.security import decrypt_token
    from app.integrations.suap.client import SuapClient
    username = str((session.get("suap_user") or {}).get("username") or "").strip()
    if not username:
        return None, (jsonify({"erro": "Usuário SUAP não identificado na sessão."}), 401)
    row = db.session.execute(text("SELECT token_cifrado, expira_em FROM suap_tokens WHERE username=:u"), {"u": username}).mappings().first()
    if not row:
        return None, (jsonify({"erro": "Token de acesso à API não está disponível. Saia e entre novamente pelo SUAP."}), 401)
    if row["expira_em"] and row["expira_em"].replace(tzinfo=None) <= datetime.utcnow():
        return None, (jsonify({"erro": "Token SUAP expirado. Entre novamente para renovar a autorização."}), 401)
    try:
        return SuapClient(decrypt_token(row["token_cifrado"])), None
    except RuntimeError as exc:
        return None, (jsonify({"erro": str(exc)}), 401)


@dashboard_bp.get("/api/session")
def api_session():
    return jsonify({"authenticated": bool(session.get("authenticated")),
                    "usuario": session.get("suap_user") if session.get("authenticated") else None})


@dashboard_bp.get("/processos")
def processos_pagamento():
    """Compatibilidade: mantém o endereço antigo, mas direciona para a página única."""
    return redirect(url_for("dashboard.faturas"))


@dashboard_bp.post("/api/processos-pagamento/<int:processo_id>/editar-valor")
def editar_valor_processo_pagamento(processo_id):
    """Permite corrigir o valor de um lançamento de processo/fatura já cadastrado."""
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    reg = FaturaCadastro.query.filter_by(id=processo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not reg:
        return jsonify({"erro": "Lançamento de processo não encontrado."}), 404
    d = request.get_json(silent=True) or {}
    try:
        bruto = str(d.get("valor", "")).strip().replace("R$", "").replace(" ", "")
        if "," in bruto:
            bruto = bruto.replace(".", "").replace(",", ".")
        valor = float(bruto)
        if valor < 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"erro": "Informe um valor de fatura válido e não negativo."}), 400
    reg.valor = round(valor, 2)
    db.session.commit()
    return jsonify({"ok": True, "id": reg.id, "valor": money(reg.valor)})


@dashboard_bp.get("/api/processos-pagamento")
def api_processos_pagamento():
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    try:
        ano = int(request.args.get("ano", date.today().year))
    except (TypeError, ValueError):
        return jsonify({"erro": "Ano inválido."}), 400
    q = FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano).join(Categoria, FaturaCadastro.categoria_id == Categoria.id, isouter=True)
    termo = (request.args.get("q") or "").strip()
    if termo:
        q = q.filter(or_(FaturaCadastro.processo.ilike(f"%{termo}%"), FaturaCadastro.descricao.ilike(f"%{termo}%"), Categoria.codigo.ilike(f"%{termo}%"), FaturaCadastro.fornecedor.ilike(f"%{termo}%")))
    if request.args.get("resumo") == "1":
        regs_resumo = q.with_entities(
            FaturaCadastro.valor, FaturaCadastro.pagamentos, FaturaCadastro.pagamento_manual,
            FaturaCadastro.suap_autorizado_em, FaturaCadastro.siafi_documento_pagamento
        ).all()
        total_valor = sum((Decimal(x.valor or 0) for x in regs_resumo), Decimal("0"))
        pendentes = aguardando = pagos = 0
        for x in regs_resumo:
            total_pago = sum((Decimal(str(p.get("total", 0) or 0)) for p in (x.pagamentos or []) if isinstance(p, dict)), Decimal("0"))
            pago_integral = bool(x.pagamento_manual) or (Decimal(x.valor or 0) > 0 and total_pago >= Decimal(x.valor or 0) - Decimal("0.01"))
            if pago_integral or x.siafi_documento_pagamento:
                pagos += 1
            elif x.suap_autorizado_em:
                aguardando += 1
            else:
                pendentes += 1
        return jsonify({"kpis": {"total": len(regs_resumo), "pendentes": pendentes,
            "aguardando": aguardando, "pagos": pagos, "valor_total": money(total_valor)},
            "campus": c["nome"]})
    regs = q.order_by(FaturaCadastro.criado_em.desc(), FaturaCadastro.id.desc()).all()
    contratos = [x.codigo for x in Categoria.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(Categoria.codigo).all()]
    contratos_configurados = ContratoGerencial.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(ContratoGerencial.codigo).all()
    cores_contratos = _cores_contratos_com_padrao(contratos_configurados)
    fornecedores_por_contrato = {}
    for vinc in VinculoFornecedorContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all():
        codigo = str(vinc.contrato.codigo if vinc.contrato else "").strip()
        if codigo:
            fornecedores_por_contrato.setdefault(codigo, []).append({"codigo": str(vinc.fornecedor_codigo or ""), "nome": str(vinc.fornecedor_nome or vinc.fornecedor_codigo or "")})
    empenhos_por_contrato = {}
    codigos_contrato_por_id = {str(item.id): str(item.codigo) for item in contratos_configurados}
    for vinc in ContratoEmpenho.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all():
        codigo = codigos_contrato_por_id.get(str(vinc.contrato_id), "")
        if codigo:
            empenhos_por_contrato.setdefault(codigo, []).append(str(vinc.empenho_codigo or ""))
    processos_json = []
    for x in regs:
        valor = Decimal(x.valor or 0)
        pagamentos = x.pagamentos or []
        total_pago = sum((Decimal(str(p.get("total", 0) or 0)) for p in pagamentos if isinstance(p, dict)), Decimal("0"))
        pago_integral = bool(x.pagamento_manual) or (valor > 0 and total_pago >= valor - Decimal("0.01"))
        processos_json.append({"id": x.id, "processo": x.processo, "descricao": x.descricao or "", "mes": x.mes, "ano": x.ano, "categoria_id": x.categoria_id, "contrato": x.contrato or "", "fornecedor": x.fornecedor or "", "empenho_codigo": x.empenho_codigo or "", "valor": money(x.valor), "origem": x.origem, "pagamentos_alocados": len(pagamentos), "total_pago": money(total_pago), "pago_integral": pago_integral, "pagamento_manual": bool(x.pagamento_manual), "pagamento_manual_em": x.pagamento_manual_em.isoformat(sep=" ") if x.pagamento_manual_em else "", "pagamento_manual_por": x.pagamento_manual_por or "", "cor_contrato": cores_contratos.get(x.contrato or "", "#e4eee8"), "suap_autorizado_em": x.suap_autorizado_em.isoformat(sep=" ") if x.suap_autorizado_em else "", "suap_autorizado_por": x.suap_autorizado_por or "", "siafi_documento_pagamento": x.siafi_documento_pagamento or "", "siafi_pago_em": x.siafi_pago_em.isoformat(sep=" ") if x.siafi_pago_em else "", "criado_em": x.criado_em.isoformat(sep=" ") if x.criado_em else "", "status": "PAGO" if pago_integral else ("AUTORIZADO_SUAP" if x.suap_autorizado_em else "PENDENTE")})
    return jsonify({"cores_contratos": cores_contratos, "processos": processos_json, "contratos": contratos, "fornecedores_por_contrato": fornecedores_por_contrato, "empenhos_por_contrato": empenhos_por_contrato, "total": len(regs), "campus": c["nome"], "usuario_sugerido": (session.get("suap_user") or {}).get("nome", "")})


def _agora_local():
    """Data/hora local do campus para trilha de auditoria."""
    return datetime.now(ZoneInfo("America/Fortaleza")).replace(tzinfo=None)


def _usuario_requisicao():
    """Obtém identidade injetada pelo proxy/SSO, quando disponível."""
    for key in ("X-Authenticated-User", "X-Forwarded-User", "X-Remote-User"):
        valor = (request.headers.get(key) or "").strip()
        if valor:
            return valor[:200]
    return (request.environ.get("REMOTE_USER") or "").strip()[:200]


def _processo_json(reg):
    return {"id": reg.id, "processo": reg.processo, "descricao": reg.descricao or "", "mes": reg.mes,
        "ano": reg.ano, "categoria_id": reg.categoria_id, "contrato": reg.contrato or "", "fornecedor": reg.fornecedor or "", "empenho_codigo": reg.empenho_codigo or "", "valor": money(reg.valor),
        "cor_contrato": reg.cor_contrato or "", "suap_autorizado_em": reg.suap_autorizado_em.isoformat(sep=" ") if reg.suap_autorizado_em else "",
        "suap_autorizado_por": reg.suap_autorizado_por or "", "siafi_documento_pagamento": reg.siafi_documento_pagamento or "",
        "siafi_pago_em": reg.siafi_pago_em.isoformat(sep=" ") if reg.siafi_pago_em else "", "pagamento_manual": bool(reg.pagamento_manual), "pagamento_manual_em": reg.pagamento_manual_em.isoformat(sep=" ") if reg.pagamento_manual_em else "", "pagamento_manual_por": reg.pagamento_manual_por or "", "criado_em": reg.criado_em.isoformat(sep=" ") if reg.criado_em else ""}


def _cor_padrao_categoria(codigo):
    # Cor estável por código: o mesmo contrato mantém a mesma cor entre sessões.
    import hashlib
    indice = int(hashlib.sha256(str(codigo).encode("utf-8")).hexdigest()[:8], 16) % len(_PALETA_CORES_CONTRATOS)
    return _PALETA_CORES_CONTRATOS[indice]


def _obter_categoria_contrato(ug, gestao, codigo):
    """Retorna ou cadastra automaticamente o código do contrato em categorias."""
    codigo = str(codigo or "").strip()
    if not codigo:
        return None
    categoria = Categoria.query.filter_by(ug=str(ug), gestao=str(gestao), codigo=codigo).first()
    if not categoria:
        categoria = Categoria(ug=str(ug), gestao=str(gestao), codigo=codigo, cor=_cor_padrao_categoria(codigo))
        db.session.add(categoria)
        db.session.flush()
    return categoria


def _validar_dados_processo(dados, ano_padrao=None):
    dados = dados or {}
    processo = str(dados.get("processo", "")).strip()
    if not processo:
        raise ValueError("Informe o número do processo.")
    ano = int(dados.get("ano") or ano_padrao or date.today().year)
    mes = int(dados.get("mes") or date.today().month)
    if ano < 2000 or ano > date.today().year + 5: raise ValueError("Ano inválido.")
    if mes < 1 or mes > 12: raise ValueError("Mês inválido.")
    bruto = str(dados.get("valor", "0")).strip().replace("R$", "").replace(" ", "")
    if "," in bruto: bruto = bruto.replace(".", "").replace(",", ".")
    valor = Decimal(bruto or "0")
    if valor < 0: raise ValueError("O valor não pode ser negativo.")
    contrato = str(dados.get("contrato", "")).strip()
    return {"processo": processo, "descricao": str(dados.get("descricao", "")).strip(), "mes": mes, "ano": ano,
        "contrato": contrato, "fornecedor": str(dados.get("fornecedor", "")).strip(), "empenho_codigo": str(dados.get("empenho_codigo", "")).strip(), "valor": valor}


@dashboard_bp.post("/api/processos-pagamento")
def criar_processo_pagamento():
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    try: dados = _validar_dados_processo(request.get_json(silent=True), date.today().year)
    except Exception as exc: return jsonify({"erro": str(exc) or "Dados inválidos."}), 400
    codigo_contrato = dados.pop("contrato", "")
    categoria = _obter_categoria_contrato(c["ug"], c["gestao"], codigo_contrato)
    reg = FaturaCadastro(ug=str(c["ug"]), gestao=str(c["gestao"]), categoria=categoria, origem="manual", pagamentos=[], **dados)
    db.session.add(reg); db.session.commit()
    return jsonify({"ok": True, "processo": _processo_json(reg)}), 201


@dashboard_bp.put("/api/processos-pagamento/<int:processo_id>")
def atualizar_processo_pagamento(processo_id):
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    reg = FaturaCadastro.query.filter_by(id=processo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not reg: return jsonify({"erro": "Processo não encontrado."}), 404
    try: dados = _validar_dados_processo(request.get_json(silent=True), date.today().year)
    except Exception as exc: return jsonify({"erro": str(exc) or "Dados inválidos."}), 400
    codigo_contrato = dados.pop("contrato", "")
    reg.categoria = _obter_categoria_contrato(c["ug"], c["gestao"], codigo_contrato)
    for key, value in dados.items(): setattr(reg, key, value)
    db.session.commit()
    return jsonify({"ok": True, "processo": _processo_json(reg)})



@dashboard_bp.post("/api/processos-pagamento/excluir-lote")
def excluir_processos_lote():
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    dados = request.get_json(silent=True) or {}
    try: ids = list({int(x) for x in (dados.get("ids") or [])})
    except (TypeError, ValueError): return jsonify({"erro": "Seleção inválida."}), 400
    if not ids: return jsonify({"erro": "Selecione ao menos um processo."}), 400
    regs = FaturaCadastro.query.filter(FaturaCadastro.id.in_(ids), FaturaCadastro.ug == str(c["ug"]), FaturaCadastro.gestao == str(c["gestao"])).all()
    pagos = [x.processo for x in regs if x.siafi_documento_pagamento]
    if pagos: return jsonify({"erro": "Não é permitido excluir processos já vinculados a pagamento no SIAFI: " + ", ".join(pagos[:5])}), 409
    for reg in regs: db.session.delete(reg)
    db.session.commit()
    return jsonify({"ok": True, "excluidos": len(regs)})


@dashboard_bp.post("/api/processos-pagamento/desfazer-autorizacao-lote")
def desfazer_autorizacao_processos_lote():
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    dados = request.get_json(silent=True) or {}
    try: ids = list({int(x) for x in (dados.get("ids") or [])})
    except (TypeError, ValueError): return jsonify({"erro": "Seleção inválida."}), 400
    if not ids: return jsonify({"erro": "Selecione ao menos um processo."}), 400
    regs = FaturaCadastro.query.filter(FaturaCadastro.id.in_(ids), FaturaCadastro.ug == str(c["ug"]), FaturaCadastro.gestao == str(c["gestao"])).all()
    bloqueados = [x.processo for x in regs if x.siafi_documento_pagamento]
    if bloqueados: return jsonify({"erro": "Não é possível desfazer autorização de processo já pago no SIAFI: " + ", ".join(bloqueados[:5])}), 409
    alterados = 0
    for reg in regs:
        if reg.suap_autorizado_em:
            reg.suap_autorizado_em = None
            reg.suap_autorizado_por = None
            alterados += 1
    db.session.commit()
    return jsonify({"ok": True, "desfeitas": alterados})


@dashboard_bp.delete("/api/processos-pagamento/<int:processo_id>")
def excluir_processo_pagamento(processo_id):
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    reg = FaturaCadastro.query.filter_by(id=processo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not reg: return jsonify({"erro": "Processo não encontrado."}), 404
    if reg.siafi_documento_pagamento: return jsonify({"erro": "Não é permitido excluir processo já pago no SIAFI."}), 409
    db.session.delete(reg); db.session.commit()
    return jsonify({"ok": True})


@dashboard_bp.post("/api/processos-pagamento/autorizar-lote")
def autorizar_processos_lote():
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    dados = request.get_json(silent=True) or {}; ids = dados.get("ids") or []
    identidade = session.get("suap_user") or {}
    usuario = str(identidade.get("nome") or identidade.get("username") or "").strip()
    matricula = str(identidade.get("matricula") or "").strip()
    if not usuario: return jsonify({"erro": "Não foi possível identificar o usuário autenticado no SUAP."}), 401
    usuario = (usuario + (f" ({matricula})" if matricula else ""))[:200]
    if not isinstance(ids, list) or not ids: return jsonify({"erro": "Selecione ao menos um processo."}), 400
    regs = FaturaCadastro.query.filter(FaturaCadastro.id.in_([int(x) for x in ids]), FaturaCadastro.ug == str(c["ug"]), FaturaCadastro.gestao == str(c["gestao"])).all()
    agora = _agora_local()
    for reg in regs:
        if not reg.siafi_documento_pagamento and not reg.suap_autorizado_em:
            reg.suap_autorizado_em = agora; reg.suap_autorizado_por = usuario[:200]
    db.session.commit()
    return jsonify({"ok": True, "autorizados": sum(1 for x in regs if x.suap_autorizado_em == agora), "data_hora": agora.isoformat(sep=" "), "usuario": usuario})


@dashboard_bp.post("/api/processos-pagamento/<int:processo_id>/autorizar")
def autorizar_processo_individual(processo_id):
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    reg = FaturaCadastro.query.filter_by(id=processo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not reg: return jsonify({"erro": "Processo não encontrado."}), 404
    dados = request.get_json(silent=True) or {}
    identidade = session.get("suap_user") or {}
    usuario = str(identidade.get("nome") or identidade.get("username") or "").strip()
    matricula = str(identidade.get("matricula") or "").strip()
    if not usuario: return jsonify({"erro": "Não foi possível identificar o usuário autenticado no SUAP."}), 401
    usuario = (usuario + (f" ({matricula})" if matricula else ""))[:200]
    if reg.siafi_documento_pagamento: return jsonify({"erro": "Este processo já está marcado como pago no SIAFI."}), 409
    reg.suap_autorizado_em = _agora_local(); reg.suap_autorizado_por = usuario[:200]
    db.session.commit()
    return jsonify({"ok": True, "processo": _processo_json(reg)})


@dashboard_bp.post("/api/processos-pagamento/<int:processo_id>/vincular-siafi")
def vincular_pagamento_siafi_processo(processo_id):
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    reg = FaturaCadastro.query.filter_by(id=processo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not reg: return jsonify({"erro": "Processo não encontrado."}), 404
    dados = request.get_json(silent=True) or {}; codigo = str(dados.get("documento") or "").strip()
    if not codigo: return jsonify({"erro": "Informe o número do documento de pagamento no SIAFI."}), 400
    doc = Documento.query.filter(Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]), Documento.fase == FASE_PAGAMENTO,
        or_(Documento.numero_documento == codigo, Documento.codigo == codigo)).first()
    if not doc: return jsonify({"erro": "Documento de pagamento não encontrado entre os documentos importados do SIAFI."}), 404
    reg.siafi_documento_pagamento = str(doc.numero_documento or doc.codigo)
    reg.siafi_pago_em = _agora_local(); reg.data_pagamento_siafi = date.today()
    db.session.commit()
    return jsonify({"ok": True, "documento": reg.siafi_documento_pagamento, "data_hora": reg.siafi_pago_em.isoformat(sep=" ")})


@dashboard_bp.get("/api/processos-pagamento/documentos-siafi")
def documentos_siafi_processos():
    """Retorna pagamentos do exercício vigente ranqueados por compatibilidade com o processo."""
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    ano = date.today().year
    processo_id = request.args.get("processo_id", type=int)
    reg = None
    if processo_id:
        reg = FaturaCadastro.query.filter_by(id=processo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
        if not reg:
            return jsonify({"erro": "Processo/fatura não encontrado."}), 404
    docs = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_PAGAMENTO,
        Documento.data_emissao >= date(ano, 1, 1),
        Documento.data_emissao <= date(ano, 12, 31)
    ).order_by(Documento.data_emissao.desc()).all()

    esperado_fornecedor = _normalizar_nome_fornecedor(reg.fornecedor) if reg else ""
    esperado_processo = _normalizar_nome_fornecedor(reg.processo) if reg else ""
    esperado_valor = money(reg.valor) if reg else 0
    # A data de referência é o meio da competência cadastrada.
    data_ref = date(reg.ano, reg.mes, min(15, calendar.monthrange(reg.ano, reg.mes)[1])) if reg else date.today()
    vinculados = set()
    outros_cadastros = FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all()
    for cadastro in outros_cadastros:
        if cadastro.id == (reg.id if reg else None):
            continue
        if cadastro.siafi_documento_pagamento:
            vinculados.add(str(cadastro.siafi_documento_pagamento))
        for codigo_alocado in (cadastro.pagamentos or []):
            vinculados.add(str(codigo_alocado))
    resultados = []
    for doc in docs:
        codigos_doc = {str(doc.codigo), str(doc.numero_documento or doc.codigo)}
        if codigos_doc & vinculados:
            continue
        origem = _normalizar_nome_fornecedor(doc.origem_pagamento or "")
        # Não oferecer documentos identificados explicitamente como restos a pagar.
        if "RP" in origem or "RESTOSAPAGAR" in origem:
            continue
        fornecedor = str(doc.favorecido_nome or "")
        fornecedor_norm = _normalizar_nome_fornecedor(fornecedor)
        processo_norm = _normalizar_nome_fornecedor(doc.processo or "")
        valor = money(doc.valor)
        pontos = 0
        motivos = []
        if esperado_processo and processo_norm:
            if esperado_processo == processo_norm or esperado_processo in processo_norm or processo_norm in esperado_processo:
                pontos += 120
                motivos.append("Processo correspondente")
        if esperado_fornecedor and fornecedor_norm:
            if esperado_fornecedor == fornecedor_norm:
                pontos += 100
                motivos.append("Mesmo fornecedor")
            elif esperado_fornecedor in fornecedor_norm or fornecedor_norm in esperado_fornecedor:
                pontos += 70
                motivos.append("Fornecedor semelhante")
        distancia_dias = abs((doc.data_emissao - data_ref).days) if doc.data_emissao else 9999
        if distancia_dias <= 7:
            pontos += 45
        elif distancia_dias <= 30:
            pontos += 35
        elif distancia_dias <= 60:
            pontos += 25
        elif distancia_dias <= 90:
            pontos += 12
        if esperado_valor > 0 and valor > 0:
            diferenca = abs(valor - esperado_valor) / esperado_valor
            if diferenca <= 0.01:
                pontos += 40
                motivos.append("Valor muito próximo")
            elif diferenca <= 0.10:
                pontos += 25
                motivos.append("Valor semelhante")
            elif diferenca <= 0.30:
                pontos += 10
        if not motivos:
            motivos.append("Data mais próxima da competência" if distancia_dias <= 90 else "Pagamento do exercício")
        resultados.append({
            "codigo": str(doc.numero_documento or doc.codigo),
            "data": doc.data_emissao.isoformat() if doc.data_emissao else "",
            "data_br": doc.data_emissao.strftime("%d/%m/%Y") if doc.data_emissao else "",
            "fornecedor": fornecedor, "valor": valor,
            "descricao": str(doc.descricao or "")[:500],
            "pontuacao": pontos, "motivo": " · ".join(motivos),
            "distancia_dias": distancia_dias
        })
    resultados.sort(key=lambda x: (x["pontuacao"], -x["distancia_dias"], x["data"]), reverse=True)
    return jsonify({"documentos": resultados[:500], "total": len(resultados), "ano": ano,
                    "processo": _processo_json(reg) if reg else None})


@dashboard_bp.get("/faturas")
def faturas():
    """Acompanhamento de faturas, pagamentos, deduções e processo administrativo."""
    return render_template("dashboard/faturas.html", unidades=UNIDADES, ano_atual=date.today().year)


@dashboard_bp.post("/api/faturas/atualizar-vinculacao")
def api_atualizar_vinculacao_faturas():
    """Concilia as faturas do exercício com pagamentos cuja descrição contém o processo."""
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    dados = request.get_json(silent=True) or {}
    try:
        ano = int(dados.get("ano") or request.args.get("ano") or date.today().year)
        if ano < 2000 or ano > 2100:
            raise ValueError
    except (TypeError, ValueError):
        return jsonify({"erro": "Ano inválido."}), 400
    from app.services.vinculacao_faturas_service import atualizar_vinculacoes
    try:
        resultado = atualizar_vinculacoes(c["ug"], c["gestao"], ano=ano)
        resultado["ano"] = ano
        resultado["ok"] = True
        return jsonify(resultado)
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception("Falha ao atualizar vinculação de faturas do ano %s", ano)
        return jsonify({"erro": "Não foi possível atualizar as vinculações. Consulte o log da aplicação."}), 500


@dashboard_bp.get("/api/faturas")
def api_faturas():
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    try:
        ano = int(request.args.get("ano", date.today().year))
    except (TypeError, ValueError):
        return jsonify({"erro": "Ano inválido."}), 400
    fornecedor_filtro = (request.args.get("fornecedor") or "").strip()
    somente_cadastros = request.args.get("somente_cadastros") == "1"
    resumo = request.args.get("resumo") == "1"
    codigo_detalhe = (request.args.get("codigo_fatura") or "").strip()
    detalhes = request.args.get("detalhes") == "1"
    if detalhes and not codigo_detalhe:
        return jsonify({"erro": "Informe a fatura para consultar seus detalhes."}), 400
    cadastro_detalhe = codigo_detalhe.startswith("cadastro-")
    id_cadastro_detalhe = codigo_detalhe.removeprefix("cadastro-") if cadastro_detalhe else None
    query = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_LIQUIDACAO,
        Documento.data_emissao >= date(ano, 1, 1), Documento.data_emissao <= date(ano, 12, 31)
    )
    if fornecedor_filtro:
        query = query.filter(or_(Documento.favorecido_nome.ilike(f"%{fornecedor_filtro}%"),
                                    Documento.descricao.ilike(f"%{fornecedor_filtro}%")))
    if codigo_detalhe and not cadastro_detalhe:
        query = query.filter(Documento.codigo == codigo_detalhe)
    liquidacoes = [] if (somente_cadastros or cadastro_detalhe) else query.order_by(Documento.data_emissao.desc()).all()

    # Carrega impactos de liquidação e pagamento em lote. A implementação anterior
    # executava uma consulta por documento (padrão N+1) dentro dos loops.
    codigos_liquidacoes = [str(doc.codigo) for doc in liquidacoes]
    impactos_liquidacao = (EmpenhoImpactado.query.filter(
        EmpenhoImpactado.fase == FASE_LIQUIDACAO,
        EmpenhoImpactado.codigo_documento.in_(codigos_liquidacoes)
    ).all() if codigos_liquidacoes else [])
    impactos_liq_por_documento = {}
    empenhos_relevantes = set()
    for impacto in impactos_liquidacao:
        impactos_liq_por_documento.setdefault(str(impacto.codigo_documento), []).append(impacto)
        empenhos_relevantes.add(str(impacto.empenho_codigo))

    # Pagamentos automáticos: somente documentos que possuem impacto nos empenhos
    # das liquidações do período selecionado. Isso evita carregar pagamentos alheios.
    pagamentos_por_empenho = {}
    if empenhos_relevantes:
        impactos_pagamento = EmpenhoImpactado.query.filter(
            EmpenhoImpactado.fase == FASE_PAGAMENTO,
            EmpenhoImpactado.empenho_codigo.in_(list(empenhos_relevantes))
        ).all()
        codigos_pagamento = {str(i.codigo_documento) for i in impactos_pagamento}
        docs_pagamento = (Documento.query.filter(
            Documento.codigo.in_(codigos_pagamento), Documento.fase == FASE_PAGAMENTO,
            Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"])
        ).all() if codigos_pagamento else [])
        docs_pagamento_por_codigo = {str(d.codigo): d for d in docs_pagamento}
        for impacto in impactos_pagamento:
            pag = docs_pagamento_por_codigo.get(str(impacto.codigo_documento))
            if pag:
                pagamentos_por_empenho.setdefault(str(impacto.empenho_codigo), []).append((pag, impacto))

    linhas = []
    for fat in liquidacoes:
        impactos_fat = impactos_liq_por_documento.get(str(fat.codigo), [])
        codigos_emp = sorted({str(i.empenho_codigo) for i in impactos_fat})
        docs_pag = {}
        for emp_cod in codigos_emp:
            for pag, imp in pagamentos_por_empenho.get(emp_cod, []):
                key = (str(pag.codigo), str(emp_cod))
                docs_pag[key] = (pag, imp)
        lista_pag = []
        total_pago = total_rp = total_deducao = 0.0
        for (cod_pag, emp_cod), (pag, imp) in docs_pag.items():
            vp, vrp = money(imp.valor_pago), money(imp.valor_rp_pago)
            numero = str(pag.numero_documento or pag.codigo)
            deducao = numero.upper().startswith("DR") or "DEDUC" in str(pag.descricao or "").upper()
            if deducao:
                total_deducao += vp + vrp
            else:
                total_pago += vp
                total_rp += vrp
            if not resumo:
                lista_pag.append({
                    "data": pag.data_emissao.strftime("%d/%m/%Y") if pag.data_emissao else "",
                    "competencia_pagamento": pag.data_emissao.strftime("%m/%Y") if pag.data_emissao else "",
                    "documento": numero, "codigo": str(pag.codigo), "empenho": codigo_empenho_exibicao(emp_cod),
                    "valor_exercicio": vp, "valor_rp": vrp, "total": vp + vrp,
                    "tipo": "Dedução/retenção" if deducao else ("Exercício + RP" if vp and vrp else ("RP" if vrp else "Exercício")),
                    "descricao": pag.descricao or ""
                })
        lista_pag.sort(key=lambda x: (x["data"], x["documento"]))
        descricao = str(fat.descricao or "")
        processo, origem_processo = _extrair_processo_fatura(fat)
        valor_fatura = money(fat.valor)
        deducao_pendente = max(0.0, valor_fatura - total_pago - total_rp - total_deducao)
        competencia = fat.data_emissao.strftime("%m/%Y") if fat.data_emissao else ""
        m_comp = re.search(r"(?<!\d)(0?[1-9]|1[0-2])[/.-](20\d{2})(?!\d)", descricao)
        if m_comp:
            competencia = f"{int(m_comp.group(1)):02d}/{m_comp.group(2)}"
        linhas.append({
            "competencia": competencia,
            "data_fatura": fat.data_emissao.strftime("%d/%m/%Y") if fat.data_emissao else "",
            "documento_fatura": str(fat.numero_documento or fat.codigo), "codigo_fatura": str(fat.codigo),
            "fornecedor": fat.favorecido_nome or fat.favorecido or "Não informado",
            "processo": processo or "Não identificado", "descricao": descricao,
            "origem_registro": "Liquidação importada do SIAFI",
            "situacao_identificacao_processo": "identificado" if processo else "não localizado no documento SIAFI",
            "origem_identificacao_processo": origem_processo,
            "valor_fatura": valor_fatura, "total_pago_exercicio": total_pago,
            "total_pago_rp": total_rp, "total_deducoes": total_deducao,
            "saldo_nao_baixado_estimado": deducao_pendente,
            "status_deducao": "Dedução identificada" if total_deducao else "Verificar dedução/retenção",
            "empenhos": [codigo_empenho_exibicao(x) for x in codigos_emp],
            "pagamentos": lista_pag, "pagamentos_quantidade": len(docs_pag),
            "total_pago_calculado": total_pago + total_rp + total_deducao,
            "sem_impacto": not bool(impactos_fat), "acao_orcamentaria": "Não vinculada a uma ação"
        })

    # Cadastros manuais/importados: resolve todos os códigos de pagamento e impactos
    # em duas consultas em lote, em vez de consultar o banco para cada item JSON.
    consulta_manuais = FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano)
    if cadastro_detalhe:
        try:
            consulta_manuais = consulta_manuais.filter(FaturaCadastro.id == int(id_cadastro_detalhe))
        except (TypeError, ValueError):
            return jsonify({"erro": "Identificador de fatura inválido."}), 400
    elif codigo_detalhe:
        consulta_manuais = consulta_manuais.filter(FaturaCadastro.id == -1)
    manuais = consulta_manuais.all()
    codigos_manuais = {str(cod) for reg in manuais for cod in (reg.pagamentos or []) if cod}
    docs_manuais = (Documento.query.filter(
        Documento.codigo.in_(codigos_manuais), Documento.fase == FASE_PAGAMENTO,
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"])
    ).all() if codigos_manuais else [])
    docs_manuais_por_codigo = {str(d.codigo): d for d in docs_manuais}
    impactos_manuais = (EmpenhoImpactado.query.filter(
        EmpenhoImpactado.codigo_documento.in_(list(docs_manuais_por_codigo)),
        EmpenhoImpactado.fase == FASE_PAGAMENTO
    ).all() if docs_manuais_por_codigo else [])
    impactos_manuais_por_documento = {}
    for impacto in impactos_manuais:
        impactos_manuais_por_documento.setdefault(str(impacto.codigo_documento), []).append(impacto)

    for reg in manuais:
        lista_pag=[]; total_ex=total_rp=total_ded=0.0
        for codigo in (reg.pagamentos or []):
            pag = docs_manuais_por_codigo.get(str(codigo))
            if not pag:
                continue
            imps = impactos_manuais_por_documento.get(str(pag.codigo), [])
            valores_pagamento = _valores_pagamento_documento(pag, imps)
            vp=valores_pagamento["valor_exercicio"]; vrp=valores_pagamento["valor_rp"]
            numero=str(pag.numero_documento or pag.codigo)
            ded=numero.upper().startswith("DR") or "DEDUC" in str(pag.descricao or "").upper()
            if ded: total_ded += vp+vrp
            else: total_ex += vp; total_rp += vrp
            if not resumo:
                lista_pag.append({"data":pag.data_emissao.strftime("%d/%m/%Y") if pag.data_emissao else "",
                    "competencia_pagamento":pag.data_emissao.strftime("%m/%Y") if pag.data_emissao else "",
                    "documento":numero,"codigo":str(pag.codigo),"empenho":"","valor_exercicio":vp,"valor_rp":vrp,
                    "total":vp+vrp,"tipo":"Dedução/retenção" if ded else ("RP" if vrp and not vp else ("Exercício + RP" if vp and vrp else "Exercício")),
                    "descricao":pag.descricao or "", "valor_por_referencia_documento":valores_pagamento["valor_por_referencia_documento"],
                    "valor_confirmado_impactos":valores_pagamento["valor_confirmado_impactos"]})
        linhas.append({"competencia":f"{reg.mes:02d}/{reg.ano}","data_fatura":"","documento_fatura":f"Cadastro #{reg.id}",
            "codigo_fatura":f"cadastro-{reg.id}","fornecedor":reg.fornecedor or "Não informado","processo":reg.processo or "Não informado",
            "empenho_codigo":reg.empenho_codigo or "", "empenho": codigo_empenho_exibicao(reg.empenho_codigo) if reg.empenho_codigo else "",
            "descricao":reg.descricao or "Fatura cadastrada manualmente","valor_fatura":money(reg.valor),
            "total_pago_exercicio":total_ex,"total_pago_rp":total_rp,"total_deducoes":total_ded,
            "saldo_nao_baixado_estimado":max(0,money(reg.valor)-total_ex-total_rp-total_ded),
            "status_deducao":"Pago" if (reg.pagamentos or []) or reg.pagamento_manual else ("Pagamento parcial" if total_ex+total_rp+total_ded>0 else "Não pago"),
            "empenhos":[],"pagamentos":lista_pag,"pagamentos_quantidade":len(lista_pag) if not resumo else len(reg.pagamentos or []),
            "pagamentos_automaticos":[str(x) for x in (reg.pagamentos_automaticos or [])],
            "total_pago_calculado":total_ex+total_rp+total_ded,"sem_impacto":False,"cadastro_id":reg.id,"contrato":reg.contrato,"acao_orcamentaria":(reg.categoria.acao_orcamentaria if reg.categoria else "") or "Não classificada","natureza_despesa":(reg.categoria.natureza_despesa if reg.categoria else "") or "Não classificada","origem":reg.origem,"data_pagamento_siafi":reg.data_pagamento_siafi.isoformat() if reg.data_pagamento_siafi else "",
            "pagamento_manual":bool(reg.pagamento_manual),"pagamento_manual_em":reg.pagamento_manual_em.isoformat(sep=" ") if reg.pagamento_manual_em else "","pagamento_manual_por":reg.pagamento_manual_por or "",
            "origem_registro":"Cadastro manual/importado", "situacao_identificacao_processo":"identificado" if reg.processo else "não informado no cadastro"})
    # Sinaliza possíveis duplicidades entre liquidações SIAFI e cadastros manuais.
    # Não remove registros automaticamente: a confirmação exige análise humana,
    # pois duas notas do mesmo fornecedor podem ter mesmo processo/valor.
    grupos_duplicidade = {}
    for linha in linhas:
        processo_linha = str(linha.get("processo") or "").strip()
        if not processo_linha or processo_linha in {"Não identificado", "Não informado"}:
            continue
        competencia_linha = str(linha.get("competencia") or "")
        fornecedor_linha = _normalizar_nome_fornecedor(linha.get("fornecedor"))
        valor_linha = round(money(linha.get("valor_fatura")), 2)
        chave_dup = (processo_linha, competencia_linha, fornecedor_linha, valor_linha)
        grupos_duplicidade.setdefault(chave_dup, []).append(linha)
    possiveis_duplicidades = 0
    for grupo_dup in grupos_duplicidade.values():
        origens = {x.get("origem_registro") for x in grupo_dup}
        if len(grupo_dup) > 1 and len(origens) > 1:
            possiveis_duplicidades += 1
            for linha in grupo_dup:
                linha["possivel_duplicidade"] = True
                linha["alerta_duplicidade"] = "Mesmo processo, fornecedor, competência e valor aparecem em mais de uma origem. Confira antes de consolidar; nenhum registro foi excluído."

    return jsonify({"ano": ano, "campus": c["nome"], "faturas": linhas,
                    "possiveis_duplicidades": possiveis_duplicidades,
                    "observacao": "A listagem diferencia liquidações importadas do SIAFI e cadastros manuais/importados. Registros sem processo identificado são documentos SIAFI cujo campo estruturado e descrição não forneceram número de processo. Possíveis duplicidades entre origens são sinalizadas para conferência, sem exclusão automática. As liquidações tentam associação automática por empenhos impactados; confira pendências de dedução antes de considerá-las confirmadas."})



def _validar_empenho_da_fatura(campus, categoria, empenho_codigo, fornecedor):
    """Garante que o empenho pertence ao contrato e ao fornecedor da fatura."""
    if not empenho_codigo:
        return True
    if not categoria:
        return False
    vinculo = ContratoEmpenho.query.filter_by(
        ug=str(campus["ug"]), gestao=str(campus["gestao"]),
        contrato_id=categoria.id, empenho_codigo=str(empenho_codigo)
    ).first()
    if not vinculo:
        return False
    doc = Documento.query.filter_by(
        ug=str(campus["ug"]), gestao=str(campus["gestao"]),
        fase=FASE_EMPENHO, codigo=str(empenho_codigo)
    ).first()
    if not doc:
        return False
    fornecedor_doc = str(doc.favorecido_nome or doc.favorecido or "").strip()
    fornecedor_fatura = str(fornecedor or "").strip()
    if fornecedor_fatura and fornecedor_doc and not _fornecedor_compativel(
        fornecedor_fatura, fornecedor_doc, "", str(doc.favorecido or "")
    ):
        return False
    return True


@dashboard_bp.post("/api/faturas/cadastrar")
def cadastrar_fatura():
    c = campus_selecionado()
    if not c: return jsonify({"erro":"Campus inválido."}), 400
    d = request.get_json(silent=True) or {}
    try:
        mes, ano = int(d.get("mes")), int(d.get("ano"))
        bruto = str(d.get("valor", "0")).strip().replace("R$", "").replace(" ", "")
        if "," in bruto:
            bruto = bruto.replace(".", "").replace(",", ".")
        valor_decimal = Decimal(bruto or "0")
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100 or not valor_decimal.is_finite() or valor_decimal <= 0:
            raise ValueError()
        valor = float(valor_decimal)
    except (TypeError, ValueError, ArithmeticError):
        return jsonify({"erro":"Não foi possível identificar a competência da célula ou o valor da fatura. Feche o modal e abra novamente a célula."}), 400
    processo = str(d.get("processo","")).strip()
    contrato = str(d.get("contrato","")).strip()
    fornecedor = str(d.get("fornecedor","")).strip()
    descricao = str(d.get("descricao","")).strip()
    empenho_codigo = str(d.get("empenho_codigo") or "").strip() or None
    categoria_fatura = _obter_categoria_contrato(c["ug"], c["gestao"], contrato) if contrato else None
    if empenho_codigo and not _validar_empenho_da_fatura(c, categoria_fatura, empenho_codigo, fornecedor):
        return jsonify({"erro": "O empenho selecionado não está vinculado ao contrato e ao fornecedor desta fatura."}), 409
    chave = hashlib.sha256(f'{c["ug"]}|{c["gestao"]}|{ano}|{mes}|{processo}|{contrato}|{fornecedor}|{empenho_codigo or ""}|{valor:.2f}'.encode()).hexdigest()
    reg = FaturaCadastro.query.filter_by(chave_importacao=chave).first()
    if not reg:
        categoria = categoria_fatura
        reg = FaturaCadastro(ug=str(c["ug"]),gestao=str(c["gestao"]),processo=processo,categoria=categoria,
            fornecedor=fornecedor,descricao=descricao,mes=mes,ano=ano,valor=valor,empenho_codigo=empenho_codigo,pagamentos=[],origem="manual",chave_importacao=chave)
        db.session.add(reg)
    else:
        reg.descricao=descricao
    db.session.commit()
    return jsonify({"ok":True,"id":reg.id,"categoria_id":reg.categoria_id,"duplicada":False})

@dashboard_bp.put("/api/faturas/<int:fatura_id>")
def atualizar_fatura_cadastrada(fatura_id):
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    reg = FaturaCadastro.query.filter_by(
        id=fatura_id, ug=str(c["ug"]), gestao=str(c["gestao"])
    ).first()
    if not reg:
        return jsonify({"erro": "Lançamento cadastrado não encontrado."}), 404
    d = request.get_json(silent=True) or {}
    try:
        mes, ano = int(d.get("mes", reg.mes)), int(d.get("ano", reg.ano))
        bruto = str(d.get("valor", reg.valor)).strip().replace("R$", "").replace(" ", "")
        if "," in bruto:
            bruto = bruto.replace(".", "").replace(",", ".")
        valor = Decimal(bruto or "0")
        if not 1 <= mes <= 12 or not 2000 <= ano <= 2100 or valor < 0:
            raise ValueError()
    except (TypeError, ValueError):
        return jsonify({"erro": "Informe mês, ano e valor válidos."}), 400
    processo = str(d.get("processo", reg.processo)).strip()
    if not processo:
        return jsonify({"erro": "Informe o número do processo."}), 400
    contrato = str(d.get("contrato", reg.contrato or "")).strip()
    fornecedor = str(d.get("fornecedor", reg.fornecedor or "")).strip()
    categoria = _obter_categoria_contrato(c["ug"], c["gestao"], contrato) if contrato else None
    empenho_codigo = str(d.get("empenho_codigo", reg.empenho_codigo or "")).strip() or None
    if empenho_codigo and not _validar_empenho_da_fatura(c, categoria, empenho_codigo, fornecedor):
        return jsonify({"erro": "O empenho selecionado não está vinculado ao contrato e ao fornecedor desta fatura."}), 409

    try:
        # Atualiza a relação da categoria diretamente para manter categoria_id
        # e o objeto relacionado sincronizados nesta mesma sessão ORM.
        reg.categoria = categoria
        reg.empenho_codigo = empenho_codigo
        reg.fornecedor = fornecedor
        reg.mes, reg.ano, reg.valor = mes, ano, valor
        reg.processo = processo
        reg.descricao = str(d.get("descricao", reg.descricao or "")).strip()
        # A chave_importacao identifica a origem do registro e deve permanecer
        # estável durante edições. Recalculá-la podia colidir com outra chave
        # única e impedir a gravação de uma alteração legítima.
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({
            "erro": "Já existe outro lançamento com os mesmos dados de identificação. Verifique processo, contrato, competência, fornecedor e valor."
        }), 409
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Erro ao atualizar lançamento de fatura %s", fatura_id)
        return jsonify({"erro": "O servidor encontrou um erro ao atualizar o lançamento. Consulte o log da aplicação para identificar a causa."}), 500

    return jsonify({
        "ok": True, "id": reg.id, "contrato": reg.contrato,
        "fornecedor": reg.fornecedor, "mes": reg.mes, "ano": reg.ano,
        "empenho_codigo": reg.empenho_codigo or ""
    })


@dashboard_bp.delete("/api/faturas/<int:fatura_id>")
def excluir_fatura_cadastrada(fatura_id):
    """Exclui um lançamento somente quando não há pagamento ou baixa associados."""
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    reg = FaturaCadastro.query.filter_by(
        id=fatura_id, ug=str(c["ug"]), gestao=str(c["gestao"])
    ).first()
    if not reg:
        return jsonify({"erro": "Lançamento cadastrado não encontrado."}), 404
    if reg.pagamentos:
        return jsonify({
            "erro": "Não é possível excluir este lançamento porque existem pagamentos vinculados ao SIAFI. Desvincule os pagamentos antes de excluir."
        }), 409
    if reg.pagamento_manual:
        return jsonify({
            "erro": "Não é possível excluir este lançamento enquanto houver baixa manual registrada. Desfaça a baixa manual antes de excluir."
        }), 409
    db.session.delete(reg)
    db.session.commit()
    return jsonify({"ok": True, "id": fatura_id})


@dashboard_bp.post("/api/faturas/<int:fatura_id>/pagamento-manual")
def marcar_fatura_paga_manual(fatura_id):
    """Registra baixa manual integral sem simular vínculo a documento do SIAFI."""
    c = campus_selecionado()
    reg = FaturaCadastro.query.filter_by(id=fatura_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not reg:
        return jsonify({"erro": "Fatura cadastrada não encontrada."}), 404
    usuario = session.get("suap_user") or {}
    reg.pagamento_manual = True
    reg.pagamento_manual_em = _agora_local()
    reg.pagamento_manual_por = str(usuario.get("nome") or usuario.get("username") or "Usuário autenticado")[:200]
    db.session.commit()
    return jsonify({"ok": True, "pagamento_manual": True,
        "pagamento_manual_em": reg.pagamento_manual_em.isoformat(sep=" "),
        "pagamento_manual_por": reg.pagamento_manual_por})


@dashboard_bp.delete("/api/faturas/<int:fatura_id>/pagamento-manual")
def desfazer_baixa_manual_fatura(fatura_id):
    """Desfaz somente a baixa manual; documentos SIAFI vinculados são preservados."""
    c = campus_selecionado()
    reg = FaturaCadastro.query.filter_by(id=fatura_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not reg:
        return jsonify({"erro": "Fatura cadastrada não encontrada."}), 404
    reg.pagamento_manual = False
    reg.pagamento_manual_em = None
    reg.pagamento_manual_por = None
    db.session.commit()
    return jsonify({"ok": True, "pagamento_manual": False,
        "pagamentos_preservados": list(reg.pagamentos or [])})


@dashboard_bp.post("/api/faturas/<int:fatura_id>/data-pagamento-siafi")
def salvar_data_pagamento_siafi(fatura_id):
    """Registra a data do pagamento no SIAFI para localizar documentos do mesmo dia."""
    c = campus_selecionado()
    reg = FaturaCadastro.query.filter_by(id=fatura_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not reg:
        return jsonify({"erro": "Fatura cadastrada não encontrada."}), 404
    d = request.get_json(silent=True) or {}
    valor = str(d.get("data_pagamento_siafi") or "").strip()
    if valor:
        try:
            reg.data_pagamento_siafi = date.fromisoformat(valor)
        except ValueError:
            return jsonify({"erro": "Informe uma data válida."}), 400
    else:
        reg.data_pagamento_siafi = None
    db.session.commit()
    return jsonify({"ok": True, "data_pagamento_siafi": reg.data_pagamento_siafi.isoformat() if reg.data_pagamento_siafi else ""})

@dashboard_bp.get("/api/faturas/<int:fatura_id>/pagamentos-disponiveis")
def pagamentos_disponiveis_fatura(fatura_id):
    """Lista pagamentos posteriores à competência, do fornecedor e ainda não alocados."""
    c = campus_selecionado()
    reg = FaturaCadastro.query.filter_by(id=fatura_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not reg:
        return jsonify({"erro": "Fatura cadastrada não encontrada."}), 404
    from datetime import date, timedelta
    # A competência é inclusiva. Quando há data inicial do pagamento no SIAFI,
    # procurar documentos desse dia e dos 30 dias seguintes, pois retenções e
    # depósitos em garantia podem ser registrados posteriormente.
    limite = date(reg.ano, reg.mes, 1)
    data_inicial_siafi = reg.data_pagamento_siafi
    data_final_siafi = data_inicial_siafi + timedelta(days=30) if data_inicial_siafi else None
    todos = FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all()
    alocados = {str(cod) for f in todos for cod in (f.pagamentos or [])}
    ja_desta = {str(cod) for cod in (reg.pagamentos or [])}
    total_ja_alocado = 0.0
    if ja_desta:
        impactos_ja_alocados = EmpenhoImpactado.query.filter(
            EmpenhoImpactado.codigo_documento.in_(list(ja_desta)),
            EmpenhoImpactado.fase == FASE_PAGAMENTO
        ).all()
        impactos_agrupados = {}
        for impacto in impactos_ja_alocados:
            impactos_agrupados.setdefault(str(impacto.codigo_documento), []).append(impacto)
        docs_ja_alocados = Documento.query.filter(Documento.codigo.in_(list(ja_desta)), Documento.fase == FASE_PAGAMENTO, Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"])).all()
        total_ja_alocado = sum(_valores_pagamento_documento(doc, impactos_agrupados.get(str(doc.codigo), []))["total"] for doc in docs_ja_alocados)
    q = Documento.query.filter(Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]), Documento.fase == FASE_PAGAMENTO)
    if data_inicial_siafi:
        # Janela inclusiva de 31 dias: data inicial + 30 dias corridos.
        q = q.filter(Documento.data_emissao >= data_inicial_siafi,
                     Documento.data_emissao <= data_final_siafi)
    else:
        q = q.filter(Documento.data_emissao >= limite)
    fornecedor = (reg.fornecedor or "").strip()
    # O fornecedor da fatura pode ser uma sigla/apelido (ex.: CAERN), enquanto o
    # documento SIAFI usa a razão social. Acrescenta os fornecedores associados ao
    # código de contrato e filtra em Python por nome/código normalizado.
    nomes_aceitos = [fornecedor] if fornecedor else []
    codigos_aceitos = []
    if reg.contrato:
        contrato_cfg = ContratoGerencial.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), codigo=str(reg.contrato)).first()
        if contrato_cfg:
            vinculos_cfg = VinculoFornecedorContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), contrato_id=contrato_cfg.id).all()
            for v in vinculos_cfg:
                if v.fornecedor_nome and v.fornecedor_nome not in nomes_aceitos: nomes_aceitos.append(v.fornecedor_nome)
                if v.fornecedor_codigo: codigos_aceitos.append(str(v.fornecedor_codigo))
    # Correspondência textual estrita: só sugere vínculo quando o número do
    # processo da fatura aparece integralmente na descrição do pagamento.
    processo_fatura = str(reg.processo or '').strip()
    processo_digitos = re.sub(r'\D', '', processo_fatura)
    docs = q.order_by(Documento.data_emissao.asc()).all()
    codigos_documentos = [pag.codigo for pag in docs]
    # Mapeia o documento já alocado para a fatura responsável, para exibir
    # os vínculos existentes e permitir corrigir uma associação equivocada.
    faturas_por_pagamento = {}
    for f in todos:
        for cod in (f.pagamentos or []):
            faturas_por_pagamento.setdefault(str(cod), []).append(f)
    pagamentos_ja_vinculados = []
    pagamentos_vinculados_esta_fatura = []
    impactos_por_documento = {}
    if codigos_documentos:
        impactos_candidatos = EmpenhoImpactado.query.filter(
            EmpenhoImpactado.codigo_documento.in_(codigos_documentos),
            EmpenhoImpactado.fase == FASE_PAGAMENTO
        ).all()
        for impacto in impactos_candidatos:
            impactos_por_documento.setdefault(str(impacto.codigo_documento), []).append(impacto)
    docs_por_codigo = {}
    if ja_desta:
        docs_ja_desta = Documento.query.filter(
            Documento.codigo.in_(list(ja_desta)), Documento.ug == str(c["ug"]),
            Documento.gestao == str(c["gestao"]), Documento.fase == FASE_PAGAMENTO
        ).all()
        docs_por_codigo = {str(pag.codigo): pag for pag in docs_ja_desta}
        impactos_ja_desta = EmpenhoImpactado.query.filter(
            EmpenhoImpactado.codigo_documento.in_(list(ja_desta)),
            EmpenhoImpactado.fase == FASE_PAGAMENTO
        ).all()
        impactos_por_documento_atuais = {}
        for impacto in impactos_ja_desta:
            impactos_por_documento_atuais.setdefault(str(impacto.codigo_documento), []).append(impacto)
        for codigo, itens in impactos_por_documento_atuais.items():
            impactos_por_documento[codigo] = itens
    for codigo in sorted(ja_desta):
        pag = docs_por_codigo.get(codigo)
        if not pag:
            continue
        imps = impactos_por_documento.get(codigo, [])
        valores_pagamento = _valores_pagamento_documento(pag, imps)
        vp = valores_pagamento["valor_exercicio"]
        vrp = valores_pagamento["valor_rp"]
        pagamentos_vinculados_esta_fatura.append({
            "codigo": codigo,
            "documento": str(pag.numero_documento or pag.codigo),
            "data": pag.data_emissao.strftime("%d/%m/%Y") if pag.data_emissao else "",
            "fornecedor": pag.favorecido_nome or "Não informado",
            "descricao": pag.descricao or "",
            "valor_exercicio": vp,
            "valor_rp": vrp,
            "total": vp + vrp,
            "valor_por_referencia_documento": valores_pagamento["valor_por_referencia_documento"],
            "valor_confirmado_impactos": valores_pagamento["valor_confirmado_impactos"],
        })
    candidatos = []
    for pag in docs:
        codigo = str(pag.codigo)
        nome_doc = pag.favorecido_nome or ""
        codigo_doc = str(pag.favorecido or "")
        numero_doc = str(pag.numero_documento or pag.codigo).strip().upper()
        descricao_doc = str(pag.descricao or "")
        descricao_digitos = re.sub(r'\D', '', descricao_doc)
        corresponde_processo = bool(processo_digitos and len(processo_digitos) >= 8 and processo_digitos in descricao_digitos)
        nome_norm = _normalizar_nome_fornecedor(nome_doc)
        eh_sem_info = ("SEMINFORMACAO" in nome_norm or nome_norm in {
            "NAOINFORMADO", "NAOINFORMACAO", "NAOINFORMADA", "", "N/A", "NA"
        })
        eh_dr_sem_info = numero_doc.startswith("DR") and eh_sem_info
        corresponde_fornecedor = bool(fornecedor and _fornecedor_compativel(fornecedor, nome_doc))
        corresponde_contrato = (any(_fornecedor_compativel(n, nome_doc) for n in nomes_aceitos)
            or any(_normalizar_nome_fornecedor(x) == _normalizar_nome_fornecedor(codigo_doc) for x in codigos_aceitos))
        imps = impactos_por_documento.get(codigo, [])
        valores_pagamento = _valores_pagamento_documento(pag, imps)
        vp = valores_pagamento["valor_exercicio"]
        vrp = valores_pagamento["valor_rp"]
        total = valores_pagamento["total"]
        if total <= 0:
            continue
        if codigo in alocados and codigo not in ja_desta:
            # Só revelar pagamentos já vinculados quando houver correspondência
            # exata com o processo desta fatura. Nunca listar a relação geral.
            if corresponde_processo:
                for fatura_dona in faturas_por_pagamento.get(codigo, []):
                    if fatura_dona.id == reg.id:
                        continue
                    pagamentos_ja_vinculados.append({
                        "codigo": codigo, "documento": str(pag.numero_documento or pag.codigo),
                        "data": pag.data_emissao.strftime("%d/%m/%Y") if pag.data_emissao else "",
                        "fornecedor": nome_doc, "descricao": descricao_doc,
                        "valor_exercicio": vp, "valor_rp": vrp, "total": total,
                        "valor_por_referencia_documento": valores_pagamento["valor_por_referencia_documento"],
                        "valor_confirmado_impactos": valores_pagamento["valor_confirmado_impactos"],
                        "fatura_id": fatura_dona.id, "processo_fatura": fatura_dona.processo or "",
                        "fornecedor_fatura": fatura_dona.fornecedor or "",
                        "contrato_fatura": fatura_dona.contrato or "",
                        "competencia_fatura": f"{fatura_dona.mes:02d}/{fatura_dona.ano}"
                    })
            continue
        if codigo in alocados:
            continue
        candidatos.append({"codigo": codigo, "documento": str(pag.numero_documento or pag.codigo),
            "data": pag.data_emissao.strftime("%d/%m/%Y") if pag.data_emissao else "",
            "fornecedor": nome_doc, "descricao": descricao_doc,
            "tipo_documento": ("DR — fornecedor SEM INFORMACAO" if eh_dr_sem_info else
                               ("Documento — fornecedor SEM INFORMACAO" if eh_sem_info else "OB/Ordem de pagamento")),
            "valor_exercicio": vp, "valor_rp": vrp, "total": total,
            "valor_por_referencia_documento": valores_pagamento["valor_por_referencia_documento"],
            "valor_confirmado_impactos": valores_pagamento["valor_confirmado_impactos"],
            "ja_vinculado_a_esta_fatura": codigo in ja_desta,
            "corresponde_processo": corresponde_processo,
            "processo_identificado": processo_fatura if corresponde_processo else "",
            "fornecedor_compativel": corresponde_fornecedor,
            "contrato_compativel": bool(corresponde_contrato)})

    # Prioridade: fornecedor informado na fatura; depois fornecedores do contrato;
    # somente quando nenhum dos dois tiver pagamentos, ampliar para todos os elegíveis.
    do_fornecedor = [p for p in candidatos if p["fornecedor_compativel"]]
    do_contrato = [p for p in candidatos if p["contrato_compativel"]]
    if do_fornecedor:
        disponiveis = do_fornecedor
        criterio_busca = "fornecedor"
    elif do_contrato:
        disponiveis = do_contrato
        criterio_busca = "contrato"
    else:
        disponiveis = candidatos
        criterio_busca = "todos"

    # Correspondências exatas do número do processo também entram na lista,
    # mesmo que o favorecido do documento esteja divergente/sem informação.
    codigos_visiveis = {p["codigo"] for p in disponiveis}
    disponiveis.extend(p for p in candidatos if p["corresponde_processo"] and p["codigo"] not in codigos_visiveis)
    fornecedores_vinculados = []
    for nome in nomes_aceitos:
        if nome and nome not in fornecedores_vinculados:
            fornecedores_vinculados.append(nome)
    return jsonify({"fatura_id": reg.id, "fornecedor": fornecedor, "fornecedores_vinculados": fornecedores_vinculados,
        "processo": processo_fatura, "competencia": f"{reg.mes:02d}/{reg.ano}",
        "valor_fatura": money(reg.valor), "total_ja_alocado": total_ja_alocado,
        "saldo_disponivel": max(0.0, money(reg.valor) - total_ja_alocado),
        "pagamentos_ja_alocados": sorted(ja_desta), "pagamentos": disponiveis,
        "pagamentos_vinculados_esta_fatura": pagamentos_vinculados_esta_fatura,
        "pagamentos_vinculados_outras_faturas": pagamentos_ja_vinculados,
        "criterio_busca": criterio_busca,
        "data_pagamento_siafi": reg.data_pagamento_siafi.isoformat() if reg.data_pagamento_siafi else "",
        "observacao": (f"Documentos de todos os favorecidos entre {data_inicial_siafi:%d/%m/%Y} e {data_final_siafi:%d/%m/%Y} (data inicial + 30 dias), ainda não vinculados a outra fatura." if data_inicial_siafi else "Documentos a partir do mês da fatura (inclusive), do fornecedor informado ou sem informação de fornecedor, e não vinculados a outra fatura.")})


@dashboard_bp.post("/api/faturas/<int:fatura_id>/alocar-pagamento")
def alocar_pagamento_fatura(fatura_id):
    c = campus_selecionado()
    reg = FaturaCadastro.query.filter_by(id=fatura_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not reg:
        return jsonify({"erro": "Fatura cadastrada não encontrada."}), 404
    d = request.get_json(silent=True) or {}
    codigos_novos = d.get("codigos_pagamento")
    if codigos_novos is None:
        codigos_novos = [d.get("codigo_pagamento", "")]
    codigos_novos = list(dict.fromkeys(str(x).strip() for x in codigos_novos if str(x).strip()))
    if not codigos_novos:
        return jsonify({"erro": "Selecione pelo menos um pagamento."}), 400
    todos = FaturaCadastro.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all()
    alocados_outros = {str(cod) for f in todos if f.id != reg.id for cod in (f.pagamentos or [])}
    atuais = list(dict.fromkeys(str(x) for x in (reg.pagamentos or [])))
    soma_atual = 0.0
    for codigo in atuais:
        pag = Documento.query.filter_by(codigo=codigo, fase=FASE_PAGAMENTO, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
        if pag:
            imps = EmpenhoImpactado.query.filter_by(codigo_documento=pag.codigo, fase=FASE_PAGAMENTO).all()
            soma_atual += _valores_pagamento_documento(pag, imps)["total"]
    soma_nova = 0.0
    fornecedor_incluido_automaticamente = None
    contrato_cfg = None
    if reg.contrato:
        contrato_cfg = ContratoGerencial.query.filter_by(
            ug=str(c["ug"]), gestao=str(c["gestao"]), codigo=str(reg.contrato)
        ).first()
    for codigo in codigos_novos:
        if codigo in alocados_outros:
            return jsonify({"erro": f"O pagamento {codigo} já está vinculado a outra fatura."}), 409
        pag = Documento.query.filter_by(codigo=codigo, fase=FASE_PAGAMENTO, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
        if not pag:
            return jsonify({"erro": f"Documento de pagamento {codigo} não encontrado para este campus."}), 404
        # A competência é inclusiva: documentos datados dentro do mês da fatura
        # (inclusive o primeiro e o último dia) podem ser vinculados. Só rejeitar
        # documentos anteriores ao primeiro dia da competência.
        from datetime import date
        inicio_competencia = date(reg.ano, reg.mes, 1)
        if pag.data_emissao and pag.data_emissao < inicio_competencia and not (reg.data_pagamento_siafi and pag.data_emissao == reg.data_pagamento_siafi):
            return jsonify({"erro": f"O pagamento {codigo} é anterior à competência da fatura ({reg.mes:02d}/{reg.ano})."}), 400
        nomes_aceitos = [reg.fornecedor or '']
        codigos_aceitos = []
        if contrato_cfg:
            for vinculo_cfg in VinculoFornecedorContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), contrato_id=contrato_cfg.id).all():
                nomes_aceitos.append(vinculo_cfg.fornecedor_nome or '')
                codigos_aceitos.append(str(vinculo_cfg.fornecedor_codigo or ''))
        numero_doc = str(pag.numero_documento or pag.codigo).strip().upper()
        nome_doc = pag.favorecido_nome or ""
        nome_norm = _normalizar_nome_fornecedor(nome_doc)
        pagamento_sem_info = ("SEMINFORMACAO" in nome_norm or nome_norm in {"NAOINFORMADO", "NAOINFORMACAO", "NAOINFORMADA", "", "N/A", "NA"})
        fornecedor_compativel = (any(_fornecedor_compativel(n, nome_doc) for n in nomes_aceitos if n.strip())
            or any(_normalizar_nome_fornecedor(x) == _normalizar_nome_fornecedor(str(pag.favorecido or '')) for x in codigos_aceitos if x))
        pagamento_banco_brasil = _normalizar_nome_fornecedor(nome_doc) in {"BANCODOBRASILSA", "BANCODOBRASIL"} or str(pag.favorecido or "").replace(".", "").replace("/", "").replace("-", "") == "00000000000191"
        from datetime import timedelta
        data_siafi_compativel = bool(reg.data_pagamento_siafi and pag.data_emissao and reg.data_pagamento_siafi <= pag.data_emissao <= reg.data_pagamento_siafi + timedelta(days=30))
        if not fornecedor_compativel and not pagamento_sem_info and not pagamento_banco_brasil and not data_siafi_compativel:
            # Ao vincular explicitamente um pagamento, permitir cadastrar o favorecido
            # que ainda não consta no contrato/fatura. Exige identificação CPF/CNPJ
            # válida e nome informado; nunca cria fornecedor a partir de dado vazio.
            codigo_fornecedor = re.sub(r"\D", "", str(pag.favorecido or ""))
            nome_fornecedor = str(nome_doc or "").strip()
            nome_fornecedor_norm = _normalizar_nome_fornecedor(nome_fornecedor)
            nome_fornecedor_valido = bool(nome_fornecedor_norm) and nome_fornecedor_norm not in {
                "SEMINFORMACAO", "NAOINFORMADO", "NAOINFORMACAO", "NAOINFORMADA"
            }
            if not contrato_cfg or len(codigo_fornecedor) not in (11, 14) or not nome_fornecedor_valido:
                return jsonify({"erro": f"O pagamento {codigo} não corresponde ao fornecedor cadastrado ou associado ao contrato. Para incluí-lo automaticamente, é necessário contrato configurado, nome e CPF/CNPJ identificável."}), 400
            if fornecedor_incluido_automaticamente and _normalizar_nome_fornecedor(fornecedor_incluido_automaticamente) != nome_fornecedor_norm:
                return jsonify({"erro": "Os pagamentos selecionados pertencem a fornecedores diferentes. Vincule cada fornecedor em uma operação separada."}), 400
            vinculo_existente = VinculoFornecedorContrato.query.filter_by(
                ug=str(c["ug"]), gestao=str(c["gestao"]),
                contrato_id=contrato_cfg.id, fornecedor_codigo=codigo_fornecedor
            ).first()
            if not vinculo_existente:
                db.session.add(VinculoFornecedorContrato(
                    ug=str(c["ug"]), gestao=str(c["gestao"]),
                    contrato_id=contrato_cfg.id, fornecedor_codigo=codigo_fornecedor,
                    fornecedor_nome=nome_fornecedor
                ))
            fornecedor_incluido_automaticamente = nome_fornecedor
        imps = EmpenhoImpactado.query.filter_by(codigo_documento=pag.codigo, fase=FASE_PAGAMENTO).all()
        soma_nova += _valores_pagamento_documento(pag, imps)["total"]
    soma_nova_existente = 0.0
    for codigo in codigos_novos:
        if codigo in atuais:
            pag = Documento.query.filter_by(codigo=codigo, fase=FASE_PAGAMENTO, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
            imps = EmpenhoImpactado.query.filter_by(codigo_documento=pag.codigo, fase=FASE_PAGAMENTO).all() if pag else []
            soma_nova_existente += _valores_pagamento_documento(pag, imps)["total"] if pag else 0.0
    total_resultante = soma_atual + soma_nova - soma_nova_existente
    if total_resultante > money(reg.valor) + 0.02:
        return jsonify({"erro": f"A soma dos pagamentos (R$ {total_resultante:,.2f}) ultrapassa a tolerância de arredondamento de R$ 0,02 para a fatura (R$ {money(reg.valor):,.2f})."}), 400
    reg.pagamentos = list(dict.fromkeys(atuais + codigos_novos))
    if fornecedor_incluido_automaticamente:
        # A fatura passa a refletir o favorecido do pagamento selecionado.
        reg.fornecedor = fornecedor_incluido_automaticamente
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify({"erro": "Não foi possível salvar o fornecedor e a vinculação. Atualize a tela e tente novamente."}), 409
    return jsonify({"ok": True, "pagamentos": reg.pagamentos, "total_alocado": total_resultante,
        "saldo_fatura": max(0, money(reg.valor) - total_resultante),
        "fornecedor_incluido_automaticamente": fornecedor_incluido_automaticamente})


@dashboard_bp.post("/api/faturas/<int:fatura_id>/desalocar-pagamento")
def desalocar_pagamento_fatura(fatura_id):
    """Remove um documento da lista de pagamentos vinculados a uma fatura."""
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    reg = FaturaCadastro.query.filter_by(id=fatura_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
    if not reg:
        return jsonify({"erro": "Fatura cadastrada não encontrada."}), 404
    d = request.get_json(silent=True) or {}
    codigo = str(d.get("codigo_pagamento") or "").strip()
    if not codigo:
        return jsonify({"erro": "Informe o documento de pagamento a desvincular."}), 400
    atuais = [str(x) for x in (reg.pagamentos or [])]
    if codigo not in atuais:
        return jsonify({"erro": "Esse pagamento não está vinculado a esta fatura."}), 404
    reg.pagamentos = [x for x in atuais if x != codigo]
    db.session.commit()
    total_alocado = 0.0
    for cod in reg.pagamentos or []:
        pag = Documento.query.filter_by(codigo=cod, fase=FASE_PAGAMENTO, ug=str(c["ug"]), gestao=str(c["gestao"])).first()
        if not pag:
            continue
        imps = EmpenhoImpactado.query.filter_by(codigo_documento=pag.codigo, fase=FASE_PAGAMENTO).all()
        total_alocado += sum(money(i.valor_pago) + money(i.valor_rp_pago) for i in imps)
    return jsonify({"ok": True, "pagamentos": reg.pagamentos, "total_alocado": total_alocado, "saldo_fatura": max(0, money(reg.valor) - total_alocado)})


@dashboard_bp.post("/api/faturas/preview-planilha")
def preview_planilha_faturas():
    c=campus_selecionado()
    if not c: return jsonify({"erro":"Campus inválido."}),400
    arquivo=request.files.get("arquivo")
    if not arquivo: return jsonify({"erro":"Selecione a planilha XLSX."}),400
    try:
        import openpyxl
        wb=openpyxl.load_workbook(arquivo,read_only=True,data_only=True)
        if "PAGAMENTOS" not in wb.sheetnames: return jsonify({"erro":"A planilha não contém a aba PAGAMENTOS."}),400
        ws=wb["PAGAMENTOS"]; todas=ws.iter_rows(values_only=True); headers=None; rows=None
        for candidate in todas:
            nomes_cand=[str(x or "").strip().upper() for x in candidate]
            if "PROCESSO" in nomes_cand and ("MÊS" in nomes_cand or "MES" in nomes_cand) and "ANO" in nomes_cand and "VALOR" in nomes_cand:
                headers=candidate; rows=todas; break
        if headers is None or rows is None:
            return jsonify({"erro":"Não localizei na aba PAGAMENTOS uma linha com as colunas PROCESSO, MÊS, ANO e VALOR."}),400
        nomes=[str(x or "").strip().upper() for x in headers]
        def col(*opcoes):
            for op in opcoes:
                if op in nomes: return nomes.index(op)
            return None
        ip=col("PROCESSO"); ide=col("DESCRIÇÃO","DESCRICAO"); im=col("MÊS","MES"); iy=col("ANO"); ic=col("CONTRATO"); iv=col("VALOR"); iforn=col("FORNECEDOR","FAVORECIDO")
        if im is None or iy is None or iv is None:
            return jsonify({"erro":"A aba PAGAMENTOS precisa ter as colunas MÊS, ANO e VALOR."}),400
        mesmap={"JAN":1,"FEV":2,"MAR":3,"ABR":4,"MAI":5,"JUN":6,"JUL":7,"AGO":8,"SET":9,"OUT":10,"NOV":11,"DEZ":12}
        registros=[]; ignoradas=0
        for row in rows:
            try:
                mesv=row[im]; anov=row[iy]; valv=row[iv]
                if mesv is None or anov is None or valv is None: ignoradas+=1; continue
                try: mes=int(float(mesv))
                except (TypeError,ValueError): mes=mesmap.get(str(mesv).strip().upper()[:3])
                ano=int(float(anov)); texto_valor=str(valv).strip().replace("R$","").replace(" ","")
                if isinstance(valv,str) and "," in texto_valor: texto_valor=texto_valor.replace(".","").replace(",",".")
                valor=float(texto_valor)
                if not mes or not 1<=mes<=12 or not 2000<=ano<=2100 or valor<0: ignoradas+=1; continue
                registros.append({"processo":str(row[ip] or "").strip() if ip is not None else "", "descricao":str(row[ide] or "").strip() if ide is not None else "", "contrato":str(row[ic] or "").strip() if ic is not None else "", "fornecedor":str(row[iforn] or "").strip() if iforn is not None else "", "mes":mes,"ano":ano,"valor":f"{valor:.2f}"})
            except (ValueError,TypeError,IndexError): ignoradas+=1
        return jsonify({"registros":registros,"total":len(registros),"ignoradas":ignoradas})
    except Exception as exc:
        return jsonify({"erro":f"Falha ao ler a planilha: {exc}"}),400


@dashboard_bp.post("/api/faturas/importar-planilha")
def importar_planilha_faturas():
    c=campus_selecionado()
    if not c: return jsonify({"erro":"Campus inválido."}),400
    if request.is_json:
        d=request.get_json(silent=True) or {}; registros=d.get("registros") or []
        inseridas=existentes=ignoradas=0
        try:
            for item in registros:
                try:
                    mes=int(item.get("mes")); ano=int(item.get("ano")); bruto=str(item.get("valor","0")).strip().replace("R$","").replace(" ","")
                    if "," in bruto: bruto=bruto.replace(".","").replace(",",".")
                    valor=Decimal(bruto or "0")
                    if not 1<=mes<=12 or not 2000<=ano<=2100 or not valor.is_finite() or valor<0: raise ValueError()
                    processo=str(item.get("processo","")).strip(); desc=str(item.get("descricao","")).strip(); contrato=str(item.get("contrato","")).strip(); fornecedor=str(item.get("fornecedor","")).strip()
                    key=hashlib.sha256(f'{c["ug"]}|{c["gestao"]}|{ano}|{mes}|{processo}|{contrato}|{desc}|{float(valor):.2f}'.encode()).hexdigest()
                    if FaturaCadastro.query.filter_by(chave_importacao=key).first(): existentes+=1; continue
                    categoria=_obter_categoria_contrato(c["ug"],c["gestao"],contrato)
                    db.session.add(FaturaCadastro(ug=str(c["ug"]),gestao=str(c["gestao"]),processo=processo,categoria=categoria,fornecedor=fornecedor,descricao=desc,mes=mes,ano=ano,valor=float(valor),pagamentos=[],origem="planilha",chave_importacao=key)); inseridas+=1
                except (ValueError,TypeError,ArithmeticError): ignoradas+=1
            db.session.commit()
            return jsonify({"ok":True,"inseridas":inseridas,"já_existentes":existentes,"ignoradas":ignoradas})
        except Exception as exc:
            db.session.rollback(); return jsonify({"erro":f"Falha ao importar os registros: {exc}"}),400
    arquivo=request.files.get("arquivo")
    if not arquivo: return jsonify({"erro":"Selecione a planilha XLSX."}),400
    try:
        import openpyxl
        wb=openpyxl.load_workbook(arquivo,read_only=True,data_only=True)
        if "PAGAMENTOS" not in wb.sheetnames: return jsonify({"erro":"A planilha não contém a aba PAGAMENTOS."}),400
        ws=wb["PAGAMENTOS"]
        # A planilha possui uma linha superior de títulos de fluxo (DIAD/DG) e
        # a segunda linha com os cabeçalhos. Detectar o cabeçalho pelo conteúdo
        # torna a importação resiliente a linhas de título inseridas no futuro.
        todas = ws.iter_rows(values_only=True)
        headers = None
        rows = None
        for idx, candidate in enumerate(todas):
            nomes_cand = [str(x or "").strip().upper() for x in candidate]
            if "PROCESSO" in nomes_cand and ("MÊS" in nomes_cand or "MES" in nomes_cand) and "ANO" in nomes_cand and "VALOR" in nomes_cand:
                headers = candidate
                rows = todas
                break
        if headers is None or rows is None:
            return jsonify({"erro":"Não localizei na aba PAGAMENTOS uma linha com as colunas PROCESSO, MÊS, ANO e VALOR. Confira os cabeçalhos da planilha."}),400
        nomes=[str(x or "").strip().upper() for x in headers]
        def col(*opcoes):
            for op in opcoes:
                if op in nomes: return nomes.index(op)
            return None
        ip=col("PROCESSO"); ide=col("DESCRIÇÃO","DESCRICAO"); im=col("MÊS","MES"); iy=col("ANO")
        ic=col("CONTRATO"); iv=col("VALOR"); iforn=col("FORNECEDOR","FAVORECIDO")
        if im is None or iy is None or iv is None:
            return jsonify({"erro":"A aba PAGAMENTOS precisa ter as colunas MÊS, ANO e VALOR."}),400
        inseridas=atualizadas=ignoradas=0
        for row in rows:
            try:
                mesv=row[im]; anov=row[iy]; valv=row[iv]
                if mesv is None or anov is None or valv is None: ignoradas+=1; continue
                mesmap={"JAN":1,"FEV":2,"MAR":3,"ABR":4,"MAI":5,"JUN":6,"JUL":7,"AGO":8,"SET":9,"OUT":10,"NOV":11,"DEZ":12}
                try:
                    mes = int(float(mesv))
                except (TypeError, ValueError):
                    mes = mesmap.get(str(mesv).strip().upper()[:3])
                ano = int(float(anov))
                if isinstance(valv, str):
                    texto_valor = valv.strip().replace("R$", "").replace(" ", "")
                    if "," in texto_valor:
                        texto_valor = texto_valor.replace(".", "").replace(",", ".")
                    valor = float(texto_valor)
                else:
                    valor = float(valv)
                if not mes or not 1<=mes<=12 or not 2000<=ano<=2100 or valor<0: ignoradas+=1; continue
                processo=str(row[ip] or "").strip() if ip is not None else ""
                desc=str(row[ide] or "").strip() if ide is not None else ""
                contrato=str(row[ic] or "").strip() if ic is not None else ""
                fornecedor=str(row[iforn] or "").strip() if iforn is not None else ""
                key=hashlib.sha256(f'{c["ug"]}|{c["gestao"]}|{ano}|{mes}|{processo}|{contrato}|{desc}|{valor:.2f}'.encode()).hexdigest()
                reg=FaturaCadastro.query.filter_by(chave_importacao=key).first()
                if reg:
                    atualizadas+=1
                    continue
                categoria = _obter_categoria_contrato(c["ug"], c["gestao"], contrato)
                db.session.add(FaturaCadastro(ug=str(c["ug"]),gestao=str(c["gestao"]),processo=processo,categoria=categoria,
                    fornecedor=fornecedor,descricao=desc,mes=mes,ano=ano,valor=valor,pagamentos=[],origem="planilha",chave_importacao=key))
                inseridas+=1
            except (ValueError,TypeError,IndexError): ignoradas+=1
        db.session.commit()
        return jsonify({"ok":True,"inseridas":inseridas,"já_existentes":atualizadas,"ignoradas":ignoradas})
    except Exception as exc:
        db.session.rollback()
        return jsonify({"erro":f"Falha ao importar a planilha: {exc}"}),400

@dashboard_bp.get("/rp")
def rp():
    return render_template("dashboard/rp.html", unidades=UNIDADES, ano_atual=date.today().year)

@dashboard_bp.get("/api/rp")
def api_rp():
    """Consulta o saldo disponível de empenhos inscritos em RP.

    Conceito da tela:
      - ``ano_inscricao`` é o exercício em que o empenho foi emitido;
      - valor inscrito = valor do empenho no exercício de origem;
      - RP pago = soma de ``valor_rp_pago`` nos documentos de pagamento que
        impactaram aquele empenho, desde o exercício seguinte até a data de
        corte;
      - saldo disponível = valor inscrito - RP pago.

    A classificação entre pagamento do exercício e RP vem exclusivamente de
    EmpenhoImpactado, nunca de uma inferência feita pelo número do documento.
    A tela é de consulta/validação e não grava nem altera a execução.
    """
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400

    try:
        ano_atual = int(request.args.get("ano", date.today().year))
        ano_inscricao = int(request.args.get("ano_inscricao", ano_atual - 1))
    except (TypeError, ValueError):
        return jsonify({"erro": "Ano inválido."}), 400

    corte_raw = (request.args.get("corte") or date.today().strftime("%Y-%m-%d")).strip()
    try:
        corte = datetime.strptime(corte_raw, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"erro": "Data de corte inválida. Use AAAA-MM-DD."}), 400

    if ano_inscricao >= ano_atual:
        return jsonify({"erro": "O ano de inscrição deve ser anterior ao ano de utilização."}), 400
    if corte < date(ano_inscricao + 1, 1, 1):
        return jsonify({"erro": "A data de corte deve ser posterior ao exercício de inscrição."}), 400

    inicio_inscricao = date(ano_inscricao, 1, 1)
    fim_inscricao = date(ano_inscricao, 12, 31)
    inicio_rp = date(ano_inscricao + 1, 1, 1)

    empenhos = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
        Documento.data_emissao >= inicio_inscricao,
        Documento.data_emissao <= fim_inscricao,
    ).all()

    por_codigo = {str(e.codigo): e for e in empenhos if e.codigo}
    por_numero = {str(e.numero_documento): e for e in empenhos if e.numero_documento}

    # Pagamentos posteriores ao exercício de inscrição. A API de impactos já
    # informa quanto do documento foi RP; esse é o único valor que reduz o
    # saldo do empenho inscrito em RP.
    pagamentos = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_PAGAMENTO,
        Documento.data_emissao >= inicio_rp,
        Documento.data_emissao <= corte,
    ).all()

    pago_rp_por_empenho = {}
    documentos_rp_por_empenho = {}
    for doc in pagamentos:
        for imp in doc.impactos:
            valor_rp = Decimal(imp.valor_rp_pago or 0)
            if abs(valor_rp) < Decimal("0.005"):
                continue
            codigo = str(imp.empenho_codigo or "")
            emp = por_codigo.get(codigo) or por_numero.get(codigo)
            if not emp:
                continue
            chave = str(emp.codigo)
            pago_rp_por_empenho[chave] = pago_rp_por_empenho.get(chave, Decimal("0")) + valor_rp
            documentos_rp_por_empenho.setdefault(chave, []).append({
                "documento": codigo_empenho_exibicao(doc.codigo),
                "data": doc.data_emissao.strftime("%d/%m/%Y") if doc.data_emissao else "",
                "valor": float(valor_rp),
            })

    # Agrupamento por contrato para a visão gerencial, mantendo também cada
    # empenho para auditoria detalhada.
    grupos = {}
    linhas_empenhos = []
    for emp in empenhos:
        valor = Decimal(emp.valor or 0)
        if valor <= 0:
            continue
        pago_rp = pago_rp_por_empenho.get(str(emp.codigo), Decimal("0"))
        saldo = valor - pago_rp
        if saldo < Decimal("0"):
            saldo = Decimal("0")
        contrato = (emp.contrato or "").strip() or "Sem contrato informado"
        fornecedor = (emp.favorecido_nome or emp.favorecido or "Não informado").strip()
        recurso = _extrair_recurso(emp.raw_json)
        chave = contrato
        g = grupos.setdefault(chave, {
            "contrato": contrato,
            "fornecedor": fornecedor,
            "empenhado": Decimal("0"),
            "rp_pago": Decimal("0"),
            "saldo": Decimal("0"),
            "empenhos": [],
            "recursos": {},
        })
        g["empenhado"] += valor
        g["rp_pago"] += pago_rp
        g["saldo"] += saldo
        g["recursos"][recurso] = g["recursos"].get(recurso, Decimal("0")) + saldo
        g["empenhos"].append({
            "empenho": codigo_empenho_exibicao(emp.codigo),
            "data": emp.data_emissao.strftime("%d/%m/%Y") if emp.data_emissao else "",
            "fornecedor": fornecedor,
            "recurso": recurso,
            "valor_inscrito": float(valor),
            "rp_pago": float(pago_rp),
            "saldo": float(saldo),
            "pagamentos": documentos_rp_por_empenho.get(str(emp.codigo), []),
        })
        linhas_empenhos.append({
            "empenho": codigo_empenho_exibicao(emp.codigo),
            "contrato": contrato,
            "fornecedor": fornecedor,
            "recurso": recurso,
            "valor_inscrito": float(valor),
            "rp_pago": float(pago_rp),
            "saldo": float(saldo),
        })

    linhas = []
    for g in grupos.values():
        g["empenhos"].sort(key=lambda x: x["empenho"])
        g["recursos"] = [
            {"recurso": k, "saldo": float(v)}
            for k, v in sorted(g["recursos"].items(), key=lambda x: x[0])
        ]
        linhas.append({
            "contrato": g["contrato"],
            "fornecedor": g["fornecedor"],
            "empenhado": float(g["empenhado"]),
            "rp_pago": float(g["rp_pago"]),
            "saldo": float(g["saldo"]),
            "quantidade_empenhos": len(g["empenhos"]),
            "empenhos": g["empenhos"],
            "recursos": g["recursos"],
        })
    linhas.sort(key=lambda x: x["saldo"], reverse=True)

    total_inscrito = sum((Decimal(str(x["valor_inscrito"])) for x in linhas_empenhos), Decimal("0"))
    total_rp_pago = sum((Decimal(str(x["rp_pago"])) for x in linhas_empenhos), Decimal("0"))
    total_saldo = sum((Decimal(str(x["saldo"])) for x in linhas_empenhos), Decimal("0"))

    recursos = {}
    for e in linhas_empenhos:
        recursos[e["recurso"]] = recursos.get(e["recurso"], Decimal("0")) + Decimal(str(e["saldo"]))

    return jsonify({
        "campus": c["nome"],
        "ano": ano_atual,
        "ano_inscricao": ano_inscricao,
        "corte": corte.strftime("%d/%m/%Y"),
        "periodo_pagamentos_rp": f"01/01/{ano_inscricao + 1} a {corte.strftime('%d/%m/%Y')}",
        "linhas": linhas,
        "empenhos": linhas_empenhos,
        "totais": {
            "valor_inscrito": float(total_inscrito),
            "rp_pago": float(total_rp_pago),
            "saldo": float(total_saldo),
            "contratos": len(linhas),
            "empenhos": len(linhas_empenhos),
        },
        "recursos": [
            {"recurso": k, "saldo": float(v)}
            for k, v in sorted(recursos.items(), key=lambda x: x[1], reverse=True)
        ],
        "observacao": (
            "Saldo disponível = valor dos empenhos do exercício de inscrição "
            "menos os pagamentos classificados pela API como RP Pago até a data de corte. "
            "A classificação de RP vem de Empenhos Impactados."
        ),
    })

@dashboard_bp.get("/empenhos")
def pagina_empenhos():
    """Página de consulta de empenhos e saldos."""
    return render_template("dashboard/empenhos_consulta.html", unidades=UNIDADES, ano_atual=date.today().year)


@dashboard_bp.get("/api/empenhos")
def empenhos():
    """Consulta individual de empenhos, com impactos financeiros carregados em lote."""
    c = campus_selecionado()
    try:
        ano = int(request.args.get("ano", date.today().year))
    except (TypeError, ValueError):
        return jsonify({"erro": "Ano inválido."}), 400
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    inicio, fim = date(ano, 1, 1), date(ano, 12, 31)
    empenhos_docs = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
        Documento.data_emissao >= inicio, Documento.data_emissao <= fim,
    ).order_by(Documento.data_emissao.desc(), Documento.numero_documento.desc()).all()
    liq = impactos_por_empenho(c["ug"], FASE_LIQUIDACAO, ano)
    pag = impactos_por_empenho(c["ug"], FASE_PAGAMENTO, ano)
    saida = []
    for d in empenhos_docs:
        chaves = {str(d.codigo), str(d.numero_documento or "")}
        liquidado = sum(liq.get(k, 0) for k in chaves)
        pago = sum(pag.get(k, 0) for k in chaves)
        valor = money(d.valor)
        saida.append({
            "empenho": codigo_empenho_exibicao(d.codigo or d.numero_documento),
            "numero": str(d.numero_documento or d.codigo or ""),
            "codigo": str(d.codigo or ""),
            "data": d.data_emissao.strftime("%d/%m/%Y") if d.data_emissao else "",
            "fornecedor": d.favorecido_nome or d.favorecido or "Não informado",
            "codigo_fornecedor": d.favorecido or "",
            "tipo_fornecedor": d.tipo_fornecedor or "Não informado",
            "contrato": d.contrato or "Sem contrato informado",
            "acao": str(d.acao or "Não informado").strip() or "Não informado",
            "natureza": d.natureza_despesa or d.elemento_despesa or "Não informado",
            "recurso": _extrair_recurso(d.raw_json),
            "empenhado": round(valor, 2), "liquidado": round(liquidado, 2),
            "pago": round(pago, 2), "saldo": round(valor - pago, 2),
            "a_liquidar": round(valor - liquidado, 2),
        })
    return jsonify({"empenhos": saida, "total": len(saida), "ano": ano, "campus": c["nome"]})

@dashboard_bp.get("/api/empenhos/historico")
def historico_empenho():
    """Retorna o histórico de emissão/reforços/anulações e utilização do empenho."""
    c = campus_selecionado()
    codigo = str(request.args.get("codigo", "")).strip()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    if not codigo:
        return jsonify({"erro": "Informe o código do empenho."}), 400

    # A lista usa codigo interno do documento, número SIAFI ou código exibido.
    # Procuramos por ambos os identificadores porque a importação pode guardar
    # o número do empenho em campos distintos conforme a origem do arquivo.
    doc_emp = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
        or_(Documento.codigo == codigo, Documento.numero_documento == codigo),
    ).first()
    chaves = {codigo}
    if doc_emp:
        chaves.update({str(doc_emp.codigo or ""), str(doc_emp.numero_documento or "")})
    chaves = {x for x in chaves if x}
    movs = EmpenhoMovimento.query.filter(
        EmpenhoMovimento.ug == str(c["ug"]),
        EmpenhoMovimento.gestao == str(c["gestao"]),
        or_(EmpenhoMovimento.empenho_codigo.in_(chaves), EmpenhoMovimento.numero_documento.in_(chaves)),
    ).order_by(EmpenhoMovimento.data_operacao, EmpenhoMovimento.id).all()

    eventos = []
    acumulado = Decimal("0.00")
    for m in movs:
        op = str(m.operacao or "Movimentação").upper()
        valor = Decimal(m.valor or 0)
        if any(t in op for t in ("ANUL", "CANCEL", "ESTORNO", "REDUCAO", "REDUÇÃO")):
            acumulado -= abs(valor)
        elif any(t in op for t in ("INCLUSAO", "INCLUSÃO", "EMISSAO", "EMISSÃO", "REFORCO", "REFORÇO")):
            acumulado += abs(valor)
        eventos.append({
            "data": m.data_operacao.strftime("%d/%m/%Y") if m.data_operacao else "",
            "operacao": m.operacao or "Movimentação", "documento": m.numero_documento or "",
            "descricao": "Emissão/reforço/anulação do empenho", "valor": round(float(valor), 2),
            "acumulado": round(float(acumulado), 2), "ordem": m.data_operacao.isoformat() if m.data_operacao else "",
        })

    # Liquidações e pagamentos são a utilização do empenho; buscar impactos em
    # lote e associar seus documentos evita consultas individuais por movimento.
    impactos = EmpenhoImpactado.query.filter(EmpenhoImpactado.empenho_codigo.in_(chaves)).all()
    codigos_doc = {str(i.codigo_documento) for i in impactos if i.codigo_documento}
    if codigos_doc:
        docs_uso = Documento.query.filter(
            Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
            Documento.fase.in_([FASE_LIQUIDACAO, FASE_PAGAMENTO]), Documento.codigo.in_(codigos_doc),
        ).order_by(Documento.data_emissao, Documento.codigo).all()
        imps_por_doc = {}
        for imp in impactos:
            imps_por_doc.setdefault(str(imp.codigo_documento), []).append(imp)
        for d in docs_uso:
            relacionados = imps_por_doc.get(str(d.codigo), [])
            if d.fase == FASE_LIQUIDACAO:
                valor = sum((Decimal(i.valor_liquidado or 0) for i in relacionados), Decimal("0.00"))
                operacao = "Uso — liquidação"
            else:
                valor = sum((Decimal(i.valor_pago or 0) + Decimal(i.valor_rp_pago or 0) for i in relacionados), Decimal("0.00"))
                operacao = "Uso — pagamento"
            eventos.append({
                "data": d.data_emissao.strftime("%d/%m/%Y") if d.data_emissao else "",
                "operacao": operacao, "documento": d.numero_documento or d.codigo or "",
                "descricao": d.descricao or d.favorecido_nome or d.favorecido or "Documento de execução",
                "valor": round(float(valor), 2), "acumulado": round(float(acumulado), 2),
                "ordem": d.data_emissao.isoformat() if d.data_emissao else "",
            })
    eventos.sort(key=lambda x: (x.get("ordem", ""), x.get("documento", "")))
    return jsonify({
        "codigo": codigo,
        "fornecedor": ((doc_emp.favorecido_nome if doc_emp else "") or (doc_emp.favorecido if doc_emp else "") or ""),
        "valor_atual": round(float(doc_emp.valor or 0), 2) if doc_emp else round(float(acumulado), 2),
        "movimentos": [{k: v for k, v in ev.items() if k != "ordem"} for ev in eventos],
    })

@dashboard_bp.get("/api/orcamento")
def api_orcamento():
    c = campus_selecionado(); ano = int(request.args.get("ano", 2026))
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    rows = Orcamento.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano).all()
    alteracoes = AlteracaoRubrica.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano).all()
    if not rows and not alteracoes:
        return jsonify(None)
    valores_ajustados = {str(o.categoria): Decimal(str(o.valor or 0)) for o in rows}
    for a in alteracoes:
        valores_ajustados[a.rubrica_origem] = valores_ajustados.get(a.rubrica_origem, Decimal("0")) - Decimal(str(a.valor or 0))
        if a.tipo != "centralizacao_reitoria":
            valores_ajustados[a.rubrica_destino] = valores_ajustados.get(a.rubrica_destino, Decimal("0")) + Decimal(str(a.valor or 0))
    valores_ajustados = {k: max(Decimal("0"), v) for k, v in valores_ajustados.items()}
    try: ini,fim=periodo_query(ano)
    except ValueError as exc:return jsonify({"erro":str(exc)}),400
    r = ExecucaoService(c["ug"], c["gestao"]).resumo(ini,fim)
    e = sum(v["Empenhado"] for v in r.values()); l = sum(v["Liquidado"] for v in r.values()); p = sum(v["Pago 2026"] for v in r.values()); rp = sum(v["RP Pago"] for v in r.values())
    base = sum(money(o.valor) for o in rows)
    rp0 = sum(money(o.saldo_rp_inicial) for o in rows if o.saldo_rp_inicial is not None)
    return jsonify({
        "ano": ano, "dotacao_inicial": base, "dotacao_atualizada": sum(valores_ajustados.values(), Decimal("0")),
        "saldo_rp_inicial": rp0, "empenhado": e, "liquidado": l, "pago": p,
        "rp_pago": rp, "saldo_rp": max(0, rp0-rp),
        "percentuais": {"empenhado": e/base*100 if base else 0, "liquidado": l/base*100 if base else 0, "pago": p/base*100 if base else 0},
        "categorias": [{"categoria": cat, "valor": float(valor), "saldo_rp_inicial": money(next((o.saldo_rp_inicial for o in rows if o.categoria == cat), 0))} for cat, valor in sorted(valores_ajustados.items())],
        "alteracoes": [{"id": a.id, "origem": a.rubrica_origem, "destino": a.rubrica_destino, "valor": money(a.valor), "tipo": a.tipo, "justificativa": a.justificativa or "", "criado_em": a.criado_em.isoformat() if a.criado_em else ""} for a in sorted(alteracoes, key=lambda x:x.id, reverse=True)]
    })

@dashboard_bp.post("/api/alteracoes-rubrica")
def api_criar_alteracao_rubrica():
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    dados = request.get_json(silent=True) or {}
    try:
        ano = int(dados.get("ano", 2026))
        origem = str(dados.get("origem") or "").strip()
        destino = str(dados.get("destino") or "").strip()
        tipo = str(dados.get("tipo") or "transferencia").strip()
        raw = str(dados.get("valor") or "").strip()
        valor = Decimal(raw.replace(".", "").replace(",", ".")) if "," in raw else Decimal(raw)
        justificativa = str(dados.get("justificativa") or "").strip()
        if not origem or (tipo != "centralizacao_reitoria" and not destino):
            raise ValueError("Informe a rubrica de origem e destino.")
        if origem == destino:
            raise ValueError("A origem e o destino devem ser diferentes.")
        if tipo not in ("transferencia", "centralizacao_reitoria"):
            raise ValueError("Tipo de alteração inválido.")
        if valor <= 0:
            raise ValueError("O valor deve ser maior que zero.")
        saldo_origem = next((Decimal(str(o.valor or 0)) for o in Orcamento.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano, categoria=origem).all()), Decimal("0"))
        anteriores = AlteracaoRubrica.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano, rubrica_origem=origem).all()
        saldo_origem -= sum((Decimal(str(a.valor or 0)) for a in anteriores), Decimal("0"))
        if saldo_origem < valor:
            raise ValueError(f"Saldo insuficiente na rubrica de origem. Saldo disponível: R$ {saldo_origem:.2f}.")
        if tipo == "centralizacao_reitoria":
            destino = "Centralização para Reitoria"
        else:
            existe_destino = Orcamento.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano, categoria=destino).first()
            if not existe_destino:
                raise ValueError("A rubrica de destino precisa estar cadastrada no orçamento deste campus.")
        a = AlteracaoRubrica(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano, rubrica_origem=origem, rubrica_destino=destino, valor=valor, tipo=tipo, justificativa=justificativa)
        db.session.add(a); db.session.commit()
        return jsonify({"ok": True, "id": a.id})
    except (ValueError, ArithmeticError) as exc:
        db.session.rollback()
        return jsonify({"erro": str(exc)}), 400
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Falha ao registrar alteração de rubrica")
        return jsonify({"erro": "Não foi possível registrar a alteração."}), 500

@dashboard_bp.get("/api/orcamento-acoes")
def api_orcamento_acoes():
    c = campus_selecionado()
    ano = int(request.args.get("ano", 2026))
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    rows = db.session.query(Documento.acao).filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO, Documento.acao.isnot(None),
        Documento.data_emissao >= date(ano,1,1), Documento.data_emissao <= date(ano,12,31)
    ).distinct().order_by(Documento.acao).all()
    acoes = [str(r[0]).strip() for r in rows if str(r[0] or "").strip()]
    return jsonify(acoes)

@dashboard_bp.route("/orcamento", methods=["GET", "POST"])
def orcamento():
    if request.method == "POST":
        try:
            c = next((u for u in UNIDADES if u["slug"] == request.form.get("campus") and u.get("ug")), None)
            if not c:
                raise ValueError("Campus inválido.")
            categoria = str(request.form.get("categoria") or "").strip()
            if not categoria:
                raise ValueError("Selecione uma Categoria (Ação).")
            ano = int(request.form.get("ano", 2026))
            raw_valor = str(request.form.get("valor") or "").strip()
            if not raw_valor:
                raise ValueError("Informe o valor do orçamento.")
            dec = lambda v: Decimal(str(v or "").replace(".", "").replace(",", "."))
            valor = dec(raw_valor)
            if valor < 0:
                raise ValueError("O valor do orçamento não pode ser negativo.")
            raw_rp = str(request.form.get("saldo_rp_inicial") or "").strip()
            rp = dec(raw_rp) if raw_rp else None
            if rp is not None and rp < 0:
                raise ValueError("O saldo inicial de RP não pode ser negativo.")

            o = Orcamento.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano, categoria=categoria).first()
            if not o:
                o = Orcamento(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano, categoria=categoria)
                db.session.add(o)
            o.valor = valor
            o.saldo_rp_inicial = rp
            # Mantém compatibilidade com telas antigas que consultem a dotação.
            o.dotacao_inicial = valor
            o.dotacao_atualizada = valor
            db.session.commit()
            return jsonify({"ok": True, "categoria": categoria, "valor": float(valor), "saldo_rp_inicial": float(rp) if rp is not None else None})
        except Exception as e:
            db.session.rollback()
            return jsonify({"erro": str(e)}), 400
    return render_template("orcamento/form.html", unidades=UNIDADES)

