"""Automations: schedules, restart after a crash and their history.

Imported at the end of main.py; uses its app and helpers."""
from __future__ import annotations


from datetime import datetime
from urllib.parse import quote
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.responses import HTMLResponse

from . import (audit, automation, db, i18n, retention, setup)
from .permissions import (UserContext)
from .views import fmt_dt
from .main import (app, back, check_csrf, current_user, deny, fail, ip_of, render, server_context, server_names,
                   settings)


def require_automation(request: Request) -> tuple[UserContext, dict[str, str]]:
    """Owner oder Benutzer mit dem Recht „Zeitpläne verwalten“. Liefert die Server, die er verwalten darf."""
    user = current_user(request)
    if not user.can_automate:
        deny(request, user, "automation.manage")
    names = server_names()
    allowed = user.automation_servers(names)
    return user, {i: n for i, n in names.items() if i in allowed}


def crash_allowed(user: UserContext, ident: str) -> bool:
    """Neustart nach Absturz umschalten: Zeitpläne verwalten und den Server selbst starten dürfen."""
    return user.is_owner or (user.can(ident, "automation.manage") and user.can(ident, "power.start"))


def own_schedule(request: Request, user: UserContext, sched_id: int):
    """Zeitplan laden; Benutzer dürfen nur Zeitpläne ändern, die sie auch selbst anlegen dürften."""
    with db.connect() as con:
        row = con.execute("SELECT * FROM schedules WHERE id = ?", (sched_id,)).fetchone()
    if row is not None and not user.schedule_allowed(row["identifier"], row["action"]):
        deny(request, user, "automation.manage", row["identifier"])
    return row


AUTOMATION_TABS = [("/admin/automation", "Zeitpläne"), ("/admin/automation/crash", "Neustart nach Absturz"),
                   ("/admin/automation/history", "Verlauf")]


def automation_servers(names: dict) -> list:
    with db.connect() as con:
        return [s for s in con.execute(
            "SELECT s.identifier, s.name, COALESCE(m.game_name, s.egg) AS egg FROM servers s"
            " LEFT JOIN server_meta m ON m.identifier = s.identifier WHERE s.present = 1"
            " ORDER BY s.name COLLATE NOCASE")
            if s["identifier"] in names]


def render_automation(request: Request, tab: str, **context):
    page_tab = "/admin/automation" if tab in ("/admin/automation/new", "/admin/automation/edit") else tab
    server_ctx = server_context(request, current_user(request), (context.get("from_server") or {}).get("identifier", ""))
    return render(request, "admin_automation.html", tab=tab, page_tab=page_tab,
                  server_ctx=server_ctx, page_tabs=None if server_ctx else AUTOMATION_TABS,
                  page_tabs_label="Zeitpläne", tz_offset=setup.utc_offset_label(settings.timezone), **context)


@app.get("/admin/automation", response_class=HTMLResponse)
async def admin_automation(request: Request):
    user, names = require_automation(request)
    marks = ",".join("?" * len(names)) or "NULL"
    with db.connect() as con:
        schedules = con.execute(f"SELECT * FROM schedules WHERE identifier IN ({marks}) ORDER BY time, name",
                                tuple(names)).fetchall()
    sched_view = [{
        "s": s, "server": names.get(s["identifier"], s["identifier"]), "when": automation.describe(s),
        "action": i18n.t(automation.ACTIONS.get(s["action"], s["action"])),
        "editable": user.schedule_allowed(s["identifier"], s["action"]),
        "duration": automation.duration_text(s["duration_minutes"]) if s["action"] == "update" else "",
        "until": (fmt_dt(s["window_until"], settings.timezone) if s["window_until"] else ""),
    } for s in schedules]
    q = request.query_params
    flt = {"q": q.get("q", "").strip(), "server": q.get("server", ""), "action": q.get("action", ""),
           "state": q.get("state", "")}
    shown = [x for x in sched_view
             if (not flt["q"] or flt["q"].casefold() in x["s"]["name"].casefold())
             and (not flt["server"] or x["s"]["identifier"] == flt["server"])
             and (not flt["action"] or x["s"]["action"] == flt["action"])
             and (not flt["state"] or bool(x["s"]["enabled"]) == (flt["state"] == "on"))]
    picked = {"identifier": flt["server"], "name": names[flt["server"]]} if flt["server"] in names else None
    crash = None
    if picked:
        with db.connect() as con:
            row = con.execute("SELECT crash_restart FROM automation_settings WHERE identifier = ?", (flt["server"],)).fetchone()
        crash = bool(row and row["crash_restart"])
    return render_automation(request, "/admin/automation", schedules=shown, schedules_total=len(sched_view),
                             from_server=picked, crash_restart=crash,
                             filter={**flt, "active": any(flt.values())},
                             filter_servers=sorted({(x["s"]["identifier"], x["server"]) for x in sched_view},
                                                   key=lambda kv: kv[1].casefold()),
                             filter_actions=sorted({(x["s"]["action"], x["action"]) for x in sched_view},
                                                   key=lambda kv: kv[1].casefold()))


