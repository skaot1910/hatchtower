"""Users, permission groups, reviews and the audit log (owner).

Imported at the end of main.py; uses its app and helpers."""
from __future__ import annotations


from urllib.parse import quote

from fastapi import Form, Request
from fastapi.responses import HTMLResponse

from . import (audit, db, i18n, mailer, retention, security, notify)
from .permissions import (BY_KEY, PERMISSIONS, create_starter_groups, describe_access,
                          grouped_permissions, load_assignments, load_default_group, load_grants, load_groups,
                          save_assignments, save_default_group, save_group, starter_groups_missing,
                          users_with_default_access, with_dependencies)
from .views import fmt_dt
from .main import app, back, check_csrf, fail, ip_of, local_next, render, require_owner, server_names, settings, vault, view_choice


@app.get("/admin/users", response_class=HTMLResponse)
async def admin_users(request: Request):
    require_owner(request)
    from . import accounts
    names = server_names()
    with db.connect() as con:
        users = con.execute("SELECT * FROM users ORDER BY username COLLATE NOCASE").fetchall()
    group_names = {g["id"]: g["name"] for g in load_groups()}
    rows = []
    for u in users:
        access = [] if u["role"] == "owner" else describe_access(load_assignments(u["id"]), group_names, names,
                                                                    load_default_group(u["id"]))
        grants = load_grants(u["id"])
        visible = sum(1 for ident in names if "server.view" in grants.get(ident, set()))
        rows.append({"u": u, "access": access, "visible": visible,
                     "last_login": fmt_dt(u["last_login_at"], settings.timezone)})
    # Abschnitte der Liste: Owner, Benutzer, Deaktiviert
    sections = [("Owner", [r for r in rows if r["u"]["is_active"] and r["u"]["role"] == "owner"]),
                ("Benutzer", [r for r in rows if r["u"]["is_active"] and r["u"]["role"] != "owner"]),
                ("Deaktiviert", [r for r in rows if not r["u"]["is_active"]])]
    return render(request, "admin_users.html", sections=[s for s in sections if s[1]], user_count=len(rows),
                  server_count=len(names), invite_count=len(accounts.open_invites()),
                  email_required=mailer.email_required(mailer.load_config(vault)))


@app.get("/admin/users/new", response_class=HTMLResponse)
async def admin_users_new(request: Request):
    """Einladungslinks, offene Einladungen und direktes Anlegen – getrennt von der Benutzerliste."""
    require_owner(request)
    names = server_names()
    from . import accounts
    from .routes_extra import describe_invite_access, link_base
    base = link_base(request)

    def invite_link(i) -> str | None:
        raw = vault.decrypt(i["token_enc"])
        return f"{base}/invite/{raw}" if raw else None

    invites = [{"hash": i["token_hash"], "role": __import__("json").loads(i["data"] or "{}").get("role", "user"),
                "view": __import__("json").loads(i["data"] or "{}").get("view"),
                "view_locked": __import__("json").loads(i["data"] or "{}").get("view_locked"),
                "email": i["email"], "created": fmt_dt(i["created_at"], settings.timezone),
                "expires": None if i["expires_at"] == accounts.NEVER else fmt_dt(i["expires_at"], settings.timezone),
                "creator": i["creator"], "link": invite_link(i),
                "note": i["note"], "uses": accounts.uses_text(i["uses"], i["max_uses"]),
                "access": describe_invite_access(__import__("json").loads(i["data"] or "{}").get("access"))}
               for i in accounts.open_invites()]
    return render(request, "admin_users_new.html", error=None, invites=invites,
                  invite_link=getattr(request.state, "invite_link", None),
                  invite_message=getattr(request.state, "invite_message", None),
                  invite_no_access=getattr(request.state, "invite_no_access", False),
                  invite_valid=getattr(request.state, "invite_valid", None),
                  invite_days=accounts.INVITE_DAYS, invite_uses=accounts.INVITE_USES,
                  groups=load_groups(), servers=sorted(names.items(), key=lambda kv: kv[1].lower()),
                  mail_ready=mailer.load_config(vault).ready, email_optional=mailer.email_optional(),
                  email_required=mailer.email_required(mailer.load_config(vault)))


