import csv
import hashlib
import io
import os
import re
import tempfile
import unicodedata
import urllib.request
import zipfile
from datetime import date, datetime
from decimal import Decimal

BUCKET = "https://dadosabertos-download.cgu.gov.br/PortalDaTransparencia/saida/"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/152.0 Safari/537.36")

class DadosAbertosDespesasService:
    """Leitura do conjunto oficial diário de Despesas do Portal da Transparência.

    Usa o ZIP diário como fonte complementar para a fase Empenho, especialmente
    o ItemEmpenhoHistorico, que preserva Inclusão/Reforço/Anulação por data.
    """

    def __init__(self, ug, gestao):
        self.ug = str(ug)
        self.gestao = str(gestao or "")
        self.cache_dir = os.getenv("OPEN_DATA_CACHE_DIR", os.path.join("data", "open_data_cache"))
        os.makedirs(self.cache_dir, exist_ok=True)

    @staticmethod
    def norm(value):
        s = unicodedata.normalize("NFKD", str(value or ""))
        s = "".join(c for c in s if not unicodedata.combining(c))
        return re.sub(r"\s+", " ", s).strip().lower()

    @classmethod
    def pick(cls, row, *names, default=""):
        if not isinstance(row, dict):
            return default
        for n in names:
            if n in row and row[n] not in (None, ""):
                return row[n]
        normalized = {cls.norm(k): v for k, v in row.items()}
        for n in names:
            nn = cls.norm(n)
            if nn in normalized and normalized[nn] not in (None, ""):
                return normalized[nn]
        # tolera pequenas diferenças de layout do CSV.
        for n in names:
            nn = cls.norm(n)
            for k, v in normalized.items():
                if nn and (nn in k or k in nn) and v not in (None, ""):
                    return v
        return default

    @staticmethod
    def money(value):
        if value in (None, "", "-"): return Decimal("0")
        if isinstance(value, (int, float, Decimal)): return Decimal(str(value))
        s = str(value).strip().replace("R$", "").replace(" ", "")
        negative = s.startswith("-")
        s = s.lstrip("+-")
        if "," in s: s = s.replace(".", "").replace(",", ".")
        try: d = Decimal(s)
        except Exception: return Decimal("0")
        return -d if negative else d

    @staticmethod
    def parse_date(value):
        if not value: return None
        s = str(value).strip()[:10]
        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%Y%m%d"):
            try: return datetime.strptime(s, fmt).date()
            except ValueError: pass
        return None

    def url(self, periodo):
        return f"{BUCKET}despesas/{periodo}_Despesas.zip"

    def _download(self, periodo):
        path = os.path.join(self.cache_dir, f"{periodo}_Despesas.zip")
        if os.path.exists(path) and os.path.getsize(path) > 1000:
            return path
        req = urllib.request.Request(self.url(periodo), headers={"User-Agent": UA})
        tmp = path + ".part"
        try:
            with urllib.request.urlopen(req, timeout=900) as response, open(tmp, "wb") as out:
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk: break
                    out.write(chunk)
            os.replace(tmp, path)
            return path
        except Exception:
            if os.path.exists(tmp): os.remove(tmp)
            raise RuntimeError(f"Não foi possível baixar os dados abertos de despesas ({periodo}). URL: {self.url(periodo)}")

    @staticmethod
    def _csv_name(names, token):
        for n in names:
            if token.lower() in n.lower() and n.lower().endswith(".csv"):
                return n
        return None

    def _read_csv(self, zf, name, callback):
        with zf.open(name, "r") as raw:
            text = io.TextIOWrapper(raw, encoding="latin-1", errors="replace", newline="")
            reader = csv.DictReader(text, delimiter=";")
            return callback(reader)

    def snapshot(self, periodo, inicio, fim):
        """Lê um snapshot diário e devolve (documentos, movimentos)."""
        path = self._download(periodo)
        documentos = []
        movimentos = []
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            nome_emp = self._csv_name(names, "_Despesas_Empenho.csv")
            nome_hist = self._csv_name(names, "_Despesas_ItemEmpenhoHistorico.csv")
            if not nome_emp or not nome_hist:
                raise RuntimeError("ZIP de despesas sem os CSVs de Empenho/ItemEmpenhoHistorico esperados.")

            def process_emp(reader):
                for row in reader:
                    ug = str(self.pick(row, "Código Unidade Gestora", "Codigo Unidade Gestora", "Código UG", "Codigo UG", "Unidade Gestora", "UG", default="")).strip()
                    if ug != self.ug: continue
                    gestao = str(self.pick(row, "Código Gestão", "Codigo Gestao", "Gestão", "Gestao", default="")).strip()
                    if self.gestao and gestao and gestao != self.gestao: continue
                    data = self.parse_date(self.pick(row, "Data Emissão", "Data Emissao", "Data", default=""))
                    if data is None or data > fim: continue
                    codigo = str(self.pick(row, "Código Empenho", "Codigo Empenho", "Código do Empenho", "Codigo do Empenho", "Empenho", "Documento", default="")).strip()
                    if not codigo: continue
                    documentos.append(row)

            def process_hist(reader):
                for row in reader:
                    ug = str(self.pick(row, "Código Unidade Gestora", "Codigo Unidade Gestora", "Código UG", "Codigo UG", "Unidade Gestora", "UG", default="")).strip()
                    if ug != self.ug: continue
                    gestao = str(self.pick(row, "Código Gestão", "Codigo Gestao", "Gestão", "Gestao", default="")).strip()
                    if self.gestao and gestao and gestao != self.gestao: continue
                    data = self.parse_date(self.pick(row, "Data Operação", "Data Operacao", "Data da Operação", "Data da Operacao", "Data Movimento", "Data", default=""))
                    if data is None or data < inicio or data > fim: continue
                    codigo = str(self.pick(row, "Código Empenho", "Codigo Empenho", "Código do Empenho", "Codigo do Empenho", "Empenho", "Documento", default="")).strip()
                    if not codigo: continue
                    operacao = str(self.pick(row, "Operação", "Operacao", "Tipo Operação", "Tipo Operacao", "Espécie Empenho", "Especie Empenho", "Tipo de Operação", "Tipo de Operacao", default="")).strip()
                    raw_val = self.pick(row, "Valor da Operação", "Valor da Operacao", "Valor do Item", "Valor Item", "Valor Total", "Valor", "Valor Empenhado", default="0")
                    valor = self.money(raw_val)
                    op = self.norm(operacao)
                    if any(k in op for k in ("anulacao", "anulação", "cancelamento", "estorno")):
                        valor = -abs(valor)
                    else:
                        valor = abs(valor)
                    chave_base = f"{self.ug}|{self.gestao}|{codigo}|{data.isoformat()}|{operacao}|{str(raw_val)}|{hashlib.sha1(repr(sorted(row.items())).encode('utf-8', 'ignore')).hexdigest()}"
                    movimentos.append({"chave": hashlib.sha256(chave_base.encode()).hexdigest(), "ug": self.ug, "gestao": self.gestao, "empenho_codigo": codigo, "data_operacao": data, "operacao": operacao, "valor": valor, "raw_json": row})

            self._read_csv(zf, nome_emp, process_emp)
            self._read_csv(zf, nome_hist, process_hist)

        return documentos, movimentos

    def movimentos_periodo(self, inicio, fim, preferir_data=None):
        """Usa um snapshot no fim do período; se indisponível, tenta datas anteriores."""
        candidatos = []
        base = min(preferir_data or date.today(), date.today())
        for i in range(0, 60):
            d = base.fromordinal(base.toordinal() - i)
            if d.year == inicio.year or d >= inicio:
                candidatos.append(d.strftime("%Y%m%d"))
        ultimo_erro = None
        for periodo in candidatos:
            try:
                return periodo, *self.snapshot(periodo, inicio, fim)
            except Exception as exc:
                ultimo_erro = exc
        raise ultimo_erro or RuntimeError("Nenhum snapshot de dados abertos disponível.")
