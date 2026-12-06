import base64
import hmac
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from playwright.async_api import async_playwright, BrowserContext, Page

APP_TOKEN = os.environ.get("RYBKA_API_TOKEN", "")
PROFILE_DIR = Path(os.environ.get("RYBKA_PROFILE_DIR", "/data/chromium-profile"))
BROWSER_CACHE = Path(os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "/data/ms-playwright"))
HEADLESS = os.environ.get("RYBKA_HEADLESS", "true").lower() == "true"

app = FastAPI(title="Rybka Browser", version="0.4.0", docs_url=None, redoc_url=None)
_playwright = None
_context: Optional[BrowserContext] = None
_page: Optional[Page] = None
_lock = __import__("asyncio").Lock()
_browser_runtime_ready = False


async def authorize(authorization: str = Header(default="")):
    if len(APP_TOKEN) < 32:
        raise HTTPException(status_code=503, detail="RYBKA_API_TOKEN must contain at least 32 characters")
    supplied = authorization.removeprefix("Bearer ").strip()
    if not hmac.compare_digest(supplied.encode("utf-8"), APP_TOKEN.encode("utf-8")):
        raise HTTPException(status_code=401, detail="Unauthorized")


class NavigateRequest(BaseModel):
    url: str


class ClickRequest(BaseModel):
    x: int = Field(ge=0, le=5000)
    y: int = Field(ge=0, le=5000)


class TypeRequest(BaseModel):
    text: str = Field(max_length=10000)


class PressRequest(BaseModel):
    key: str = Field(min_length=1, max_length=32)


class FillRequest(BaseModel):
    selector: str = Field(max_length=1000)
    value: str = Field(max_length=10000)


def _validate_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(status_code=400, detail="Only complete HTTP(S) URLs are allowed")
    return url


def _install_browser_runtime():
    """Install only Chromium's headless shell into the persistent /data volume."""
    BROWSER_CACHE.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSER_CACHE)
    subprocess.run(
        [sys.executable, "-m", "playwright", "install-deps", "chromium"],
        check=True,
        env=env,
        timeout=900,
    )
    subprocess.run(
        [sys.executable, "-m", "playwright", "install", "--only-shell", "chromium"],
        check=True,
        env=env,
        timeout=900,
    )


async def _ensure_browser():
    global _playwright, _context, _page, _browser_runtime_ready
    async with _lock:
        if _context is not None:
            try:
                if _page is None or _page.is_closed():
                    _page = await _context.new_page()
                return
            except Exception:
                _context = None
                _page = None
                if _playwright is not None:
                    try:
                        await _playwright.stop()
                    except Exception:
                        pass
                    _playwright = None
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        if not _browser_runtime_ready:
            import asyncio
            await asyncio.to_thread(_install_browser_runtime)
            _browser_runtime_ready = True
        _playwright = await async_playwright().start()
        launch_options = {
            "user_data_dir": str(PROFILE_DIR),
            "headless": HEADLESS,
            "viewport": {"width": 1440, "height": 1000},
            "accept_downloads": True,
            "args": ["--no-sandbox", "--no-first-run", "--no-default-browser-check", "--disable-dev-shm-usage"],
        }
        # Always use Playwright's managed Chromium binary from PLAYWRIGHT_BROWSERS_PATH.
        # Do not accept an environment override: a secret or arbitrary string here
        # can be mistaken for an executable path and prevent the browser from starting.
        _context = await _playwright.chromium.launch_persistent_context(**launch_options)
        _page = _context.pages[0] if _context.pages else await _context.new_page()


