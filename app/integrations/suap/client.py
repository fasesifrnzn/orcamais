import os
from urllib.parse import urljoin
import requests


class SuapAPIError(Exception):
    def __init__(self, message, status_code=502):
        super().__init__(message)
        self.status_code = status_code


class SuapClient:
    """Cliente HTTP mínimo. Endpoints só são habilitados após conferência no Swagger do IFRN."""
    def __init__(self, token):
        self.base = os.getenv("SUAP_BASE_URL", "https://suap.ifrn.edu.br").rstrip("/")
        self.api_base = os.getenv("SUAP_API_BASE_URL", self.base).rstrip("/")
        self.token = token
        self.timeout = (5, int(os.getenv("SUAP_API_TIMEOUT", "30")))

    def request(self, method, path, params=None):
        if not path:
            raise SuapAPIError("Endpoint ainda não configurado. Consulte o Swagger autenticado do SUAP e configure as variáveis SUAP_PROCESS_LOOKUP_PATH, SUAP_PROCESS_DOCUMENTS_PATH e SUAP_DOCUMENT_DOWNLOAD_PATH.", 503)
        url = path if path.startswith("https://") else urljoin(self.api_base + "/", path.lstrip("/"))
        try:
            response = requests.request(method, url, params=params, headers={
                "Authorization": "Bearer " + self.token,
                "Accept": "application/json, application/pdf, application/xml, */*",
            }, timeout=self.timeout)
        except requests.RequestException as exc:
            raise SuapAPIError("Falha de comunicação com o SUAP: " + str(exc), 502)
        if response.status_code in (401, 403):
            raise SuapAPIError("O SUAP recusou o acesso. A sessão pode ter expirado ou o usuário não possui permissão para este processo/documento.", response.status_code)
        if not response.ok:
            raise SuapAPIError(f"SUAP retornou HTTP {response.status_code}.", 502)
        return response
