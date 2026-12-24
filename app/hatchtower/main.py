"""Web-Anwendung von Hatchtower."""
from __future__ import annotations

import asyncio
import logging
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipMiddleware

from . import (APP_NAME, __version__, audit, automation, backups, db, donations, extras, glossary, i18n, inbox, installwatch, legal, logarchive, logbuffer, mailer, retention, security, notify, setup, statusfeed, themes, updates)
from .config import apply_db_values, is_trusted_proxy, load_settings
from .panels import make_client
from .monitor import Monitor
from .permissions import (UserContext, load_grants, users_with_default_access)
from .ptero import PteroError, ReadOnlyViolation
from .views import SERVER_QUERY, server_view

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logbuffer.install()
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("hatchtower")

BASE = Path(__file__).parent
settings = load_settings()
vault = security.Vault(settings.data_key)
notify.SECRET_KEY = settings.secret_key
throttle = security.LoginThrottle()
templates = Jinja2Templates(directory=str(BASE / "templates"))
templates.env.globals.update(app_name=APP_NAME, version=__version__, settings=settings, _=i18n.t,
                             languages=i18n.LANGUAGES, all_themes=themes.THEMES, glossary=glossary.TERMS)
LANG_COOKIE = "hatchtower_lang"
PUBLIC_LANGUAGE = "en"   # login page and other public pages until a language is chosen there
# Cache parameter for CSS/JS without showing the version number. It also covers the file contents, so a deploy
# without a version bump still reaches browsers that keep /static/ files for a year (see security_headers).
_STATIC_DIGEST = __import__("hashlib").sha256(
    b"".join(p.read_bytes() for p in sorted((BASE / "static").rglob("*")) if p.is_file())).hexdigest()
templates.env.filters["hash_version"] = lambda v: __import__("hashlib").sha256(
    f"{v}:{settings.secret_key}:{_STATIC_DIGEST}".encode()).hexdigest()[:10]

# Bereiche der Owner-Navigation mit ihren Reitern: (Adresse, Name, weitere Pfad-Anfänge des Reiters)
NAV_SECTIONS = {
    "users": [
        ("/admin/users", "Benutzer", ("/admin/users/",)),
        ("/admin/users/new", "Einladungen", ("/admin/users/invite",)),
        ("/admin/groups", "Rechtegruppen", ()),
    ],
    "appearance": [
        ("/admin/appearance", "Erscheinungsbild", ()),
        ("/admin/statuspage", "Statusseite", ()),
        ("/admin/announcements", "Ankündigungen", ()),
        ("/admin/donations", "Spenden", ()),
        ("/admin/legal", "Rechtliches", ()),
    ],
    "system": [
        ("/admin/system", "Zustand", ()),
        ("/admin/connection", "Panel", ("/admin/ports",)),
        ("/admin/network", "Allgemein", ()),
        ("/admin/mail", "E-Mail", ()),
        ("/admin/notify", "Benachrichtigungen", ()),
        ("/admin/data", "Daten", ()),
        ("/admin/audit", "Audit-Log", ()),
        ("/admin/updates", "Updates", ("/admin/system/update",)),
    ],
}


def nav_tab(path: str) -> tuple[str | None, str | None]:
    """Bereich und aktiver Reiter zu einer Adresse, sonst (None, None). Der genaueste Treffer gewinnt
    (z. B. „/admin/users/new“ vor dem Pfad-Anfang „/admin/users/“)."""
    best, length = (None, None), -1
    for section, tabs in NAV_SECTIONS.items():
        for href, _label, prefixes in tabs:
            hits = ([len(href) + 1] if path == href else []) + [len(p) for p in prefixes if path.startswith(p)]
            if hits and max(hits) > length:
                best, length = (section, href), max(hits)
    return best


def load_connection() -> None:
    """Liest die in der Oberfläche gespeicherten Verbindungsdaten in die laufenden Einstellungen."""
    with db.connect() as con:
        values = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM app_settings WHERE key LIKE 'conn_%'")}
    apply_db_values(settings, values, vault.decrypt)
    i18n.set_panel(settings.panel.name)
    mailer.LOGO_DIR, mailer.TIMEZONE = settings.logo_dir, settings.timezone


async def apply_connection() -> None:
    """Baut die Verbindung zum Panel mit den aktuellen Einstellungen neu auf (ohne Neustart)."""
    load_connection()
    old = app.state.ptero
    new = make_client(settings)
    app.state.ptero = new
    app.state.monitor.client = new
    app.state.automation.client = new
    app.state.logarchive.client = new
    app.state.automation.set_timezone(settings.timezone)
    app.state.monitor.request_sync()
    await old.close()


