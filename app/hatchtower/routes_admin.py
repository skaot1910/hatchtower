"""Server administration through the panel API (optional admin key with write access).

Create servers, change details, resources, ports and startup parameters, reinstall, suspend and delete
servers, and manage the ports of the nodes. All of this needs the admin key. Without it the pages are
still shown, with the forms locked and a hint how to add the key. Writing needs the read-write mode and
the matching right; creating, deleting and suspending servers, changing owner or egg and the ports of the
nodes are reserved for owners.

Imported at the end of main.py and uses its helpers.
"""
from __future__ import annotations

import base64
import binascii
import dataclasses
import ipaddress
import json
import posixpath
import re
from urllib.parse import quote

import httpx
from fastapi import File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from . import audit, db, eggcatalog, eggsetup, i18n, installwatch, main, setup
from .main import (app, back, check_csrf, current_user, deny, fail, get_server_or_deny, ip_of, render, require,
                   require_owner, settings, vault)
from .ptero import AdminKeyMissing, PteroError, ReadOnlyViolation
from .views import fmt_dt

ADMIN_CHECK_KEY = "admin_key_check"
MAX_NEW_PORTS = 1000


# -- Availability and helpers ------------------------------------------------------------------

def unavailable() -> str | None:
    """Why server administration can't be used right now: "key" (no admin key), "read_only"; None = usable."""
    if not settings.admin_key:
        return "key"
    if settings.read_only:
        return "read_only"
    return None


def may(user, ident: str, key: str) -> bool:
    """Has the right, ignoring the read-only mode (decides what is shown; writing still checks user.can)."""
    return user.is_owner or key in user.grants.get(ident, set())


def client():
    return app.state.ptero


def server_ref(ident: str) -> str | None:
    with db.connect() as con:
        row = con.execute("SELECT ptero_id, uuid FROM servers WHERE identifier = ? AND present = 1",
                          (ident,)).fetchone()
    return client().admin_ref(row) if row else None


def guard_write() -> None:
    if settings.read_only:
        raise ReadOnlyViolation("Server-Administration ist im Read-Only-Modus gesperrt")


def last_admin_check() -> dict | None:
    try:
        value = json.loads(db.get_setting(ADMIN_CHECK_KEY) or "null")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def diff(before: dict, after: dict) -> dict:
    """Changed fields for the audit log: {field: [before, after]}."""
    return {k: [before.get(k), v] for k, v in after.items() if before.get(k) != v}


async def run_admin(request: Request, user, action: str, target: str, ok: str, detail: dict, coro,
                    ident: str | None = None, done: str | None = None) -> RedirectResponse:
    """Run a write to the panel, write the audit log and come back with a message (on success to done)."""
    try:
        await coro
    except AdminKeyMissing:
        return fail(target, "Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.")
    except PteroError as exc:
        audit.record(action, result="error", user_id=user.id, username=user.username, ip=ip_of(request),
                     server=ident, detail={**detail, "fehler": str(exc)[:300]})
        return fail(target, i18n.t("Das Panel hat die Änderung abgelehnt: {grund}", grund=str(exc)))
    audit.record(action, user_id=user.id, username=user.username, ip=ip_of(request), server=ident, detail=detail)
    app.state.monitor.request_sync()
    return back(done or target, ok)


def number(form, name: str, low: int, high: int, default: int = 0) -> int:
    raw = str(form.get(name, "")).strip()
    if raw == "":
        return default
    if not re.fullmatch(r"-?\d{1,9}", raw) or not low <= int(raw) <= high:
        raise ValueError(i18n.t("„{feld}“ muss eine Zahl von {von} bis {bis} sein.", feld=i18n.t(FIELD_LABELS.get(name, name)),
                                von=low, bis=high))
    return int(raw)


FIELD_LABELS = {"memory": "RAM", "swap": "Swap", "disk": "Speicher", "io": "Block-IO-Gewicht", "cpu": "CPU",
                "threads": "CPU-Kerne", "databases": "Datenbanken", "allocations": "Ports", "backups": "Backups",
                "schedules": "Zeitpläne"}
LIMIT_RANGES = {"memory": (0, 10_000_000), "swap": (-1, 10_000_000), "disk": (0, 100_000_000), "io": (0, 1000),
                "cpu": (0, 100_000)}


def parse_limits(form, c) -> tuple[dict, dict, bool]:
    limits: dict = {}
    for name in c.LIMIT_FIELDS:
        if name == "threads":
            threads = str(form.get("threads", "")).strip()
            if threads and not re.fullmatch(r"\d{1,3}(-\d{1,3})?(,\d{1,3}(-\d{1,3})?)*", threads):
                raise ValueError(i18n.t("CPU-Kerne: z. B. 0-1 oder 0,2,4 – oder leer lassen."))
            limits["threads"] = threads
        else:
            low, high = LIMIT_RANGES[name]
            limits[name] = number(form, name, low, high)
    if "io" in limits and limits["io"] and not 10 <= limits["io"] <= 1000:
        raise ValueError(i18n.t("Das Block-IO-Gewicht muss zwischen 10 und 1000 liegen."))
    features = {name: number(form, name, 0, 1_000_000) for name in c.FEATURE_FIELDS}
    return limits, features, bool(form.get("oom_disabled"))


def parse_ports(text: str) -> list[str]:
    """"25565, 27015-27020" → ["25565", "27015-27020"] (ports 1024–65535, at most MAX_NEW_PORTS)."""
    parts, total = [], 0
    for part in re.split(r"[\s,;]+", text.strip()):
        if not part:
            continue
        m = re.fullmatch(r"(\d{1,5})(?:-(\d{1,5}))?", part)
        if not m:
            raise ValueError(i18n.t("Ports: einzelne Ports oder Bereiche wie 27015-27020, durch Komma getrennt."))
        low, high = int(m.group(1)), int(m.group(2) or m.group(1))
        if not 1024 <= low <= high <= 65535:
            raise ValueError(i18n.t("Ports müssen zwischen 1024 und 65535 liegen."))
        total += high - low + 1
        parts.append(part if m.group(2) else str(low))
    if not parts:
        raise ValueError(i18n.t("Bitte mindestens einen Port angeben."))
    if total > MAX_NEW_PORTS:
        raise ValueError(i18n.t("Höchstens {n} Ports auf einmal.", n=MAX_NEW_PORTS))
    return parts


def environment_from(form, variables: list[dict]) -> dict[str, str]:
    env = {}
    for v in variables:
        value = str(form.get(f"var__{v['env']}", v["value"]))
        if "required" in v["rules"].split("|") and not value.strip():
            raise ValueError(i18n.t("„{name}“ darf nicht leer sein.", name=v["name"]))
        env[v["env"]] = value
    return env


def clean_text(value: str, limit: int) -> str:
    return " ".join(str(value).split())[:limit]


# -- Admin key (System → Panel; the setup wizard uses the check) -------------------------------

