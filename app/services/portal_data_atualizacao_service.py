"""Leitura da data de atualização publicada no HTML do Portal da Transparência."""
import json, os, re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import requests
from bs4 import BeautifulSoup

BASE_URL = os.getenv("PORTAL_DATA_ATUALIZACAO_URL", "https://portaldatransparencia.gov.br/despesas/orgao/consulta")
STATUS_PATH = Path(os.getenv("PORTAL_DATA_ATUALIZACAO_FILE", "config/portal_atualizacao.json"))

def consultar_data_portal(ug="158368", inicio="01/01/2026", fim="31/01/2026"):
    """Consulta a página HTML e extrai 'Dados atualizados até: DD/MM/AAAA'."""
    params={"de": inicio, "ate": fim, "orgaos": str(ug), "ordenarPor":"mesAno", "direcao":"desc"}
    r=requests.get(BASE_URL, params=params, timeout=35, headers={"User-Agent":"Mozilla/5.0 (compatible; ORCA+/1.0)","Accept":"text/html,application/xhtml+xml"})
    r.raise_for_status()
    soup=BeautifulSoup(r.text, "html.parser")
    texto=" ".join(soup.stripped_strings)
    m=re.search(r"Dados\s+atualizados\s+at[eé]\s*:\s*(\d{2}/\d{2}/\d{4})", texto, re.I)
    if not m:
        # fallback for markup where the phrase is split among tags
        m=re.search(r"Dados\s+atualizados\s+at[eé]\s*:\s*(\d{2}/\d{2}/\d{4})", r.text, re.I)
    if not m:
        raise ValueError("O HTML do Portal não apresentou a etiqueta 'Dados atualizados até'.")
    from datetime import datetime as dt
    data=dt.strptime(m.group(1), "%d/%m/%Y").date()
    agora=datetime.now(ZoneInfo(os.getenv("ORCA_TIMEZONE", "America/Fortaleza"))).isoformat(timespec="seconds")
    status={"fonte_url":r.url,"data_atualizacao_portal":data.isoformat(),"data_atualizacao_portal_br":data.strftime("%d/%m/%Y"),"consultado_em":agora,"http_status":r.status_code}
    STATUS_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATUS_PATH.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    return status

def ler_status_portal():
    try:
        return json.loads(STATUS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