def record_finished_update() -> None:
    """Nach einem Update aus der Oberfläche: Ergebnis einmal ins Audit-Log schreiben."""
    state = updates.read_state(settings.data_dir)
    finished = state.get("finished")
    if state.get("state") in ("done", "failed") and finished and db.get_setting("update_audited") != finished:
        audit.record("system.update", result="ok" if state["state"] == "done" else "error", username="System",
                     ip="intern", detail={"von": state.get("from"), "auf": state.get("to") or state.get("from")})
        db.set_setting("update_audited", finished, None)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init(settings.db_path)
    load_connection()
    app.state.ptero = make_client(settings)
    app.state.monitor = Monitor(app.state.ptero, vault, settings.poll_interval, settings.sync_interval)
    app.state.automation = automation.Automation(app.state.ptero, settings.timezone, vault)
    app.state.logarchive = logarchive.LogArchive(app.state.ptero)
    app.state.monitor.on_offline = app.state.automation.on_offline
    app.state.monitor.on_silent_restart = app.state.automation.on_silent_restart
    app.state.logarchive.on_status = lambda ident: app.state.monitor.follow(ident, 20)
    app.state.logarchive.on_line = app.state.monitor.presence.feed
    app.state.monitor.on_new_servers = announce_new_servers
    app.state.monitor.start()
    app.state.automation.start()
    app.state.logarchive.start()
    # routes_extra ist am Dateiende schon importiert; dort steht, welche Angaben öffentlich sind
    app.state.statusfeed = statusfeed.StatusFeed(vault, routes_extra.discord_status_view)
    app.state.statusfeed.start()
    app.state.updates = updates.UpdateCheck()
    app.state.updates.start()
    app.state.backups = backups.BackupManager(app.state, vault, settings)
    app.state.backups.start()
    app.state.installs = installwatch.InstallWatcher(app.state)
    app.state.installs.start()
    record_finished_update()
    cleanup_task = asyncio.create_task(retention.run_forever(), name="hatchtower-retention")
    log.info("%s %s gestartet (Modus: %s, Ziel: %s %s)", APP_NAME, __version__, settings.manager_mode,
             settings.panel.name, settings.pterodactyl_url)
    yield
    cleanup_task.cancel()
    await app.state.installs.stop()
    await app.state.backups.stop()
    await app.state.statusfeed.stop()
    await app.state.updates.stop()
    await app.state.logarchive.stop()
    await app.state.automation.stop()
    await app.state.monitor.stop()
    await app.state.ptero.close()


app = FastAPI(title=APP_NAME, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# CSS/JS are ~200 KB uncompressed; HTML stays uncompressed (no BREACH risk for pages with CSRF tokens)
app.mount("/static", GZipMiddleware(StaticFiles(directory=str(BASE / "static")), minimum_size=1024), name="static")


# -- Infrastruktur ---------------------------------------------------------

class LoginRequired(Exception):
    pass


class NotFound(Exception):
    def __init__(self, message: str = "Diese Seite gibt es nicht oder sie ist ausgeschaltet."):
        self.message = message


class Forbidden(Exception):
    def __init__(self, message: str = "Dafür fehlt dir die Berechtigung."):
        self.message = message


CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
)


def is_https(request: Request) -> bool:
    peer = request.client.host if request.client else None
    trusted = is_trusted_proxy(peer, settings.trusted_proxies)
    return request.url.scheme == "https" or (trusted and request.headers.get("x-forwarded-proto") == "https")


# Zuletzt gesehener Reverse-Proxy, der nicht eingetragen ist: (IP, Zeitpunkt aus time.monotonic())
_untrusted_proxy: list = [None, 0.0]
UNTRUSTED_PROXY_HINT = 86400   # so lange bleibt der Hinweis nach der letzten solchen Anfrage stehen


def note_forwarded(request: Request) -> None:
    """Merkt sich Anfragen mit Proxy-Headern von einer IP, die nicht als Reverse-Proxy eingetragen ist.
    Dann fehlen HTTPS-Erkennung und echte Besucher-IPs, das soll der Owner erfahren."""
    if not (request.headers.get("x-forwarded-for") or request.headers.get("x-forwarded-proto")):
        return
    peer = request.client.host if request.client else None
    if peer and not is_trusted_proxy(peer, settings.trusted_proxies):
        _untrusted_proxy[:] = [peer, time.monotonic()]