def render_schedule_form(request: Request, user: UserContext, names: dict, values: dict, sched_id: int | None = None,
                         from_server: dict | None = None):
    """Form for a new schedule or for editing one (values prefilled)."""
    servers = automation_servers(names)
    # Pro Server die Aktionen, die dieser Benutzer planen darf (blendet im Formular die übrigen aus)
    allowed_actions = {s["identifier"]: " ".join(a for a in automation.ACTIONS if user.schedule_allowed(s["identifier"], a))
                       for s in servers}
    return render_automation(request, "/admin/automation/new" if sched_id is None else "/admin/automation/edit",
                             servers=servers, f=values, sched_id=sched_id, from_server=from_server,
                             weekdays=[i18n.t(d) for d in automation.WEEKDAYS],
                             actions={k: i18n.t(v) for k, v in automation.ACTIONS.items()},
                             allowed_actions=allowed_actions,
                             durations={m: automation.duration_text(m) for m in automation.DURATIONS})


SCHEDULE_DEFAULTS = {"name": "", "identifier": "", "action": "restart", "repeat": "weekly", "date": "", "time": "05:00",
                     "command": "", "duration": 60, "weekdays": "0123456", "only_if_running": True,
                     "warn_minutes": "", "warn_command": ""}


@app.get("/admin/automation/new", response_class=HTMLResponse)
async def admin_automation_new(request: Request, server: str = ""):
    """?server= (tab on the server page) fills in that server and a nightly restart."""
    user, names = require_automation(request)
    values = dict(SCHEDULE_DEFAULTS)
    if server in names:
        values |= {"identifier": server, "name": i18n.t("Nächtlicher Neustart")}
    return render_schedule_form(request, user, names, values,
                                from_server={"identifier": server, "name": names[server]} if server in names else None)


@app.get("/admin/automation/schedules/{sched_id}/edit", response_class=HTMLResponse)
async def admin_schedule_edit(request: Request, sched_id: int):
    user, names = require_automation(request)
    row = own_schedule(request, user, sched_id)
    if row is None or row["identifier"] not in names:
        return fail("/admin/automation", "Diesen Zeitplan gibt es nicht mehr.")
    run_at = row["run_at"] or ""
    values = {"name": row["name"], "identifier": row["identifier"], "action": row["action"],
              "repeat": "once" if run_at else "weekly", "date": run_at[:10], "time": run_at[11:16] or row["time"],
              "command": row["command"] or "", "duration": row["duration_minutes"] or 60,
              "weekdays": row["weekdays"] or ("" if run_at else "0123456"),
              "only_if_running": bool(row["only_if_running"]), "warn_minutes": row["warn_minutes"] or "",
              "warn_command": row["warn_command"] or ""}
    return render_schedule_form(request, user, names, values, sched_id)


@app.get("/admin/automation/crash", response_class=HTMLResponse)
async def admin_automation_crash_page(request: Request):
    user, names = require_automation(request)
    marks = ",".join("?" * len(names)) or "NULL"
    with db.connect() as con:
        settings_rows = {r["identifier"]: r["crash_restart"] for r in con.execute("SELECT * FROM automation_settings")}
        crashes = con.execute(f"SELECT * FROM crash_events WHERE identifier IN ({marks}) ORDER BY id DESC LIMIT 20",
                              tuple(names)).fetchall()
    servers = automation_servers(names)
    crash_view = [{"server": names.get(c["identifier"], c["identifier"]),
                   "at": fmt_dt(c["detected_at"], settings.timezone), "outcome": c["outcome"]} for c in crashes]
    return render_automation(request, "/admin/automation/crash", servers=servers, crash=settings_rows,
                             crashes=crash_view,
                             crash_allowed={s["identifier"] for s in servers if crash_allowed(user, s["identifier"])})


