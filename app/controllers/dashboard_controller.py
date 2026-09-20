import json
from decimal import Decimal
from datetime import date, datetime
import calendar
import re
from flask import Blueprint, jsonify, render_template, request
from sqlalchemy import func
from app import db
from app.models import Documento, EmpenhoImpactado, Orcamento, EmpenhoMovimento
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
    return jsonify(FONTE_DADOS)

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
    return jsonify(ExecucaoService(c["ug"],c["gestao"]).resumo())

@dashboard_bp.get("/api/documentos")
def documentos():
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

    # Lista de saída usada por todas as fases.
    # A fase 1 retorna antes do bloco comum, portanto precisa inicializá-la aqui.
    out = []

    # Fase 1 é calculada mensalmente pelos movimentos do histórico do empenho.
    # Portanto, o detalhamento precisa usar a mesma fonte do resumo:
    # EmpenhoMovimento.data_operacao, e não Documento.data_emissao. Um NE pode
    # ter sido incluído em janeiro e alterado em fevereiro/julho; nesse caso,
    # a competência de janeiro continua pertencendo ao movimento de janeiro.
    if fase == 1:
        movimentos = EmpenhoMovimento.query.filter(
            EmpenhoMovimento.ug == str(c["ug"]),
            EmpenhoMovimento.gestao == str(c["gestao"]),
            EmpenhoMovimento.data_operacao >= ini,
            EmpenhoMovimento.data_operacao <= fim,
        ).order_by(EmpenhoMovimento.data_operacao, EmpenhoMovimento.empenho_codigo).all()

        # Consolida as operações do mesmo NE dentro do mês para que o clique
        # mostre documentos, e não uma linha para cada operação do histórico.
        consolidados = {}
        for movimento in movimentos:
            op = str(movimento.operacao or "").upper()
            valor = money(movimento.valor)
            if op in ("INCLUSAO", "REFORCO"):
                sinal = 1
            elif any(t in op for t in ("ANUL", "CANCEL", "ESTORNO", "REDUCAO", "REDUÇÃO")):
                sinal = -1
            else:
                continue

            codigo = str(movimento.empenho_codigo or "")
            if not codigo:
                continue
            item = consolidados.setdefault(codigo, {
                "data": movimento.data_operacao,
                "valor": 0.0,
            })
            item["valor"] += sinal * valor
            if movimento.data_operacao < item["data"]:
                item["data"] = movimento.data_operacao

        for codigo, item in consolidados.items():
            if abs(item["valor"]) < 0.005:
                continue
            emp = localizar_empenho(codigo)
            # Se o NE ainda não tiver metadados em Documento, o número continua
            # sendo exibido; isso evita que o detalhamento fique vazio apenas
            # porque a listagem diária da API não trouxe o NE na data da operação.
            out.append({
                "data": item["data"].strftime("%d/%m/%Y"),
                "empenho": codigo_empenho_exibicao(codigo),
                "fornecedor": (emp.favorecido_nome if emp else "") or (emp.favorecido if emp else "") or "",
                "valor": item["valor"],
                "contrato": (emp.contrato if emp else "") or "",
                "descricao": (emp.descricao if emp else "") or "",
                "divergencia": any(getattr(m, "divergente", False) for m in movimentos if str(m.empenho_codigo or "") == codigo),
                "divergencia_valor_api": sum(money(m.valor_api) for m in movimentos if getattr(m, "divergente", False) and str(m.empenho_codigo or "") == codigo),
                "divergencia_valor_aproximado": sum(money(m.valor) for m in movimentos if getattr(m, "divergente", False) and str(m.empenho_codigo or "") == codigo),
            })

        out.sort(key=lambda x: (x["data"], x["empenho"]))
        return jsonify({"campus": c["nome"], "mes": mes, "fase": fase, "documentos": out, "total": sum(x["valor"] for x in out)})

    docs = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.fase == fase,
        Documento.data_emissao >= ini, Documento.data_emissao <= fim
    ).order_by(Documento.data_emissao, Documento.codigo).all()
    out = []

    def row(d, valor=0, emp=None):
        return {
            "data": d.data_emissao.strftime("%d/%m/%Y") if d.data_emissao else "",
            "empenho": codigo_empenho_exibicao(emp.codigo if emp else (d.codigo if fase == 1 else "")),
            "fornecedor": (emp.favorecido_nome if emp else d.favorecido_nome) or (emp.favorecido if emp else d.favorecido) or "",
            "valor": money(valor),
            "contrato": (emp.contrato if emp else d.contrato) or "",
            "descricao": d.descricao or ""
        }

    if fase == 1:
        out = [row(d, d.valor, d) for d in docs]
    elif fase == 2:
        for d in docs:
            for imp in d.impactos:
                valor = money(imp.valor_liquidado)
                emp = localizar_empenho(imp.empenho_codigo)
                if valor:
                    out.append(row(d, valor, emp))
    elif fase == 3:
        for d in docs:
            for imp in d.impactos:
                emp = localizar_empenho(imp.empenho_codigo)
                pago = money(imp.valor_pago)
                rp = money(imp.valor_rp_pago)
                if rp_only:
                    if rp:
                        out.append(row(d, rp, emp))
                else:
                    # A célula "Pago 2026" representa exclusivamente valorPago.
                    # RP Pago é exibido pela mesma fase, mas com rp=1.
                    if pago:
                        out.append(row(d, pago, emp))
    return jsonify({"campus": c["nome"], "mes": mes, "fase": fase, "documentos": out, "total": sum(x["valor"] for x in out)})