@app.post("/admin/users")
async def admin_user_create(request: Request, username: str = Form(""), password: str = Form(""),
                            role: str = Form("user"), email: str = Form(""), no_email: str = Form(""),
                            view_mode: str = Form(""), view_locked: str = Form("")):
    from .routes_extra import send_verify_mail
    owner = require_owner(request)
    await check_csrf(request)
    username = username.strip()
    if not username or len(username) > 32 or not all(c.isalnum() or c in "-_." for c in username):
        return fail("/admin/users/new#anlegen", "Benutzername: 1–32 Zeichen, nur Buchstaben, Zahlen, - _ .")
    problem = security.password_message(password, username)
    if problem:
        return fail("/admin/users/new#anlegen", problem)
    cfg = mailer.load_config(vault)
    email = email.strip() if cfg.ready and not no_email else ""   # ohne eingeschaltete E-Mail ist das Feld gesperrt
    if not email and not no_email and mailer.email_required(cfg):
        return fail("/admin/users/new#anlegen",
                    "Bitte eine E-Mail-Adresse angeben oder „ohne E-Mail-Adresse“ wählen")
    if email and not mailer.valid_email(email):
        return fail("/admin/users/new#anlegen", "Bitte eine gültige E-Mail-Adresse eingeben")
    role = "owner" if role == "owner" else "user"
    view, locked = view_choice(view_mode, view_locked)
    try:
        with db.connect() as con:
            cur = con.execute(
                "INSERT INTO users (username, password_hash, role, created_at, email, no_email, view_mode, view_locked)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (username, security.hash_password(password), role, db.utcnow(), email or None, 1 if no_email else 0,
                 view, locked),
            )
            new_id = cur.lastrowid
    except Exception:
        return fail("/admin/users/new#anlegen", "Diesen Benutzernamen gibt es schon")
    audit.record("user.create", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"user": username, "role": role, "email": email or ("keine" if no_email else None),
                         "ansicht": (view or "standard") + (" (festgelegt)" if locked else "")})
    if email:
        error = await send_verify_mail(request, new_id, username, email)
        if error:
            return fail(f"/admin/users/{new_id}", i18n.t(
                "Benutzer angelegt, aber der Bestätigungslink konnte nicht verschickt werden: {grund}", grund=error))
        return back(f"/admin/users/{new_id}", i18n.t(
            "Benutzer angelegt, Bestätigungslink an {email} geschickt. Vergib jetzt die Rechte.", email=email))
    return back(f"/admin/users/{new_id}", "Benutzer angelegt. Vergib jetzt die Rechte.")


def get_user_or_404(user_id: int):
    with db.connect() as con:
        return con.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def active_owner_count() -> int:
    with db.connect() as con:
        return con.execute("SELECT COUNT(*) FROM users WHERE role = 'owner' AND is_active = 1").fetchone()[0]


@app.get("/admin/users/{user_id}", response_class=HTMLResponse)
async def admin_user_detail(request: Request, user_id: int):
    require_owner(request)
    target = get_user_or_404(user_id)
    if target is None:
        return back("/admin/users")
    with db.connect() as con:
        servers = con.execute("SELECT s.identifier, s.name, COALESCE(m.game_name, s.egg) AS egg FROM servers s"
                              " LEFT JOIN server_meta m ON m.identifier = s.identifier WHERE s.present = 1"
                              " ORDER BY s.name COLLATE NOCASE").fetchall()
        pending = con.execute("SELECT email FROM tokens WHERE purpose = 'verify' AND user_id = ? AND expires_at > ?",
                              (user_id, db.utcnow())).fetchone()
    groups = load_groups()
    for g in groups:
        g["has_write"] = any(BY_KEY[k].write for k in g["keys"] if k in BY_KEY)
    return render(
        request, "admin_user.html", target=target, servers=servers, assignments=load_assignments(user_id),
        pending_email=pending["email"] if pending else None, mail_ready=mailer.load_config(vault).ready,
        default_group=load_default_group(user_id),
        groups=groups, grouped=grouped_permissions(), permissions=PERMISSIONS,
        deps={p.key: list(p.requires) for p in PERMISSIONS},
        labels={p.key: i18n.t(p.label) for p in PERMISSIONS},
        group_keys={str(g["id"]): g["keys"] for g in groups},
    )


