"""Setup wizard and the panel connection (owner).

Imported at the end of main.py; uses its app and helpers."""
from __future__ import annotations


import json
import re

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import (audit, db, diagnose, i18n, security, setup)
from .config import DB_KEYS, parse_proxies
from .panels import PANELS
from .ptero import PteroError
from .views import fmt_dt
from .main import (VIEW_MODES, app, apply_connection, back, check_csrf, current_user, deny, fail, ip_of, is_https, render,
                   require_owner, settings, throttle, vault)


# -- Einrichtung (Assistent) und Verbindung ------------------------------------------

SETUP_STEPS = [("owner", "Konto"), ("goal", "Zweck"), ("panel", "Panel"), ("client", "Client-Key"),
               ("review", "Prüfen und speichern"), ("friends", "Für deine Freunde"), ("done", "Fertig")]
CONNECTION_STEPS = ("panel", "client", "review")


def setup_steps(panel=None, repair: bool = False) -> list[tuple[str, str]]:
    """Schritte des Assistenten; Panels mit nur einem API-Key (Calagopus) brauchen keinen Client-Key-Schritt.
    Beim Reparieren oder Wechseln einer bestehenden Verbindung nur die Verbindungsschritte."""
    panel = panel or settings.panel
    steps = [s for s in SETUP_STEPS if not (panel.single_key and s[0] == "client")]
    if repair:
        steps = [s for s in steps if s[0] in CONNECTION_STEPS]
    return steps


def login_response(request: Request, user_id: int, username: str, target: str) -> RedirectResponse:
    token, _ = security.create_session(user_id, ip_of(request), request.headers.get("user-agent", ""))
    response = RedirectResponse(target, status_code=303)
    response.set_cookie(security.SESSION_COOKIE, token, httponly=True, samesite="lax", secure=is_https(request))
    return response


def connection_context(step: str | None, draft: dict | None = None) -> dict:
    """Daten für die Formulare von Assistent und Verbindungsseite. Im Assistenten zeigen die Formulare den
    Entwurf (noch nicht gespeichert), sonst die gespeicherte Verbindung."""
    if draft is not None:
        cand = setup.draft_candidate(draft, vault)
        panel, url, app_key, client_key = cand.panel, cand.url, cand.app_key, cand.client_key
        report = draft["report"] if draft["checked_version"] == draft["version"] else None
    else:
        panel, url, app_key, client_key = settings.panel, settings.pterodactyl_url, settings.app_key, settings.client_key
        report = None
    return {
        "panel_type": panel.key, "panel": panel, "panels": list(PANELS.values()),
        "panel_url": url,
        "app_key_masked": setup.mask_key(app_key), "client_key_masked": setup.mask_key(client_key),
        # without a panel address yet: the address towards the internet, right for most home networks
        "manager_ip": setup.manager_ip_towards(url) if url else next(iter(setup.own_addresses()), None),
        "mode": settings.manager_mode, "public_host": db.get_setting("public_host"),
        "goal": setup.goal() or ("create" if settings.admin_key else "control"),
        # the wizard recommends the simple view only as long as nothing was chosen; after that it shows what is stored
        "default_view": "simple" if setup.is_open() else db.get_setting("default_view") or "full",
        "nodes": report.nodes if report else [], "report": report, "draft": draft,
        "steps": setup_steps(panel)[1:], "step": step,
    }


def draft_changes(draft: dict) -> list[dict]:
    """Was beim Speichern geändert wird (Übersicht vor dem Speichern). Keys nur maskiert."""
    cand = setup.draft_candidate(draft, vault)
    single = cand.panel.single_key
    configured = settings.configured

    def key_state(name: str, value: str, old: str) -> str:
        if not value:
            return i18n.t("fehlt")
        masked = setup.mask_key(value)
        return i18n.t("{key} (neu)", key=masked) if value != old else i18n.t("{key} (unverändert)", key=masked)

    def overrides_text(values: dict) -> str:
        return ", ".join(f"{k} → {v}" for k, v in values.items()) or i18n.t("keine")

    rows = [
        ("Panel", cand.panel.name, settings.panel.name),
        ("Adresse des Panels", setup.normalize_url(cand.url) or cand.url, settings.pterodactyl_url),
        ("API-Key" if single else "Application-API-Key", key_state("app_key", cand.app_key, settings.app_key),
         setup.mask_key(settings.app_key)),
    ]
    if not single:
        rows.append(("Client-API-Key", key_state("client_key", cand.client_key, settings.client_key),
                     setup.mask_key(settings.client_key)))
    rows.append(("Andere Wings-Adressen", overrides_text(cand.node_overrides), overrides_text(settings.node_overrides)))
    return [{"label": label, "new": new, "old": old if configured else "",
             "changed": configured and old != new and not new.endswith(i18n.t("(unverändert)"))}
            for label, new, old in rows]


