"""Overview, server pages, console, power and per-server settings.

Imported at the end of main.py; uses its app and helpers."""
from __future__ import annotations


import asyncio
import json
import time
from contextlib import aclosing

from fastapi import File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

from . import (audit, automation, db, eggsetup, extras, i18n, installwatch, logos,
               retention, security, serverlog, setup)
from .permissions import (UserContext, load_grants)
from .ptero import PteroError
from .views import fmt_dt, presence_detail, presence_history
from .wings import console_stream
from .main import (app, back, check_csrf, check_csrf_header, current_user, deny, fail, get_server_or_deny, ip_of, load_server,
                   load_servers, power_error_text, render, require, settings, simple_view, vault)
from .routes_users import pending_reviews, pending_users


# -- Übersicht -------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, als: int | None = None):
    if not setup.users_exist():
        return RedirectResponse("/setup", status_code=303)
    user = current_user(request)
    if user.is_owner and not settings.configured:
        return RedirectResponse("/setup", status_code=303)
    view_user, preview = user, None
    if als is not None:
        if not user.is_owner:
            deny(request, user, "preview")
        with db.connect() as con:
            target = con.execute("SELECT id, username, role, view_mode, view_locked FROM users WHERE id = ?",
                                 (als,)).fetchone()
        if target is None:
            return back("/admin/users")
        view_user = UserContext(target["id"], target["username"], target["role"], settings.read_only,
                                load_grants(target["id"]), view_mode=target["view_mode"],
                                view_locked=bool(target["view_locked"]))
        preview = target["username"]
        audit.record("preview.as_user", user_id=user.id, username=user.username, ip=ip_of(request),
                     detail=target["username"])
    servers = load_servers(view_user)
    down = app.state.monitor.down_since
    return render(request, "dashboard.html", servers=servers, preview=preview, preview_id=als,
                  simple_view=simple_view(view_user), nav_user=view_user, many_servers=MANY_SERVERS,
                  first_steps=first_steps(servers) if user.is_owner and not preview else None,
                  setup_open=user.is_owner and not preview and setup.is_open(),
                  new_servers=pending_reviews() if user.is_owner and not preview else [],
                  new_users=pending_users() if user.is_owner and not preview else [],
                  fmt_down_since=fmt_dt(down, settings.timezone) if down else None)


FIRST_STEPS_HIDDEN = "first_steps_hidden"
MANY_SERVERS = 7        # from here on the overview offers search, sorting, filters and "select all"


def first_steps(servers: list) -> list[dict] | None:
    """Checklist for owners until everything is done or hidden: what makes Hatchtower useful, each with its link."""
    if db.get_setting(FIRST_STEPS_HIDDEN) == "1":
        return None
    with db.connect() as con:
        users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        # a direct download stores nothing: only jobs with a target count as a backup
        jobs = con.execute("SELECT COUNT(*) FROM backup_jobs WHERE target_id IS NOT NULL").fetchone()[0]
        targets = con.execute("SELECT COUNT(*) FROM backup_targets").fetchone()[0]
    from . import legal
    steps = [
        {"done": True, "text": i18n.t("Mit {panel} verbunden"), "href": "/admin/connection"},
        {"done": not settings.read_only, "text": i18n.t("Starten und Stoppen erlauben: Modus „Lesen und steuern“"),
         "href": "/admin/connection#modus"},
        {"done": bool(settings.admin_key), "optional": True,
         "text": i18n.t("Server in Hatchtower anlegen: Admin-Key hinterlegen (optional)"),
         "href": "/admin/connection#admin-key"},
        {"done": bool(servers), "text": i18n.t("Ersten Server anlegen"), "href": "/admin/servers/new"},
        {"done": bool(db.get_setting("public_host")), "text": i18n.t("Öffentliche Adresse eintragen, damit Spieler die richtige Adresse sehen"),
         "href": "/admin/network#adressen"},
        {"done": jobs > 0, "text": i18n.t("Backups einrichten"),
         "href": "/admin/backups/new" if targets else "/admin/backups/targets"},
        {"done": users > 1, "text": i18n.t("Freunde einladen"), "href": "/admin/users/new"},
        {"done": bool(settings.trusted_proxies), "optional": True,
         "text": i18n.t("Aus dem Internet erreichbar machen: Domain und Reverse-Proxy (optional)"),
         "href": "/admin/network#domain"},
        {"done": any(legal.enabled(p) for p in legal.PAGES), "optional": True,
         "text": i18n.t("Impressum und Datenschutzerklärung (optional, wenn Hatchtower öffentlich ist)"), "href": "/admin/legal"},
    ]
    return None if all(s["done"] or s.get("optional") for s in steps) else steps