@app.post("/admin/users/{user_id}/permissions")
async def admin_user_permissions(request: Request, user_id: int):
    owner = require_owner(request)
    await check_csrf(request)
    target = get_user_or_404(user_id)
    if target is None:
        return back("/admin/users")
    form = await request.form()
    known = server_names()
    groups = load_groups()
    group_ids = {g["id"]: g["name"] for g in groups}
    assignments: dict[str, dict] = {}
    log_detail: dict[str, str] = {}
    default_raw = str(form.get("default_group", ""))
    default_group = int(default_raw) if default_raw.isdigit() and int(default_raw) in group_ids else None
    if default_group is not None:
        log_detail["Alle Server, auch künftige"] = f"Gruppe {group_ids[default_group]}"
    for ident in known:
        mode = str(form.get(f"mode__{ident}", "auto"))
        if mode == "none":
            assignments[ident] = {"mode": "none", "group_id": None, "keys": set()}
            log_detail[known[ident]] = "kein Zugriff"
        elif mode.startswith("g:") and mode[2:].isdigit() and int(mode[2:]) in group_ids:
            assignments[ident] = {"mode": "group", "group_id": int(mode[2:]), "keys": set()}
            log_detail[known[ident]] = f"Gruppe {group_ids[int(mode[2:])]}"
        elif mode == "custom":
            keys = {k for k in BY_KEY if form.get(f"perm__{ident}__{k}")}
            if keys:
                assignments[ident] = {"mode": "custom", "group_id": None, "keys": keys}
                log_detail[known[ident]] = "individuell: " + ", ".join(sorted(with_dependencies(keys)))
    save_assignments(user_id, assignments)
    save_default_group(user_id, default_group)
    audit.record("permissions.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"user": target["username"], "rechte": log_detail})
    group = next((g for g in groups if g["id"] == default_group), None)
    if group and any(BY_KEY[k].write for k in group["keys"] if k in BY_KEY):
        return back(f"/admin/users/{user_id}", i18n.t(
            "Rechte gespeichert. Achtung: „{gruppe}“ enthält Steuer- oder Schreibrechte – {name} kann damit auch jeden"
            " neu hinzukommenden Server sofort steuern.", gruppe=group["name"], name=target["username"]))
    return back(f"/admin/users/{user_id}", "Rechte gespeichert")


def announce_new_user(user_id: int, username: str, role: str, granted) -> None:
    """Someone registered through an invitation link: notice in the overview, bell, webhook/e-mail (owners)."""
    with db.connect() as con:
        con.execute("UPDATE users SET review_pending = 1 WHERE id = ?", (user_id,))
    i18n.use_default()
    if role == "owner":
        what = i18n.t("Rolle: Owner")
    elif granted:
        what = i18n.t("Rechte aus der Einladung: {list}",
                      list="; ".join(f"{i18n.t(k)}: {v}" for k, v in granted.items()))
    else:
        what = i18n.t("Noch keine Rechte – bitte unter Benutzer vergeben.")
    notify.emit(vault, "new_user", None, i18n.t("„{name}“ hat sich über einen Einladungslink registriert. {what}",
                                                name=username, what=what))


def pending_users() -> list[dict]:
    """Users who registered through an invitation and were not looked at yet (owner notice)."""
    if not notify.owner_notice("new_user"):
        return []
    with db.connect() as con:
        rows = con.execute("SELECT id, username, role, created_at FROM users WHERE review_pending = 1"
                           " ORDER BY created_at").fetchall()
        result = []
        for r in rows:
            servers = con.execute(
                "SELECT COUNT(*) FROM (SELECT identifier FROM user_server_permissions WHERE user_id = ?"
                " UNION SELECT identifier FROM user_server_groups WHERE user_id = ?)",
                (r["id"], r["id"])).fetchone()[0] if r["role"] != "owner" else 0
            default = con.execute("SELECT 1 FROM user_default_access WHERE user_id = ?", (r["id"],)).fetchone()
            result.append({"id": r["id"], "username": r["username"], "owner": r["role"] == "owner",
                           "servers": servers, "all_servers": bool(default),
                           "created": fmt_dt(r["created_at"], settings.timezone)})
    return result


def pending_reviews() -> list[dict]:
    if not notify.owner_notice("new_server"):
        return []
    with db.connect() as con:
        rows = con.execute("SELECT s.identifier, s.name, COALESCE(m.game_name, s.egg) AS egg FROM servers s"
                           " LEFT JOIN server_meta m ON m.identifier = s.identifier WHERE s.present = 1"
                           " AND s.review_pending = 1 ORDER BY s.name COLLATE NOCASE").fetchall()
    if not rows:
        return []
    who = ", ".join(u["username"] for u in users_with_default_access())
    return [{"identifier": r["identifier"], "name": r["name"], "egg": r["egg"] or "", "auto": who} for r in rows]


@app.post("/admin/servers/{ident}/reviewed")
async def admin_server_reviewed(request: Request, ident: str, next: str = Form("/")):
    owner = require_owner(request)
    await check_csrf(request)
    with db.connect() as con:
        changed = con.execute("UPDATE servers SET review_pending = 0 WHERE identifier = ? AND review_pending = 1",
                              (ident,)).rowcount
    if changed:
        audit.record("server.reviewed", user_id=owner.id, username=owner.username, ip=ip_of(request), server=ident)
    return back(local_next(next))


@app.post("/admin/users/{user_id}/reviewed")
async def admin_user_reviewed(request: Request, user_id: int):
    owner = require_owner(request)
    await check_csrf(request)
    with db.connect() as con:
        row = con.execute("SELECT username FROM users WHERE id = ? AND review_pending = 1", (user_id,)).fetchone()
        if row:
            con.execute("UPDATE users SET review_pending = 0 WHERE id = ?", (user_id,))
    if row:
        audit.record("user.reviewed", user_id=owner.id, username=owner.username, ip=ip_of(request),
                     detail=row["username"])
    return back("/")


# -- Rechtegruppen ------------------------------------------------------------------

@app.get("/admin/groups", response_class=HTMLResponse)
async def admin_groups(request: Request, edit: int | None = None):
    require_owner(request)
    groups = load_groups()
    editing = next((g for g in groups if g["id"] == edit), None)
    return render(request, "admin_groups.html", groups=groups, editing=editing, grouped=grouped_permissions(),
                  starter_missing=starter_groups_missing(groups),
                  labels={p.key: i18n.t(p.label) for p in PERMISSIONS}, deps={p.key: list(p.requires) for p in PERMISSIONS})


@app.post("/admin/groups")
async def admin_group_save(request: Request, group_id: str = Form(""), name: str = Form(""),
                           description: str = Form("")):
    owner = require_owner(request)
    await check_csrf(request)
    form = await request.form()
    name = name.strip()
    keys = {k for k in BY_KEY if form.get(f"perm__{k}")}
    gid = int(group_id) if group_id.isdigit() else None
    target = f"/admin/groups?edit={gid}" if gid else "/admin/groups"
    if not name or len(name) > 40:
        return fail(target, "Name: 1–40 Zeichen")
    if not keys:
        return fail(target, "Wähle mindestens ein Recht")
    try:
        gid = save_group(gid, name, description.strip()[:200], keys)
    except Exception:
        return fail(target, "Diesen Gruppennamen gibt es schon")
    audit.record("group.save", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"gruppe": name, "rechte": sorted(with_dependencies(keys))})
    return back("/admin/groups", i18n.t("Gruppe „{name}“ gespeichert", name=name))