def untrusted_proxy() -> str | None:
    peer, seen = _untrusted_proxy
    if peer is None or time.monotonic() - seen > UNTRUSTED_PROXY_HINT:
        return None
    if is_trusted_proxy(peer, settings.trusted_proxies):
        return None
    return peer


# Höchstgröße einer Anfrage, geprüft bevor der Inhalt gelesen wird (Schutz vor Speicher-/Plattenflutung)
BODY_LIMIT_DEFAULT = 1024 * 1024
BODY_LIMITS = [
    (re.compile(r"^/servers/[^/]+/files/upload$"), 201 * 1024 * 1024),
    (re.compile(r"^/(admin/data|setup)/import$"), 51 * 1024 * 1024),
    (re.compile(r"^/(servers/[^/]+/logo|admin/branding/logo/[^/]+)$"), 3 * 1024 * 1024),
    (re.compile(r"^/servers/[^/]+/files/edit$"), 4 * 1024 * 1024),
]


def body_problem(request: Request) -> Response | None:
    if request.method not in ("POST", "PUT", "PATCH"):
        return None
    path = request.url.path
    limit = next((size for pattern, size in BODY_LIMITS if pattern.match(path)), BODY_LIMIT_DEFAULT)
    length = request.headers.get("content-length")
    if length is None:
        if request.headers.get("transfer-encoding"):
            return Response("Content-Length required", status_code=411)
        return None
    if not length.isdigit() or int(length) > limit:
        return Response("Request too large", status_code=413)
    # Einrichtung ist nur ohne Benutzer möglich: dann gar nicht erst Daten annehmen
    if path in ("/setup/import", "/setup/owner") and setup.users_exist():
        return RedirectResponse("/login", status_code=303)
    return None


@app.middleware("http")
async def security_headers(request: Request, call_next):
    # Language for pages without login: the choice made there (cookie), otherwise English.
    # Signed-in users get their own choice (or the system default) in current_user().
    i18n.set_language(i18n.valid(request.cookies.get(LANG_COOKIE)) or PUBLIC_LANGUAGE)
    note_forwarded(request)
    response = body_problem(request) or await call_next(request)
    response.headers["Content-Security-Policy"] = CSP
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    if is_https(request):
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if "cache-control" not in response.headers:
        if request.url.path.startswith("/static/"):
            # Versioned URLs (?v=, see hash_version) never change; others are revalidated (ETag) instead of reloaded
            immutable = "v" in request.query_params and response.status_code == 200
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if immutable else "no-cache"
        else:
            response.headers["Cache-Control"] = "no-store"
    return response


def ip_of(request: Request) -> str:
    return security.client_ip(
        request.client.host if request.client else None, request.headers.get("x-forwarded-for"), settings
    )


def current_user(request: Request) -> UserContext:
    row = security.load_session(request.cookies.get(security.SESSION_COOKIE), settings)
    if row is None:
        raise LoginRequired()
    request.state.csrf = row["csrf"]
    user = UserContext(
        id=row["user_id"], username=row["username"], role=row["role"], read_only=settings.read_only,
        grants=load_grants(row["user_id"]), theme=row["theme"], language=row["language"],
        view_mode=row["view_mode"], view_locked=bool(row["view_locked"]),
    )
    i18n.set_language(i18n.valid(row["language"]) or i18n.valid(db.get_setting("default_language")) or i18n.current())
    request.state.user = user
    return user


def require_owner(request: Request) -> UserContext:
    user = current_user(request)
    if not user.is_owner:
        deny(request, user, "admin")
    return user


def deny(request: Request, user: UserContext, what: str, server: str | None = None):
    audit.record("access.denied", result="denied", user_id=user.id, username=user.username,
                 ip=ip_of(request), server=server, detail=what)
    raise Forbidden()


def require(request: Request, user: UserContext, ident: str, key: str) -> None:
    if not user.can(ident, key):
        deny(request, user, key, ident)


async def check_csrf(request: Request) -> None:
    form = await request.form()
    if not security.csrf_ok(getattr(request.state, "csrf", None), form.get("csrf")):
        raise Forbidden("Die Sitzung ist abgelaufen oder das Formular ist ungültig. Lade die Seite neu.")


# -- Erscheinungsbild: Name und Logos -----------------------------------------------

