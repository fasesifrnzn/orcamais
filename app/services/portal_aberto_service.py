import csv
import io
import os
import re
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.parse import urljoin

import requests

BASE = "https://portaldatransparencia.gov.br/"

class PortalAbertoService:
    """Importa dados diretamente dos arquivos oficiais de Dados Abertos do Portal.

    A API não participa do caminho normal de importação. A API permanece apenas
    para diagnósticos explícitos.
    """
    def __init__(self, ug, gestao):
        self.ug = str(ug)
        self.gestao = str(gestao)
        self.timeout = int(os.getenv("PORTAL_ABERTO_TIMEOUT", "180"))
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/153.0.0.0 Safari/537.36 ORCA+/0.5.38", "Accept": "application/zip,application/octet-stream,*/*", "Accept-Language": "pt-BR,pt;q=0.9,en-US;q=0.8,en;q=0.7", "Accept-Encoding": "gzip, deflate, br"})

    @staticmethod
    def _norm(s):
        import unicodedata
        s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
        return re.sub(r"[^a-z0-9]+", "", s)

    @staticmethod
    def money(v):
        if v in (None, "", "-"): return Decimal("0")
        s = str(v).strip().replace("R$", "").replace(" ", "")
        if "," in s: s = s.replace(".", "").replace(",", ".")
        try: return Decimal(s)
        except Exception: return Decimal("0")

    def _download_zip(self, url):
        # O host de dados abertos pode responder 403 quando o arquivo é
        # acessado diretamente sem a sessão/referer do Portal. Primeiro
        # aquecemos a sessão no Portal e depois repetimos o download com
        # cabeçalhos de navegador.
        referer = BASE + "download-de-dados/despesas"
        try:
            self.session.get(referer, timeout=min(self.timeout, 30), allow_redirects=True)
        except requests.RequestException:
            pass

        headers = {
            "Referer": referer,
            "Origin": BASE.rstrip("/"),
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-site",
        }
        r = self.session.get(url, headers=headers, timeout=self.timeout, allow_redirects=True)
        if r.status_code == 403:
            # Segunda tentativa usando a variante www do Portal como referer.
            referer_www = "https://www.portaldatransparencia.gov.br/download-de-dados/despesas"
            headers["Referer"] = referer_www
            headers["Origin"] = "https://www.portaldatransparencia.gov.br"
            r = self.session.get(url, headers=headers, timeout=self.timeout, allow_redirects=True)
        if r.status_code >= 400:
            raise requests.HTTPError(
                f"{r.status_code} Client Error: {r.reason} for url: {r.url}. "
                "O Portal bloqueou o download direto do pacote de Dados Abertos; "
                "a sessão/referer foram tentados automaticamente.", response=r
            )
        return r.content, r.url

    def _csv_members(self, content):
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            return [n for n in z.namelist() if n.lower().endswith(".csv")]

    def _iter_csv(self, content, member):
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            with z.open(member) as raw:
                sample = raw.read(65536)
                raw.seek(0)
                enc = "utf-8-sig"
                text = io.TextIOWrapper(raw, encoding=enc, errors="replace", newline="")
                first = sample.decode(enc, errors="replace")
                try: dialect = csv.Sniffer().sniff(first, delimiters=";,|\t")
                except Exception:
                    dialect = csv.excel
                    dialect.delimiter = ";"
                reader = csv.DictReader(text, dialect=dialect)
                for row in reader:
                    yield row

    def _field(self, row, *names):
        wanted = {self._norm(x) for x in names}
        for k, v in row.items():
            if self._norm(k) in wanted:
                return v
        return None

    def _ug_ok(self, row):
        value = self._field(row, "Código Unidade Gestora", "Codigo Unidade Gestora", "codigoUg", "unidadeGestora", "UG")
        return str(value or "").strip().lstrip("0") == self.ug.lstrip("0")

    def _gestao_ok(self, row):
        value = self._field(row, "Código Gestão", "Codigo Gestão", "Codigo Gestao", "codigoGestao", "gestao", "Gestão")
        # Alguns extratos podem não trazer a coluna de gestão. Nesse caso,
        # mantém-se o filtro pela UG, que é a unidade selecionada na tela.
        if value in (None, ""):
            return True
        return str(value).strip().lstrip("0") == self.gestao.lstrip("0")

    def _download_month(self, yyyymm, kind):
        if kind == "despesas":
            path = f"download-de-dados/despesas/{yyyymm}"
        else:
            path = f"download-de-dados/despesas-execucao/{yyyymm}"
        return self._download_zip(urljoin(BASE, path))

    def importar_mes(self, ano, mes):
        """Baixa exclusivamente o arquivo oficial de Execução da despesa.

        O Portal define "Despesas Execucao" como o arquivo de execução mensal
        consolidada da despesa. O pacote /despesas é documental (empenho,
        liquidação e pagamento) e não deve ser usado como fallback para montar
        a execução mensal.

        Se o pacote de execução falhar ou não contiver o CSV esperado, a
        importação falha explicitamente em vez de importar silenciosamente
        outro conjunto de dados com semântica diferente.
        """
        yyyymm = f"{ano:04d}{mes:02d}"
        content, final_url = self._download_month(yyyymm, "execucao")
        members = self._csv_members(content)

        # O pacote mensal oficial do conjunto "Despesas - Execução" não usa
        # necessariamente o nome histórico "Despesas_Execucao". Em 2026, por
        # exemplo, o arquivo vem como "202601_Despesas.csv". Não devemos
        # rejeitar o pacote apenas por essa diferença de nomenclatura.
        # Normaliza o nome SEM a extensão. O nome real de 2026 é, por exemplo,
        # ``202601_Despesas.csv``; após normalização com a extensão ele vira
        # ``202601despesascsv`` e, portanto, um teste ``endswith("despesas")``
        # nunca encontraria o arquivo.
        norm_members = []
        for m in members:
            nome = Path(m).name
            stem = Path(nome).stem
            norm_members.append((m, self._norm(stem)))

        candidatos = [
            m for m, n in norm_members
            if (n.endswith("despesas") or n.endswith("despesasexecucao"))
            and not any(x in n for x in (
                "empenho", "liquidacao", "pagamento",
                "itemempenho", "impactados"
            ))
        ]
        # Compatibilidade com nomes antigos/alternativos, caso o Portal volte
        # a disponibilizar "Despesas_Execucao.csv" ou equivalente.
        if not candidatos:
            candidatos = [m for m, n in norm_members if "despesasexecucao" in n]

        if not candidatos:
            raise RuntimeError(
                f"Pacote de execução {yyyymm} não contém o CSV mensal de execução. "
                "Arquivos encontrados: " + ", ".join(members[:20])
            )

        return {
            "tipo": "execucao",
            "url": final_url,
            "content": content,
            "members": members,
            "member_execucao": candidatos[0],
        }


    def importar_despesas_mes(self, ano, mes, snapshot_date=None):
        """Baixa o snapshot diário oficial do conjunto Despesas.

        O Portal documenta ``despesas`` como conjunto de periodicidade diária,
        com arquivos no padrão ``AAAAMMDD_Despesas_*.csv``. Não devemos
        montar ``AAAAMM_Despesas.zip`` por mês. Um snapshot diário contém o
        histórico necessário para reconstruir as operações dos empenhos.
        """
        if snapshot_date is None:
            base = date.today()
            candidatos = [base.fromordinal(base.toordinal() - i) for i in range(8)]
        elif isinstance(snapshot_date, str):
            candidatos = [date.fromisoformat(snapshot_date)]
        else:
            candidatos = [snapshot_date]

        ultimo_erro = None
        for dia in candidatos:
            chave = dia.strftime("%Y%m%d")
            try:
                content, final_url = self._download_zip(
                    urljoin(BASE, f"download-de-dados/despesas/{chave}")
                )
                members = self._csv_members(content)
                return {
                    "tipo": "despesas",
                    "url": final_url,
                    "content": content,
                    "members": members,
                    "snapshot_date": chave,
                }
            except requests.RequestException as exc:
                ultimo_erro = exc
                continue
        raise ultimo_erro or RuntimeError("Não foi possível baixar um snapshot diário de Despesas do Portal.")

    def _member_por_token(self, pacote, *tokens):
        candidatos = []
        for m in pacote.get("members", []):
            n = self._norm(Path(m).stem)
            if all(self._norm(t) in n for t in tokens):
                candidatos.append(m)
        # ``Despesas_Empenho`` não pode casar com
        # ``Despesas_ItemEmpenhoHistorico`` quando procuramos o arquivo de
        # documentos. Para o histórico, a presença explícita de
        # ``itemempenhohistorico`` é obrigatória.
        if self._norm("ItemEmpenhoHistorico") not in self._norm(" ".join(tokens)) and "empenho" in self._norm(" ".join(tokens)):
            candidatos = [m for m in candidatos if "itemempenho" not in self._norm(Path(m).stem)]
        return candidatos[0] if candidatos else None

    def ler_empenhos_e_movimentos(self, pacote, inicio=None, fim=None):
        """Lê Empenho + ItemEmpenhoHistorico dos Dados Abertos oficiais.

        Não usa a planilha de validação nem a API. O código do NE é resolvido
        preferencialmente no histórico; quando o histórico traz apenas o ID do
        empenho, usa-se a tabela oficial de Empenho do mesmo pacote.
        """
        member_emp = self._member_por_token(pacote, "Despesas", "Empenho")
        member_hist = self._member_por_token(pacote, "Despesas", "ItemEmpenhoHistorico")
        if not member_hist:
            raise RuntimeError(
                "Pacote de Despesas do Portal não contém o arquivo de histórico "
                "de empenho. Arquivos encontrados: " + ", ".join(pacote.get("members", [])[:30])
            )

        # Mapa de IDs do Empenho -> código SIAFI completo.
        id_para_codigo = {}
        if member_emp:
            for row in self._iter_csv(pacote["content"], member_emp):
                if not self._ug_ok(row) or not self._gestao_ok(row):
                    continue
                ident = self._field(row, "Id Empenho", "ID Empenho", "idEmpenho", "id")
                codigo = self._field(row, "Código Empenho", "Codigo Empenho", "codigoEmpenho")
                if ident not in (None, "") and codigo not in (None, ""):
                    id_para_codigo[str(ident).strip()] = str(codigo).strip()

        def normalizar_codigo(row):
            codigo = self._field(
                row, "Código Empenho", "Codigo Empenho", "codigoEmpenho",
                "Código Empenho Resumido", "Codigo Empenho Resumido",
                "codigoEmpenhoResumido", "empenho"
            )
            if codigo not in (None, ""):
                codigo = str(codigo).strip()
                # O arquivo pode trazer o código resumido (AAAANE0000000).
                # O banco do ORÇA+ usa preferencialmente o código completo
                # SIAFI; quando possível, completamos com UG + Gestão.
                if len(codigo) == 11 and "NE" in codigo:
                    return f"{self.ug}{self.gestao.zfill(5)}{codigo}"
                return codigo
            ident = self._field(row, "Id Empenho", "ID Empenho", "idEmpenho", "id")
            return id_para_codigo.get(str(ident).strip()) if ident not in (None, "") else None

        def valor_movimento(row):
            valor_api = self.money(self._field(
                row, "Valor Total", "Valor Total (R$)", "valorTotal",
                "Valor Operação", "Valor Operacao", "valorOperacao", "valor"
            ))
            quantidade = self.money(self._field(row, "Quantidade", "quantidade"))
            unitario = self.money(self._field(row, "Valor Unitário", "Valor Unitario", "valorUnitario"))
            calculado = quantidade * unitario if quantidade and unitario else None
            valor = valor_api
            divergente = False
            aproximado = False
            if calculado is not None and calculado > 0:
                limite = max(Decimal("1.00"), abs(calculado) * Decimal("0.01"))
                if abs(valor_api - calculado) > limite:
                    valor = calculado.quantize(Decimal("0.01"))
                    divergente = True
                    aproximado = True
            return valor, valor_api, calculado, divergente, aproximado

        movimentos = []
        for row in self._iter_csv(pacote["content"], member_hist):
            if not self._ug_ok(row) or not self._gestao_ok(row):
                continue
            codigo = normalizar_codigo(row)
            if not codigo:
                continue
            data = self._field(row, "Data", "Data Operação", "Data Operacao", "data", "dataOperacao")
            data = self._parse_date_local(data)
            if not data:
                continue
            if inicio and data < inicio:
                continue
            if fim and data > fim:
                continue
            operacao = str(self._field(row, "Operação", "Operacao", "operacao", "Tipo Operação", "Tipo Operacao", "tipoOperacao") or "").strip().upper()
            valor, valor_api, valor_calculado, divergente, aproximado = valor_movimento(row)
            movimentos.append({
                "codigo": codigo, "data": data, "operacao": operacao,
                "valor": valor, "valor_api": valor_api,
                "valor_calculado": valor_calculado,
                "divergente": divergente, "valor_aproximado": aproximado,
                "raw": row,
            })
        return {"movimentos": movimentos, "arquivo_historico": member_hist, "arquivo_empenho": member_emp}

    @staticmethod
    def _parse_date_local(value):
        if not value:
            return None
        value = str(value).strip()[:10]
        for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
            try:
                from datetime import datetime
                return datetime.strptime(value, fmt).date()
            except ValueError:
                pass
        return None

    def encontrar(self, pacote, termo):
        n = self._norm(termo)
        for m in pacote["members"]:
            if n in self._norm(m): return m
        return None

    def ler_execucao(self, pacote):
        member = pacote.get("member_execucao") or self.encontrar(pacote, "Despesas_Execucao") or self.encontrar(pacote, "Despesas")
        if not member:
            raise RuntimeError("Nenhum CSV mensal de execução encontrado no pacote do Portal.")
        totais = {"empenhado": Decimal("0"), "liquidado": Decimal("0"), "pago": Decimal("0"), "rp_pago": Decimal("0")}
        por_acao = {}
        rows = 0
        for row in self._iter_csv(pacote["content"], member):
            if not self._ug_ok(row): continue
            if not self._gestao_ok(row): continue
            rows += 1
            acao = str(self._field(row, "Código Ação", "Codigo Ação", "Código da Ação", "Nome Ação", "Nome Ação Orçamentária") or "Não informado").strip()
            nome = str(self._field(row, "Nome Ação", "Nome da Ação") or "").strip()
            chave = f"{acao} - {nome}" if nome and acao and nome != acao else (nome or acao or "Não informado")
            vals = {
                "empenhado": self.money(self._field(row, "Valor Empenhado (R$)", "Valor Empenhado")),
                "liquidado": self.money(self._field(row, "Valor Liquidado (R$)", "Valor Liquidado")),
                "pago": self.money(self._field(row, "Valor Pago (R$)", "Valor Pago")),
                "rp_pago": self.money(self._field(row, "Valor Restos a Pagar Pagos (R$)", "Valor Restos a Pagar Pagos")),
            }
            for k,v in vals.items(): totais[k] += v
            a = por_acao.setdefault(chave, {"acao": chave, **{k:Decimal("0") for k in vals}})
            for k,v in vals.items(): a[k] += v
        return {"totais": totais, "por_acao": por_acao, "rows": rows, "arquivo": member}

    def ler_documentos(self, pacote):
        """Extrai documentos dos arquivos oficiais quando o pacote documental existir.
        Retorna contagens e registros normalizados, sem qualquer chamada à API."""
        arquivos = {"empenho": self.encontrar(pacote, "Despesas_Empenho"),
                    "liquidacao": self.encontrar(pacote, "Despesas_Liquidacao"),
                    "pagamento": self.encontrar(pacote, "Despesas_Pagamento"),
                    "hist": self.encontrar(pacote, "Despesas_ItemEmpenhoHistorico"),
                    "liqimp": self.encontrar(pacote, "Despesas_Liquidacao_EmpenhosImpactados"),
                    "pagimp": self.encontrar(pacote, "Despesas_Pagamento_EmpenhosImpactados")}
        return arquivos