async def test_admin_key(key: str, **connection) -> list[dict]:
    """Which rights the key has. connection: panel and address of a setup that is not stored yet."""
    # The check only sends requests that change nothing (empty bodies, answered with 422), so it also runs
    # while Hatchtower is read-only.
    temp = dataclasses.replace(settings, admin_key=key, manager_mode="read-write", **connection)
    c = main.make_client(temp)
    try:
        return await c.admin_check()
    finally:
        await c.close()


def admin_back(target: str, message: str, error: bool = False) -> RedirectResponse:
    if not target.startswith("/admin/connection"):
        target = "/admin/connection"
    return back(target + "#admin-key", message, error)


def admin_fail(target: str, message: str) -> RedirectResponse:
    return admin_back(target, message, error=True)


@app.post("/admin/connection/admin-key")
async def admin_key_save(request: Request, admin_key: str = Form(""), next: str = Form("/admin/connection"),
                         use_app_key: str = Form("")):
    """Store the optional admin key after checking which rights it has (the check changes nothing).
    use_app_key=1: the stored application key also serves as admin key, if it was given write rights
    (one key less to create; reading still goes through the read-only code paths)."""
    owner = require_owner(request)
    await check_csrf(request)
    key = settings.app_key if use_app_key == "1" else admin_key.strip()
    if not settings.configured:
        return admin_fail(next, "Bitte zuerst die Verbindung zum Panel speichern.")
    if not key:
        return admin_fail(next, "Bitte den Admin-Key eintragen.")
    if use_app_key != "1" and key in (settings.app_key, settings.client_key):
        return admin_fail(next, "Das ist einer der bereits gespeicherten Keys. Für die Server-Administration bitte einen "
                                "eigenen Key mit Schreibrechten anlegen.")
    problem = None if use_app_key == "1" else setup.key_problem(key, settings.panel.app_prefix)
    if problem:
        return admin_fail(next, problem)
    try:
        results = await test_admin_key(key)
    except PteroError as exc:
        return admin_fail(next, i18n.t("Der Admin-Key wurde abgelehnt: {grund}",
                                       grund=setup.explain(exc, "Admin-Key", settings.panel.name)))
    missing = [r for r in results if r["ok"] is False]
    db.set_setting(ADMIN_CHECK_KEY, json.dumps({"at": db.utcnow(), "results": results, "saved": not missing}), owner.id)
    audit.record("connection.admin_key", result="error" if missing else "ok", user_id=owner.id,
                 username=owner.username, ip=ip_of(request),
                 detail={"fehlende_rechte": [r["need"] for r in missing] or None, "gespeichert": not missing})
    if missing:
        if use_app_key == "1":
            return admin_fail(next, i18n.t("Der Application-Key hat nicht genug Rechte ({rechte}). Gib ihm diese Rechte im Panel oder leg einen eigenen Admin-Key an.",
                                           rechte=", ".join(r["need"] for r in missing)))
        return admin_fail(next, i18n.t("Nicht gespeichert: Dem Key fehlen Rechte ({rechte}).",
                                       rechte=", ".join(r["need"] for r in missing)))
    setup.save_values({"admin_key": key}, vault, owner.id)
    settings.admin_key = key
    client().forget_admin_cache()
    return admin_back(next, "Admin-Key gespeichert. Die Server-Administration ist eingeschaltet.")


@app.post("/admin/connection/admin-key/remove")
async def admin_key_remove(request: Request):
    owner = require_owner(request)
    await check_csrf(request)
    setup.save_values({"admin_key": ""}, vault, owner.id)
    settings.admin_key = ""
    db.set_setting(ADMIN_CHECK_KEY, "", owner.id)
    client().forget_admin_cache()
    audit.record("connection.admin_key", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"entfernt": True})
    return admin_back("/admin/connection", "Admin-Key entfernt. Lösche ihn auch im Panel, wenn du ihn nicht mehr brauchst.")


def admin_key_context() -> dict:
    check = last_admin_check()
    return {"admin_key_masked": setup.mask_key(settings.admin_key), "admin_check": check,
            "admin_check_at": fmt_dt(check.get("at"), settings.timezone) if check and check.get("at") else ""}


# -- Server: panel settings ---------------------------------------------------------------------

def admin_page_target(ident: str, anchor: str = "") -> str:
    return f"/servers/{ident}/settings" + (f"#{anchor}" if anchor else "")


async def load_admin_server(request: Request, user, ident: str):
    """Server (view), admin data from the panel (or None) and an error text."""
    server = get_server_or_deny(request, user, ident)
    ref = server_ref(ident)
    if ref is None:
        deny(request, user, "server.view", ident)
    try:
        return server, await client().admin_server(ref), ""
    except AdminKeyMissing:
        return server, None, ""
    except PteroError as exc:
        return server, None, str(exc)


@app.get("/servers/{ident}/admin")
async def server_admin(request: Request, ident: str, egg: str = ""):
    """Former page of the panel settings: they are part of the settings page now (browsers keep the #section)."""
    user = current_user(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "admin.view")
    return RedirectResponse(admin_page_target(ident) + (f"?egg={quote(egg)}" if egg else ""), status_code=303)


async def panel_settings(user, ident: str, egg: str) -> dict:
    """The panel's part of a server's settings (right "admin.view"). Without the admin key there is nothing to show;
    sections without the matching right or in read-only mode stay locked."""
    rights = {key: may(user, ident, key) for key in ("admin.details", "admin.build", "admin.startup",
                                                      "admin.reinstall")}
    srv = egg_info = None
    users, eggs, free = [], [], []
    error = ""
    ref = server_ref(ident)
    if settings.admin_key and ref is not None:
        c = client()
        try:
            if app.state.monitor.down_since:          # do not make the whole page wait for a panel that is down
                raise PteroError(i18n.t("nicht erreichbar"))
            srv = await c.admin_server(ref)
            if user.is_owner:
                users = await c.admin_users()
                eggs = await c.admin_eggs()
            egg_info = await c.admin_egg(egg if user.is_owner and egg else srv["egg"])
            if rights["admin.build"]:
                free = [a for a in await c.node_allocations(srv["node"]) if not a["assigned"]]
        except AdminKeyMissing:
            pass
        except PteroError as exc:
            error = str(exc)
    egg_change = bool(srv and egg_info and egg_info["id"] != srv["egg"])
    variables = []
    if srv and egg_info:
        current = {v["env"]: v["value"] for v in srv["variables"]}
        variables = [{**v, "value": current.get(v["env"], v["default"]) if not egg_change else v["default"]}
                     for v in egg_info["variables"]]
    return {"srv": srv, "rights": rights, "reason": unavailable(), "panel_error": error, "users": users, "eggs": eggs,
            "egg_info": egg_info, "egg_change": egg_change, "variables": variables, "free": free[:500], "c": client()}


