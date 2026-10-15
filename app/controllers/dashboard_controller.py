import json
from decimal import Decimal
from datetime import date, datetime
from types import SimpleNamespace
import calendar
import re
from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import func
from app import db
from app.models import Documento, EmpenhoImpactado, Orcamento, EmpenhoMovimento, ExecucaoPortalMensal, ContratoGerencial, VinculoFornecedorContrato
from app.services.execucao_service import ExecucaoService

dashboard_bp = Blueprint("dashboard", __name__)
with open("config/unidades_gestoras.json", encoding="utf-8") as f: UNIDADES=json.load(f)
with open("config/fonte_dados.json", encoding="utf-8") as f: FONTE_DADOS=json.load(f)
FASE_EMPENHO,FASE_LIQUIDACAO,FASE_PAGAMENTO=1,2,3

def campus_selecionado():
    slug=request.args.get("campus","natal-zona-norte"); return next((u for u in UNIDADES if u["slug"]==slug and u.get("ug")),None)
def money(v): return float(v or 0)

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

    return jsonify({
        "fonte": "Portal da Transparência do Governo Federal",
        "dados_atualizados_ate": dados_ate,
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
    orc_por_cat={str(o.categoria or "").strip():money(o.valor) for o in orcamentos}

    rows_exec = _execucao_rows_por_periodo(c["ug"], c["gestao"], f"{ano:04d}-01", f"{ano:04d}-12")
    acumulado={}
    for r in rows_exec:
        cat=str(r.acao or "Não informado").strip() or "Não informado"
        item=acumulado.setdefault(cat,{"empenhado":Decimal("0"),"liquidado":Decimal("0"),"pago":Decimal("0")})
        item["empenhado"] += Decimal(r.empenhado or 0)
        item["liquidado"] += Decimal(r.liquidado or 0)
        item["pago"] += Decimal(r.pago or 0)

    dados=[]
    for cat,item in acumulado.items():
        o=orc_por_cat.get(cat)
        e,l,p=money(item["empenhado"]),money(item["liquidado"]),money(item["pago"])
        dados.append({"categoria":cat,"acao_curta":simplificar_acao(cat),"orcamento":o,"empenhado":e,"liquidado":l,"pago":p,
            "perc_empenhado":(e/o*100) if o else None,"perc_liquidado":(l/o*100) if o else None,
            "perc_pago":(p/o*100) if o else None,"saldo_empenhar":(o-e) if o is not None else None})
    for cat,o in orc_por_cat.items():
        if not any(d["categoria"]==cat for d in dados):
            dados.append({"categoria":cat,"acao_curta":simplificar_acao(cat),"orcamento":o,"empenhado":0,"liquidado":0,"pago":0,
                "perc_empenhado":0,"perc_liquidado":0,"perc_pago":0,"saldo_empenhar":o})
    dados.sort(key=lambda d:(-(d["orcamento"] or 0),str(d["categoria"]).lower()))
    return jsonify({"campus":c["nome"],"ano":ano,"data_corte":"dados oficiais do Portal já importados no banco",
        "observacao":"Execução mensal e execução por ação usam o mesmo fechamento oficial persistido em ExecucaoPortalMensal, com fallback de gestão aplicado por competência apenas para bases antigas.",
        "categorias":dados,"globais":{"orcamento_conhecido":sum(orc_por_cat.values()),
        "quantidade_categorias_com_orcamento":len(orc_por_cat),
        "empenhado_nas_categorias_com_orcamento":sum(d["empenhado"] for d in dados if d["orcamento"] is not None),
        "falta_empenhar_nas_categorias_com_orcamento":sum(max(0,d["saldo_empenhar"]) for d in dados if d["saldo_empenhar"] is not None),
        "empenhado_total_identificado":sum(d["empenhado"] for d in dados),"liquidado_total_identificado":sum(d["liquidado"] for d in dados),"pago_total_identificado":sum(d["pago"] for d in dados)}})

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
    for codigo, item in consolidados.items():
        valor = item["valor"].quantize(Decimal("0.01"))
        if abs(valor) < Decimal("0.005"):
            continue
        d = item["emp"]
        empenhos.append({
            "empenho": codigo_empenho_exibicao(codigo),
            "data": item["data"].strftime("%d/%m/%Y") if item["data"] else "",
            "fornecedor": d.favorecido_nome or d.favorecido or "Não informado",
            "contrato": d.contrato or "",
            "natureza": d.natureza_despesa or d.elemento_despesa or "Não informado",
            "valor": valor,
            "valor_atual": money(d.valor),
            "divergencia": item["divergencia"],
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
    })



@dashboard_bp.get("/configuracoes/contratos")
def configuracoes_contratos():
    return render_template("dashboard/configuracoes_contratos.html", unidades=UNIDADES)


@dashboard_bp.get("/api/configuracoes/contratos")
def api_configuracoes_contratos():
    c = campus_selecionado()
    if not c: return jsonify({"erro": "Campus inválido."}), 400
    contratos = ContratoGerencial.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).order_by(ContratoGerencial.codigo).all()
    vinculos = VinculoFornecedorContrato.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"])).all()
    # Fornecedores conhecidos no cadastro de empenhos; um fornecedor pode ter vários contratos.
    empenhos = Documento.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), fase=FASE_EMPENHO).all()
    fornecedores = {}
    for d in empenhos:
        codigo = str(d.favorecido or d.favorecido_nome or "").strip()
        nome = str(d.favorecido_nome or d.favorecido or "Não informado").strip()
        if codigo: fornecedores[codigo] = {"codigo": codigo, "nome": nome}
    return jsonify({"contratos": [{"id": x.id, "codigo": x.codigo, "descricao": x.descricao} for x in contratos],
        "vinculos": [{"id": v.id, "fornecedor_codigo": v.fornecedor_codigo, "fornecedor_nome": v.fornecedor_nome or "", "contrato_id": v.contrato_id, "contrato_codigo": v.contrato.codigo} for v in vinculos],
        "fornecedores": sorted(fornecedores.values(), key=lambda x: x["nome"].casefold())})


