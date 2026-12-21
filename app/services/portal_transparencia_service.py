import os
import time
import requests
from datetime import date, timedelta
import time
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.portaldatransparencia.gov.br/api-de-dados"

class PortalTransparenciaService:
    def __init__(self, ug=None, gestao=None):
        self.api_key = os.getenv("PORTAL_TRANSPARENCIA_API_KEY")
        self.ug = str(ug or os.getenv("UG", "158368"))
        self.gestao = str(gestao or os.getenv("GESTAO", "26435"))
        self.delay = float(os.getenv("API_REQUEST_DELAY", "1.0"))
        self.max_retries = int(os.getenv("API_MAX_RETRIES", "5"))
        self.backoff_base = float(os.getenv("API_BACKOFF_BASE", "2.0"))
        self.chunk_commit = int(os.getenv("API_CHUNK_COMMIT", "10"))
        # Callback opcional usado pelo job multicampi para manter o painel
        # atualizado mesmo enquanto uma chamada HTTP está aguardando o Portal.
        self.progress_callback = None
        self.progress_context = {}

    def _headers(self):
        if not self.api_key:
            raise RuntimeError("PORTAL_TRANSPARENCIA_API_KEY não configurada.")
        return {"chave-api-dados": self.api_key, "Accept": "application/json"}

    def get_raw(self, path, params):
        """GET resiliente para a API do Portal.

        O Portal pode resetar conexões (WinError 10054) ou responder 429/5xx
        durante consultas longas. Cada página é uma unidade independente:
        retry aqui evita perder todo o lote e não duplica dados.
        """
        ultimo = None
        for tentativa in range(1, self.max_retries + 1):
            contexto = dict(self.progress_context or {})
            if self.progress_callback:
                self.progress_callback(**contexto, mensagem=(
                    f"Consultando Portal (tentativa {tentativa}/{self.max_retries})..."
                ))
            if self.delay:
                time.sleep(self.delay)
            try:
                response = requests.get(
                    BASE_URL + path,
                    headers=self._headers(),
                    params=params,
                    timeout=(15, 90),
                )
                if response.status_code not in (429, 500, 502, 503, 504):
                    if self.progress_callback:
                        self.progress_callback(**contexto, mensagem=(
                            f"Portal respondeu HTTP {response.status_code}."
                        ))
                    return response
                ultimo = RuntimeError(f"Portal retornou HTTP {response.status_code}")
            except (requests.ConnectionError, requests.Timeout) as exc:
                ultimo = exc
                if self.progress_callback:
                    self.progress_callback(**contexto, mensagem=(
                        f"Falha temporária de comunicação com o Portal: {type(exc).__name__}."
                    ))

            if tentativa < self.max_retries:
                espera = self.backoff_base * (2 ** (tentativa - 1))
                time.sleep(min(espera, 30))

        if ultimo:
            raise ultimo
        raise RuntimeError("Falha de comunicação com o Portal.")

    def get(self, path, params):
        response = self.get_raw(path, params)
        if response.status_code >= 400:
            raise RuntimeError(f"Portal retornou HTTP {response.status_code}: {response.text[:1000]}")
        try:
            return response.json()
        except ValueError as exc:
            raise RuntimeError("Portal retornou uma resposta que não é JSON.") from exc

    def documentos_dia(self, data: date, fase: int, pagina=1):
        return self.get("/despesas/documentos", {
            "dataEmissao": data.strftime("%d/%m/%Y"),
            "fase": fase,
            "pagina": pagina,
            "unidadeGestora": self.ug,
            "gestao": self.gestao,
        })

    def diagnostico(self, data: date, fase: int = 1):
        params = {
            "dataEmissao": data.strftime("%d/%m/%Y"),
            "fase": fase,
            "pagina": 1,
            "unidadeGestora": self.ug,
            "gestao": self.gestao,
        }
        response = self.get_raw("/despesas/documentos", params)
        try:
            payload = response.json()
            json_valido = True
        except ValueError:
            payload = response.text[:5000]
            json_valido = False
        if isinstance(payload, dict):
            rows = payload.get("data", payload.get("results", []))
        else:
            rows = payload if isinstance(payload, list) else []
        return {
            "url": response.url,
            "http_status": response.status_code,
            "content_type": response.headers.get("Content-Type", ""),
            "json_valido": json_valido,
            "data": params["dataEmissao"],
            "fase": fase,
            "fase_nome": {1:"Empenho",2:"Liquidação",3:"Pagamento"}.get(fase, str(fase)),
            "ug": self.ug,
            "gestao": self.gestao,
            "quantidade": len(rows),
            "resposta": payload,
        }


    def diagnostico_tres_fases(self, data):
        """Diagnóstico somente leitura das três fases para uma data.

        Além dos totais, detalha 100% dos documentos retornados pela API e,
        nas fases 2 e 3, todos os empenhos impactados por cada documento.
        """
        resultado = {
            "data": data.strftime("%d/%m/%Y"),
            "ug": self.ug,
            "gestao": self.gestao,
            "fases": {},
        }

        def num(value):
            if value in (None, "", "-"):
                return 0.0
            try:
                text = str(value).strip().replace("R$", "").replace(" ", "")
                # API normalmente retorna padrão brasileiro: 1.234,56.
                if "," in text:
                    text = text.replace(".", "").replace(",", ".")
                return float(text)
            except Exception:
                try:
                    return float(value)
                except Exception:
                    return 0.0

        def valor_documento(row):
            if not isinstance(row, dict):
                return 0.0
            for name in ("valor", "valorDocumento", "valorDespesa", "valorEmpenhado", "valorLiquidado", "valorPago"):
                if row.get(name) not in (None, "", "-"):
                    return num(row.get(name))
            return 0.0

        def codigo_documento(row):
            if not isinstance(row, dict):
                return None
            for key in ("documento", "codigoDocumento", "codigoDocumentoSiafi", "codigo", "documentoResumido", "id"):
                if row.get(key) not in (None, ""):
                    return str(row[key])
            return None

        def resumo_documento(row):
            if not isinstance(row, dict):
                return None
            for key in ("documentoResumido", "empenhoResumido", "codigoDocumentoResumido"):
                if row.get(key) not in (None, ""):
                    return str(row[key])
            codigo = codigo_documento(row)
            if codigo and len(codigo) >= 12:
                return codigo[-12:]
            return codigo

        for fase, nome in ((1, "Empenho"), (2, "Liquidação"), (3, "Pagamento")):
            pagina = 1
            documentos = []
            chamadas = []
            while True:
                params = {
                    "dataEmissao": data.strftime("%d/%m/%Y"),
                    "fase": fase,
                    "pagina": pagina,
                    "unidadeGestora": self.ug,
                    "gestao": self.gestao,
                }
                response = self.get_raw("/despesas/documentos", params)
                info = {"pagina": pagina, "http_status": response.status_code, "url": response.url}
                try:
                    payload = response.json()
                    info["json_valido"] = True
                except ValueError:
                    payload = response.text[:5000]
                    info["json_valido"] = False
                chamadas.append(info)

                if response.status_code >= 400:
                    resultado["fases"][str(fase)] = {
                        "nome": nome, "http_status": response.status_code,
                        "documentos": 0, "valor_documentos": 0,
                        "paginas": chamadas, "erro": str(payload)[:1000]
                    }
                    break

                if isinstance(payload, dict):
                    rows = payload.get("data", payload.get("results", []))
                else:
                    rows = payload if isinstance(payload, list) else []
                if not rows:
                    break
                documentos.extend(rows)
                if len(rows) < 15:
                    break
                pagina += 1

            valor_documentos = sum(valor_documento(r) for r in documentos)
            fase_resultado = {
                "nome": nome,
                "http_status": 200 if chamadas and all(x["http_status"] < 400 for x in chamadas) else None,
                "documentos": len(documentos),
                "valor_documentos": valor_documentos,
                "paginas": chamadas,
                "exemplos": documentos[:3],
            }

            if fase in (2, 3):
                impactos_total = 0
                valor_impactos = 0.0
                valor_liquidado = 0.0
                valor_pago = 0.0
                valor_rp_pago = 0.0
                erros_impactos = []
                impactos_todos = []
                documentos_detalhados = []
                impacto_chaves = []

                for doc in documentos:
                    codigo = codigo_documento(doc)
                    detalhe = {
                        "documento": codigo,
                        "documento_resumido": resumo_documento(doc),
                        "data": doc.get("data") if isinstance(doc, dict) else None,
                        "valor_documento": valor_documento(doc),
                        "favorecido": (doc.get("favorecido") if isinstance(doc, dict) else None),
                        "impactos": [],
                    }

                    if not codigo:
                        documentos_detalhados.append(detalhe)
                        continue

                    pagina_i = 1
                    while True:
                        try:
                            resp_i = self.get_raw(
                                "/despesas/empenhos-impactados",
                                {"codigoDocumento": codigo, "fase": fase, "pagina": pagina_i},
                            )
                            try:
                                payload_i = resp_i.json()
                            except ValueError:
                                payload_i = resp_i.text[:5000]

                            if isinstance(payload_i, dict):
                                rows_i = payload_i.get("data", payload_i.get("results", []))
                            else:
                                rows_i = payload_i if isinstance(payload_i, list) else []

                            if resp_i.status_code >= 400:
                                erros_impactos.append({
                                    "documento": codigo,
                                    "http_status": resp_i.status_code,
                                    "resposta": str(payload_i)[:500],
                                })
                                break

                            for item in rows_i:
                                dados = item.get("item") if isinstance(item, dict) and isinstance(item.get("item"), dict) else item
                                if not isinstance(dados, dict):
                                    dados = {}

                                vl = num(dados.get("valorLiquidado"))
                                vp = num(dados.get("valorPago"))
                                vrp = num(dados.get("valorRestoPago"))

                                impactos_total += 1
                                valor_liquidado += vl
                                valor_pago += vp
                                valor_rp_pago += vrp
                                valor_impactos += vl if fase == 2 else (vp + vrp)

                                for k in dados.keys():
                                    if k not in impacto_chaves:
                                        impacto_chaves.append(k)

                                impacto_detalhe = {
                                    "empenho": dados.get("empenhoResumido") or dados.get("empenho"),
                                    "empenho_completo": dados.get("empenho"),
                                    "subitem": dados.get("subitem"),
                                    "valor_liquidado": vl,
                                    "valor_pago": vp,
                                    "valor_rp_pago": vrp,
                                }
                                detalhe["impactos"].append(impacto_detalhe)
                                impactos_todos.append({
                                    "documento_origem": codigo,
                                    **impacto_detalhe,
                                })

                            if len(rows_i) < 15:
                                break
                            pagina_i += 1
                        except Exception as exc:
                            erros_impactos.append({"documento": codigo, "erro": str(exc)})
                            break

                    documentos_detalhados.append(detalhe)

                fase_resultado.update({
                    "impactos": impactos_total,
                    "valor_impactos": valor_impactos,
                    "valor_liquidado_impactos": valor_liquidado,
                    "valor_pago_impactos": valor_pago,
                    "valor_rp_pago_impactos": valor_rp_pago,
                    "erros_impactos": erros_impactos,
                    "impacto_chaves": impacto_chaves,
                    "documentos_detalhados": documentos_detalhados,
                    "impactos_todos": impactos_todos,
                    # Mantém os campos antigos para compatibilidade com versões anteriores da tela.
                    "impactos_exemplos": impactos_todos[:5],
                })

            resultado["fases"][str(fase)] = fase_resultado

        return resultado

    def iterar_documentos(self, inicio: date, fim: date, fase: int):
        atual = inicio
        while atual <= fim:
            pagina = 1
            while True:
                rows = self.documentos_dia(atual, fase, pagina)
                if isinstance(rows, dict):
                    rows = rows.get("data", rows.get("results", []))
                if not rows:
                    break
                yield from rows
                if len(rows) < 15:
                    break
                pagina += 1
            atual += timedelta(days=1)


    def itens_empenho(self, codigo_documento, pagina=1):
        return self.get("/despesas/itens-de-empenho", {
            "codigoDocumento": codigo_documento,
            "pagina": pagina,
        })

    def historico_item_empenho(self, codigo_documento, sequencial, pagina=1):
        return self.get("/despesas/itens-de-empenho/historico", {
            "codigoDocumento": codigo_documento,
            "sequencial": sequencial,
            "pagina": pagina,
        })

    def empenhos_impactados(self, codigo_documento, fase, pagina=1):
        return self.get("/despesas/empenhos-impactados", {
            "codigoDocumento": codigo_documento,
            "fase": fase,
            "pagina": pagina,
        })