@app.post("/admin/groups/starter")
async def admin_group_starter(request: Request, target: str = Form("")):
    """Vorschlagsgruppen anlegen (Zuschauer, Spieler, Moderator), vorhandene Namen bleiben unberührt."""
    owner = require_owner(request)
    await check_csrf(request)
    created = create_starter_groups()
    if created:
        audit.record("group.save", user_id=owner.id, username=owner.username, ip=ip_of(request),
                     detail={"vorlagen": created})
    url = "/admin/users/new#einladen" if target == "users" else "/admin/groups"
    if not created:
        return back(url, "Die Vorschlagsgruppen gibt es schon")
    return back(url, i18n.t("Gruppen angelegt: {namen}. Du kannst sie jederzeit anpassen.", namen=", ".join(created)))


@app.post("/admin/groups/{group_id}/delete")
async def admin_group_delete(request: Request, group_id: int):
    owner = require_owner(request)
    await check_csrf(request)
    group = next((g for g in load_groups() if g["id"] == group_id), None)
    if group is None:
        return back("/admin/groups")
    with db.connect() as con:
        con.execute("DELETE FROM perm_groups WHERE id = ?", (group_id,))
    audit.record("group.delete", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"gruppe": group["name"], "zuweisungen_entfernt": group["usage"],
                         "alle_server_entfernt": group["default_users"]})
    return back("/admin/groups", i18n.t("Gruppe „{name}“ gelöscht", name=group["name"]))


