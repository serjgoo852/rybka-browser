import base64
import os
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from playwright.async_api import async_playwright, BrowserContext, Page

APP_TOKEN = os.environ.get("RYBKA_API_TOKEN", "")
PROFILE_DIR = Path(os.environ.get("RYBKA_PROFILE_DIR", "/data/chromium-profile"))
HEADLESS = os.environ.get("RYBKA_HEADLESS", "true").lower() == "true"

app = FastAPI(title="Rybka Browser", version="0.1.0")
_playwright = None
_context: Optional[BrowserContext] = None
_page: Optional[Page] = None
_lock = __import__("asyncio").Lock()


async def authorize(authorization: str = Header(default="")):
    if not APP_TOKEN:
        raise HTTPException(status_code=503, detail="RYBKA_API_TOKEN is not configured")
    if authorization != f"Bearer {APP_TOKEN}":
        raise HTTPException(status_code=401, detail="Unauthorized")


class NavigateRequest(BaseModel):
    url: str


class ClickRequest(BaseModel):
    x: int = Field(ge=0)
    y: int = Field(ge=0)


class TypeRequest(BaseModel):
    text: str


class FillRequest(BaseModel):
    selector: str
    value: str


def _validate_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Only complete HTTP(S) URLs are allowed")
    return url


async def _ensure_browser():
    global _playwright, _context, _page
    async with _lock:
        if _context is not None:
            try:
                if _page is None or _page.is_closed():
                    _page = await _context.new_page()
                return
            except Exception:
                _context = None
                _page = None
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        _playwright = await async_playwright().start()
        _context = await _playwright.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=HEADLESS,
            viewport={"width": 1440, "height": 1000},
            accept_downloads=True,
            args=["--no-first-run", "--no-default-browser-check"],
        )
        _page = _context.pages[0] if _context.pages else await _context.new_page()


@app.get("/health")
async def health():
    return {"ok": True, "service": "rybka-browser"}


@app.post("/browser/start", dependencies=[Depends(authorize)])
async def start_browser():
    await _ensure_browser()
    return {"running": True, "persistent_profile": True, "page": _page.url}


@app.get("/browser/status", dependencies=[Depends(authorize)])
async def browser_status():
    return {
        "running": _context is not None,
        "page": _page.url if _page and not _page.is_closed() else None,
        "persistent_profile": True,
    }


@app.post("/browser/navigate", dependencies=[Depends(authorize)])
async def navigate(request: NavigateRequest):
    await _ensure_browser()
    url = _validate_url(request.url)
    await _page.goto(url, wait_until="domcontentloaded", timeout=60000)
    return {"url": _page.url, "title": await _page.title()}


@app.get("/browser/screenshot", dependencies=[Depends(authorize)])
async def screenshot():
    await _ensure_browser()
    data = await _page.screenshot(type="png", full_page=False)
    return {"mime_type": "image/png", "data_base64": base64.b64encode(data).decode("ascii")}


@app.post("/browser/click", dependencies=[Depends(authorize)])
async def click(request: ClickRequest):
    await _ensure_browser()
    await _page.mouse.click(request.x, request.y)
    return {"ok": True}


@app.post("/browser/type", dependencies=[Depends(authorize)])
async def type_text(request: TypeRequest):
    await _ensure_browser()
    await _page.keyboard.type(request.text, delay=25)
    return {"ok": True}


@app.post("/browser/fill", dependencies=[Depends(authorize)])
async def fill(request: FillRequest):
    await _ensure_browser()
    await _page.locator(request.selector).fill(request.value)
    return {"ok": True}


@app.get("/browser/read", dependencies=[Depends(authorize)])
async def read_page():
    await _ensure_browser()
    return {
        "url": _page.url,
        "title": await _page.title(),
        "text": (await _page.locator("body").inner_text())[:100000],
    }


@app.post("/browser/stop", dependencies=[Depends(authorize)])
async def stop_browser():
    global _context, _page, _playwright
    async with _lock:
        if _context is not None:
            await _context.close()
        if _playwright is not None:
            await _playwright.stop()
        _context = None
        _page = None
        _playwright = None
    return {"running": False, "profile_preserved": True}
