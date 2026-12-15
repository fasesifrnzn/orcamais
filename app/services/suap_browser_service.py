import os
from pathlib import Path
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

_ALLOWED_HOSTS = {"suap.ifrn.edu.br", "portal.ifrn.edu.br"}
_playwright = None
_context = None
_page = None

def _profile_dir():
    path = Path(os.getenv("SUAP_BROWSER_PROFILE_DIR", "/app/data/suap-profile"))
    path.mkdir(parents=True, exist_ok=True)
    return str(path)

def start_browser():
    global _playwright, _context, _page
    if _context is not None:
        try:
            if _page and not _page.is_closed():
                return _page
        except Exception:
            pass
        stop_browser()
    _playwright = sync_playwright().start()
    _context = _playwright.chromium.launch_persistent_context(
        user_data_dir=_profile_dir(),
        headless=True,
        args=["--no-sandbox", "--disable-dev-shm-usage"],
        viewport={"width": 1365, "height": 900},
        accept_downloads=True,
    )
    _page = _context.pages[0] if _context.pages else _context.new_page()
    return _page

def get_page():
    if _context is None:
        raise RuntimeError("Navegador ainda não iniciado.")
    if _page is None or _page.is_closed():
        return _context.new_page()
    return _page

def navigate(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in _ALLOWED_HOSTS:
        raise ValueError("A navegação está restrita aos domínios oficiais do IFRN.")
    page = get_page()
    page.goto(url, wait_until="domcontentloaded", timeout=60000)
    return {"url": page.url, "title": page.title()}

def screenshot():
    page = get_page()
    return page.screenshot(type="jpeg", quality=75, full_page=False)

def click(x, y):
    page = get_page()
    page.mouse.click(float(x), float(y))
    return {"url": page.url, "title": page.title()}

def type_text(value):
    if len(value) > 2000:
        raise ValueError("Texto muito longo.")
    get_page().keyboard.type(value, delay=25)
    return {"ok": True}

def press_key(key):
    allowed = {"ENTER", "TAB", "ESC", "ESCAPE", "BACKSPACE", "DELETE", "ARROWUP", "ARROWDOWN", "ARROWLEFT", "ARROWRIGHT"}
    normalized = key.upper()
    if normalized not in allowed:
        raise ValueError("Tecla não permitida.")
    get_page().keyboard.press(normalized)
    return {"ok": True}

def status():
    if _context is None:
        return {"running": False, "url": None, "title": None}
    try:
        page = get_page()
        return {"running": True, "url": page.url, "title": page.title()}
    except Exception:
        return {"running": False, "url": None, "title": None}

def stop_browser():
    global _playwright, _context, _page
    try:
        if _context is not None:
            _context.close()
    finally:
        _context = None
        _page = None
        if _playwright is not None:
            _playwright.stop()
        _playwright = None