# Gespeichert wird in doppelter Auflösung der Anzeige, damit Logos auf scharfen Bildschirmen nicht verschwimmen.
BRAND_LOGOS = {
    "login": {"key": "brand_logo_login", "box": (640, 240), "label": "Login"},
}


def load_brand() -> dict:
    with db.connect() as con:
        values = {r["key"]: r["value"] for r in con.execute(
            "SELECT key, value FROM app_settings WHERE key LIKE 'brand_%'")}
    custom = (values.get("brand_name") or "").strip()
    return {
        "name": APP_NAME,                 # browser tab: always Hatchtower
        "custom": custom,                 # eigener Name (optional)
        "product": APP_NAME,              # Hatchtower, wird immer dezent mit angezeigt
        "show_name": values.get("brand_show_name", "1") == "1",
        "logo_login": values.get("brand_logo_login") or None,
    }


def check_csrf_header(request: Request) -> None:
    if not security.csrf_ok(getattr(request.state, "csrf", None), request.headers.get("x-csrf-token")):
        raise Forbidden("Die Sitzung ist abgelaufen. Lade die Seite neu.")


# The Hatchtower project itself: repository (footer, everyone), support channels (footer, owners only)
PROJECT_DISCORD = "https://discord.gg/tDQny3fnjw"
PROJECT_REPO = "https://github.com/skaot1910/hatchtower"
PROJECT_DISCUSSIONS = f"{PROJECT_REPO}/discussions"
DISCORD_RE = re.compile(r"^https://(discord\.gg|discord\.com/invite)/[A-Za-z0-9-]{2,32}$")


def community_discord() -> str:
    url = db.get_setting("community_discord").strip()
    return url if DISCORD_RE.match(url) else ""


def render(request: Request, template: str, status: int = 200, **context) -> HTMLResponse:
    context.setdefault("user", getattr(request.state, "user", None))
    context.setdefault("csrf", getattr(request.state, "csrf", ""))
    context.setdefault("monitor", app.state.monitor)
    context.setdefault("flash", request.query_params.get("ok"))
    context.setdefault("flash_error", request.query_params.get("err"))
    context.setdefault("brand", load_brand())
    context.setdefault("lang", i18n.current())
    context.setdefault("i18n_browser", {"locale": i18n.locale_tag(), "texts": i18n.browser_catalog(),
                                        "panel": settings.panel.name})
    context.setdefault("here", request.url.path + (f"?{request.url.query}" if request.url.query else ""))
    context.setdefault("legal_links", legal.links())
    context.setdefault("discord_url", community_discord())
    context.setdefault("project_repo", PROJECT_REPO)
    context.setdefault("project_discord", PROJECT_DISCORD)
    context.setdefault("project_discussions", PROJECT_DISCUSSIONS)
    if template in ("login.html", "setup.html"):
        from . import mailer
        context.setdefault("forgot_enabled", mailer.load_config(vault).ready)
    section, tab = nav_tab(request.url.path)
    context.setdefault("nav_section", section)
    context.setdefault("nav_tab", tab)
    context.setdefault("section_tabs", NAV_SECTIONS.get(section, []))
    if context.get("user") is not None:
        context.setdefault("announcements", extras.active_announcements())
        context.setdefault("update_available", getattr(app.state, "updates", None) is not None and app.state.updates.available)
        context.setdefault("status_page_on", db.get_setting("status_enabled") == "1")
        context.setdefault("inbox_unread", inbox.unread_count(context["user"]))
        context.setdefault("donate_in_app", donations.in_app())
        if context["user"].is_owner:
            context.setdefault("proxy_warning", untrusted_proxy())
    user = context.get("user")
    context.setdefault("nav_user", user)                 # whose menu is shown (the preview shows the other user's)
    context.setdefault("simple_view", simple_view(user))
    context.setdefault("view_locked", view_locked(user))
    context.setdefault("theme", themes.valid(getattr(user, "theme", None)) or themes.valid(db.get_setting("default_theme")) or themes.DEFAULT)
    return templates.TemplateResponse(request, template, context, status_code=status)


VIEW_MODES = ("simple", "full")


def view_choice(view_mode: str | None, view_locked: str | None) -> tuple[str | None, int]:
    """Ansicht aus einem Owner-Formular: (Modus oder None = Standard, festgelegt 0/1).
    Festlegen ohne eigenen Modus legt den aktuellen Standard der Instanz fest."""
    mode = view_mode if view_mode in VIEW_MODES else None
    if not view_locked:
        return mode, 0
    return mode or ("simple" if db.get_setting("default_view") == "simple" else "full"), 1


