import io
import re
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower()


def parse_xml(content):
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return {"tipo": "XML", "reconhecido": False, "campos": {}, "avisos": ["XML inválido ou não reconhecido."]}
    values = {}
    aliases = {
        "cnpj": "cnpj_fornecedor", "cnpjemit": "cnpj_fornecedor", "xnome": "razao_social",
        "nnf": "numero_nota_fiscal", "vprod": "valor_produtos", "vnf": "valor_total",
        "dhemi": "data_emissao", "demi": "data_emissao", "nct": "numero_contrato",
        "nemp": "numero_empenho", "n_empenho": "numero_empenho",
    }
    for node in root.iter():
        key = _local(node.tag)
        if node.text and node.text.strip():
            target = aliases.get(key.lower())
            if target and target not in values:
                values[target] = node.text.strip()
    if "valor_total" in values:
        try:
            values["valor_total"] = str(Decimal(values["valor_total"].replace(",", ".")))
        except InvalidOperation:
            pass
    return {"tipo": "XML", "reconhecido": bool(values), "campos": values, "avisos": [] if values else ["Estrutura XML sem campos fiscais reconhecidos; revisão manual necessária."]}


def parse_pdf(content):
    try:
        import fitz
        doc = fitz.open(stream=content, filetype="pdf")
        text = "\n".join(page.get_text("text") for page in doc)
    except Exception as exc:
        return {"tipo": "PDF", "reconhecido": False, "campos": {}, "avisos": ["Não foi possível extrair texto do PDF: " + str(exc)]}
    if not text.strip():
        return {"tipo": "PDF", "reconhecido": False, "campos": {}, "avisos": ["PDF possivelmente digitalizado. OCR ainda não está habilitado nesta etapa."]}
    campos = {}
    patterns = {
        "cnpj_fornecedor": r"\b\d{2}[.\s]?\d{3}[.\s]?\d{3}[/\s]?\d{4}[-\s]?\d{2}\b",
        "numero_nota_fiscal": r"(?:NF(?:-e)?|Nota Fiscal)\s*(?:n[ºo.]?\s*)?[:#-]?\s*(\d{1,})",
        "valor_total": r"(?:Valor\s+Total|Total\s+da\s+Nota|Valor\s+da\s+Nota)\s*[:R$\s]*([\d.]+,\d{2})",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, text, re.I)
        if match:
            campos[key] = match.group(1) if match.lastindex else match.group(0)
    return {"tipo": "PDF", "reconhecido": bool(campos), "campos": campos, "avisos": [] if campos else ["Texto extraído, mas sem campos fiscais identificados com segurança."], "texto_extraido": text[:30000]}


def analyze(content, filename, content_type=""):
    name = (filename or "").lower()
    if name.endswith(".xml") or "xml" in (content_type or "").lower():
        return parse_xml(content)
    if name.endswith(".pdf") or "pdf" in (content_type or "").lower():
        return parse_pdf(content)
    return {"tipo": "OUTRO", "reconhecido": False, "campos": {}, "avisos": ["Formato ainda não suportado para extração automática."]}