async def admin_server_for(request: Request, user, ident: str, perm: str | None) -> tuple[dict, str]:
    """Checks for a write on a server and loads its current admin data. perm None = owner only."""
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    if perm is None:
        if not user.is_owner:
            deny(request, user, "server.admin", ident)
        guard_write()
    else:
        require(request, user, ident, perm)
    ref = server_ref(ident)
    if ref is None:
        deny(request, user, "server.view", ident)
    return await client().admin_server(ref), ref


async def admin_write(request: Request, ident: str, perm: str | None, handler) -> RedirectResponse:
    """Shared frame of the write routes: rights, current data from the panel, errors as a message."""
    user = current_user(request)
    try:
        srv, _ref = await admin_server_for(request, user, ident, perm)
        return await handler(user, srv, await request.form())
    except AdminKeyMissing:
        return fail(admin_page_target(ident), "Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.")
    except ValueError as exc:
        return fail(admin_page_target(ident), str(exc))
    except PteroError as exc:
        return fail(admin_page_target(ident), i18n.t("Das Panel antwortet nicht wie erwartet: {grund}", grund=str(exc)))


@app.post("/servers/{ident}/admin/details")
async def server_admin_details(request: Request, ident: str):
    async def handler(user, srv, form):
        name = clean_text(form.get("name", ""), 191)
        if not name:
            raise ValueError(i18n.t("Bitte einen Namen angeben."))
        description = str(form.get("description", ""))[:2000].strip()
        owner, external_id = srv["owner"], srv["external_id"]
        if user.is_owner:
            owner = str(form.get("owner") or owner)
            external_id = clean_text(form.get("external_id", ""), 191)
        before = {"name": srv["name"], "beschreibung": srv["description"], "besitzer": srv["owner"],
                  "external_id": srv["external_id"]}
        after = {"name": name, "beschreibung": description, "besitzer": owner, "external_id": external_id}
        return await run_admin(request, user, "server.admin.details", admin_page_target(ident, "details"), "Gespeichert",
                               diff(before, after), client().update_details(srv, name, description, owner, external_id),
                               ident)
    return await admin_write(request, ident, "admin.details", handler)


@app.post("/servers/{ident}/admin/build")
async def server_admin_build(request: Request, ident: str):
    async def handler(user, srv, form):
        c = client()
        limits, features, oom = parse_limits(form, c)
        before = {**srv["limits"], **srv["feature_limits"], "oom_disabled": srv["oom_disabled"]}
        after = {**limits, **features, **({"oom_disabled": oom} if c.HAS_OOM else {})}
        return await run_admin(request, user, "server.admin.build", admin_page_target(ident, "ressourcen"),
                               "Gespeichert. Neue Limits gelten nach dem nächsten Neustart des Servers.",
                               diff(before, after), c.update_limits(srv, limits, features, oom), ident)
    return await admin_write(request, ident, "admin.build", handler)


@app.post("/servers/{ident}/admin/ports")
async def server_admin_ports(request: Request, ident: str):
    async def handler(user, srv, form):
        c = client()
        own = {a["id"]: a for a in srv["allocations"]}
        primary = str(form.get("primary") or srv["primary"])
        remove = [a for a in form.getlist("remove") if a in own and a != primary]
        free = {a["id"]: a for a in await c.node_allocations(srv["node"]) if not a["assigned"]}
        add = [a for a in form.getlist("add") if a in free][:50]
        if primary not in own:
            raise ValueError(i18n.t("Der Hauptport muss einer der Ports des Servers sein."))
        if not add and not remove and primary == srv["primary"]:
            return back(admin_page_target(ident, "ports"), "Nichts geändert")
        port = lambda a: f"{a['ip']}:{a['port']}"  # noqa: E731
        detail = {"hauptport": [port(own[srv["primary"]]) if srv["primary"] in own else None, port(own[primary])]
                  if primary != srv["primary"] else None,
                  "hinzu": [port(free[a]) for a in add] or None, "entfernt": [port(own[a]) for a in remove] or None}
        return await run_admin(request, user, "server.admin.ports", admin_page_target(ident, "ports"),
                               "Ports gespeichert. Sie gelten nach dem nächsten Neustart des Servers.",
                               detail, c.update_allocations(srv, primary, add, remove), ident)
    return await admin_write(request, ident, "admin.build", handler)


@app.post("/servers/{ident}/admin/startup")
async def server_admin_startup(request: Request, ident: str):
    async def handler(user, srv, form):
        c = client()
        egg = str(form.get("egg") or srv["egg"]) if user.is_owner else srv["egg"]
        egg_info = await c.admin_egg(egg)
        startup = str(form.get("startup", "")).strip()[:4000]
        if not startup:
            raise ValueError(i18n.t("Bitte einen Startbefehl angeben."))
        image = str(form.get("image", "")).strip()
        if user.is_owner and str(form.get("image_custom", "")).strip():
            image = str(form.get("image_custom")).strip()
        allowed = set(egg_info["images"].values()) | ({srv["image"]} if egg == srv["egg"] else set())
        if not image or (image not in allowed and not user.is_owner):
            raise ValueError(i18n.t("Bitte ein Docker-Image aus der Liste wählen."))
        if not re.fullmatch(r"[A-Za-z0-9._/:@-]{1,255}", image):
            raise ValueError(i18n.t("Das Docker-Image hat kein gültiges Format."))
        current = {v["env"]: v["value"] for v in srv["variables"]}
        variables = [{**v, "value": current.get(v["env"], v["default"])} for v in egg_info["variables"]]
        env = environment_from(form, variables)
        before = {"egg": srv["egg"], "startbefehl": srv["startup"], "image": srv["image"]}
        after = {"egg": egg, "startbefehl": startup, "image": image}
        # Only the names of changed variables: values can be passwords and the server log shows the details
        detail = {**diff(before, after),
                  "variablen": sorted(k for k, v in env.items() if current.get(k) != v) or None}
        return await run_admin(request, user, "server.admin.startup", admin_page_target(ident, "start"),
                               "Gespeichert. Die Startparameter gelten nach dem nächsten Neustart des Servers.",
                               detail, c.update_startup(srv, startup, image, env, egg), ident)
    return await admin_write(request, ident, "admin.startup", handler)


@app.post("/servers/{ident}/admin/reinstall")
async def server_admin_reinstall(request: Request, ident: str):
    async def handler(user, srv, form):
        return await run_admin(request, user, "server.admin.reinstall", admin_page_target(ident, "verwaltung"),
                               "Neuinstallation gestartet. Der Server ist währenddessen nicht verfügbar.",
                               {"name": srv["name"]}, client().reinstall(srv), ident)
    return await admin_write(request, ident, "admin.reinstall", handler)


@app.post("/servers/{ident}/admin/suspend")
async def server_admin_suspend(request: Request, ident: str):
    async def handler(user, srv, form):
        suspend = form.get("suspend") == "1"
        return await run_admin(request, user, "server.admin.suspend", admin_page_target(ident, "verwaltung"),
                               "Server gesperrt" if suspend else "Server entsperrt",
                               {"gesperrt": [srv["suspended"], suspend]}, client().set_suspended(srv, suspend), ident)
    return await admin_write(request, ident, None, handler)