def draft_expired(owner_id: int) -> RedirectResponse:
    """The keys live only in memory: after 30 minutes or a restart they are gone, start over visibly."""
    setup.draft_start(owner_id, settings, vault)
    return fail("/setup?step=panel", "Deine Keys im Assistenten sind verfallen (nach 30 Minuten ohne Eingabe oder einem "
                                     "Neustart von Hatchtower). Bitte trag sie noch einmal ein, gespeichert wurde nichts.")


def next_step(draft: dict | None) -> str:
    """Where the wizard goes on when no step is named: the first one that is still open."""
    if draft is None and settings.configured:
        return "friends"
    if not setup.goal() and not settings.configured:
        return "goal"
    if draft is None or not draft["url"] or not draft["app_key"]:
        return "panel"
    return "review" if draft["client_key"] or PANELS[draft["panel_type"]].single_key else "client"


@app.get("/setup", response_class=HTMLResponse)
async def setup_page(request: Request, step: str = ""):
    if not setup.users_exist():
        return owner_step(request, None, "")
    user = current_user(request)
    if not user.is_owner:
        deny(request, user, "setup")
    draft = setup.draft_get(user.id)
    panel = PANELS[draft["panel_type"]] if draft else settings.panel
    if not step and draft is None and settings.configured and not setup.is_open():
        return RedirectResponse("/admin/connection", status_code=303)
    if step == "client" and panel.single_key:
        step = "review"
    if step not in dict(setup_steps(panel)) or step == "owner":
        step = next_step(draft)
    if step in CONNECTION_STEPS and draft is None:
        if settings.configured:                # already stored: repairing it starts at System → Panel
            return RedirectResponse("/setup?step=friends" if setup.is_open() else "/admin/connection", status_code=303)
        if step != "panel":
            return draft_expired(user.id)
        draft = setup.draft_start(user.id, settings, vault)
    if step in ("friends", "done") and not settings.configured:
        return RedirectResponse("/setup", status_code=303)
    repair = bool(draft and draft["repair"] and step in CONNECTION_STEPS)
    extra: dict = {}
    if step == "review" and draft is not None:
        extra["changes"] = draft_changes(draft)
    if step == "done":
        extra["final"] = await final_report()
        setup.set_open(False)
    steps = setup_steps(panel, repair)
    if settings.configured and draft is None:
        extra["locked"] = CONNECTION_STEPS     # stored: going back there would mean repairing the connection
    return render(request, "setup.html", conn=connection_context(step, draft if step in CONNECTION_STEPS else None),
                  step=step, steps=steps if repair else steps[1:], repair=repair, error=None, levels=LEVEL_TEXTS,
                  areas=diagnose.AREAS, **extra)


# Stufen der Prüfergebnisse: Zeichen, Name, Erklärung
LEVEL_TEXTS = {
    diagnose.ERROR: ("✕", "Fehler", "Muss behoben werden, sonst funktioniert Hatchtower nicht. Speichern ist gesperrt."),
    diagnose.WARNING: ("!", "Warnung", "Funktioniert, aber etwas ist eingeschränkt oder riskant. Speichern ist möglich."),
    diagnose.OPTIONAL: ("○", "Optional", "Nur für eine Zusatzfunktion wichtig oder ein Hinweis. Kann so bleiben."),
    diagnose.OK: ("✓", "In Ordnung", ""),
}


async def final_report() -> dict:
    """Ergebnisbericht am Ende des Assistenten: Prüfung der gespeicherten Verbindung und die gewählten Optionen."""
    report = await diagnose.run(settings, diagnose.candidate_from_settings(settings))
    db.set_setting("connection_last_check", json.dumps(diagnose.summary(report)), None)
    return {
        "report": report, "servers": report.facts.get("servers") or report.facts.get("client_servers"),
        "mode": settings.manager_mode, "timezone": settings.timezone, "public_host": db.get_setting("public_host"),
        "default_view": db.get_setting("default_view") or "full",
    }