@app.get("/", response_class=HTMLResponse)
async def home():
    return HTMLResponse("""<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Рыбка — удалённый браузер</title>
<style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#10151d;color:#edf2f7;font:16px system-ui,sans-serif}
main{max-width:1100px;margin:auto;padding:18px}h1{font-size:25px;margin:0 0 6px}.muted{color:#aab6c5;font-size:14px}
.panel{background:#1b2532;border:1px solid #334155;border-radius:12px;padding:14px;margin:14px 0}
input,textarea,button{font:inherit;border-radius:8px;border:1px solid #526174;padding:10px;background:#111a25;color:#fff}
input{width:100%}button{background:#245c91;border:0;cursor:pointer;margin:4px 4px 4px 0}button:disabled{opacity:.5}
.row{display:flex;gap:8px;flex-wrap:wrap}.row input{flex:1;min-width:180px}.screen{width:100%;height:auto;display:block;background:#080b10;border:1px solid #46566a;border-radius:8px;cursor:crosshair}
textarea{width:100%;min-height:70px}.status{white-space:pre-wrap;color:#c5d2df}.warning{color:#ffd18a}
</style></head><body><main>
<h1>Рыбка — удалённый браузер</h1>
<div class="muted">Откройте страницу, введите ключ доступа и нажмите «Подключиться». После этого браузер запустится на сервере.</div>
<section class="panel">
<label for="token">Ключ доступа Рыбки</label>
<div class="row"><input id="token" type="password" autocomplete="off" placeholder="Ключ задаётся в настройках сервера"><button id="connect">Подключиться</button></div>
<div class="muted">Ключ хранится только в памяти этой вкладки. Не отправляйте его в чат и никому не передавайте.</div>
</section>
<section class="panel">
<div class="row"><input id="url" value="https://github.com/login" aria-label="Адрес сайта"><button id="go">Перейти</button><button id="refresh">Обновить экран</button></div>
<div id="status" class="status">Ожидание подключения.</div>
</section>
<section class="panel">
<img id="screen" class="screen" alt="Экран удалённого браузера. Подключитесь, чтобы увидеть его.">
<div class="muted">Нажимайте прямо на изображение, чтобы управлять страницей.</div>
</section>
<section class="panel">
<label for="typing">Текст для ввода в браузер</label><textarea id="typing" placeholder="Введите текст, затем нажмите «Ввести текст»"></textarea>
<div class="row"><button id="type">Ввести текст</button><input id="key" placeholder="Клавиша, например Enter или Tab"><button id="press">Нажать клавишу</button></div>
</section>
</main>
<script>
const $=id=>document.getElementById(id);let token="";let timer=null;
function say(s){$("status").textContent=s}
async function request(path,opts={}){const headers={...(opts.headers||{}),"Authorization":"Bearer "+token};if(opts.body)headers["Content-Type"]="application/json";const r=await fetch(path,{...opts,headers});if(!r.ok){let msg=r.status+" "+r.statusText;try{const j=await r.json();msg=j.detail||msg}catch{}throw new Error(msg)}return r.json()}
async function shot(){try{const j=await request("/browser/screenshot");$("screen").src="data:"+j.mime_type+";base64,"+j.data_base64}catch(e){say("Ошибка снимка: "+e.message)}}
async function connect(){token=$("token").value.trim();if(!token){say("Введите ключ доступа.");return}sessionStorage.setItem("rybka_token",token);const button=$("connect");button.disabled=true;button.textContent="Подключение…";say("Подключаюсь к серверу. При первом запуске установка Chromium может занять несколько минут. Не закрывайте вкладку.");try{const j=await request("/browser/start",{method:"POST"});say("Браузер запущен. Загружаю экран…");await shot();if(timer)clearInterval(timer);timer=setInterval(shot,2500)}catch(e){token="";sessionStorage.removeItem("rybka_token");say("Не удалось подключиться: "+e.message)}finally{button.disabled=false;button.textContent="Подключиться"}}
$("connect").onclick=connect;
const savedToken=sessionStorage.getItem("rybka_token");if(savedToken){$("token").value=savedToken;connect()}
$("go").onclick=async()=>{try{const j=await request("/browser/navigate",{method:"POST",body:JSON.stringify({url:$("url").value.trim()})});say("Открыта страница: "+j.url+" — "+j.title);await shot()}catch(e){say("Ошибка перехода: "+e.message)}};
$("refresh").onclick=shot;
$("screen").onclick=async e=>{if(!token)return;const r=e.currentTarget.getBoundingClientRect();const x=Math.round((e.clientX-r.left)*e.currentTarget.naturalWidth/r.width);const y=Math.round((e.clientY-r.top)*e.currentTarget.naturalHeight/r.height);try{await request("/browser/click",{method:"POST",body:JSON.stringify({x,y})});setTimeout(shot,350)}catch(err){say("Ошибка нажатия: "+err.message)}};
$("type").onclick=async()=>{try{await request("/browser/type",{method:"POST",body:JSON.stringify({text:$("typing").value})});$("typing").value="";await shot()}catch(e){say("Ошибка ввода: "+e.message)}};
$("press").onclick=async()=>{try{await request("/browser/press",{method:"POST",body:JSON.stringify({key:$("key").value.trim()})});$("key").value="";await shot()}catch(e){say("Ошибка клавиши: "+e.message)}};
</script></body></html>""")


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