@app.post("/servers/{ident}/admin/delete")
async def server_admin_delete(request: Request, ident: str):
    async def handler(user, srv, form):
        if str(form.get("confirm_name", "")).strip() != srv["name"]:
            raise ValueError(i18n.t("Zum Löschen bitte den Namen des Servers genau so eintragen, wie er angezeigt wird."))
        force = form.get("force") == "1"
        return await run_admin(request, user, "server.admin.delete", admin_page_target(ident, "verwaltung"),
                               i18n.t("Server „{name}“ wurde im Panel gelöscht.", name=srv["name"]),
                               {"name": srv["name"], "erzwungen": force or None},
                               client().delete_server(srv, force), ident, done="/")
    return await admin_write(request, ident, None, handler)


# -- Owner: create servers, ports of the nodes ----------------------------------------------------

@app.get("/admin/servers")
async def admin_servers(request: Request):
    """Former list of all servers: the overview has them all, old links and bookmarks end up there."""
    require_owner(request)
    return RedirectResponse("/", status_code=303)


@app.get("/admin/servers/new", response_class=HTMLResponse)
async def admin_server_new(request: Request, node: str = "", egg: str = "", expert: str = "", reload: str = ""):
    """Create a server. Guided: pick a game, name, size and the few settings that matter; node, ports, image and
    everything else are chosen automatically and can be changed under "Erweitert". expert=1: the full form."""
    require_owner(request)
    if reload == "1":                     # back from importing an egg in the panel: read the list again
        client().forget_admin_cache("eggs")
    if expert == "1":
        return await expert_page(request, node, egg)
    reason = unavailable()
    if reason or not egg:
        tiles, error = [], ""
        if settings.admin_key:
            try:
                tiles = eggsetup.game_tiles(await client().admin_eggs())
            except AdminKeyMissing:
                pass
            except PteroError as exc:
                error = str(exc)
        return render(request, "admin_server_new.html", reason=reason, error=error, tiles=tiles, guided=None,
                      checks=base_checks(reason))
    return await guided_page(request, egg, node, {}, {})


async def expert_page(request: Request, node: str, egg: str) -> HTMLResponse:
    """The full form: node and egg first, then every setting of the panel."""
    reason = unavailable()
    nodes, eggs, users, free = [], [], [], []
    egg_info = None
    error = ""
    if settings.admin_key:
        c = client()
        try:
            nodes, eggs, users = await c.admin_nodes(), await c.admin_eggs(), await c.admin_users()
            if node and egg and any(n["id"] == node for n in nodes) and any(e["id"] == egg for e in eggs):
                egg_info = await c.admin_egg(egg)
                free = [a for a in await c.node_allocations(node) if not a["assigned"]]
        except AdminKeyMissing:
            pass
        except PteroError as exc:
            error = str(exc)
    return render(request, "admin_server_expert.html", reason=reason, error=error, nodes=nodes, eggs=eggs,
                  users=users, node=node, egg=egg, egg_info=egg_info, free=free[:500], c=client())


def base_checks(reason: str | None) -> list[dict]:
    """Why creating can't work at all, each with the way to fix it."""
    if reason == "key":
        return [{"level": "error", "text": i18n.t("Zum Anlegen braucht Hatchtower einen Admin-Key mit Schreibrechten für {panel}. Er wird einmal im Panel erstellt und hier hinterlegt."),
                 "href": "/admin/connection#admin-key", "action": i18n.t("Admin-Key hinterlegen")}]
    if reason == "read_only":
        return [{"level": "error", "text": i18n.t("Hatchtower ist im Modus „Nur lesen“. Zum Anlegen stell den Modus auf „Lesen und steuern“."),
                 "href": "/admin/connection", "action": i18n.t("Modus ändern")}]
    return []


async def choose_node(c, nodes: list[dict], wanted: str, memory: int) -> tuple[str, list[dict], dict | None]:
    """The wanted node, else the one with free ports and the most free RAM. Returns (node, free ports, capacity)."""
    candidates = [n for n in nodes if n["id"] == wanted] or nodes
    best: tuple | None = None
    for n in candidates[:10]:
        free = [a for a in await c.node_allocations(n["id"]) if not a["assigned"]]
        try:
            capacity = await c.node_capacity(n["id"])
        except PteroError:
            capacity = None
        room = free_mib(capacity, "memory")
        score = (bool(free), room is None or room >= memory, room if room is not None else 10 ** 9)
        if best is None or score > best[0]:
            best = (score, n["id"], free, capacity)
    if best is None:
        return "", [], None
    return best[1], best[2], best[3]


def bind_address(fqdn: str) -> tuple[str, str]:
    """IP and alias for the first ports of a node: its own IP when the panel knows the node by IP (players then see
    that address); for a host name 0.0.0.0 (all interfaces – a name may point to a router or another network)
    with the name as alias, so players see the name instead of 0.0.0.0."""
    try:
        return str(ipaddress.ip_address(fqdn)), ""
    except ValueError:
        return "0.0.0.0", fqdn if fqdn and re.fullmatch(r"[A-Za-z0-9.\-]+", fqdn) else ""


def free_mib(capacity: dict | None, kind: str) -> int | None:
    if not capacity or capacity.get(kind) is None:
        return None
    return max(capacity[kind] - (capacity.get(f"{kind}_used") or 0), 0)


def allotted_text(capacity: dict | None) -> str:
    """What the panel already handed out to servers; a resource without a limit on the node is left out."""
    parts = []
    for kind, text in (("memory", "{used} von {total} RAM"), ("disk", "{used} von {total} Speicher")):
        if capacity and capacity.get(kind) is not None:
            parts.append(i18n.t(text, used=eggsetup.fmt_gb(capacity.get(f"{kind}_used") or 0),
                                total=eggsetup.fmt_gb(capacity[kind])))
    return ", ".join(parts)


async def guided_page(request: Request, egg_id: str, node: str, values, errors: dict, status: int = 200,
                      panel_error: str = "") -> HTMLResponse:
    try:
        g = await guided_context(egg_id, node, values)
    except AdminKeyMissing:
        return render(request, "admin_server_new.html", reason="key", error="", tiles=[], guided=None,
                      checks=base_checks("key"))
    except PteroError as exc:
        return render(request, "admin_server_new.html", reason=None, error=str(exc), tiles=[], guided=None, checks=[])
    if g is None:
        return fail("/admin/servers/new", "Dieses Spiel gibt es im Panel nicht (mehr). Bitte neu wählen.")
    advanced = {"ports", "limits", "owner", "image"} | {f.env for f in g["advanced"]}
    g["advanced_error"] = bool(advanced & set(errors))
    return render(request, "admin_server_new.html", status=status, reason=None, error=panel_error, tiles=[], guided=g,
                  checks=g["checks"], errors=errors, c=client())