@app.post("/dashboard/first-steps/hide")
async def first_steps_hide(request: Request):
    user = current_user(request)
    await check_csrf(request)
    if not user.is_owner:
        deny(request, user, "first_steps")
    db.set_setting(FIRST_STEPS_HIDDEN, "1", user.id)
    return back("/", "Die Checkliste ist ausgeblendet.")


@app.get("/api/overview")
async def api_overview(request: Request):
    user = current_user(request)
    m = app.state.monitor
    return {
        "servers": load_servers(user),
        "monitor": {"healthy": m.healthy, "error": i18n.t(m.last_error) if m.last_error else None,
                    "last_ok": fmt_dt(m.last_ok, settings.timezone),
                    "down_since": fmt_dt(m.down_since, settings.timezone) if m.down_since else None},
    }


# -- Verlauf: CPU, RAM, Netzwerk -----------------------------------------------

METRIC_RANGES = (120, 3600, 6 * 3600, 12 * 3600, 24 * 3600, 72 * 3600)
METRIC_POINTS = 300


@app.get("/api/servers/{ident}/metrics")
async def api_metrics(request: Request, ident: str, range: int = 3600):
    user = current_user(request)
    get_server_or_deny(request, user, ident)
    span = range if range in METRIC_RANGES else 3600
    now = int(time.time())
    with db.connect() as con:
        limits = con.execute("SELECT limit_cpu, limit_memory FROM servers WHERE identifier = ?", (ident,)).fetchone()
        rows = con.execute(
            "SELECT ts, cpu, mem, rx, tx FROM metrics WHERE identifier = ? AND ts >= ? ORDER BY ts",
            (ident, now - span - 60),
        ).fetchall()
    cpu_limit = limits["limit_cpu"] if limits else 0

    # Netzwerk: Pterodactyl liefert Summen seit Containerstart -> in Bytes pro Sekunde umrechnen
    samples = []
    prev = None
    for r in rows:
        rx_rate = tx_rate = None
        if prev is not None and 0 < r["ts"] - prev["ts"] <= 120:
            dt = r["ts"] - prev["ts"]
            rx_rate = max(r["rx"] - prev["rx"], 0) / dt
            tx_rate = max(r["tx"] - prev["tx"], 0) / dt
        prev = r
        if r["ts"] < now - span:
            continue
        cpu = r["cpu"] or 0.0
        cpu_pct = min(cpu / cpu_limit * 100, 100.0) if cpu_limit else cpu
        samples.append((r["ts"], cpu_pct, r["mem"] or 0, rx_rate, tx_rate))

    bucket = max(1, span // METRIC_POINTS)
    points = []
    if bucket <= 15:
        points = [list(s) for s in samples]
    else:
        groups: dict[int, list] = {}
        for s in samples:
            groups.setdefault(s[0] // bucket, []).append(s)
        def avg(group: list, i: int) -> float | None:
            values = [x[i] for x in group if x[i] is not None]
            return sum(values) / len(values) if values else None

        for key in sorted(groups):
            g = groups[key]
            points.append([key * bucket + bucket // 2, avg(g, 1), avg(g, 2), avg(g, 3), avg(g, 4)])
    return {
        "range": span, "now": now, "bucket": bucket, "points": points,
        "cpu_limit": cpu_limit, "mem_limit": (limits["limit_memory"] or 0) * 1024 * 1024 if limits else 0,
    }


# -- Serverdetails, Konsole, Dateien ---------------------------------------

@app.get("/servers/{ident}", response_class=HTMLResponse)
async def server_detail(request: Request, ident: str, log: str = "", log_n: int = serverlog.PAGE,
                        log_user: str = "", log_sort: str = ""):
    from . import routes_backup  # imported here: it imports from this module
    user = current_user(request)
    server = get_server_or_deny(request, user, ident)
    server["favorite"] = ident in extras.favorites(user.id)
    log = log if log in serverlog.KINDS else ""
    log_sort = log_sort if log_sort in serverlog.SORTS else ""
    log_users = serverlog.users(ident) if server["can_log"] else []
    log_user = log_user if log_user in log_users else ""
    log_entries, log_more = (serverlog.entries(ident, settings.timezone, log, log_n, log_user, log_sort)
                             if server["can_log"] else ([], False))
    return render(request, "server.html", server=server, uptime=extras.availability(ident),
                  uptime_bars=extras.uptime_bars(ident, 30, settings.timezone)["bars"],
                  archive_days=retention.console_days(), log_entries=log_entries, log_more=log_more,
                  log_kind=log, log_n=min(max(log_n, 1), serverlog.MAX), log_kinds=serverlog.KIND_LABELS,
                  log_users=log_users, log_user=log_user, log_sort=log_sort, log_sorts=serverlog.SORTS,
                  audit_days=retention.audit_days(), log_page=serverlog.PAGE, log_max=serverlog.MAX,
                  players=load_presence(server) if server["can_players"] else None,
                  savegame=routes_backup.savegame_for(user, ident), welcome=welcome_for(request, user, server))


def welcome_for(request: Request, user, server: dict) -> dict | None:
    """"So verbindest du dich" right after creating (?neu=1), while the server is being installed and, for owners, until
    they tick the new server off: the address, the ports to open in the router with the protocol of the game, and what
    to set up next. Not after a failed installation: there is nothing to connect to."""
    install = server.get("install_state")
    fresh = user.is_owner and any(n["identifier"] == server["identifier"] for n in pending_reviews())
    if install == "failed" or not (install or fresh or request.query_params.get("neu") == "1"):
        return None
    game = eggsetup.find_game(server.get("egg_ptero") or "", server.get("egg") or "")
    task = installwatch.pending(server["identifier"])
    ports = sorted({a["port"] for a in server["allocations"] if a.get("port")})
    node_ip = (server.get("internal_address") or "").rpartition(":")[0]
    return {"protocol": i18n.t(game.protocol) if game else i18n.t("TCP und UDP"), "ports": ports, "node_ip": node_ip,
            "eula": bool(task and task["accept_eula"]), "autostart": bool(task and task["start"]),
            "public_missing": not server.get("has_public_address"), "owner": user.is_owner, "can_close": fresh}


def load_presence(server: dict) -> dict:
    with db.connect() as con:
        row = con.execute("SELECT state, updated_at, presence, presence_source, presence_players, presence_info"
                          " FROM server_state WHERE identifier = ?", (server["identifier"],)).fetchone()
    if row is None:
        row = {"state": None, "updated_at": None, "presence": None, "presence_source": None,
               "presence_players": None, "presence_info": None}
    lines = server["can_console"] or server["can_archive"]
    detail = presence_detail(row, settings.timezone, lines)
    detail["history"] = presence_history(server["identifier"], settings.timezone, lines)
    return detail


@app.get("/servers/{ident}/players", response_class=HTMLResponse)
async def server_players(request: Request, ident: str):
    """The 'Spieler' tab on its own, reloaded every few seconds while it is open."""
    user = current_user(request)
    server = get_server_or_deny(request, user, ident)
    if not server["can_players"]:
        deny(request, user, "server.players", ident)
    return render(request, "_players.html", server=server, players=load_presence(server))


CONSOLE_RECHECK_SECONDS = 15


def session_still_allows(token: str | None, ident: str, key: str) -> bool:
    """Für lange offene Verbindungen: Sitzung und Recht erneut prüfen, ohne die Sitzung zu verlängern."""
    row = security.load_session(token, settings, touch=False)
    if row is None:
        return False
    user = UserContext(row["user_id"], row["username"], row["role"], settings.read_only, load_grants(row["user_id"]))
    return load_server(user, ident) is not None and user.can(ident, key)


@app.get("/servers/{ident}/console/stream")
async def console_sse(request: Request, ident: str):
    user = current_user(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "console.read")
    audit.record("console.open", user_id=user.id, username=user.username, ip=ip_of(request), server=ident)
    token = request.cookies.get(security.SESSION_COOKIE)
    revoked = {"type": "error", "text": i18n.t("Die Sitzung ist abgelaufen oder das Recht wurde entzogen.")}

    async def events():
        # Die Verbindung bleibt lange offen: Entzogene Rechte, gesperrte Konten und
        # abgelaufene Sitzungen beenden sie spätestens nach CONSOLE_RECHECK_SECONDS.
        checked = time.monotonic()
        try:
            async with aclosing(console_stream(app.state.ptero, ident)) as stream:
                async for item in stream:
                    if time.monotonic() - checked >= CONSOLE_RECHECK_SECONDS:
                        if not session_still_allows(token, ident, "console.read"):
                            yield f"data: {json.dumps(revoked, ensure_ascii=False)}\n\n"
                            return
                        checked = time.monotonic()
                    yield f"data: {json.dumps(item, ensure_ascii=False)}\n\n"
        except PteroError as exc:
            yield f"data: {json.dumps({'type': 'error', 'text': str(exc)}, ensure_ascii=False)}\n\n"
        except asyncio.CancelledError:
            raise

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# -- Steuerung: Start, Stop, Restart, Befehle ---------------------------------

POWER_LABELS = {"start": "Start", "stop": "Stopp", "restart": "Neustart", "kill": "Kill"}
POWER_COOLDOWN = 5.0
_power_last: dict[str, float] = {}


async def json_body(request: Request) -> dict:
    try:
        body = await request.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


@app.post("/api/servers/{ident}/power")
async def api_power(request: Request, ident: str):
    user = current_user(request)
    check_csrf_header(request)
    server = get_server_or_deny(request, user, ident)
    signal = str((await json_body(request)).get("signal", ""))
    if signal not in POWER_LABELS:
        return JSONResponse({"error": i18n.t("Unbekannte Aktion.")}, status_code=400)
    if signal == "kill":
        if not user.is_owner:
            deny(request, user, "power.kill", ident)
    else:
        require(request, user, ident, f"power.{signal}")
    if server.get("install_state") == "installing":
        return JSONResponse({"error": i18n.t("Der Server wird noch installiert. Starten geht, sobald die Installation fertig ist.")},
                            status_code=409)
    if server.get("install_state") == "failed":
        return JSONResponse({"error": i18n.t("Die Installation ist fehlgeschlagen. Installiere den Server unter Einstellungen neu.")},
                            status_code=409)
    now = asyncio.get_running_loop().time()
    if now - _power_last.get(ident, -1e9) < POWER_COOLDOWN:
        return JSONResponse({"error": i18n.t("Bitte ein paar Sekunden warten.")}, status_code=429)
    _power_last[ident] = now
    try:
        await app.state.ptero.power(ident, signal)
    except PteroError as exc:
        audit.record(f"power.{signal}", result="error", user_id=user.id, username=user.username,
                     ip=ip_of(request), server=ident, detail=str(exc))
        return JSONResponse({"error": power_error_text(exc, user.is_owner)}, status_code=502)
    app.state.automation.note_power(ident, signal)
    app.state.monitor.follow(ident)
    if signal in ("start", "restart"):
        app.state.monitor.request_light_sync()   # beim Start übernommene Limits gleich mitlesen
    audit.record(f"power.{signal}", user_id=user.id, username=user.username, ip=ip_of(request), server=ident)
    return {"ok": True, "message": i18n.t("{action} für {name} an {panel} gesendet.", action=i18n.t(POWER_LABELS[signal]), name=server["name"])}


@app.post("/servers/{ident}/eula")
async def server_eula(request: Request, ident: str):
    """Accept the Minecraft EULA from the hint on the server page: writes eula=true and starts the server."""
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.edit")
    started = False
    try:
        await app.state.ptero.write_file(ident, installwatch.EULA_FILE, installwatch.EULA_TEXT)
        if user.can(ident, "power.start"):
            await app.state.ptero.power(ident, "start")
            started = True
    except PteroError as exc:
        audit.record("server.eula", result="error", user_id=user.id, username=user.username, ip=ip_of(request),
                     server=ident, detail=str(exc)[:300])
        return fail(f"/servers/{ident}", i18n.t("Das hat nicht geklappt: {grund}", grund=str(exc)))
    if started:
        app.state.automation.note_power(ident, "start")
        app.state.monitor.follow(ident)
    audit.record("server.eula", user_id=user.id, username=user.username, ip=ip_of(request), server=ident,
                 detail={"gestartet": started})
    return back(f"/servers/{ident}", "EULA akzeptiert, der Server startet." if started
                else "EULA akzeptiert. Jemand mit Startrecht kann den Server jetzt starten.")


@app.post("/api/servers/{ident}/command")
async def api_command(request: Request, ident: str):
    user = current_user(request)
    check_csrf_header(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "console.command")
    command = str((await json_body(request)).get("command", "")).strip()
    if not command or len(command) > 500 or any(c in command for c in "\r\n\x00"):
        return JSONResponse({"error": i18n.t("Befehl leer oder ungültig (max. 500 Zeichen, eine Zeile).")}, status_code=400)
    try:
        await app.state.ptero.command(ident, command)
    except PteroError as exc:
        audit.record("console.command", result="error", user_id=user.id, username=user.username,
                     ip=ip_of(request), server=ident, detail=f"{command} → {exc}")
        message = i18n.t("Der Server ist nicht gestartet.") if exc.status == 502 else str(exc)
        return JSONResponse({"error": message}, status_code=502)
    if command.lstrip("/").split(" ")[0].lower() in automation.STOP_WORDS:
        app.state.automation.note_power(ident, "stop")
    audit.record("console.command", user_id=user.id, username=user.username, ip=ip_of(request), server=ident,
                 detail=command)
    return {"ok": True}


# -- Serverangaben im Manager (verändert Pterodactyl nicht) -----------------

@app.get("/servers/{ident}/settings", response_class=HTMLResponse)
async def server_settings(request: Request, ident: str, egg: str = ""):
    """All settings of a server: what only Hatchtower stores (right "server.manage") and what is changed in the
    panel (right "admin.view"). One of the two rights is enough for the page, it shows only the matching part."""
    from . import routes_admin  # imported here: it imports from this module's main
    user = current_user(request)
    server = get_server_or_deny(request, user, ident)
    panel_part = user.can(ident, "admin.view")
    if not panel_part:
        require(request, user, ident, "server.manage")
    with db.connect() as con:
        meta = con.execute("SELECT * FROM server_meta WHERE identifier = ?", (ident,)).fetchone()
    manual_password = vault.decrypt(meta["password_enc"]) if meta else None
    # Verwalten heißt nicht Lesen: Klarschrift nur mit dem Recht „Passwort sehen“
    can_see_password = user.can(ident, "server.password")
    return render(request, "server_settings.html", server=server, meta=meta,
                  manual_password=manual_password if can_see_password else None,
                  password_hidden=bool(manual_password) and not can_see_password,
                  public_host=db.get_setting("public_host"),
                  **(await routes_admin.panel_settings(user, ident, egg) if panel_part else {"rights": None}))


def upsert_meta(ident: str, user: UserContext, **fields) -> None:
    with db.connect() as con:
        con.execute("INSERT OR IGNORE INTO server_meta (identifier) VALUES (?)", (ident,))
        sets = ", ".join(f"{k} = ?" for k in fields)
        con.execute(f"UPDATE server_meta SET {sets}, updated_at = ?, updated_by = ? WHERE identifier = ?",
                    (*fields.values(), db.utcnow(), user.id, ident))


@app.post("/servers/{ident}/settings")
async def server_settings_save(request: Request, ident: str, ingame_name: str = Form(""), game_name: str = Form(""),
                               password: str = Form(""), public_address: str = Form(""),
                               query_port: str = Form(""), tags: str = Form(""), password_clear: str = Form(""),
                               show_players: str = Form("")):
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "server.manage")
    port = None
    if query_port.strip():
        if not query_port.strip().isdigit() or not 1 <= int(query_port) <= 65535:
            return fail(f"/servers/{ident}/settings#anzeige", "Query-Port muss zwischen 1 und 65535 liegen")
        port = int(query_port)
    # Wer das Passwort nicht sieht, bekommt ein leeres Feld: leer heißt dann „unverändert“
    password_field = {}
    if password:
        password_field["password_enc"] = vault.encrypt(password)
    elif password_clear or user.can(ident, "server.password"):
        password_field["password_enc"] = None
    upsert_meta(
        ident, user,
        ingame_name=ingame_name.strip()[:120] or None,
        game_name=" ".join(game_name.split())[:60] or None,
        **password_field,
        public_address=public_address.strip()[:200] or None,
        query_port=port,
        tags=", ".join(extras.parse_tags(tags)) or None,
        show_players=1 if show_players else 0,
    )
    app.state.monitor.query.forget(ident)
    audit.record("server.meta.update", user_id=user.id, username=user.username, ip=ip_of(request), server=ident,
                 detail={"ingame_name": ingame_name.strip() or None, "game_name": game_name.strip() or None,
                         "password_set": bool(password),
                         "password_removed": not password and password_field.get("password_enc", "") is None,
                         "public_address": public_address.strip() or None, "query_port": port,
                         "tags": extras.parse_tags(tags), "show_players": bool(show_players)})
    return back(f"/servers/{ident}/settings#anzeige", "Gespeichert")


@app.post("/servers/{ident}/logo")
async def server_logo(request: Request, ident: str, logo: UploadFile = File(...)):
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "server.manage")
    data = await logo.read(logos.MAX_UPLOAD_BYTES + 1)
    try:
        filename = logos.store_logo(data, settings.logo_dir)
    except logos.LogoError as exc:
        return fail(f"/servers/{ident}/settings#anzeige", str(exc))
    with db.connect() as con:
        old = con.execute("SELECT logo_file FROM server_meta WHERE identifier = ?", (ident,)).fetchone()
    upsert_meta(ident, user, logo_file=filename)
    logos.delete_logo(old["logo_file"] if old else None, settings.logo_dir)
    audit.record("server.logo.update", user_id=user.id, username=user.username, ip=ip_of(request), server=ident)
    return back(f"/servers/{ident}/settings#anzeige", "Logo gespeichert")


@app.post("/servers/{ident}/logo/delete")
async def server_logo_delete(request: Request, ident: str):
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "server.manage")
    with db.connect() as con:
        old = con.execute("SELECT logo_file FROM server_meta WHERE identifier = ?", (ident,)).fetchone()
    upsert_meta(ident, user, logo_file=None)
    logos.delete_logo(old["logo_file"] if old else None, settings.logo_dir)
    audit.record("server.logo.update", user_id=user.id, username=user.username, ip=ip_of(request), server=ident,
                 detail="entfernt")
    return back(f"/servers/{ident}/settings#anzeige", "Logo entfernt")


@app.get("/logos/{filename}")
async def logo_file(request: Request, filename: str):
    current_user(request)
    if len(filename) != 37 or not filename.endswith(".webp") or not all(c in "0123456789abcdef" for c in filename[:32]):
        return Response(status_code=404)
    path = settings.logo_dir / filename
    if not path.is_file():
        return Response(status_code=404)
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})
