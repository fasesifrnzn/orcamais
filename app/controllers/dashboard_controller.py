import json
from decimal import Decimal
from datetime import date, datetime
from types import SimpleNamespace
import calendar
import re
from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import func
from app import db
from app.models import Documento, EmpenhoImpactado, Orcamento, EmpenhoMovimento, ExecucaoPortalMensal
from app.services.execucao_service import ExecucaoService

dashboard_bp = Blueprint("dashboard", __name__)
with open("config/unidades_gestoras.json", encoding="utf-8") as f: UNIDADES=json.load(f)
with open("config/fonte_dados.json", encoding="utf-8") as f: FONTE_DADOS=json.load(f)
FASE_EMPENHO,FASE_LIQUIDACAO,FASE_PAGAMENTO=1,2,3

def campus_selecionado():
    slug=request.args.get("campus","natal-zona-norte"); return next((u for u in UNIDADES if u["slug"]==slug and u.get("ug")),None)
def money(v): return float(v or 0)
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

@dashboard_bp.get("/fornecedores")
def fornecedores():
    return render_template("dashboard/fornecedores.html", unidades=UNIDADES)

@dashboard_bp.get("/api/fornecedores-pagamentos")
def fornecedores_pagamentos():
    """Pagamentos 2026 por fornecedor, mês a mês, com projeção até dezembro.

    A fonte de pagamento é a fase 3 já importada do Portal da Transparência.
    Para evitar atribuição incorreta, cada pagamento é vinculado ao empenho
    retornado no impacto; o fornecedor é herdado do empenho de 2026 quando
    ele existe. Pagamentos de RP são mantidos separados.

    O Portal API informa o RP efetivamente pago, mas não fornece no mesmo
    conjunto o saldo de RP ainda disponível por fornecedor. Portanto, o
    endpoint expõe `rp_saldo` como zero até que esse dado seja informado por
    fonte própria (ex.: SIAFI/STA ou cadastro manual). Nunca estima RP por
    rateio, para não distorcer a necessidade de novos empenhos.
    """
    c = campus_selecionado()
    ano = int(request.args.get("ano", 2026))
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400

    inicio_ano = date(ano, 1, 1)
    fim_ano = date(ano, 12, 31)

    # Empenhos vigentes do exercício: o valor atual do Documento representa
    # o saldo/valor vigente do NE, enquanto o histórico é usado para o
    # empenhado mensal no dashboard.
    empenhos = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
        Documento.data_emissao >= inicio_ano,
        Documento.data_emissao <= fim_ano,
    ).all()

    por_codigo = {}
    por_numero = {}
    fornecedores = {}

    def chave_fornecedor(codigo, nome):
        codigo = str(codigo or "").strip()
        nome = str(nome or "").strip()
        # O código do favorecido é o identificador preferencial. Quando não
        # existe, usa o nome normalizado como fallback.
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
                "falta_empenhar": 0.0,
                "media_mensal": 0.0,
                "estimativa_restante": 0.0,
                "estimativa_total_ano": 0.0,
                "empenhos": [],
            }
            fornecedores[chave] = g
        return g

    for emp in empenhos:
        codigo = str(emp.codigo or "")
        numero = str(emp.numero_documento or "")
        por_codigo[codigo] = emp
        if numero:
            por_numero[numero] = emp
        g = obter_fornecedor(emp.favorecido, emp.favorecido_nome or emp.favorecido)
        valor_atual = money(emp.valor)
        g["empenhado_atual"] += valor_atual
        g["empenhos"].append({
            "empenho": codigo_empenho_exibicao(codigo),
            "valor_atual": valor_atual,
            "data": emp.data_emissao.strftime("%d/%m/%Y") if emp.data_emissao else "",
            "contrato": emp.contrato or "",
        })

    pagamentos = Documento.query.filter(
        Documento.ug == str(c["ug"]),
        Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_PAGAMENTO,
        Documento.data_emissao >= inicio_ano,
        Documento.data_emissao <= fim_ano,
    ).all()

    # Último mês com dados efetivamente pagos. É o corte usado na média e na
    # projeção; meses futuros não entram como zeros na média.
    meses_com_dado = set()
    for doc in pagamentos:
        if not doc.data_emissao:
            continue
        impactos = EmpenhoImpactado.query.filter_by(
            codigo_documento=doc.codigo, fase=FASE_PAGAMENTO
        ).all()
        for imp in impactos:
            if money(imp.valor_pago) > 0:
                meses_com_dado.add(doc.data_emissao.month)

    mes_corte = max(meses_com_dado) if meses_com_dado else 0
    meses_decorridos = mes_corte if mes_corte else 0
    meses_restantes = max(0, 12 - mes_corte) if mes_corte else 0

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
            else:
                codigo_f = doc.favorecido
                nome_f = doc.favorecido_nome or doc.favorecido

            g = obter_fornecedor(codigo_f, nome_f)
            if pago:
                g["meses"][mes_key] += pago
                g["total_pago"] += pago
            if rp_pago:
                g["rp_pago"] += rp_pago

    # Inclui fornecedores que têm empenho mas ainda não tiveram pagamento.
    # A média usa apenas o período transcorrido até o último mês com pagamento.
    for g in fornecedores.values():
        if meses_decorridos:
            g["media_mensal"] = g["total_pago"] / meses_decorridos
        g["estimativa_restante"] = g["media_mensal"] * meses_restantes
        g["estimativa_total_ano"] = g["total_pago"] + g["estimativa_restante"]
        g["saldo_empenho"] = g["empenhado_atual"] - g["total_pago"]
        # RP disponível será alimentado quando houver fonte de saldo por
        # fornecedor. Por segurança, não estimamos esse saldo a partir de RP pago.
        g["falta_empenhar"] = max(
            0.0,
            g["estimativa_restante"] - max(0.0, g["saldo_empenho"]) - g["rp_saldo"]
        )
        g["empenhos"].sort(key=lambda x: x["empenho"])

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
        "estimativa_restante": sum(x["estimativa_restante"] for x in linhas),
        "falta_empenhar": sum(x["falta_empenhar"] for x in linhas),
    }

    return jsonify({
        "campus": c["nome"],
        "ano": ano,
        "mes_corte": mes_corte,
        "meses_decorridos": meses_decorridos,
        "meses_restantes": meses_restantes,
        "fornecedores": linhas,
        "totais": totais,
        "observacao_rp": (
            "O Portal da Transparência informa o RP pago, mas o saldo de RP ainda "
            "disponível por fornecedor não é calculado nesta página. O campo será "
            "subtraído da necessidade de novo empenho quando essa informação for "
            "integrada a partir do SIAFI/STA ou cadastrada no ORÇA+."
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