async def guided_context(egg_id: str, node: str, values) -> dict | None:
    """Everything the guided form shows; values = what was sent when the page is shown again with errors."""
    c = client()
    eggs = await c.admin_eggs()
    meta = next((e for e in eggs if e["id"] == egg_id), None)
    if meta is None:
        return None
    egg = await c.admin_egg(egg_id)
    game = eggsetup.find_game(egg["name"], meta.get("group", ""))
    fields = eggsetup.fields_for(egg["variables"])
    size_list = eggsetup.sizes(egg, game)
    size = str(values.get("size") or "")
    own, own_error = eggsetup.custom_size(values, next(z for z in size_list if z["key"] == "mittel"))
    nodes, users = await c.admin_nodes(), await c.admin_users()
    wanted_memory = own["memory"] if size == "eigene" else \
        next((z["memory"] for z in size_list if z["key"] == (size or "mittel")), 0)
    node, free, capacity = await choose_node(c, nodes, str(values.get("node") or node), wanted_memory)
    room_memory, room_disk = free_mib(capacity, "memory"), free_mib(capacity, "disk")
    for z in [*size_list, own]:
        z["fits"] = (room_memory is None or z["memory"] <= room_memory) and (room_disk is None or z["disk"] <= room_disk)
    if size not in eggsetup.SIZE_KEYS and size != "eigene":
        fitting = [z["key"] for z in size_list if z["fits"]]
        size = "mittel" if "mittel" in fitting else (fitting[-1] if fitting else "klein")
    plan = eggsetup.plan_ports(free, game, fields)
    version_field = next((f for f in fields if f.role == "version"), None)
    version = str(values.get(f"var__{version_field.env}", version_field.value)) if version_field else ""
    owner_default = next((u["id"] for u in users if u.get("admin")), users[0]["id"] if users else "")
    ip = plan["ip"] or next((a["ip"] for a in await c.node_allocations(node)), "") if node else plan["ip"]
    alias = ""
    if not ip and node:
        ip, alias = bind_address(next((n.get("fqdn", "") for n in nodes if n["id"] == node), ""))
    checks = []
    if not nodes:
        checks.append({"level": "error", "text": i18n.t("Im Panel ist noch keine Node eingerichtet. Eine Node ist der Rechner, auf dem die Gameserver laufen; sie wird in {panel} angelegt.")})
    elif plan["primary"] is None or plan["missing"]:
        ports = sorted(set(plan["missing"]))
        text = (i18n.t("Auf der Node ist kein Port frei.") if plan["primary"] is None else
                i18n.t("Für alle Funktionen fehlen Ports: {ports}.", ports=", ".join(map(str, ports))))
        checks.append({"level": "error" if plan["primary"] is None else "warning", "text": text,
                       "ports": ports, "ip": ip, "alias": alias, "node": node})
    chosen = own if size == "eigene" else next(z for z in size_list if z["key"] == size)
    room_text = allotted_text(capacity)
    # Only a hint: the panels check the limit of a node when they pick the node themselves, not for a given port
    if not chosen["fits"]:
        checks.append({"level": "warning", "text": i18n.t(
            "„{size}“ ist mehr, als das Panel für diese Node noch eingeplant hat (vergeben: {vergeben}). Das sind die Obergrenzen aller Server zusammen, nicht der echte Verbrauch – anlegen kannst du den Server trotzdem. Hat der Rechner mehr Platz, erhöhe das Limit der Node im Panel.",
            size=chosen["label"], vergeben=room_text)})
    title = game.title if game else egg["name"]
    custom = values.get("custom_limits") == "1"
    limits = {"memory": chosen["memory"], "swap": 0, "disk": chosen["disk"], "io": 500, "cpu": chosen["cpu"], "threads": ""}
    features = {"databases": 0, "allocations": 0, "backups": 2, "schedules": 0}
    if custom:
        limits = {k: values.get(k, v) for k, v in limits.items()}
        features = {k: values.get(k, v) for k, v in features.items()}
    sent_ports = hasattr(values, "getlist") and values.get("has_additional") == "1"
    field_values = {k: v for k, v in values.items()} if values else {}
    for env, port in plan["env"].items():
        field_values.setdefault(f"var__{env}", str(port))
    return {
        "chosen": chosen, "own": own, "own_error": own_error,
        "title": title, "initials": eggsetup.initials(title), "room_text": room_text, "limits": limits,
        "features": features, "field_values": field_values,
        "primary": str(values.get("allocation") or (plan["primary"] or {}).get("id", "")),
        "extra": values.getlist("additional") if sent_ports else [a["id"] for a in plan["additional"]],
        "start": values.get("start") == "1" if values else True, "advanced_error": False,
        "egg": egg, "meta": meta, "game": game, "fields": fields, "sizes": size_list, "size": size,
        "important": [f for f in fields if f.important and f.role not in ("eula", "port")],
        "advanced": [f for f in fields if not f.important and f.role != "eula"],
        "eula": eggsetup.needs_eula(egg, game, fields), "eula_var": any(f.role == "eula" for f in fields),
        "nodes": nodes, "node": node, "free": free[:500], "plan": plan, "capacity": capacity,
        "room_memory": room_memory, "room_disk": room_disk, "users": users, "owner": str(values.get("owner") or owner_default),
        "image_auto": eggsetup.pick_image(egg["images"], game, version), "checks": checks, "sent": values,
        "additional": [a["id"] for a in plan["additional"]],
    }


def port_env(form, g: dict, chosen_ports: set[int]) -> tuple[dict[str, int], dict[str, str]]:
    """Port variables: the value sent (default: the planned port); each must be one of the server's ports."""
    env, errors = {}, {}
    for f in eggsetup.port_fields(g["fields"]):
        raw = str(form.get(f"var__{f.env}", g["plan"]["env"].get(f.env, f.value))).strip()
        if not raw:
            continue
        if not raw.isdigit():
            errors[f.env] = i18n.t("Bitte eine Portnummer eingeben.")
            continue
        if int(raw) not in chosen_ports:
            errors[f.env] = i18n.t("Port {port} gehört nicht zu diesem Server. Nimm ihn unter „Weitere Ports“ dazu oder wähle einen der Ports des Servers.",
                                   port=raw)
        env[f.env] = int(raw)
    return env, errors


@app.post("/admin/servers/new")
async def admin_server_create(request: Request):
    owner = require_owner(request)
    await check_csrf(request)
    guard_write()
    form = await request.form()
    if form.get("mode") == "guided":
        return await create_guided(request, owner, form)
    return await create_expert(request, owner, form)