@dashboard_bp.get("/api/acoes")
def acoes():
    c=campus_selecionado();ano=int(request.args.get("ano",2026))
    if not c:return jsonify({"erro":"Campus inválido."}),400
    rows=db.session.query(Documento.acao,func.sum(Documento.valor)).filter(Documento.ug==str(c["ug"]),Documento.fase==1,Documento.data_emissao>=date(ano,1,1),Documento.data_emissao<=date(ano,12,31)).group_by(Documento.acao).order_by(func.sum(Documento.valor).desc()).all()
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
    """Execução por ação/categoria, usando o orçamento cadastrado por ação."""
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    ano = int(request.args.get("ano", 2026))
    ini, fim = date(ano, 1, 1), date(ano, 12, 31)

    orcamentos = Orcamento.query.filter_by(
        ug=str(c["ug"]), gestao=str(c["gestao"]), ano=ano
    ).all()
    orc_por_cat = {str(o.categoria or "").strip(): money(o.valor) for o in orcamentos}

    empenhos = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
        Documento.data_emissao >= ini, Documento.data_emissao <= fim,
    ).all()

    # Empenhado por ação: utiliza os movimentos históricos, pois o valor atual
    # do NE não representa necessariamente o que ocorreu em cada mês.
    codigos = {str(d.codigo): d for d in empenhos}
    empenhado = {}
    movimentos = EmpenhoMovimento.query.filter(
        EmpenhoMovimento.ug == str(c["ug"]),
        EmpenhoMovimento.gestao == str(c["gestao"]),
        EmpenhoMovimento.data_operacao >= ini,
        EmpenhoMovimento.data_operacao <= fim,
    ).all()
    for m in movimentos:
        d = codigos.get(str(m.empenho_codigo)) or localizar_empenho(m.empenho_codigo)
        if not d or not d.acao:
            cat = "Não informado"
        else:
            cat = str(d.acao).strip() or "Não informado"
        op = str(m.operacao or "").upper()
        if op in ("INCLUSAO", "REFORCO"):
            sinal = 1
        elif any(x in op for x in ("ANUL", "CANCEL", "ESTORNO", "REDUCAO", "REDUÇÃO")):
            sinal = -1
        else:
            continue
        empenhado[cat] = empenhado.get(cat, 0) + sinal * money(m.valor)

    # Fallback para NEs que não tenham histórico persistido.
    for d in empenhos:
        cat = str(d.acao or "Não informado").strip() or "Não informado"
        empenhado.setdefault(cat, 0)
        if not any(str(m.empenho_codigo) == str(d.codigo) for m in movimentos):
            empenhado[cat] += money(d.valor)

    liquidado, pago = {}, {}
    impactos = EmpenhoImpactado.query.join(
        Documento,
        (Documento.codigo == EmpenhoImpactado.codigo_documento) &
        (Documento.fase == EmpenhoImpactado.fase)
    ).filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.data_emissao >= ini, Documento.data_emissao <= fim,
        EmpenhoImpactado.fase.in_([FASE_LIQUIDACAO, FASE_PAGAMENTO]),
    ).all()
    for imp in impactos:
        emp = localizar_empenho(imp.empenho_codigo)
        cat = str(emp.acao if emp else "Não informado").strip() or "Não informado"
        if imp.fase == FASE_LIQUIDACAO:
            liquidado[cat] = liquidado.get(cat, 0) + money(imp.valor_liquidado)
        elif imp.fase == FASE_PAGAMENTO:
            pago[cat] = pago.get(cat, 0) + money(imp.valor_pago)

    categorias = set(orc_por_cat) | set(empenhado) | set(liquidado) | set(pago)
    dados = []
    for cat in sorted(categorias, key=lambda x: (-orc_por_cat.get(x, 0), x.lower())):
        o = orc_por_cat.get(cat)
        e, l, p = empenhado.get(cat, 0), liquidado.get(cat, 0), pago.get(cat, 0)
        dados.append({
            "categoria": cat,
            "orcamento": o,
            "empenhado": e,
            "liquidado": l,
            "pago": p,
            "perc_empenhado": (e / o * 100) if o else None,
            "perc_liquidado": (l / o * 100) if o else None,
            "perc_pago": (p / o * 100) if o else None,
            "saldo_empenhar": (o - e) if o is not None else None,
        })

    orc_total = sum(orc_por_cat.values())
    empenhado_com_orc = sum(d["empenhado"] for d in dados if d["orcamento"] is not None)
    saldo_total = sum(max(0, d["saldo_empenhar"]) for d in dados if d["saldo_empenhar"] is not None)
    return jsonify({
        "campus": c["nome"], "ano": ano,
        "data_corte": "dados importados até a última data disponível",
        "observacao": "A coluna Orçamento vem exclusivamente dos cadastros de orçamento do campus/ano por Categoria (Ação). O saldo a empenhar só é calculado quando existe orçamento cadastrado para a ação.",
        "categorias": dados,
        "globais": {
            "orcamento_conhecido": orc_total,
            "quantidade_categorias_com_orcamento": sum(1 for d in dados if d["orcamento"] is not None),
            "empenhado_nas_categorias_com_orcamento": empenhado_com_orc,
            "falta_empenhar_nas_categorias_com_orcamento": saldo_total,
            "empenhado_total_identificado": sum(d["empenhado"] for d in dados),
            "liquidado_total_identificado": sum(d["liquidado"] for d in dados),
            "pago_total_identificado": sum(d["pago"] for d in dados),
        }
    })