@app.post("/admin/users/{user_id}/update")
async def admin_user_update(request: Request, user_id: int, role: str = Form("user"), note: str | None = Form(None), view_form: str = Form(""), view_mode: str = Form(""),
                            view_locked: str = Form("")):
    owner = require_owner(request)
    await check_csrf(request)
    target = get_user_or_404(user_id)
    if target is None:
        return back("/admin/users")
    role = "owner" if role == "owner" else "user"
    active = target["is_active"]          # Aktivieren/Deaktivieren nur über /active (eigener Knopf)
    losing_owner = target["role"] == "owner" and target["is_active"] and role != "owner"
    if losing_owner and active_owner_count() <= 1:
        return fail(f"/admin/users/{user_id}", "Es muss mindestens ein aktiver Owner bleiben")
    note = target["note"] if note is None else (note.strip()[:500] or None)
    if not view_form:                     # Formular ohne Ansichtsfelder: unverändert lassen
        view, locked = target["view_mode"], target["view_locked"]
    else:
        view, locked = view_choice(view_mode, view_locked)
    with db.connect() as con:
        con.execute("UPDATE users SET role = ?, is_active = ?, note = ?, view_mode = ?, view_locked = ? WHERE id = ?",
                    (role, active, note, view, locked, user_id))
    detail = {"user": target["username"], "role": role}
    if note != target["note"]:
        detail["note"] = note
    if view != target["view_mode"] or locked != target["view_locked"]:
        detail["ansicht"] = (view or "standard") + (" (festgelegt)" if locked else "")
    audit.record("user.update", user_id=owner.id, username=owner.username, ip=ip_of(request), detail=detail)
    return back(f"/admin/users/{user_id}", "Benutzer gespeichert")


@app.post("/admin/users/{user_id}/active")
async def admin_user_active(request: Request, user_id: int, active: str = Form(""), next: str = Form("")):
    """Konto deaktivieren (Anmelden gesperrt, alle Sitzungen beendet) oder wieder aktivieren. Nur Owner;
    sich selbst und den letzten aktiven Owner kann man nicht deaktivieren."""
    owner = require_owner(request)
    await check_csrf(request)
    target = get_user_or_404(user_id)
    if target is None:
        return back("/admin/users")
    page = "/admin/users" if next == "list" else f"/admin/users/{user_id}"
    enable = active == "1"
    if bool(target["is_active"]) == enable:
        return back(page)
    if not enable:
        if target["id"] == owner.id:
            return fail(page, "Du kannst dich nicht selbst deaktivieren")
        if target["role"] == "owner" and active_owner_count() <= 1:
            return fail(page, "Es muss mindestens ein aktiver Owner bleiben")
    with db.connect() as con:
        con.execute("UPDATE users SET is_active = ? WHERE id = ?", (1 if enable else 0, user_id))
    if not enable:
        security.delete_user_sessions(user_id)
    audit.record("user.enable" if enable else "user.disable", user_id=owner.id, username=owner.username,
                 ip=ip_of(request), detail={"user": target["username"]})
    if enable:
        return back(page, i18n.t("{name} ist wieder aktiv und kann sich anmelden.", name=target["username"]))
    return back(page, i18n.t("{name} ist deaktiviert und wurde überall abgemeldet.", name=target["username"]))