def view_locked(user: UserContext | None) -> bool:
    return user is not None and user.view_locked and not user.is_owner


def simple_view(user: UserContext | None) -> bool:
    """Einfache Ansicht: eigene Wahl des Benutzers, sonst der Standard der Instanz (gilt nicht für Owner)."""
    if user is None:
        return False
    if user.view_mode in VIEW_MODES:
        return user.view_mode == "simple"
    return not user.is_owner and db.get_setting("default_view") == "simple"


def back(url: str, message: str | None = None, error: bool = False) -> RedirectResponse:
    """Redirect with a message at the top of the page: green (ok=), or red for something that did not work (err=)."""
    if message:
        message = i18n.t(message)
        url, hash_, anchor = url.partition("#")      # Meldung vor den Anker, sonst kommt sie nicht an
        url += ("&" if "?" in url else "?") + ("err=" if error else "ok=") + quote(message) + hash_ + anchor
    return RedirectResponse(url, status_code=303)


def fail(url: str, message: str) -> RedirectResponse:
    """Like back(), for something that did not work: refused, invalid or not saved."""
    return back(url, message, error=True)


# Addresses that download or switch something: after signing in, the overview is the better place to land
NOT_A_PAGE = re.compile(r"^/(theme|view|logos)/|/(download|export|support|wizard|stream)$|\.txt$")


def local_next(target: str) -> str:
    """Page of this installation to go to next (never another host), otherwise the overview."""
    ok = (target.startswith("/") and not target.startswith("//") and "\\" not in target
          and all(ord(c) >= 32 for c in target))
    return target if ok else "/"


@app.exception_handler(LoginRequired)
async def _login_required(request: Request, exc: LoginRequired):
    if request.url.path.startswith("/api/") or request.headers.get("accept") == "text/event-stream":
        return JSONResponse({"error": "login"}, status_code=401)
    here = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    page = request.method == "GET" and here != "/" and not NOT_A_PAGE.search(request.url.path)
    wanted = "?next=" + quote(here, safe="") if page else ""
    return RedirectResponse("/login" + wanted, status_code=303)


@app.exception_handler(NotFound)
async def _not_found(request: Request, exc: NotFound):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": i18n.t(exc.message)}, status_code=404)
    return render(request, "error.html", status=404, title="Nicht gefunden", message=exc.message)


@app.exception_handler(HTTPException)
async def _http_error(request: Request, exc: HTTPException):
    """Unknown address: a normal page instead of raw JSON (with the menu if someone is signed in)."""
    if exc.status_code != 404 or request.url.path.startswith(("/api/", "/static/")):
        return await http_exception_handler(request, exc)
    try:
        current_user(request)
    except LoginRequired:
        pass
    return await _not_found(request, NotFound())


@app.exception_handler(Forbidden)
async def _forbidden(request: Request, exc: Forbidden):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": i18n.t(exc.message)}, status_code=403)
    return render(request, "error.html", status=403, title="Kein Zugriff", message=exc.message)


@app.exception_handler(RequestValidationError)
async def _invalid_request(request: Request, exc: RequestValidationError):
    """Ungültige Anfrage: nur die Namen der Felder melden, nie die gesendeten Werte (könnten API-Keys sein)."""
    fields = sorted({str(e.get("loc", ["?"])[-1]) for e in exc.errors()})
    return JSONResponse({"error": i18n.t("Ungültige Anfrage"), "fields": fields}, status_code=422)


@app.exception_handler(ReadOnlyViolation)
async def _read_only(request: Request, exc: ReadOnlyViolation):
    user = getattr(request.state, "user", None)
    audit.record("readonly.blocked", result="blocked", user_id=getattr(user, "id", None),
                 username=getattr(user, "username", None), ip=ip_of(request), detail=str(exc))
    if request.url.path.startswith("/api/"):
        return JSONResponse({"error": i18n.t("Hatchtower ist im Modus „Nur lesen“.")}, status_code=403)
    return render(request, "error.html", status=403, title="Modus „Nur lesen“",
                  message="Hatchtower ist im Modus „Nur lesen“ und ändert nichts in {panel}. Ein Owner kann das unter "
                          "System → Panel → Modus auf „Lesen und steuern“ umstellen.")


