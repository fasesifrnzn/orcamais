FROM mcr.microsoft.com/playwright/python:v1.51.0-noble

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    xvfb x11vnc novnc websockify fluxbox python3.12-venv \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/suap-browser
# Instala dependências em ambiente virtual isolado. A imagem-base do Playwright
# inclui pacotes Python gerenciados pelo sistema (ex.: typing_extensions), que
# não possuem metadados RECORD para desinstalação pelo pip.
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt
COPY server.py entrypoint.sh ./
RUN chmod +x entrypoint.sh && mkdir -p /data/profile

EXPOSE 6080 8000
ENTRYPOINT ["./entrypoint.sh"]