def owner_step(request: Request, error: str | None, username: str, setup_token: str = "",
               importing: bool = False) -> HTMLResponse:
    """First step. After an error the setup code stays in its field and the part that failed stays open."""
    token = security.prelogin_token(settings.secret_key)
    response = render(request, "setup.html", status=400 if error else 200, step="owner", steps=setup_steps()[1:],
                      error=error, username=username, prelogin=token, setup_token=setup_token[:40], importing=importing)
    response.set_cookie(security.PRELOGIN_COOKIE, token, httponly=True, samesite="strict",
                        secure=is_https(request), max_age=1800)
    return response


@app.post("/setup/owner")
async def setup_owner(request: Request, token: str = Form(""), username: str = Form(""), password: str = Form(""),
                      repeat: str = Form(""), prelogin: str = Form(""), zone: str = Form("", alias="timezone")):
    if setup.users_exist():
        return RedirectResponse("/login", status_code=303)
    ip = ip_of(request)

    def fail(message: str):
        return owner_step(request, message, username, token)

    if not security.prelogin_valid(settings.secret_key, request.cookies.get(security.PRELOGIN_COOKIE), prelogin):
        return fail("Das Formular ist abgelaufen. Versuch es noch einmal.")
    if throttle.ip_blocked(ip):
        return fail("Zu viele Versuche. Warte ein paar Minuten.")
    if not setup.check_setup_token(token):
        throttle.record_failure(ip)
        audit.record("setup.owner", result="failed", ip=ip, detail="Einrichtungscode falsch oder abgelaufen")
        return fail("Der Einrichtungscode stimmt nicht oder ist abgelaufen. "
                    "Einen neuen erzeugst du auf dem Server mit: hatchtower setup-token")
    username = username.strip()
    if not username or len(username) > 32 or not all(c.isalnum() or c in "-_." for c in username):
        return fail("Benutzername: 1–32 Zeichen, nur Buchstaben, Zahlen, - _ .")
    if password != repeat:
        return fail("Die Passwörter stimmen nicht überein.")
    problem = security.password_message(password, username)
    if problem:
        return fail(problem)
    with db.connect() as con:
        user_id = con.execute(
            "INSERT INTO users (username, password_hash, role, created_at, language) VALUES (?, ?, 'owner', ?, ?)",
            (username, security.hash_password(password), db.utcnow(), i18n.current())).lastrowid
    # The language of this page and the browser's time zone become the defaults, both are shown in the options step
    db.set_setting("default_language", i18n.current(), user_id)
    if setup.valid_timezone(zone) and not db.get_setting(DB_KEYS["timezone"]):
        setup.save_values({"timezone": zone}, vault, user_id)
        await apply_connection()
    setup.clear_setup_token()
    setup.set_open(True)
    audit.record("setup.owner", user_id=user_id, username=username, ip=ip)
    return login_response(request, user_id, username, "/setup?step=goal")