def load_servers(user: UserContext) -> list[dict]:
    with db.connect() as con:
        rows = con.execute(SERVER_QUERY + " ORDER BY s.name COLLATE NOCASE").fetchall()
    host = db.get_setting("public_host")
    favs = extras.favorites(user.id)
    result = [server_view(r, user, vault, settings.timezone, host) for r in rows if user.visible(r["identifier"])]
    for s in result:
        s["favorite"] = s["identifier"] in favs
    return result


def load_server(user: UserContext, ident: str) -> dict | None:
    with db.connect() as con:
        row = con.execute(SERVER_QUERY + " AND s.identifier = ?", (ident,)).fetchone()
    if row is None or not user.visible(ident):
        return None
    return server_view(row, user, vault, settings.timezone, db.get_setting("public_host"))


def server_context(request: Request, user: UserContext, ident: str) -> dict | None:
    """The server whose tabs a page shows: backups and schedules opened from the server page (?from=server)."""
    return load_server(user, ident) if ident and request.query_params.get("from") == "server" else None


def get_server_or_deny(request: Request, user: UserContext, ident: str) -> dict:
    server = load_server(user, ident)
    if server is None:
        if user.is_owner:                    # owners see every server, so it is gone; others must not learn that
            raise NotFound("Diesen Server gibt es nicht (mehr). Vielleicht wurde er im Panel gelöscht.")
        deny(request, user, "server.view", ident)
    return server


def power_error_text(exc: PteroError, technical: bool) -> str:
    """Verständliche Meldung, wenn Start/Stop scheitert. Die Rohmeldung des Panels (HTTP-Code, Request-ID)
    sehen nur Owner; sie steht immer im Audit-Log."""
    if exc.status == 429:
        text = i18n.t("Das Panel hat gerade zu viele Anfragen bekommen. Versuch es in einer Minute noch einmal.")
    elif exc.status == 409:
        text = i18n.t("Der Server ist gerade beschäftigt, z. B. mit einer Installation, einem Update oder einer"
                      " Übertragung. Versuch es später noch einmal.")
    elif exc.status in (401, 403):
        text = i18n.t("Hatchtower darf diesen Server im Panel gerade nicht steuern.")
    elif exc.status is None or exc.status >= 500:
        text = i18n.t("Der Server ist gerade nicht erreichbar, weil das Panel oder der Spieleserver-Rechner nicht"
                      " antwortet. Versuch es gleich noch einmal.")
    else:
        text = i18n.t("Das hat nicht geklappt. Versuch es noch einmal.")
    if technical:
        return f"{text} ({exc})"
    return text if exc.status in (409, 429) else f"{text} {i18n.t('Wenn es wieder passiert, sag dem Owner Bescheid.')}"


# -- Verwaltung (nur Owner) -----------------------------------------------------

def server_names() -> dict[str, str]:
    with db.connect() as con:
        return {r["identifier"]: r["name"] for r in
                con.execute("SELECT identifier, name FROM servers WHERE present = 1")}


# -- Neue Server ----------------------------------------------------------------------

def announce_new_servers(idents: list[str]) -> None:
    """Pterodactyl liefert einen bisher unbekannten Server: Audit-Log, Meldung an die Owner.
    Freigegeben ist er nur für Benutzer mit „Alle Server, auch künftige“."""
    names = server_names()
    auto = users_with_default_access()
    i18n.use_default()
    for ident in idents:
        name = names.get(ident, ident)
        audit.record("server.new", username="Monitoring", ip="intern", server=ident,
                     detail={"server": name, "automatisch freigegeben": [f"{u['username']} ({u['group_name']})" for u in auto]})
        who = ", ".join(u["username"] for u in auto) or i18n.t("niemand (nur Owner)")
        notify.emit(vault, "new_server", ident, i18n.t(
            "Neuer Server „{name}“ in {panel}. Automatisch freigegeben für: {wer}. Statusseite und Neustart nach"
            " Absturz sind für ihn noch aus.", name=name, wer=who))


# Routes live in these modules; they import app and the helpers above (order = route matching order)
from . import routes_account  # noqa: E402,F401
from . import routes_setup  # noqa: E402,F401
from . import routes_servers  # noqa: E402,F401
from . import routes_files  # noqa: E402,F401
from . import routes_users  # noqa: E402,F401
from . import routes_automation  # noqa: E402,F401
from . import routes_system  # noqa: E402,F401
from . import routes_extra  # noqa: E402,F401
from . import routes_backup  # noqa: E402,F401
from . import routes_admin  # noqa: E402,F401