async def create_guided(request: Request, owner, form):
    egg_id = str(form.get("egg", ""))
    c = client()
    try:
        g = await guided_context(egg_id, str(form.get("node", "")), form)
    except AdminKeyMissing:
        return fail("/admin/servers/new", "Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.")
    except PteroError as exc:
        return fail("/admin/servers/new", i18n.t("{panel} antwortet nicht wie erwartet: {grund}", grund=str(exc)))
    if g is None:
        return fail("/admin/servers/new", "Dieses Spiel gibt es im Panel nicht (mehr). Bitte neu wählen.")
    errors: dict[str, str] = {}
    name = clean_text(form.get("name", ""), 191)
    if not name:
        errors["name"] = i18n.t("Bitte gib dem Server einen Namen.")
    size = g["chosen"]
    if g["size"] == "eigene" and g["own_error"]:
        errors["size"] = g["own_error"]
    limits = {"memory": size["memory"], "swap": 0, "disk": size["disk"], "io": 500, "cpu": size["cpu"], "threads": ""}
    limits = {k: v for k, v in limits.items() if k in c.LIMIT_FIELDS}
    features = {k: v for k, v in {"databases": 0, "allocations": 0, "backups": 2, "schedules": 0}.items()
                if k in c.FEATURE_FIELDS}
    oom = False
    if form.get("custom_limits") == "1":
        try:
            limits, features, oom = parse_limits(form, c)
        except ValueError as exc:
            errors["limits"] = str(exc)
    free = {a["id"]: a for a in g["free"]}
    allocation = str(form.get("allocation") or (g["plan"]["primary"] or {}).get("id", ""))
    if allocation not in free:
        errors["ports"] = i18n.t("Auf der Node ist kein Port frei. Leg oben zuerst Ports an.")
    if "additional" in form or form.get("has_additional") == "1":
        additional = [a for a in form.getlist("additional") if a in free and a != allocation][:50]
    else:
        additional = [a for a in g["additional"] if a != allocation]
    chosen_ports = {free[a]["port"] for a in [allocation, *additional] if a in free}
    ports, port_errors = port_env(form, g, chosen_ports)
    errors.update(port_errors)
    eula = form.get("eula") == "1"
    if g["eula"] and not eula:
        errors["eula"] = i18n.t("Ohne Zustimmung zur Lizenz startet der Server nicht.")
    env, var_errors = eggsetup.environment(g["fields"], form, name, ports, eula)
    errors.update({k: v for k, v in var_errors.items() if k not in errors})
    version_field = next((f for f in g["fields"] if f.role == "version"), None)
    image = str(form.get("image", "")).strip()
    if image not in g["egg"]["images"].values():
        image = eggsetup.pick_image(g["egg"]["images"], g["game"], env.get(version_field.env, "") if version_field else "")
    if not image:
        errors["image"] = i18n.t("Das Egg nennt kein Docker-Image. Bitte im Expertenmodus anlegen.")
    users = {u["id"] for u in g["users"]}
    owner_id = str(form.get("owner") or g["owner"])
    if owner_id not in users:
        errors["owner"] = i18n.t("Bitte einen Besitzer wählen.")
    if errors:
        return await guided_page(request, egg_id, g["node"], form, errors, status=422)
    start = form.get("start") == "1"
    eula_file = g["eula"] and not g["eula_var"]           # no EULA variable: Hatchtower writes eula.txt afterwards
    spec = {"name": name, "description": str(form.get("description", ""))[:2000].strip(), "owner": owner_id,
            "node": g["node"], "egg": egg_id, "image": image,
            "startup": str(form.get("startup", "")).strip()[:4000] or g["egg"]["startup"], "environment": env,
            "limits": limits, "features": features, "oom_disabled": oom, "allocation": allocation,
            "additional": additional, "start": start and not eula_file}
    try:
        ident = await c.create_server(spec)
    except AdminKeyMissing:
        return fail("/admin/servers/new", "Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.")
    except PteroError as exc:
        audit.record("server.admin.create", result="error", user_id=owner.id, username=owner.username,
                     ip=ip_of(request), detail={"name": name, "fehler": str(exc)[:300]})
        return await guided_page(request, egg_id, g["node"], form, {}, status=422,
                                 panel_error=i18n.t("Das Panel hat den Server nicht angelegt: {grund}", grund=str(exc)))
    audit.record("server.admin.create", user_id=owner.id, username=owner.username, ip=ip_of(request), server=ident or None,
                 detail={"name": name, "node": g["node"], "egg": g["egg"]["name"], "port": free[allocation]["port"],
                         "ram": limits.get("memory"), "speicher": limits.get("disk"), "cpu": limits.get("cpu"),
                         "groesse": None if form.get("custom_limits") == "1" else g["size"]})
    if ident:
        installwatch.add(ident, eula_file, start and eula_file, owner.id, owner.username)
    app.state.monitor.request_sync()
    return RedirectResponse(f"/admin/servers/new/done?ident={quote(ident or '')}", status_code=303)


@app.get("/admin/servers/new/done", response_class=HTMLResponse)
async def admin_server_created(request: Request, ident: str = ""):
    """Right after creating: wait until the server shows up in Hatchtower, then go to its page."""
    require_owner(request)
    with db.connect() as con:
        row = con.execute("SELECT 1 FROM servers WHERE identifier = ? AND present = 1", (ident,)).fetchone()
    if row:
        return RedirectResponse(f"/servers/{quote(ident)}?neu=1", status_code=303)
    app.state.monitor.request_sync()
    return render(request, "admin_server_done.html", ident=ident)


async def create_expert(request: Request, owner, form):
    node, egg = str(form.get("node", "")), str(form.get("egg", ""))
    target = f"/admin/servers/new?expert=1&node={node}&egg={egg}"
    c = client()
    try:
        egg_info = await c.admin_egg(egg)
        free = {a["id"]: a for a in await c.node_allocations(node) if not a["assigned"]}
        name = clean_text(form.get("name", ""), 191)
        if not name:
            raise ValueError(i18n.t("Bitte einen Namen angeben."))
        users = {u["id"] for u in await c.admin_users()}
        if str(form.get("owner", "")) not in users:
            raise ValueError(i18n.t("Bitte einen Besitzer wählen."))
        allocation = str(form.get("allocation", ""))
        if allocation not in free:
            raise ValueError(i18n.t("Bitte einen freien Port als Hauptport wählen."))
        additional = [a for a in form.getlist("additional") if a in free and a != allocation][:50]
        image = str(form.get("image", "")).strip()
        if str(form.get("image_custom", "")).strip():
            image = str(form.get("image_custom")).strip()
        if not image or not re.fullmatch(r"[A-Za-z0-9._/:@-]{1,255}", image):
            raise ValueError(i18n.t("Bitte ein Docker-Image wählen."))
        startup = str(form.get("startup", "")).strip()[:4000] or egg_info["startup"]
        limits, features, oom = parse_limits(form, c)
        env = environment_from(form, egg_info["variables"])
        spec = {"name": name, "description": str(form.get("description", ""))[:2000].strip(),
                "owner": str(form.get("owner")), "node": node, "egg": egg, "image": image, "startup": startup,
                "environment": env, "limits": limits, "features": features, "oom_disabled": oom,
                "allocation": allocation, "additional": additional, "start": form.get("start") == "1"}
        ident = await c.create_server(spec)
    except AdminKeyMissing:
        return fail(target, "Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.")
    except ValueError as exc:
        return fail(target, str(exc))
    except PteroError as exc:
        audit.record("server.admin.create", result="error", user_id=owner.id, username=owner.username,
                     ip=ip_of(request), detail={"name": form.get("name"), "fehler": str(exc)[:300]})
        return fail(target, i18n.t("Das Panel hat den Server nicht angelegt: {grund}", grund=str(exc)))
    audit.record("server.admin.create", user_id=owner.id, username=owner.username, ip=ip_of(request), server=ident or None,
                 detail={"name": name, "node": node, "egg": egg_info["name"], "port": free[allocation]["port"],
                         "ram": limits.get("memory"), "speicher": limits.get("disk"), "cpu": limits.get("cpu")})
    app.state.monitor.request_sync()
    return back("/admin/servers/new?expert=1", i18n.t("Server „{name}“ angelegt (Kennung {ident}). {panel} installiert ihn jetzt; "
                                                      "er erscheint in wenigen Sekunden in der Übersicht.", name=name,
                                                      ident=ident or "?"))