@app.post("/setup/goal")
async def setup_goal(request: Request, goal: str = Form("")):
    """What Hatchtower is for: decides the mode and which rights the panel's key needs."""
    owner = require_owner(request)
    await check_csrf(request)
    if goal not in setup.GOALS:
        return fail("/setup?step=goal", "Bitte wähle eine der drei Möglichkeiten.")
    old_mode, mode = settings.manager_mode, "read-only" if goal == "view" else "read-write"
    db.set_setting(setup.GOAL_KEY, goal, owner.id)
    setup.save_values({"mode": mode}, vault, owner.id)
    await apply_connection()
    draft = setup.draft_get(owner.id)
    if draft is not None:
        draft["checked_version"] = -1          # the key's rights are checked for this goal again
    audit.record("connection.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"ziel": goal, "modus": [old_mode, mode]})
    return RedirectResponse("/setup?step=friends" if settings.configured else "/setup?step=panel", status_code=303)


@app.post("/setup/friends")
async def setup_friends(request: Request, public_host: str = Form(""), default_view: str = Form("")):
    """Last question of the wizard (optional): address and view for the people who play."""
    owner = require_owner(request)
    await check_csrf(request)
    host, problem = clean_public_host(public_host)
    if problem:
        return fail("/setup?step=friends", problem)
    db.set_setting("public_host", host, owner.id)
    if default_view in VIEW_MODES:
        db.set_setting("default_view", default_view, owner.id)
    setup.set_open(False)
    audit.record("connection.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"public_host": host, "standard_ansicht": default_view})
    return RedirectResponse("/setup?step=done", status_code=303)


def parse_overrides(form) -> tuple[dict, str | None]:
    """Andere Wings-Adressen aus einem Formular (Felder override__<fqdn>)."""
    overrides = {}
    for field, value in form.items():
        if field.startswith("override__") and isinstance(value, str) and value.strip():
            value = value.strip().rstrip("/")
            if not re.fullmatch(r"(https?://)?[A-Za-z0-9.\-]+(:\d{1,5})?", value):
                return {}, i18n.t("Ungültige Adresse: {value}", value=value)
            overrides[field[len("override__"):]] = value
    return overrides, None


async def check_create_rights(draft: dict, report: diagnose.Report) -> bool:
    """Is one key enough for reading and for creating servers? Adds the result to the report. The check sends only
    requests that change nothing. While repairing, only if the stored application key serves as admin key already."""
    from . import routes_admin  # imported here: it imports from this module
    wanted = settings.admin_key and settings.admin_key == settings.app_key if draft["repair"] else setup.goal() == "create"
    if not wanted or not draft["app_key"] or report.has_errors("panel", "app"):
        return False
    cand = setup.draft_candidate(draft, vault)
    try:
        results = await routes_admin.test_admin_key(cand.app_key, panel_type=cand.panel.key, pterodactyl_url=cand.url)
        missing = [r["need"] for r in results if r["ok"] is False]
        detail = i18n.Msg("Es fehlen: {rechte}", rechte=", ".join(missing)) if missing else ""
    except PteroError as exc:
        missing, detail = ["?"], setup.explain(exc, "API-Key", cand.panel.name)
    if missing:
        report.add("app", diagnose.WARNING, i18n.Msg("Mit diesem Key lassen sich noch keine Server anlegen."), detail,
                   i18n.Msg("Alles andere funktioniert trotzdem. Einen passenden Key kannst du auch später hinterlegen."),
                   [i18n.Msg("Im Panel einen neuen Key mit den Rechten aus der Anleitung erstellen und hier eintragen.")])
    else:
        report.add("app", diagnose.OK, i18n.Msg("Mit diesem Key lassen sich auch Server anlegen."))
    return not missing


@app.post("/admin/connection/check")
async def connection_check(request: Request, step: str = Form("review"), panel_type: str = Form(""),
                           panel_url: str = Form(""), app_key: str = Form(""), client_key: str = Form("")):
    """Assistent: Eingaben in den Entwurf übernehmen und alles prüfen (ohne Änderung). Speichert nichts in der
    Datenbank und ändert nichts am Panel. Keys stehen nur im Formular, nie in der Weiterleitung."""
    owner = require_owner(request)
    await check_csrf(request)
    draft = setup.draft_get(owner.id)
    if draft is None:
        if step != "panel":                    # never check a key typed for one panel against another one
            return draft_expired(owner.id)
        draft = setup.draft_start(owner.id, settings, vault)
    values: dict = {}
    entered = panel_url.strip().rstrip("/")
    if step == "panel":
        panel = PANELS.get(panel_type) or PANELS[draft["panel_type"]]
        values = {"panel_type": panel.key, "url": setup.tidy_url(panel_url), "app_key": app_key.strip()}
    elif step == "client":
        values = {"client_key": client_key.strip()}
    elif step == "nodes":                      # part of the review: other addresses for Wings
        overrides, problem = parse_overrides(await request.form())
        if problem:
            return fail("/setup?step=review#wings", problem)
        values = {"node_overrides": overrides}
    else:
        step = "review"
    dropped = setup.draft_update(draft, vault, **values)
    if step == "panel" and not settings.configured:
        setup.draft_keep_panel(draft)
    report = await diagnose.run(settings, setup.draft_candidate(draft, vault))
    if step == "panel" and draft["url"] != entered:
        report.checks.insert(0, diagnose.Check(
            "panel", diagnose.OPTIONAL, i18n.Msg("Adresse angepasst: Verwendet wird {url}", url=draft["url"]),
            i18n.Msg("Gebraucht wird nur http:// oder https:// und der Name oder die IP des Panels.")))
    if dropped:
        report.checks.insert(0, diagnose.Check(
            "app", diagnose.OPTIONAL, i18n.Msg("Gespeicherte Keys wurden nicht übernommen."),
            i18n.Msg("Die neue Adresse zeigt auf einen anderen Server (oder nicht mehr auf https). Bitte die Keys "
                     "neu eintragen."),
            i18n.Msg("Schutz davor, gespeicherte Keys an eine fremde Adresse zu schicken.")))
    draft["can_create"] = await check_create_rights(draft, report)
    draft["report"], draft["checked_version"] = report, draft["version"]
    audit.record("connection.check", result="ok" if report.errors == 0 else "error", user_id=owner.id,
                 username=owner.username, ip=ip_of(request),
                 detail={"schritt": step, "panel": f"{PANELS[draft['panel_type']].name} {draft['url']}",
                         "fehler": report.errors, "warnungen": report.warnings,
                         "keys_verworfen": dropped or None})
    single = PANELS[draft["panel_type"]].single_key
    if step == "panel":
        # without the rights to create servers stay here once, too: the key can be replaced or kept
        stay = (report.has_errors("panel", "app")
                or not draft["repair"] and setup.goal() == "create" and not draft["can_create"])
        target = "panel" if stay else "review" if single else "client"
    elif step == "client":
        target = "panel" if report.has_errors("panel", "app") else "client" if report.has_errors("client") else "review"
    else:
        target = "review"
    return RedirectResponse(f"/setup?step={target}", status_code=303)


@app.post("/admin/connection/save")
async def connection_save(request: Request, confirm: str = Form("")):
    """Assistent: den geprüften Entwurf speichern – nur nach ausdrücklicher Bestätigung und ohne Fehler."""
    owner = require_owner(request)
    await check_csrf(request)
    draft = setup.draft_get(owner.id)
    if draft is None:
        return draft_expired(owner.id)
    report = draft["report"]
    if report is None or draft["checked_version"] != draft["version"]:
        return fail("/setup?step=review", "Bitte zuerst prüfen. Gespeichert wurde nichts.")
    if not report.ok_to_save:
        return fail("/setup?step=review", "Es gibt noch Fehler. Gespeichert wurde nichts.")
    if confirm != "1":
        return fail("/setup?step=review", "Bitte bestätige, dass die Zugangsdaten gespeichert werden sollen. "
                                          "Gespeichert wurde nichts.")
    cand = setup.draft_candidate(draft, vault)
    url = setup.normalize_url(cand.url) or cand.url
    switched = settings.configured and cand.panel.key != settings.panel_type
    app_new, client_new = cand.app_key != settings.app_key, cand.effective_client_key != settings.client_key
    values = {"panel_type": cand.panel.key, "panel_url": url, "app_key": cand.app_key,
              "client_key": cand.effective_client_key, "node_overrides": cand.node_overrides}
    # The admin key belongs to the old panel: never send it to another panel or host
    drop_admin = bool(settings.admin_key) and (cand.panel.key != settings.panel_type
                                               or not setup.same_origin_for_keys(settings.pterodactyl_url, url))
    if drop_admin:
        values["admin_key"] = ""
    if draft["can_create"] and (drop_admin or settings.admin_key in ("", settings.app_key)):
        values["admin_key"] = cand.app_key     # checked: one key for reading and for creating servers
    setup.save_values(values, vault, owner.id)
    db.set_setting("connection_last_check", json.dumps(diagnose.summary(report)), owner.id)
    await apply_connection()
    audit.record("connection.update", user_id=owner.id, username=owner.username, ip=ip_of(request), detail={
        "panel": f"{cand.panel.name} {url}", "panel_gewechselt": switched or None,
        "app_key": "neu" if app_new else "unverändert",
        "client_key": None if cand.panel.single_key else ("neu" if client_new else "unverändert"),
        "admin_key": "entfernt (anderes Panel)" if values.get("admin_key") == "" else "neu" if "admin_key" in values else None,
        "wings_adressen": cand.node_overrides or "keine Abweichung", "warnungen": report.warnings,
        "bestaetigt": True})
    repair = draft["repair"]
    setup.draft_clear(owner.id)
    if repair:
        return back("/admin/connection", "Verbindung gespeichert.")
    return back("/setup?step=friends", "Verbindung gespeichert.")


@app.post("/admin/connection/discard")
async def connection_discard(request: Request):
    """Assistent: Entwurf verwerfen. Die gespeicherte Verbindung bleibt, wie sie ist."""
    owner = require_owner(request)
    await check_csrf(request)
    draft = setup.draft_get(owner.id)
    setup.draft_clear(owner.id)
    if draft is not None and draft["repair"]:
        return back("/admin/connection", "Änderungen verworfen. Die bisherige Verbindung bleibt unverändert.")
    return back("/setup?step=panel", "Eingaben verworfen. Gespeichert wurde nichts.")


@app.get("/admin/connection/wizard")
async def connection_wizard(request: Request):
    """Verbindung reparieren oder anderes Panel verbinden: Assistent mit frischem Entwurf aus der gespeicherten
    Verbindung. Bis zur Bestätigung bleibt die bisherige Verbindung aktiv."""
    owner = require_owner(request)
    setup.draft_start(owner.id, settings, vault)
    return RedirectResponse("/setup?step=panel", status_code=303)


def connection_back(target: str, message: str, error: bool = False) -> RedirectResponse:
    if not target.startswith(("/setup", "/admin/connection")):
        target = "/admin/connection"
    return back(target, message, error)


def connection_fail(target: str, message: str) -> RedirectResponse:
    return connection_back(target, message, error=True)


@app.post("/admin/connection/panel")
async def connection_panel(request: Request, panel_url: str = Form(""), panel_type: str = Form(""),
                           app_key: str = Form(""), next: str = Form("/admin/connection")):
    owner = require_owner(request)
    await check_csrf(request)
    panel = PANELS.get(panel_type) or settings.panel
    url = setup.normalize_url(panel_url)
    if url is None:
        return connection_fail(next, "Bitte die Panel-Adresse vollständig angeben, z. B. https://panel.example.de")
    # Beim Wechsel des Panels passt der gespeicherte Key nicht mehr, und an einen anderen Host geht er nie
    keep = panel.key == settings.panel_type and setup.same_origin_for_keys(settings.pterodactyl_url, url)
    key = app_key.strip() or (settings.app_key if keep else "")
    key_label = "API-Key" if panel.single_key else "Application-Key"
    if not key:
        return connection_fail(next, "Bitte den API-Key eintragen" if panel.single_key
                               else "Bitte den Application-API-Key eintragen")
    problem = setup.key_problem(key, panel.app_prefix)
    if problem:
        return connection_fail(next, problem)
    try:
        result = await setup.test_panel(settings, panel.key, url, key)
    except PteroError as exc:
        return connection_fail(next, i18n.t("Verbindung fehlgeschlagen: {grund}",
                                            grund=setup.explain(exc, key_label, panel.name)))
    values = {"panel_type": panel.key, "panel_url": url, "app_key": key}
    if panel.single_key:
        values["client_key"] = key
    elif not keep:
        values["client_key"] = ""
    if not keep:
        values["admin_key"] = ""
    setup.save_values(values, vault, owner.id)
    await apply_connection()
    audit.record("connection.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"panel": f"{panel.name} {url}", "app_key": "neu" if app_key.strip() else "unverändert"})
    return connection_back(next.replace("step=panel", "step=review" if panel.single_key else "step=client"),
                           i18n.t("Verbunden: {nodes} Node(s), {servers} Server gefunden", nodes=len(result["nodes"]), servers=result["servers"]))


@app.post("/admin/connection/client")
async def connection_client(request: Request, client_key: str = Form(""), next: str = Form("/admin/connection")):
    owner = require_owner(request)
    await check_csrf(request)
    if settings.panel.single_key:
        return connection_back(next.replace("step=client", "step=review"),
                               i18n.t("{panel} braucht nur einen API-Key, der ist schon gespeichert"))
    key = client_key.strip() or settings.client_key
    if not key:
        return connection_fail(next, "Bitte den Client-API-Key eintragen")
    problem = setup.key_problem(key, settings.panel.client_prefix)
    if problem:
        return connection_fail(next, problem)
    if not settings.pterodactyl_url:
        return connection_fail(next, "Bitte zuerst die Panel-Adresse speichern")
    try:
        count = await setup.test_client(settings, key)
    except PteroError as exc:
        hint = setup.explain(exc, "Client-Key")
        ip = setup.manager_ip_towards(settings.pterodactyl_url)
        if exc.status == 403 and ip:
            hint += i18n.t(". Trage beim Key als Allowed IP {ip} ein", ip=ip)
        return connection_fail(next, i18n.t("Client-Key abgelehnt: {grund}", grund=hint))
    setup.save_values({"client_key": key}, vault, owner.id)
    await apply_connection()
    audit.record("connection.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"client_key": "neu" if client_key.strip() else "unverändert", "server_sichtbar": count})
    return connection_back(next.replace("step=client", "step=review"), i18n.t("Client-Key funktioniert: {count} Server sichtbar", count=count))


@app.post("/admin/connection/nodes")
async def connection_nodes(request: Request, next: str = Form("/admin/connection")):
    owner = require_owner(request)
    await check_csrf(request)
    overrides, problem = parse_overrides(await request.form())
    if problem:
        return connection_fail(next, problem)
    setup.save_values({"node_overrides": overrides}, vault, owner.id)
    await apply_connection()
    audit.record("connection.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"wings_adressen": overrides or "keine Abweichung"})
    return connection_back(next, "Wings-Einstellungen gespeichert")


@app.post("/admin/connection/options")
async def connection_options(request: Request, mode: str = Form("read-only")):
    """System → Panel: the mode. The wizard sets it with the question what Hatchtower is for."""
    owner = require_owner(request)
    await check_csrf(request)
    old, new = settings.manager_mode, "read-write" if mode == "read-write" else "read-only"
    setup.save_values({"mode": new}, vault, owner.id)
    await apply_connection()
    audit.record("connection.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"modus": [old, new]})
    return back("/admin/connection", "Modus gespeichert")


def proxies_problem(value: str) -> str | None:
    try:
        parse_proxies(value)
    except ValueError:
        return "Reverse-Proxy: bitte IP-Adressen oder Netze (mindestens /8) durch Komma getrennt angeben"
    return None


def clean_public_host(value: str) -> tuple[str, str | None]:
    host = value.strip().lower()
    if host and not re.fullmatch(r"[a-z0-9.\-]{1,253}", host):
        return host, "Öffentliche Adresse: nur Hostname oder IP, ohne http:// und Port"
    return host, None


@app.get("/admin/connection", response_class=HTMLResponse)
async def connection_page(request: Request, check: str = ""):
    """Panel-Seite: gespeicherte Verbindung, Prüfung auf Knopfdruck, Einstieg zum Reparieren oder Wechseln."""
    from . import routes_admin  # imported here: it imports from this module
    owner = require_owner(request)
    report = None
    if check and settings.configured:
        report = await diagnose.run(settings, diagnose.candidate_from_settings(settings))
        db.set_setting("connection_last_check", json.dumps(diagnose.summary(report)), owner.id)
    try:
        last = json.loads(db.get_setting("connection_last_check") or "null")
    except ValueError:
        last = None
    last_at = fmt_dt(last.get("at"), settings.timezone) if isinstance(last, dict) else ""
    # Wings-Nodes mit Adresse und Verbindungsstand (eine Anfrage ans Panel, dann direkt zu Wings)
    nodes, nodes_error = [], ""
    if report and report.nodes and all("connected" in n for n in report.nodes):
        nodes = report.nodes
    elif settings.configured:
        try:
            nodes = await diagnose.wings_overview(app.state.ptero, settings.node_overrides, settings.panel.key)
        except PteroError as exc:
            nodes_error = str(exc)
    return render(request, "connection.html", conn=connection_context(None), report=report, last_check=last,
                  last_check_at=last_at, nodes=nodes, nodes_error=nodes_error,
                  draft=setup.draft_get(owner.id), levels=LEVEL_TEXTS, areas=diagnose.AREAS,
                  **routes_admin.admin_key_context())
