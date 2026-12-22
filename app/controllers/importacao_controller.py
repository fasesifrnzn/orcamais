import json
import threading
import uuid
from datetime import datetime
from flask import Blueprint, jsonify, request, current_app, render_template

from app import db
from app.models import Importacao
from app.services.execucao_service import ExecucaoService

importacao_bp = Blueprint("importacao", __name__)

with open("config/unidades_gestoras.json", encoding="utf-8") as f:
    UNIDADES = json.load(f)

JOBS = {}
JOBS_LOCK = threading.Lock()

@importacao_bp.get("/importacao")
def pagina_importacao():
    return render_template("importacao/index.html", unidades=UNIDADES)

@importacao_bp.get("/api/unidades")
def unidades():
    return jsonify(UNIDADES)

def selecionar_campus():
    slug = request.args.get("campus", "natal-zona-norte")
    campus = next((u for u in UNIDADES if u["slug"] == slug), None)
    if campus is None:
        raise ValueError("Campus inválido.")
    if not campus.get("ug"):
        raise ValueError(campus.get("observacao", "Campus sem UG própria para consulta."))
    return campus

def datas():
    inicio = request.args.get("inicio")
    fim = request.args.get("fim")
    if not inicio or not fim:
        raise ValueError("Informe inicio e fim no formato DD/MM/AAAA.")
    try:
        def parse_data(valor):
            for formato in ("%d/%m/%Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(valor, formato).date()
                except ValueError:
                    pass
            raise ValueError
        di = parse_data(inicio)
        df = parse_data(fim)
    except ValueError:
        raise ValueError("Datas devem estar no formato DD/MM/AAAA ou AAAA-MM-DD.")
    if df < di:
        raise ValueError("fim não pode ser anterior ao início.")
    return inicio, fim, di, df

def _executar_job(app, job_id, campus, di, df, forcar, fase_somente=None):
    with app.app_context():
        try:
            job = JOBS[job_id]
            service = ExecucaoService(campus["ug"], campus["gestao"])
            try:
                resultado_portal = service.importar_portal_aberto(
                    di, df, forcar=forcar,
                    progress_callback=lambda **p: _atualizar_job(job_id, **p)
                )
                # Os Dados Abertos alimentam o consolidado mensal e o histórico
                # dos NEs, mas não substituem os documentos individuais que
                # abastecem a consulta de pagamentos/liquidações/empenhos.
                _atualizar_job(
                    job_id, progresso=50,
                    mensagem="Consolidado atualizado; importando documentos individuais pela API oficial...",
                    fase="API"
                )
                resultado_api = service.importar_incremental(
                    di, df, forcar=forcar,
                    progress_callback=lambda **p: _atualizar_job(
                        job_id,
                        progresso=50 + int((p.get("progresso", 0) or 0) * 0.5),
                        mensagem=p.get("mensagem", "Importando documentos pela API..."),
                        fase=p.get("fase", "API"),
                        documentos=p.get("documentos", 0),
                        impactos=p.get("impactos", 0)
                    ),
                    fase_somente=fase_somente
                )
                fases_api = {k:v for k,v in resultado_api.items() if k in ("1","2","3") and isinstance(v,dict)}
                total_docs_api = sum(int(v.get("documentos",0) or 0) for v in fases_api.values())
                total_impactos_api = sum(int(v.get("impactos",0) or 0) for v in fases_api.values())
                resultado = {
                    "fonte_consolidado": resultado_portal,
                    "fonte_documentos": resultado_api,
                    "documentos": total_docs_api,
                    "impactos": total_impactos_api,
                }
                if total_docs_api == 0:
                    resultado["aviso"] = (
                        "Consolidado atualizado, mas a API não persistiu documentos individuais. "
                        "Consulte fonte_documentos/conferencia_portal e o diagnóstico da API."
                    )
                    _atualizar_job(
                        job_id, status="concluida_com_alerta", progresso=100,
                        mensagem="Consolidado atualizado; API retornou zero documentos. Verifique o diagnóstico.",
                        documentos=0, impactos=0, resultado=resultado
                    )
                else:
                    _atualizar_job(
                        job_id, status="concluida", progresso=100,
                        mensagem="Consolidado e documentos individuais importados",
                        documentos=total_docs_api, impactos=total_impactos_api,
                        resultado=resultado
                    )
            except Exception as exc_portal:
                # O host de Dados Abertos do Portal pode bloquear o download
                # automatizado com 403/405 ou resetar a conexão (WinError 10054).
                # A 0.5.41 ainda deixava essa exceção escapar antes de acionar
                # a API. A API é uma fonte oficial do mesmo Portal e já possui
                # paginação/retry; portanto ela é o fallback operacional quando
                # o download do ZIP não está acessível.
                texto = str(exc_portal).lower()
                fallback = any(token in texto for token in (
                    "403 client error", "405 client error",
                    "connectionreseterror", "connection aborted",
                    "10054", "timed out", "timeout",
                    "502 bad gateway", "503 service unavailable",
                    "504 gateway timeout", "429 too many requests"
                ))
                if not fallback:
                    raise

                db.session.rollback()
                _atualizar_job(
                    job_id,
                    progresso=1,
                    mensagem="Dados Abertos indisponíveis; retomando pela API oficial do Portal...",
                    fase="API"
                )
                resultado = service.importar_incremental(
                    di, df, forcar=forcar,
                    progress_callback=lambda **p: _atualizar_job(job_id, **p),
                    fase_somente=fase_somente
                )
                resultado["fallback"] = {
                    "origem": "API oficial do Portal da Transparência",
                    "motivo": str(exc_portal),
                }
                _atualizar_job(
                    job_id, status="concluida", progresso=100,
                    mensagem="Importação concluída via API oficial (fallback dos Dados Abertos)",
                    resultado=resultado
                )
        except Exception as exc:
            db.session.rollback()
            _atualizar_job(job_id, status="erro", mensagem=str(exc), erro=str(exc))
        finally:
            db.session.remove()

def _atualizar_job(job_id, **kwargs):
    with JOBS_LOCK:
        if job_id in JOBS:
            JOBS[job_id].update(kwargs)
            JOBS[job_id]["atualizado_em"] = datetime.utcnow().isoformat()

@importacao_bp.get("/importar")
def importar():
    try:
        campus = selecionar_campus()
        inicio, fim, di, df = datas()
        forcar = request.args.get("forcar", "0") == "1"
        fase_param = request.args.get("fase")
        fase_somente = int(fase_param) if fase_param not in (None, "") else None
        if fase_somente not in (None, 1, 2, 3):
            raise ValueError("Fase inválida. Use 1, 2 ou 3.")
        job_id = uuid.uuid4().hex
        with JOBS_LOCK:
            JOBS[job_id] = {
                "status": "iniciando", "progresso": 0, "mensagem": "Preparando importação...",
                "campus": campus["nome"], "ug": campus["ug"], "inicio": inicio, "fim": fim,
                "forcar": forcar, "fase_somente": fase_somente, "documentos": 0, "impactos": 0,
            }
        app = current_app._get_current_object()
        threading.Thread(target=_executar_job, args=(app, job_id, campus, di, df, forcar, fase_somente), daemon=True).start()
        return jsonify({"job_id": job_id, "status": "iniciando"}), 202
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500



def _executar_job_todos(app, job_id, campi, di, df, fase_somente):
    """Executa importação sequencial por UG, sem forçar substituição dos dados existentes."""
    with app.app_context():
        resultados=[]
        total=len(campi)
        try:
            for indice,campus in enumerate(campi,1):
                _atualizar_job(job_id, status="executando", campus_atual=campus["nome"], campus_indice=indice,
                    fase="Preparando", mensagem=f"{indice}/{total} — iniciando {campus['nome']}",
                    progresso=int((indice-1)/max(total,1)*100))
                service=ExecucaoService(campus["ug"],campus["gestao"])
                try:
                    # Reproduz o mesmo fluxo da importação individual:
                    # 1) Dados Abertos oficiais (consolidado/histórico);
                    # 2) documentos individuais pela API, com filtro de fase.
                    # Assim, a rotina multicampi não usa uma fonte diferente.
                    resultado_portal = None
                    resultado_api = None
                    try:
                        resultado_portal = service.importar_portal_aberto(
                            di, df, forcar=False,
                            progress_callback=lambda **v: _callback_progresso_campus(
                                job_id, indice, total, campus["nome"], **v
                            )
                        )
                    except Exception as exc_portal:
                        texto = str(exc_portal).lower()
                        fallback = any(token in texto for token in (
                            "403 client error", "405 client error",
                            "connectionreseterror", "connection aborted",
                            "10054", "timed out", "timeout",
                            "502 bad gateway", "503 service unavailable",
                            "504 gateway timeout", "429 too many requests"
                        ))
                        if not fallback:
                            raise
                        db.session.rollback()
                        _callback_progresso_campus(
                            job_id, indice, total, campus["nome"],
                            progresso=5, fase="Dados Abertos",
                            mensagem="Dados Abertos indisponíveis; seguindo para documentos individuais pela API..."
                        )

                    resultado_api = service.importar_incremental(
                        di, df, forcar=False, fase_somente=fase_somente,
                        progress_callback=lambda **v: _callback_progresso_campus(
                            job_id, indice, total, campus["nome"], **v
                        )
                    )

                    fases_api = {
                        k: v for k, v in resultado_api.items()
                        if k in ("1", "2", "3") and isinstance(v, dict)
                    }
                    total_docs = sum(int(v.get("documentos", 0) or 0) for v in fases_api.values())
                    total_impactos = sum(int(v.get("impactos", 0) or 0) for v in fases_api.values())
                    resumo = {
                        "campus": campus["nome"],
                        "status": "concluida" if total_docs else "concluida_com_alerta",
                        "documentos": total_docs,
                        "impactos": total_impactos,
                        "fases": [fase_somente] if fase_somente in (1, 2, 3) else [1, 2, 3],
                        "fonte_consolidado": resultado_portal,
                        "fonte_documentos": resultado_api,
                    }
                    if resultado_portal is None:
                        resumo["observacao"] = "Dados Abertos indisponíveis; documentos consultados pela API."
                    if total_docs == 0:
                        resumo["observacao"] = (
                            (resumo.get("observacao", "") + " " if resumo.get("observacao") else "")
                            + "Nenhum documento individual retornado para o período/fase."
                        )
                    resultados.append(resumo)
                except Exception as exc:
                    db.session.rollback()
                    resultados.append({"campus":campus["nome"],"status":"erro","erro":str(exc),"documentos":0,"impactos":0})
                finally:
                    db.session.remove()
                concluidas=len(resultados)
                _atualizar_job(job_id,progresso=int(concluidas/max(total,1)*100),
                    mensagem=f"{concluidas}/{total} campi processados",
                    resultados=resultados, campus_atual=campus["nome"])
            erros=sum(1 for x in resultados if x["status"]=="erro")
            status="concluida_com_alerta" if erros or any(x["status"]=="concluida_com_alerta" for x in resultados) else "concluida"
            _atualizar_job(job_id,status=status,progresso=100,mensagem=f"Importação finalizada: {total-erros}/{total} campi concluídos.",resultados=resultados)
        except Exception as exc:
            _atualizar_job(job_id,status="erro",mensagem=str(exc),erro=str(exc),resultados=resultados)
        finally:
            db.session.remove()

def _callback_progresso_campus(job_id, indice, total, campus, **v):
    percentual_mes = max(0, min(100, float(v.get("progresso", 0) or 0)))
    progresso_geral = int((((indice - 1) + percentual_mes / 100) / max(total, 1)) * 100)
    _atualizar_job(
        job_id,
        status="executando",
        progresso=progresso_geral,
        campus_atual=campus,
        fase=v.get("fase") or "Importação",
        mensagem=f"{campus}: {v.get('mensagem', 'Importando...')}",
        documentos=int(v.get("documentos", 0) or 0),
        impactos=int(v.get("impactos", 0) or 0),
    )



@importacao_bp.get("/importar-todos")
def importar_todos_campi():
    try:
        _,_,di,df=datas()
        fase_param=request.args.get("fase","todas")
        mapa={"empenho":1,"liquidacao":2,"liquidação":2,"pagamento":3,"todas":None}
        if fase_param not in mapa: raise ValueError("Fase inválida. Escolha empenho, liquidação, pagamento ou todas.")
        campi=[u for u in UNIDADES if u.get("ug") and u.get("ativo",True)]
        if not campi: raise ValueError("Nenhum campus com UG própria está cadastrado.")
        job_id=uuid.uuid4().hex
        with JOBS_LOCK:
            JOBS[job_id]={"status":"iniciando","progresso":0,"mensagem":"Preparando importação de todos os campi...",
                "campus":"Todos os campi","total_campi":len(campi),"campus_indice":0,"inicio":di,
                "fim":df,"fase_somente":mapa[fase_param],"documentos":0,"impactos":0,"resultados":[]}
        app=current_app._get_current_object()
        threading.Thread(target=_executar_job_todos,args=(app,job_id,campi,di,df,mapa[fase_param]),daemon=True).start()
        return jsonify({"job_id":job_id,"status":"iniciando","campi":len(campi)}),202
    except Exception as exc:
        return jsonify({"erro":str(exc)}),400

@importacao_bp.get("/api/importacao/status/<job_id>")
def status_importacao(job_id):
    with JOBS_LOCK:
        job = JOBS.get(job_id)
    if not job:
        return jsonify({"erro": "Importação não encontrada ou expirada."}), 404
    return jsonify(job)

@importacao_bp.get("/api/importacoes/ultima")
def ultima_importacao():
    try:
        campus = selecionar_campus()
        ultima = Importacao.query.filter_by(ug=str(campus["ug"])).order_by(Importacao.atualizado_em.desc()).first()
        if not ultima:
            return jsonify(None)
        return jsonify({
            "id": ultima.id, "inicio": ultima.inicio.strftime("%d/%m/%Y"), "fim": ultima.fim.strftime("%d/%m/%Y"),
            "ultimo_dia_processado": ultima.ultimo_dia_processado.strftime("%d/%m/%Y") if ultima.ultimo_dia_processado else None,
            "status": ultima.status, "documentos": ultima.documentos, "impactos": ultima.impactos,
        })
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500

@importacao_bp.get("/api/diagnostico-api")
def diagnostico_api():
    try:
        campus = selecionar_campus()
        _, _, di, _ = datas()
        fase = int(request.args.get("fase", 1))
        return jsonify(ExecucaoService(campus["ug"], campus["gestao"]).diagnostico_api(di, fase))
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500


@importacao_bp.get("/api/diagnostico-api-tres-fases")
def diagnostico_api_tres_fases():
    try:
        campus = selecionar_campus()
        inicio, _, di, _ = datas()
        resultado = ExecucaoService(campus["ug"], campus["gestao"]).diagnostico_tres_fases(di)

        # Comparação com o que já está gravado no MySQL para a mesma data.
        from app.models import Documento, EmpenhoImpactado
        from sqlalchemy import func
        banco = {}
        for fase in (1, 2, 3):
            qtd, valor = db.session.query(func.count(Documento.codigo), func.coalesce(func.sum(Documento.valor), 0)).filter(
                Documento.ug == str(campus["ug"]), Documento.gestao == str(campus["gestao"]),
                Documento.fase == fase, Documento.data_emissao == di
            ).first()
            codigos = [x[0] for x in db.session.query(Documento.codigo).filter(
                Documento.ug == str(campus["ug"]), Documento.gestao == str(campus["gestao"]),
                Documento.fase == fase, Documento.data_emissao == di
            ).all()]
            iqtd = ivalor = 0
            if fase in (2, 3) and codigos:
                iqtd, ivalor = db.session.query(func.count(EmpenhoImpactado.id), func.coalesce(func.sum(EmpenhoImpactado.valor), 0)).filter(
                    EmpenhoImpactado.fase == fase, EmpenhoImpactado.codigo_documento.in_(codigos)
                ).first()
            banco[str(fase)] = {"documentos": int(qtd or 0), "valor_documentos": float(valor or 0), "impactos": int(iqtd or 0), "valor_impactos": float(ivalor or 0)}

        resultado["banco"] = banco
        resultado["observacao"] = "Diagnóstico somente leitura: nenhuma informação foi gravada ou alterada."
        return jsonify(resultado)
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500


@importacao_bp.get("/api/diagnostico-empenho")
def diagnostico_empenho():
    """Diagnóstico somente leitura da fase 1 para localizar empenhos ausentes."""
    try:
        campus = selecionar_campus()
        inicio = request.args.get("inicio")
        if not inicio:
            raise ValueError("Informe a data inicial no formato DD/MM/AAAA.")
        try:
            di = datetime.strptime(inicio, "%d/%m/%Y").date()
        except ValueError:
            raise ValueError("A data inicial deve estar no formato DD/MM/AAAA.")
        alvo = (request.args.get("empenho") or "").strip().upper()
        portal = ExecucaoService(campus["ug"], campus["gestao"]).portal

        def extrair(payload):
            if isinstance(payload, dict):
                rows = payload.get("data", payload.get("results", []))
            else:
                rows = payload if isinstance(payload, list) else []
            return rows

        def ident(row):
            if not isinstance(row, dict):
                return ""
            for k in ("documentoResumido", "documento", "codigoDocumento", "codigo"):
                if row.get(k) not in (None, ""):
                    return str(row[k]).upper()
            return ""

        def valor(row):
            if not isinstance(row, dict):
                return 0.0
            v = row.get("valor")
            if v in (None, "", "-"):
                v = row.get("valorEmpenhado", 0)
            try:
                t = str(v).replace("R$", "").replace(" ", "")
                if "," in t:
                    t = t.replace(".", "").replace(",", ".")
                return float(t)
            except Exception:
                return 0.0

        def consulta(params, max_paginas=20):
            rows_all, chamadas = [], []
            for pagina in range(1, max_paginas + 1):
                params_p = dict(params, pagina=pagina)
                r = portal.get_raw("/despesas/documentos", params_p)
                try:
                    payload = r.json()
                    valido = True
                except ValueError:
                    payload = r.text[:2000]
                    valido = False
                rows = extrair(payload)
                chamadas.append({"pagina": pagina, "http_status": r.status_code, "json_valido": valido, "url": r.url, "quantidade": len(rows)})
                if r.status_code >= 400 or not rows:
                    break
                rows_all.extend(rows)
                if len(rows) < 15:
                    break
            return rows_all, chamadas

        base = {"dataEmissao": di.strftime("%d/%m/%Y"), "fase": 1, "unidadeGestora": portal.ug, "gestao": portal.gestao}
        filtrado, chamadas_filtrado = consulta(base)
        sem_ug, chamadas_sem_ug = consulta({"dataEmissao": di.strftime("%d/%m/%Y"), "fase": 1, "gestao": portal.gestao}, max_paginas=20)

        # Também verifica um pequeno intervalo em torno da data informada,
        # porque a data de publicação/registro pode divergir da data do fato
        # em algumas fontes. Continua sendo somente diagnóstico.
        vizinhos = []
        for delta in (-2, -1, 0, 1, 2):
            d = di + __import__("datetime").timedelta(days=delta)
            rows, chamadas = consulta({"dataEmissao": d.strftime("%d/%m/%Y"), "fase": 1, "unidadeGestora": portal.ug, "gestao": portal.gestao}, max_paginas=5)
            encontrados = [r for r in rows if (not alvo or alvo in ident(r))]
            vizinhos.append({"data": d.strftime("%d/%m/%Y"), "documentos": len(rows), "valor": sum(valor(r) for r in rows), "alvo_encontrado": len(encontrados), "alvo": encontrados[:10], "paginas": chamadas})

        return jsonify({
            "data": inicio,
            "ug": portal.ug,
            "gestao": portal.gestao,
            "empenho_alvo": alvo or None,
            "consulta_com_ug": {"documentos": len(filtrado), "valor": sum(valor(r) for r in filtrado), "alvo_encontrado": [r for r in filtrado if not alvo or alvo in ident(r)], "paginas": chamadas_filtrado},
            "consulta_sem_ug": {"documentos": len(sem_ug), "valor": sum(valor(r) for r in sem_ug), "alvo_encontrado": [r for r in sem_ug if not alvo or alvo in ident(r)][:20], "paginas": chamadas_sem_ug},
            "datas_proximas": vizinhos,
            "observacao": "Diagnóstico somente leitura. Nenhum dado é gravado ou alterado. A consulta sem UG serve apenas para verificar se a restrição por UG está ocultando o empenho.",
        })
    except Exception as exc:
        return jsonify({"erro": str(exc)}), 500



@importacao_bp.get("/api/validacao-portal")
def validacao_portal():
    """Validação da importação contra o fechamento oficial já recebido do Portal.
    Não faz consulta externa; apenas lê o que foi salvo pela importação.
    """
    try:
        campus=selecionar_campus(); _,_,di,df=datas()
        from app.models import ConferenciaPortal
        rows=ConferenciaPortal.query.filter_by(ug=str(campus["ug"]),gestao=str(campus["gestao"])).order_by(ConferenciaPortal.mes).all()
        meses=[]
        for x in rows:
            if not x.mes: continue
            meses.append({"mes":x.mes,"portal":{"empenhado":float(x.empenhado_portal or 0),"liquidado":float(x.liquidado_portal or 0),"pago_2026":float(x.pago_portal or 0),"rp_pago":float(x.rp_portal or 0)},
                "final":{"empenhado":float(x.empenhado_final or 0),"liquidado":float(x.liquidado_final or 0),"pago_2026":float(x.pago_final or 0),"rp_pago":float(x.rp_final or 0)},
                "origem": {"empenhado":x.origem_empenhado,"liquidado":x.origem_liquidado,"pago_2026":x.origem_pago,"rp_pago":x.origem_rp},"modo":x.modo,"consultado_em":x.consultado_em.isoformat() if x.consultado_em else None})
        return jsonify({"fonte":"Portal da Transparência - Dados Abertos","modo":"dados_abertos","inicio":di.strftime("%d/%m/%Y"),"fim":df.strftime("%d/%m/%Y"),"meses":meses,"observacao":"Validação somente leitura. A API não é consultada."})
    except Exception as exc:
        return jsonify({"erro":str(exc)}),500

@importacao_bp.get("/api/auditoria-periodo")
def auditoria_periodo():
    """Auditoria somente leitura: API x MySQL, dia a dia, nas três fases."""
    try:
        campus = selecionar_campus()
        _, _, di, df = datas()
        service = ExecucaoService(campus["ug"], campus["gestao"])
        from app.models import Documento, EmpenhoImpactado
        resultado = []
        atual = di
        while atual <= df:
            dia = {"data": atual.strftime("%d/%m/%Y"), "api": {}, "mysql": {}, "diferencas": {}}
            api_diag = service.diagnostico_tres_fases(atual)
            for fase in (1,2,3):
                ax = api_diag.get("fases", {}).get(str(fase), {})
                docs = Documento.query.filter(
                    Documento.ug == str(campus["ug"]),
                    Documento.gestao == str(campus["gestao"]),
                    Documento.fase == fase,
                    Documento.data_emissao == atual,
                ).all()
                codigos = [d.codigo for d in docs]
                if fase == 1:
                    mysql_val = sum(float(d.valor or 0) for d in docs)
                elif fase == 2:
                    impacts = EmpenhoImpactado.query.filter(
                        EmpenhoImpactado.fase == fase,
                        EmpenhoImpactado.codigo_documento.in_(codigos) if codigos else EmpenhoImpactado.id == -1,
                    ).all()
                    mysql_val = sum(float(i.valor_liquidado or 0) for i in impacts)
                else:
                    impacts = EmpenhoImpactado.query.filter(
                        EmpenhoImpactado.fase == fase,
                        EmpenhoImpactado.codigo_documento.in_(codigos) if codigos else EmpenhoImpactado.id == -1,
                    ).all()
                    mysql_val_pago = sum(float(i.valor_pago or 0) for i in impacts)
                    mysql_val_rp = sum(float(i.valor_rp_pago or 0) for i in impacts)
                    mysql_val = mysql_val_pago + mysql_val_rp
                if fase == 1:
                    api_val = float(ax.get("valor_documentos", 0) or 0)
                    api_extra = {}
                elif fase == 2:
                    api_val = float(ax.get("valor_liquidado_impactos", 0) or 0)
                    api_extra = {"liquidado": api_val}
                else:
                    api_pago = float(ax.get("valor_pago_impactos", 0) or 0)
                    api_rp = float(ax.get("valor_rp_pago_impactos", 0) or 0)
                    api_val = api_pago + api_rp
                    api_extra = {"pago_2026": api_pago, "rp_pago": api_rp}
                dia["api"][str(fase)] = {"documentos": int(ax.get("documentos",0) or 0), "impactos": int(ax.get("impactos",0) or 0), "valor": round(api_val,2), **api_extra}
                if fase == 3:
                    dia["mysql"][str(fase)] = {"documentos": len(docs), "valor": round(mysql_val,2), "pago_2026": round(mysql_val_pago,2), "rp_pago": round(mysql_val_rp,2)}
                else:
                    dia["mysql"][str(fase)] = {"documentos": len(docs), "valor": round(mysql_val,2)}
                dia["diferencas"][str(fase)] = round(api_val - mysql_val, 2)
                if fase == 3:
                    dia["diferencas"]["3_pago_2026"] = round(float(ax.get("valor_pago_impactos",0) or 0) - mysql_val_pago, 2)
                    dia["diferencas"]["3_rp_pago"] = round(float(ax.get("valor_rp_pago_impactos",0) or 0) - mysql_val_rp, 2)
            resultado.append(dia)
            atual += __import__('datetime').timedelta(days=1)

        totais = {}
        for fase in (1,2,3):
            totais[str(fase)] = {
                "api": round(sum(x["api"][str(fase)]["valor"] for x in resultado),2),
                "mysql": round(sum(x["mysql"][str(fase)]["valor"] for x in resultado),2),
                "diferenca": round(sum(x["diferencas"][str(fase)] for x in resultado),2),
            }
        totais["3_pago_2026"] = {
            "api": round(sum(x["api"]["3"].get("pago_2026",0) for x in resultado),2),
            "mysql": round(sum(x["mysql"]["3"].get("pago_2026",0) for x in resultado),2),
            "diferenca": round(sum(x["diferencas"].get("3_pago_2026",0) for x in resultado),2),
        }
        totais["3_rp_pago"] = {
            "api": round(sum(x["api"]["3"].get("rp_pago",0) for x in resultado),2),
            "mysql": round(sum(x["mysql"]["3"].get("rp_pago",0) for x in resultado),2),
            "diferenca": round(sum(x["diferencas"].get("3_rp_pago",0) for x in resultado),2),
        }
        return jsonify({"ug": campus["ug"], "gestao": campus["gestao"], "inicio": di.strftime("%d/%m/%Y"), "fim": df.strftime("%d/%m/%Y"), "dias": resultado, "totais": totais, "observacao": "Auditoria somente leitura. Nenhum dado foi gravado ou alterado."})
    except Exception as exc:
        db.session.rollback()
        return jsonify({"erro": str(exc)}), 500