# -- Owner: add games (eggs from the pelican-eggs collections) ------------------------------------

@app.get("/admin/eggs", response_class=HTMLResponse)
async def admin_eggs(request: Request):
    """Search the ready-made eggs on GitHub and add a game to the panel."""
    require_owner(request)
    entries = await eggcatalog.catalog.load()
    return render(request, "admin_eggs.html", entries=entries, error=eggcatalog.catalog.error if not entries else "",
                  repos=eggcatalog.REPOS, reason=unavailable(), can_import=client().can_import_eggs,
                  panel_url=settings.pterodactyl_url.rstrip("/"))


@app.post("/admin/eggs/refresh")
async def admin_eggs_refresh(request: Request):
    """Read the collections again now (otherwise every 12 hours); at most every 5 minutes."""
    require_owner(request)
    await check_csrf(request)
    if not await eggcatalog.catalog.refresh():
        return fail("/admin/eggs", "Die Liste wurde gerade erst neu geladen. Bitte in ein paar Minuten noch einmal.")
    client().forget_admin_cache("eggs")
    return back("/admin/eggs", "Liste neu geladen.")


def catalog_entry(repo: str, path: str):
    entry = eggcatalog.catalog.find(repo, path)
    if entry is None:
        raise ValueError(i18n.t("Dieses Egg steht nicht (mehr) im Katalog. Bitte neu suchen."))
    return entry


@app.get("/admin/eggs/view", response_class=HTMLResponse)
async def admin_egg_view(request: Request, repo: str = "", path: str = ""):
    """Before adding: name, author, description, source; import (Pelican, Calagopus) or download (Pterodactyl)."""
    require_owner(request)
    await eggcatalog.catalog.load()
    try:
        entry = catalog_entry(repo, path)
        info = eggcatalog.summary(await eggcatalog.download(entry.repo, entry.path))
    except ValueError as exc:
        return fail("/admin/eggs", str(exc))
    except httpx.HTTPError:
        return fail("/admin/eggs", "GitHub ist gerade nicht erreichbar. Bitte später noch einmal versuchen.")
    c = client()
    existing, nests = [], []
    if settings.admin_key:
        try:
            existing = [e for e in await c.admin_eggs() if e["name"].strip().lower() == info["name"].strip().lower()]
            nests = await c.admin_nests()
        except PteroError:
            pass
    return render(request, "admin_egg_view.html", entry=entry, info=info, existing=existing, nests=nests,
                  reason=unavailable(), can_import=c.can_import_eggs, panel_url=settings.pterodactyl_url.rstrip("/"))


@app.get("/admin/eggs/download")
async def admin_egg_download(request: Request, repo: str = "", path: str = ""):
    """The egg file for the panel's own import (Pterodactyl), as a download."""
    owner = require_owner(request)
    await eggcatalog.catalog.load()
    try:
        entry = catalog_entry(repo, path)
        data = await eggcatalog.download(entry.repo, entry.path)
        eggcatalog.summary(data)
    except ValueError as exc:
        return fail("/admin/eggs", str(exc))
    except httpx.HTTPError:
        return fail("/admin/eggs", "GitHub ist gerade nicht erreichbar. Bitte später noch einmal versuchen.")
    audit.record("egg.download", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"quelle": f"{entry.repo}/{entry.path}"})
    name = entry.path.rpartition("/")[2]
    return Response(data, media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.post("/admin/eggs/import")
async def admin_egg_import(request: Request, repo: str = Form(""), path: str = Form(""), nest: str = Form("")):
    owner = require_owner(request)
    await check_csrf(request)
    guard_write()
    await eggcatalog.catalog.load()
    target = f"/admin/eggs/view?repo={quote(repo)}&path={quote(path)}"
    c = client()
    try:
        entry = catalog_entry(repo, path)
        # Pelican reads its own format best; Calagopus only takes the Pterodactyl JSON
        file = entry.pelican_path if entry.pelican_path and settings.panel_type == "pelican" else entry.path
        data = await eggcatalog.download(entry.repo, file)
        egg = await c.import_egg(data, nest)
    except ValueError as exc:
        return fail(target, str(exc))
    except httpx.HTTPError:
        return fail(target, "GitHub ist gerade nicht erreichbar. Bitte später noch einmal versuchen.")
    except AdminKeyMissing:
        return fail(target, "Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.")
    except PteroError as exc:
        audit.record("egg.import", result="error", user_id=owner.id, username=owner.username, ip=ip_of(request),
                     detail={"quelle": f"{entry.repo}/{file}", "fehler": str(exc)[:300]})
        return fail(target, i18n.t("Das Panel hat das Spiel nicht übernommen: {grund}", grund=str(exc)))
    audit.record("egg.import", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"quelle": f"{entry.repo}/{file}", "egg": egg["name"]})
    return back(f"/admin/servers/new?egg={quote(egg['id'])}" if egg["id"] else "/admin/servers/new",
                i18n.t("„{name}“ ist jetzt im Panel. Leg gleich einen Server dafür an.", name=egg["name"] or entry.title))


UPLOAD_ERRORS = {"too large": "Die Datei ist zu groß für ein Egg (höchstens 512 KB).",
                 "not utf-8": "Das ist keine Textdatei. Ein Egg ist eine JSON- oder YAML-Datei.",
                 "not an egg": "Das ist kein Egg: Es fehlen die typischen Angaben (meta.version, Name, Startbefehl)."}