@app.post("/browser/press", dependencies=[Depends(authorize)])
async def press_key(request: PressRequest):
    allowed = {"Enter", "Tab", "Escape", "Backspace", "Delete", "ArrowUp", "ArrowDown",
               "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", "Space"}
    if request.key not in allowed:
        raise HTTPException(status_code=400, detail="Unsupported key")
    await _ensure_browser()
    await _page.keyboard.press(request.key)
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


# ChatGPT connection: Streamable HTTP MCP endpoint.
# The same server token protects both the browser UI API and the MCP tools.
from contextlib import asynccontextmanager
from mcp.server import MCPServer
from mcp.server.mcpserver import Image
from mcp.server.transport_security import TransportSecuritySettings

from app.mcp_auth import BearerTokenASGI

mcp_server = MCPServer(
    name="Rybka Browser",
    instructions=(
        "Control the user's already-running remote Chromium browser. "
        "Use rybka_start_browser before other actions if status says it is stopped. "
        "Navigate only to URLs needed for the user's task. Never ask for or reveal "
        "passwords, API keys, cookies, or other secrets. Use screenshots and page "
        "text to verify actions before reporting success."
    ),
)

_ALLOWED_KEYS = {
    "Enter", "Tab", "Escape", "Backspace", "Delete", "ArrowUp", "ArrowDown",
    "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown", "Space",
}


@mcp_server.tool()
async def rybka_browser_status() -> str:
    """Return whether Chromium is running and the URL of its current page."""
    return str({
        "running": _context is not None and _page is not None and not _page.is_closed(),
        "url": _page.url if _page is not None and not _page.is_closed() else None,
        "persistent_profile": True,
    })


@mcp_server.tool()
async def rybka_start_browser() -> str:
    """Start or reconnect to the persistent remote Chromium browser."""
    await _ensure_browser()
    return str({"running": True, "url": _page.url, "persistent_profile": True})


@mcp_server.tool()
async def rybka_open_url(url: str) -> str:
    """Open an HTTP or HTTPS URL in the remote Chromium browser."""
    await _ensure_browser()
    target = _validate_url(url)
    await _page.goto(target, wait_until="domcontentloaded", timeout=60000)
    return str({"url": _page.url, "title": await _page.title()})


@mcp_server.tool()
async def rybka_read_page() -> str:
    """Read the current page URL, title, and visible body text."""
    await _ensure_browser()
    return str({
        "url": _page.url,
        "title": await _page.title(),
        "text": (await _page.locator("body").inner_text())[:100000],
    })


@mcp_server.tool()
async def rybka_click(x: int, y: int) -> str:
    """Click a point on the current browser page using screenshot coordinates."""
    if x < 0 or y < 0 or x > 5000 or y > 5000:
        raise ValueError("Coordinates must be between 0 and 5000")
    await _ensure_browser()
    await _page.mouse.click(x, y)
    return "Click sent."


@mcp_server.tool()
async def rybka_type_text(text: str) -> str:
    """Type text into the currently focused browser element."""
    if len(text) > 10000:
        raise ValueError("Text must not exceed 10000 characters")
    await _ensure_browser()
    await _page.keyboard.type(text, delay=25)
    return "Text entered."


@mcp_server.tool()
async def rybka_press_key(key: str) -> str:
    """Press a supported keyboard key such as Enter, Tab, Escape, or Backspace."""
    if key not in _ALLOWED_KEYS:
        raise ValueError("Unsupported key")
    await _ensure_browser()
    await _page.keyboard.press(key)
    return "Key pressed."


@mcp_server.tool()
async def rybka_screenshot() -> Image:
    """Return a fresh screenshot of the current remote browser page."""
    await _ensure_browser()
    return Image(data=await _page.screenshot(type="png", full_page=False), format="png")


_mcp_http_app = mcp_server.streamable_http_app(
    stateless_http=True,
    streamable_http_path="/",
    transport_security=TransportSecuritySettings(
        allowed_hosts=["rybka-browser.prod.page", "rybka-browser.prod.page:*"],
    ),
)
app.mount("/mcp", BearerTokenASGI(_mcp_http_app, APP_TOKEN))

_previous_lifespan = app.router.lifespan_context


@asynccontextmanager
async def _application_lifespan(application):
    async with _previous_lifespan(application):
        async with mcp_server.session_manager.run():
            yield


app.router.lifespan_context = _application_lifespan
