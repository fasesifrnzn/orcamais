import json
from decimal import Decimal
from datetime import date, datetime
import calendar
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
        out.append({"acao":texto,"valor":money(valor)})
    return jsonify(out)

@dashboard_bp.get("/api/naturezas")
def naturezas():
    c=campus_selecionado();ano=int(request.args.get("ano",2026))
    if not c:return jsonify({"erro":"Campus inválido."}),400
    rows=db.session.query(Documento.grupo_despesa,Documento.elemento_despesa,func.sum(Documento.valor)).filter(Documento.ug==str(c["ug"]),Documento.fase==1,Documento.data_emissao>=date(ano,1,1),Documento.data_emissao<=date(ano,12,31)).group_by(Documento.grupo_despesa,Documento.elemento_despesa).order_by(func.sum(Documento.valor).desc()).all()
    return jsonify([{"grupo":a or "Não informado","elemento":b or "Não informado","valor":money(v)} for a,b,v in rows])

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
    c=campus_selecionado();ano=int(request.args.get("ano",2026))
    if not c:return jsonify({"erro":"Campus inválido."}),400
    o=Orcamento.query.filter_by(ug=str(c["ug"]),gestao=str(c["gestao"]),ano=ano).first()
    if not o:return jsonify(None)
    r=ExecucaoService(c["ug"],c["gestao"]).resumo();e=sum(v["Empenhado"] for v in r.values());l=sum(v["Liquidado"] for v in r.values());p=sum(v["Pago 2026"] for v in r.values());rp=sum(v["RP Pago"] for v in r.values());base=money(o.dotacao_atualizada);rp0=money(o.saldo_rp_inicial)
    return jsonify({"ano":ano,"dotacao_inicial":money(o.dotacao_inicial),"dotacao_atualizada":base,"saldo_rp_inicial":rp0,"empenhado":e,"liquidado":l,"pago":p,"rp_pago":rp,"saldo_rp":max(0,rp0-rp),"percentuais":{"empenhado":e/base*100 if base else 0,"liquidado":l/base*100 if base else 0,"pago":p/base*100 if base else 0}})

@dashboard_bp.route("/orcamento",methods=["GET","POST"])
def orcamento():
    if request.method=="POST":
        try:
            c=next((u for u in UNIDADES if u["slug"]==request.form.get("campus") and u.get("ug")),None)
            if not c:raise ValueError("Campus inválido.")
            ano=int(request.form.get("ano",2026));dec=lambda v:Decimal(str(v or "0").replace(".","").replace(",","."));o=Orcamento.query.filter_by(ug=str(c["ug"]),gestao=str(c["gestao"]),ano=ano).first()
            if not o:o=Orcamento(ug=str(c["ug"]),gestao=str(c["gestao"]),ano=ano);db.session.add(o)
            o.dotacao_inicial=dec(request.form.get("dotacao_inicial"));o.dotacao_atualizada=dec(request.form.get("dotacao_atualizada"));o.saldo_rp_inicial=dec(request.form.get("saldo_rp_inicial"));o.observacao=request.form.get("observacao");db.session.commit();return jsonify({"ok":True})
        except Exception as e:db.session.rollback();return jsonify({"erro":str(e)}),400
    return render_template("orcamento/form.html",unidades=UNIDADES)
