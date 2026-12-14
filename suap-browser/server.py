import os
from urllib.parse import urlparse

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, HttpUrl
from playwright.async_api import async_playwright

app = FastAPI(title="ORÇA+ SUAP Browser", docs_url=None, redoc_url=None)


def authorize(token: str | None):
    expected = os.getenv("SUAP_BROWSER_API_TOKEN", "")
    if not expected or not token or token != expected:
        raise HTTPException(status_code=401, detail="Não autorizado")


async def browser_pages():
    pw = await async_playwright().start()
    try:
        browser = await pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
        contexts = browser.contexts
        pages = contexts[0].pages if contexts else []
        return pw, browser, pages
    except Exception:
        await pw.stop()
        raise


class NavigateRequest(BaseModel):
    url: HttpUrl


@app.get("/health")
async def health():
    return {"status": "ok", "service": "suap-browser"}


@app.get("/session/status")
async def session_status(x_orca_token: str | None = Header(default=None)):
    authorize(x_orca_token)
    try:
        pw, browser, pages = await browser_pages()
        result = {"connected": True, "pages": len(pages), "urls": [p.url for p in pages]}
        await pw.stop()
        return result
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Navegador indisponível: {exc}")


@app.get("/session/pages")
async def session_pages(x_orca_token: str | None = Header(default=None)):
    authorize(x_orca_token)
    try:
        pw, browser, pages = await browser_pages()
        result = [{"url": p.url, "title": await p.title()} for p in pages]
        await pw.stop()
        return {"pages": result}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Não foi possível consultar as abas: {exc}")


@app.post("/session/navigate")
async def session_navigate(payload: NavigateRequest, x_orca_token: str | None = Header(default=None)):
    authorize(x_orca_token)
    host = (urlparse(str(payload.url)).hostname or "").lower()
    if host not in {"suap.ifrn.edu.br", "portal.ifrn.edu.br"}:
        raise HTTPException(status_code=400, detail="Navegação permitida somente em domínios oficiais do IFRN.")
    try:
        pw, browser, pages = await browser_pages()
        page = pages[0] if pages else await browser.contexts[0].new_page()
        await page.goto(str(payload.url), wait_until="domcontentloaded", timeout=45000)
        result = {"url": page.url, "title": await page.title()}
        await pw.stop()
        return result
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Falha ao navegar no SUAP: {exc}")