@app.post("/admin/users/{user_id}/password")
async def admin_user_password(request: Request, user_id: int, password: str = Form("")):
    owner = require_owner(request)
    await check_csrf(request)
    target = get_user_or_404(user_id)
    if target is None:
        return back("/admin/users")
    problem = security.password_message(password, target["username"])
    if problem:
        return fail(f"/admin/users/{user_id}", problem)
    with db.connect() as con:
        con.execute("UPDATE users SET password_hash = ?, failed_logins = 0, locked_until = NULL WHERE id = ?",
                    (security.hash_password(password), user_id))
    security.delete_user_sessions(user_id)
    audit.record("user.password_reset", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"user": target["username"]})
    return back(f"/admin/users/{user_id}", "Passwort gesetzt")


@app.post("/admin/users/{user_id}/delete")
async def admin_user_delete(request: Request, user_id: int):
    owner = require_owner(request)
    await check_csrf(request)
    target = get_user_or_404(user_id)
    if target is None:
        return back("/admin/users")
    if target["id"] == owner.id:
        return fail(f"/admin/users/{user_id}", "Du kannst dich nicht selbst löschen")
    if target["role"] == "owner" and target["is_active"] and active_owner_count() <= 1:
        return fail(f"/admin/users/{user_id}", "Es muss mindestens ein aktiver Owner bleiben")
    with db.connect() as con:
        if target["role"] != "owner":
            con.execute("DELETE FROM schedules WHERE created_by = ?", (user_id,))
            con.execute("DELETE FROM backup_jobs WHERE created_by = ?", (user_id,))
        con.execute("DELETE FROM users WHERE id = ?", (user_id,))
    audit.record("user.delete", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"user": target["username"]})
    return back("/admin/users", "Benutzer gelöscht")


@app.get("/admin/audit", response_class=HTMLResponse)
async def admin_audit(request: Request, page: int = 1, action: str = "", username: str = "", server: str = "",
                      ip: str = ""):
    require_owner(request)
    page = max(1, page)
    action, username, ip = action.strip()[:100], username.strip()[:64], ip.strip()[:64]
    rows, total = audit.query(limit=50, offset=(page - 1) * 50,
                              action=audit.match_actions(action, i18n.t) if action else None,
                              username=username or None, server=server or None, ip=ip or None)
    names = server_names()
    entries = [{
        "ts": fmt_dt(r["ts"], settings.timezone, seconds=True),
        "username": r["username"] or "–", "ip": r["ip"] or "–",
        "action": i18n.t(audit.ACTION_LABELS.get(r["action"], r["action"])), "action_key": r["action"],
        "server": names.get(r["server"], r["server"]) if r["server"] else "–",
        "detail": r["detail"] or "", "result": r["result"],
    } for r in rows]
    return render(request, "admin_audit.html", entries=entries, result_labels=audit.RESULT_LABELS, page=page, pages=max(1, -(-total // 50)),
                  total=total, actions=sorted({i18n.t(v) for v in audit.ACTION_LABELS.values()}, key=str.casefold),
                  f_action=i18n.t(audit.ACTION_LABELS[action]) if action in audit.ACTION_LABELS else action,
                  f_username=username,
                  f_server=server, f_ip=ip, servers=names, retention_days=retention.audit_days(),
                  user_choices=[(name, i18n.t(hint) if hint else "") for name, hint in audit.user_choices()],
                  filter_query=f"action={quote(action)}&username={quote(username)}&server={quote(server)}"
                               f"&ip={quote(ip)}")