def check_upload(data: bytes, filename: str) -> dict:
    try:
        info = eggcatalog.parse_upload(data, filename)
    except ValueError as exc:
        raise ValueError(i18n.t(UPLOAD_ERRORS.get(str(exc), "Das ist kein Egg."))) from None
    if info["format"] == "yaml" and settings.panel_type != "pelican":
        raise ValueError(i18n.t("{panel} nimmt nur Eggs im JSON-Format. Exportiere das Egg als JSON oder nimm die Datei egg-pterodactyl-….json."))
    return info


@app.post("/admin/eggs/upload", response_class=HTMLResponse)
async def admin_egg_upload(request: Request, file: UploadFile = File(...)):
    """An egg file from the owner's computer: check it and show what it does before anything goes to the panel."""
    require_owner(request)
    await check_csrf(request)
    data = await file.read(eggcatalog.MAX_UPLOAD_BYTES + 1)
    filename = posixpath.basename(file.filename or "egg.json")[:120]
    try:
        info = check_upload(data, filename)
    except ValueError as exc:
        return fail("/admin/eggs#eigene", str(exc))
    c = client()
    existing, nests = [], []
    try:
        existing = [e for e in await c.admin_eggs() if e["name"].strip().lower() == info["name"].strip().lower()]
        nests = await c.admin_nests()
    except PteroError:
        pass
    return render(request, "admin_egg_upload.html", info=info, filename=filename, existing=existing, nests=nests,
                  payload=base64.b64encode(data).decode())


@app.post("/admin/eggs/upload/import")
async def admin_egg_upload_import(request: Request, payload: str = Form(""), filename: str = Form(""),
                                  nest: str = Form("")):
    owner = require_owner(request)
    await check_csrf(request)
    guard_write()
    filename = posixpath.basename(filename)[:120] or "egg.json"
    try:
        data = base64.b64decode(payload, validate=True)
    except binascii.Error:
        return fail("/admin/eggs#eigene", "Die Datei ist unterwegs verloren gegangen. Bitte noch einmal hochladen.")
    try:
        info = check_upload(data, filename)          # checked again: the file came back with the form
    except ValueError as exc:
        return fail("/admin/eggs#eigene", str(exc))
    try:
        egg = await client().import_egg(data, nest)
    except AdminKeyMissing:
        return fail("/admin/eggs#eigene", "Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.")
    except PteroError as exc:
        audit.record("egg.import", result="error", user_id=owner.id, username=owner.username, ip=ip_of(request),
                     detail={"datei": filename, "eigene_datei": True, "fehler": str(exc)[:300]})
        return fail("/admin/eggs#eigene", i18n.t("Das Panel hat das Spiel nicht übernommen: {grund}", grund=str(exc)))
    audit.record("egg.import", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"datei": filename, "eigene_datei": True, "egg": egg["name"] or info["name"]})
    return back(f"/admin/servers/new?egg={quote(egg['id'])}" if egg["id"] else "/admin/servers/new",
                i18n.t("„{name}“ ist jetzt im Panel. Leg gleich einen Server dafür an.", name=egg["name"] or info["name"]))


@app.get("/admin/ports", response_class=HTMLResponse)
async def admin_ports(request: Request, node: str = ""):
    require_owner(request)
    reason = unavailable()
    nodes, allocations = [], []
    error = ""
    names: dict[str, str] = {}
    if settings.admin_key:
        c = client()
        try:
            nodes = await c.admin_nodes()
            node = node if any(n["id"] == node for n in nodes) else (nodes[0]["id"] if nodes else "")
            if node:
                allocations = await c.node_allocations(node)
        except AdminKeyMissing:
            pass
        except PteroError as exc:
            error = str(exc)
        with db.connect() as con:
            for row in con.execute("SELECT name, allocations FROM servers WHERE present = 1"):
                for a in json.loads(row["allocations"] or "[]"):
                    names[str(a.get("id"))] = row["name"]
    ips = sorted({a["ip"] for a in allocations})
    return render(request, "admin_ports.html", reason=reason, error=error, nodes=nodes, node=node,
                  allocations=allocations, names=names, ips=ips,
                  free_count=sum(1 for a in allocations if not a["assigned"]))


@app.post("/admin/ports")
async def admin_ports_create(request: Request, node: str = Form(""), ip: str = Form(""), alias: str = Form(""),
                             ports: str = Form(""), next: str = Form("")):
    owner = require_owner(request)
    await check_csrf(request)
    guard_write()
    target = f"/admin/ports?node={node}"
    done = next if next.startswith("/admin/servers/new?") and "//" not in next else None   # back to "Server anlegen"
    try:
        try:
            address = str(ipaddress.ip_address(ip.strip()))
        except ValueError:
            raise ValueError(i18n.t("Bitte eine gültige IP-Adresse angeben.")) from None
        port_list = parse_ports(ports)
        alias = clean_text(alias, 191)
        if alias and not re.fullmatch(r"[A-Za-z0-9.\-:]+", alias):
            raise ValueError(i18n.t("Alias: nur Hostname oder IP."))
        if not any(n["id"] == node for n in await client().admin_nodes()):
            raise ValueError(i18n.t("Diesen Node gibt es im Panel nicht."))
        # ports that exist already (e.g. a second click) are left out: the panel would fail on them
        client().forget_admin_cache(f"allocs:{node}")
        existing = {a["port"] for a in await client().node_allocations(node) if a["ip"] == address}
        port_list = [p for p in port_list if "-" in p or int(p) not in existing]
        if not port_list:
            return fail(done or target, "Diese Ports gibt es im Panel schon.")
    except AdminKeyMissing:
        return fail(target, "Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.")
    except ValueError as exc:
        return fail(target, str(exc))
    except PteroError as exc:
        return fail(target, str(exc))
    return await run_admin(request, owner, "node.ports.create", done or target, "Ports angelegt",
                           {"node": node, "ip": address, "alias": alias or None, "ports": port_list},
                           client().create_allocations(node, address, alias, port_list), done=done)


@app.post("/admin/ports/delete")
async def admin_ports_delete(request: Request, node: str = Form("")):
    owner = require_owner(request)
    await check_csrf(request)
    guard_write()
    target = f"/admin/ports?node={node}"
    form = await request.form()
    c = client()
    try:
        current = {a["id"]: a for a in await c.node_allocations(node)}
    except AdminKeyMissing:
        return fail(target, "Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.")
    except PteroError as exc:
        return fail(target, str(exc))
    chosen = [current[a] for a in form.getlist("alloc") if a in current and not current[a]["assigned"]][:200]
    if not chosen:
        return fail(target, "Bitte freie Ports auswählen. Ports, die ein Server nutzt, lassen sich nicht löschen.")

    async def delete_all():
        for a in chosen:
            await c.delete_allocation(node, a["id"])
    return await run_admin(request, owner, "node.ports.delete", target,
                           i18n.t("{n} Port(s) gelöscht", n=len(chosen)),
                           {"node": node, "ports": [f"{a['ip']}:{a['port']}" for a in chosen]}, delete_all())