@dashboard_bp.post("/api/configuracoes/contratos")
def api_criar_contrato_gerencial():
    c = campus_selecionado(); data = request.get_json(silent=True) or {}
    codigo = str(data.get("codigo") or "").strip(); descricao = str(data.get("descricao") or "").strip()
    if not c or not codigo: return jsonify({"erro": "Informe um código de contrato e um campus válido."}), 400
    existente = ContratoGerencial.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), codigo=codigo).first()
    if existente: return jsonify({"erro": "Esse código de contrato já está cadastrado."}), 409
    item = ContratoGerencial(ug=str(c["ug"]), gestao=str(c["gestao"]), codigo=codigo, descricao=descricao or None)
    db.session.add(item); db.session.commit()
    return jsonify({"ok": True, "id": item.id})


@dashboard_bp.delete("/api/configuracoes/contratos/<int:contrato_id>")
def api_excluir_contrato_gerencial(contrato_id):
    c = campus_selecionado(); item = ContratoGerencial.query.filter_by(id=contrato_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not item: return jsonify({"erro": "Contrato não encontrado."}), 404
    VinculoFornecedorContrato.query.filter_by(contrato_id=item.id).delete(synchronize_session=False)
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
    return jsonify({"ok": True})


@dashboard_bp.delete("/api/configuracoes/contratos/vinculos/<int:vinculo_id>")
def api_excluir_vinculo_fornecedor_contrato(vinculo_id):
    c = campus_selecionado(); item = VinculoFornecedorContrato.query.filter_by(id=vinculo_id, ug=str(c["ug"]), gestao=str(c["gestao"])).first() if c else None
    if not item: return jsonify({"erro": "Vínculo não encontrado."}), 404
    db.session.delete(item); db.session.commit(); return jsonify({"ok": True})


@dashboard_bp.get("/pagamentos")
def pagamentos_contratos():
    """Painel de pagamentos por contrato e competência, com detalhamento clicável."""
    return render_template("dashboard/pagamentos.html", unidades=UNIDADES, ano_atual=date.today().year)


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
    for doc in docs:
        impactos = EmpenhoImpactado.query.filter_by(codigo_documento=doc.codigo, fase=FASE_PAGAMENTO).all()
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
    for doc in pagamentos:
        impactos = EmpenhoImpactado.query.filter_by(
            codigo_documento=doc.codigo, fase=FASE_PAGAMENTO
        ).all()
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
    for doc in pagamentos_ant:
        impactos = EmpenhoImpactado.query.filter_by(
            codigo_documento=doc.codigo, fase=FASE_PAGAMENTO
        ).all()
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
        impactos = EmpenhoImpactado.query.filter_by(
            codigo_documento=doc.codigo, fase=FASE_PAGAMENTO
        ).all()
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

    linhas = sorted(
        fornecedores.values(),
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

@dashboard_bp.get("/api/empenhos")
def empenhos():
    c=campus_selecionado();ano=int(request.args.get("ano",2026))
    if not c:return jsonify({"erro":"Campus inválido."}),400
    emp=Documento.query.filter(Documento.ug==str(c["ug"]),Documento.fase==1,Documento.data_emissao>=date(ano,1,1),Documento.data_emissao<=date(ano,12,31)).all();liq=impactos_por_empenho(c["ug"],2,ano);pag=impactos_por_empenho(c["ug"],3,ano);grupos={}
    for d in emp:
        key=(d.favorecido or "",d.contrato or "Sem contrato informado");g=grupos.setdefault(key,{"fornecedor":d.favorecido_nome or d.favorecido or "Não informado","codigo_fornecedor":d.favorecido or "","tipo_fornecedor":d.tipo_fornecedor or "Não informado","contrato":d.contrato or "Sem contrato informado","empenhado":0,"liquidado":0,"pago":0,"empenhos":[]});e=money(d.valor);chaves={str(d.codigo),str(d.numero_documento or "")};l=sum(liq.get(k,0) for k in chaves);p=sum(pag.get(k,0) for k in chaves);g["empenhado"]+=e;g["liquidado"]+=l;g["pago"]+=p;g["empenhos"].append({"documento":codigo_empenho_exibicao(d.codigo),"data":d.data_emissao.strftime("%d/%m/%Y") if d.data_emissao else "","valor":e,"liquidado":l,"pago":p,"saldo":e-p,"a_liquidar":e-l,"natureza":d.natureza_despesa or d.elemento_despesa or "Não informado"})
    out=list(grupos.values())
    for g in out:g["saldo"]=g["empenhado"]-g["pago"];g["a_liquidar"]=g["empenhado"]-g["liquidado"]
    return jsonify(sorted(out,key=lambda x:x["empenhado"],reverse=True))

@dashboard_bp.get("/api/orcamento")
def api_orcamento():
    c = campus_selecionado(); ano = int(request.args.get("ano", 2026))
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    rows = Orcamento.query.filter_by(ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano).all()
    if not rows:
        return jsonify(None)
    try: ini,fim=periodo_query(ano)
    except ValueError as exc:return jsonify({"erro":str(exc)}),400
    r = ExecucaoService(c["ug"], c["gestao"]).resumo(ini,fim)
    e = sum(v["Empenhado"] for v in r.values()); l = sum(v["Liquidado"] for v in r.values()); p = sum(v["Pago 2026"] for v in r.values()); rp = sum(v["RP Pago"] for v in r.values())
    base = sum(money(o.valor) for o in rows)
    rp0 = sum(money(o.saldo_rp_inicial) for o in rows if o.saldo_rp_inicial is not None)
    return jsonify({
        "ano": ano, "dotacao_inicial": base, "dotacao_atualizada": base,
        "saldo_rp_inicial": rp0, "empenhado": e, "liquidado": l, "pago": p,
        "rp_pago": rp, "saldo_rp": max(0, rp0-rp),
        "percentuais": {"empenhado": e/base*100 if base else 0, "liquidado": l/base*100 if base else 0, "pago": p/base*100 if base else 0},
        "categorias": [{"categoria": o.categoria, "valor": money(o.valor), "saldo_rp_inicial": money(o.saldo_rp_inicial)} for o in rows]
    })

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