# History of the automations, read from the audit log (so it is kept as long as that, see Daten)
HISTORY_KINDS = {
    "run": ("Ausführungen", ("schedule.run",)),
    "warn": ("Vorwarnungen", ("schedule.warn",)),
    "crash": ("Abstürze", ("automation.crash",)),
    "change": ("Änderungen", ("schedule.create", "schedule.update", "schedule.delete", "automation.settings")),
}
HISTORY_RESULTS = {"ok": "erfolgreich", "error": "Fehler", "blocked": "blockiert", "denied": "kein Recht"}
HISTORY_PAGE = 50


@app.get("/admin/automation/history", response_class=HTMLResponse)
async def admin_automation_history(request: Request, page: int = 1, kind: str = "", server: str = "",
                                   result: str = "", q: str = ""):
    user, names = require_automation(request)
    page, q = max(1, page), q.strip()[:100]
    kind = kind if kind in HISTORY_KINDS else ""
    result = result if result in HISTORY_RESULTS else ""
    actions = list(HISTORY_KINDS[kind][1] if kind else (a for _l, keys in HISTORY_KINDS.values() for a in keys))
    where, params = [f"action IN ({','.join('?' * len(actions))})"], list(actions)
    if not user.is_owner:
        # only the servers this user may automate (entries without a server, like the crash settings, are the owner's)
        where.append(f"server IN ({','.join('?' * len(names)) or 'NULL'})")
        params.extend(names)
    if server:
        where.append("server = ?")
        params.append(server)
    if result:
        where.append("result = ?")
        params.append(result)
    if q:
        where.append("detail LIKE ? ESCAPE '\\'")
        params.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    clause = " AND ".join(where)
    with db.connect() as con:
        total = con.execute(f"SELECT COUNT(*) FROM audit_log WHERE {clause}", params).fetchone()[0]
        rows = con.execute(f"SELECT * FROM audit_log WHERE {clause} ORDER BY id DESC LIMIT ? OFFSET ?",
                           [*params, HISTORY_PAGE, (page - 1) * HISTORY_PAGE]).fetchall()
    kind_of = {a: k for k, (_l, keys) in HISTORY_KINDS.items() for a in keys}
    entries = [{
        "ts": fmt_dt(r["ts"], settings.timezone, seconds=True), "kind": kind_of.get(r["action"], ""),
        "action": i18n.t(audit.ACTION_LABELS.get(r["action"], r["action"])),
        "server": names.get(r["server"], r["server"]) if r["server"] else "–",
        "username": r["username"] or "–", "detail": r["detail"] or "", "result": r["result"],
    } for r in rows]
    filter_query = f"kind={quote(kind)}&server={quote(server)}&result={quote(result)}&q={quote(q)}"
    return render_automation(request, "/admin/automation/history", entries=entries, page=page, total=total,
                             pages=max(1, -(-total // HISTORY_PAGE)), filter_query=filter_query,
                             filter={"kind": kind, "server": server, "result": result, "q": q,
                                     "active": any((kind, server, result, q))},
                             kinds={k: i18n.t(label) for k, (label, _a) in HISTORY_KINDS.items()},
                             results={k: i18n.t(v) for k, v in HISTORY_RESULTS.items()},
                             filter_servers=sorted(names.items(), key=lambda kv: kv[1].casefold()),
                             retention_days=retention.audit_days())


@app.post("/admin/automation/crash")
async def admin_automation_crash(request: Request):
    owner, known = require_automation(request)
    await check_csrf(request)
    form = await request.form()
    enabled = {k.split("__", 1)[1] for k in form.keys() if k.startswith("crash__")}
    # Der Neustart nach Absturz startet den Server: wie bei Zeitplänen nur mit dem eigenen Startrecht
    known = {i: n for i, n in known.items() if crash_allowed(owner, i)}
    enabled &= set(known)
    now = db.utcnow()
    with db.connect() as con:
        # Nur Server, die dieser Benutzer verwalten darf – alle anderen bleiben unverändert
        for ident in known:
            con.execute(
                "INSERT INTO automation_settings (identifier, crash_restart, updated_at, updated_by) VALUES (?, ?, ?, ?)"
                " ON CONFLICT(identifier) DO UPDATE SET crash_restart = excluded.crash_restart,"
                " updated_at = excluded.updated_at, updated_by = excluded.updated_by",
                (ident, 1 if ident in enabled else 0, now, owner.id),
            )
    audit.record("automation.settings", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"crash_restart": sorted(known[i] for i in enabled if i in known)})
    return back("/admin/automation/crash", "Absturz-Neustart gespeichert")


def parse_schedule_form(owner: UserContext, known: dict, form) -> tuple[dict, list[str]]:
    """Checks a schedule form (new or edited). Returns the column values and what is wrong."""
    def field(key: str, default: str = "") -> str:
        value = form.get(key, default)
        return value if isinstance(value, str) else default
    identifier, name, action, command = field("identifier"), field("name"), field("action"), field("command")
    time_, only_if_running, warn_minutes = field("time"), field("only_if_running"), field("warn_minutes")
    warn_command, repeat, date = field("warn_command"), field("repeat", "weekly"), field("date")
    duration = field("duration", "60")
    days = "".join(sorted(d for d in form.getlist("weekdays") if d in "0123456" and len(d) == 1))
    problems = []
    if identifier not in known:
        problems.append("Server wählen")
    if not name.strip() or len(name) > 80:
        problems.append("Name (1–80 Zeichen)")
    if action not in automation.ACTIONS:
        problems.append("Aktion wählen")
    elif identifier in known and not owner.schedule_allowed(identifier, action):
        problems.append("eine Aktion, für die du das Recht hast")
    if warn_command.strip() and identifier in known and not owner.is_owner and not owner.can(identifier, "console.command"):
        problems.append("Vorwarn-Befehl nur mit dem Recht „Befehle senden“")
    if action == "command" and (not command.strip() or len(command) > 500 or "\n" in command):
        problems.append("Befehl angeben")
    minutes = None
    if action == "update":
        minutes = int(duration) if duration.isdigit() and int(duration) in automation.DURATIONS else None
        if minutes is None:
            problems.append("Dauer des Update-Fensters")
        command, only_if_running, warn_minutes, warn_command = "", "", "", ""
    run_at = None
    if repeat == "once":
        days = ""
        try:
            run_date = datetime.strptime(date.strip(), "%Y-%m-%d").date()
            hour, minute = (int(x) for x in time_.split(":"))
            run_dt = datetime(run_date.year, run_date.month, run_date.day, hour, minute, tzinfo=ZoneInfo(settings.timezone))
            if run_dt <= datetime.now(ZoneInfo(settings.timezone)):
                problems.append("Zeitpunkt in der Zukunft")
            run_at = run_dt.replace(tzinfo=None).isoformat(timespec="minutes")
        except ValueError:
            problems.append("Datum")
    elif not days:
        problems.append("mindestens einen Wochentag")
    try:
        hour, minute = (int(x) for x in time_.split(":"))
        assert 0 <= hour < 24 and 0 <= minute < 60
        time_ = f"{hour:02d}:{minute:02d}"
    except (ValueError, AssertionError):
        problems.append("Uhrzeit (HH:MM)")
    warn = None
    if warn_minutes.strip():
        if not warn_minutes.strip().isdigit() or not 1 <= int(warn_minutes) <= 60:
            problems.append("Vorwarnung 1–60 Minuten")
        else:
            warn = int(warn_minutes)
    values = {"identifier": identifier, "name": name.strip(), "action": action,
              "command": (command.strip() if action == "command" else "") or None, "weekdays": days, "time": time_,
              "only_if_running": 1 if only_if_running else 0, "warn_minutes": warn if warn and warn_command.strip() else None,
              "warn_command": warn_command.strip() or None, "run_at": run_at, "duration_minutes": minutes}
    return values, problems


SCHEDULE_COLUMNS = ("identifier", "name", "action", "command", "weekdays", "time", "only_if_running", "warn_minutes",
                    "warn_command", "run_at", "duration_minutes")


def problems_text(problems: list[str]) -> str:
    return i18n.t("Bitte prüfen: {list}", list=", ".join(i18n.t(x) for x in problems))


@app.post("/admin/automation/schedules")
async def admin_schedule_create(request: Request):
    owner, known = require_automation(request)
    await check_csrf(request)
    v, problems = parse_schedule_form(owner, known, await request.form())
    if problems:
        return fail("/admin/automation/new", problems_text(problems))
    with db.connect() as con:
        con.execute(
            f"INSERT INTO schedules ({', '.join(SCHEDULE_COLUMNS)}, enabled, created_by, created_at)"
            f" VALUES ({', '.join('?' * len(SCHEDULE_COLUMNS))}, 1, ?, ?)",
            (*(v[k] for k in SCHEDULE_COLUMNS), owner.id, db.utcnow()),
        )
    audit.record("schedule.create", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 server=v["identifier"],
                 detail={"name": v["name"], "action": v["action"], "time": v["time"], "weekdays": v["weekdays"],
                         "einmalig": v["run_at"], **({"dauer_min": v["duration_minutes"]} if v["duration_minutes"] else {})})
    return back("/admin/automation", "Zeitplan angelegt")


@app.post("/admin/automation/schedules/{sched_id}")
async def admin_schedule_update(request: Request, sched_id: int):
    """Edit a schedule: needs the right for the old and the new setting. It keeps its creator (it still only runs
    while the creator has the rights for it) and whether it is paused."""
    owner, known = require_automation(request)
    await check_csrf(request)
    row = own_schedule(request, owner, sched_id)
    if row is None:
        return fail("/admin/automation", "Diesen Zeitplan gibt es nicht mehr.")
    v, problems = parse_schedule_form(owner, known, await request.form())
    if problems:
        return fail(f"/admin/automation/schedules/{sched_id}/edit", problems_text(problems))
    changed = {k: v[k] for k in SCHEDULE_COLUMNS if v[k] != row[k]}
    if not changed:
        return back("/admin/automation", "Nichts geändert")
    # a new time is a new appointment: forget which one already ran or was warned about
    reset = ", last_run = NULL, last_warn = NULL" if {"weekdays", "time", "run_at"} & set(changed) else ""
    with db.connect() as con:
        con.execute(f"UPDATE schedules SET {', '.join(k + ' = ?' for k in SCHEDULE_COLUMNS)}{reset} WHERE id = ?",
                    (*(v[k] for k in SCHEDULE_COLUMNS), sched_id))
    audit.record("schedule.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 server=v["identifier"], detail={"name": row["name"], "geändert": changed})
    return back("/admin/automation", "Zeitplan gespeichert")


@app.post("/admin/automation/schedules/{sched_id}/toggle")
async def admin_schedule_toggle(request: Request, sched_id: int):
    owner, _known = require_automation(request)
    await check_csrf(request)
    row = own_schedule(request, owner, sched_id)
    if row is None:
        return back("/admin/automation")
    with db.connect() as con:
        con.execute("UPDATE schedules SET enabled = ? WHERE id = ?", (0 if row["enabled"] else 1, sched_id))
    audit.record("schedule.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 server=row["identifier"], detail={"name": row["name"], "enabled": not row["enabled"]})
    return back("/admin/automation", "Zeitplan " + ("pausiert" if row["enabled"] else "aktiviert"))


@app.post("/admin/automation/schedules/{sched_id}/delete")
async def admin_schedule_delete(request: Request, sched_id: int):
    owner, _known = require_automation(request)
    await check_csrf(request)
    row = own_schedule(request, owner, sched_id)
    if row is None:
        return back("/admin/automation")
    with db.connect() as con:
        con.execute("DELETE FROM schedules WHERE id = ?", (sched_id,))
    audit.record("schedule.delete", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 server=row["identifier"], detail={"name": row["name"]})
    return back("/admin/automation", "Zeitplan gelöscht")