@dashboard_bp.get("/api/execucao-orcamento/empenhos")
def api_execucao_orcamento_empenhos():
    c = campus_selecionado()
    if not c:
        return jsonify({"erro": "Campus inválido."}), 400
    ano = int(request.args.get("ano", 2026))
    categoria = (request.args.get("categoria") or "").strip()
    if not categoria:
        return jsonify({"erro": "Categoria (Ação) não informada."}), 400
    docs = Documento.query.filter(
        Documento.ug == str(c["ug"]), Documento.gestao == str(c["gestao"]),
        Documento.fase == FASE_EMPENHO,
        Documento.data_emissao >= date(ano, 1, 1), Documento.data_emissao <= date(ano, 12, 31),
        Documento.acao == categoria,
    ).order_by(Documento.data_emissao, Documento.numero_documento).all()
    return jsonify({
        "campus": c["nome"], "ano": ano, "categoria": categoria,
        "categoria_curta": simplificar_acao(categoria),
        "empenhos": [{
            "empenho": codigo_empenho_exibicao(d.codigo),
            "data": d.data_emissao.strftime("%d/%m/%Y") if d.data_emissao else "",
            "fornecedor": d.favorecido_nome or d.favorecido or "Não informado",
            "valor": money(d.valor), "contrato": d.contrato or "",
            "natureza": d.natureza_despesa or d.elemento_despesa or "Não informado",
        } for d in docs],
        "total": sum(money(d.valor) for d in docs),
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
    r = ExecucaoService(c["ug"], c["gestao"]).resumo()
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

