"""Sign-in, sign-out, theme/view/language switches and the account page.

Imported at the end of main.py; uses its app and helpers."""
from __future__ import annotations



from fastapi import Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import (audit, db, i18n, mailer, retention, security, notify, setup, themes)
from .permissions import (UserContext)
from .views import fmt_dt
from .main import (LANG_COOKIE, VIEW_MODES, app, back, check_csrf, current_user, ip_of, is_https, render, settings,
                   throttle, vault, view_locked)


# -- Anmeldung ------------------------------------------------------------

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if not setup.users_exist():
        return RedirectResponse("/setup", status_code=303)
    # Already signed in (e.g. /login bookmarked): go straight to the start page
    if security.load_session(request.cookies.get(security.SESSION_COOKIE), settings, touch=False) is not None:
        return RedirectResponse("/", status_code=303)
    token = security.prelogin_token(settings.secret_key)
    response = render(request, "login.html", prelogin=token, error=None,
                      remember_days=security.REMEMBER_DAYS, remember=False)
    response.set_cookie(security.PRELOGIN_COOKIE, token, httponly=True, samesite="strict",
                        secure=is_https(request), max_age=900)
    return response


@app.post("/login")
async def login(request: Request, username: str = Form(""), password: str = Form(""), prelogin: str = Form(""),
                remember: str = Form("")):
    ip = ip_of(request)

    def fail(message: str) -> HTMLResponse:
        token = security.prelogin_token(settings.secret_key)
        response = render(request, "login.html", status=400, prelogin=token, error=message,
                          remember_days=security.REMEMBER_DAYS, remember=remember == "1")
        response.set_cookie(security.PRELOGIN_COOKIE, token, httponly=True, samesite="strict",
                            secure=is_https(request), max_age=900)
        return response

    if not security.prelogin_valid(settings.secret_key, request.cookies.get(security.PRELOGIN_COOKIE), prelogin):
        return fail("Das Formular ist abgelaufen. Versuch es noch einmal.")
    if throttle.ip_blocked(ip):
        audit.record("login", result="blocked", username=username[:64], ip=ip, detail="zu viele Versuche (IP)")
        return fail("Zu viele Anmeldeversuche. Warte ein paar Minuten.")

    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone()

    now = db.utcnow()
    # Kontosperre gilt pro Konto und IP: Fehlversuche eines Fremden sperren den Besitzer nicht aus
    if row is not None and throttle.account_locked(row["id"], ip, row["password_hash"]):
        security.verify_password(None, password)
        throttle.record_failure(ip)
        audit.record("login", result="blocked", user_id=row["id"], username=row["username"], ip=ip, detail="Konto gesperrt")
        return fail("Anmeldung fehlgeschlagen.")

    ok = security.verify_password(row["password_hash"] if row else None, password)
    if not ok or row is None or not row["is_active"]:
        throttle.record_failure(ip)
        if row is not None:
            throttle.account_failure(row["id"], ip, row["password_hash"])
        audit.record("login", result="failed", user_id=row["id"] if row else None,
                     username=username[:64], ip=ip)
        return fail("Anmeldung fehlgeschlagen.")

    throttle.account_success(row["id"], ip)
    with db.connect() as con:
        con.execute("UPDATE users SET failed_logins = 0, locked_until = NULL, last_login_at = ? WHERE id = ?",
                    (now, row["id"]))
    stay = remember == "1"
    token, _ = security.create_session(row["id"], ip, request.headers.get("user-agent", ""), remember=stay)
    audit.record("login", user_id=row["id"], username=row["username"], ip=ip,
                 detail="angemeldet bleiben" if stay else None)
    response = RedirectResponse("/", status_code=303)
    # Without "stay signed in" a browser-session cookie: the login ends with the browser (server side after a day)
    response.set_cookie(security.SESSION_COOKIE, token, httponly=True, samesite="lax",
                        secure=is_https(request), max_age=security.REMEMBER_DAYS * 86400 if stay else None)
    response.delete_cookie(security.PRELOGIN_COOKIE)
    return response


@app.get("/theme/{key}")
async def switch_theme(request: Request, key: str, next: str = "/"):
    """Theme umschalten (Kopfzeile), im Konto gespeichert."""
    user = current_user(request)
    target = next if next.startswith("/") and not next.startswith("//") and "\\" not in next else "/"
    chosen = themes.valid(key)
    if chosen and chosen != user.theme:
        with db.connect() as con:
            con.execute("UPDATE users SET theme = ? WHERE id = ?", (chosen, user.id))
        audit.record("theme.update", user_id=user.id, username=user.username, ip=ip_of(request), detail=chosen)
    return RedirectResponse(target, status_code=303)


@app.get("/view/{mode}")
async def switch_view(request: Request, mode: str, next: str = "/"):
    """Einfache oder vollständige Ansicht umschalten (Kopfzeile), im Konto gespeichert."""
    user = current_user(request)
    target = next if next.startswith("/") and not next.startswith("//") and "\\" not in next else "/"
    if view_locked(user):
        return RedirectResponse(target, status_code=303)
    if mode in VIEW_MODES and mode != user.view_mode:
        with db.connect() as con:
            con.execute("UPDATE users SET view_mode = ? WHERE id = ?", (mode, user.id))
        audit.record("view.update", user_id=user.id, username=user.username, ip=ip_of(request), detail=mode)
    return RedirectResponse(target, status_code=303)


@app.get("/lang/{code}")
async def switch_language(request: Request, code: str, next: str = "/"):
    """Switch language. Signed in: stored in the account only; otherwise in the cookie for the login page."""
    lang = i18n.valid(code)
    target = next if next.startswith("/") and not next.startswith("//") and "\\" not in next else "/"
    response = RedirectResponse(target, status_code=303)
    if lang is None:
        return response
    row = security.load_session(request.cookies.get(security.SESSION_COOKIE), settings)
    if row is not None:
        with db.connect() as con:
            con.execute("UPDATE users SET language = ? WHERE id = ?", (lang, row["user_id"]))
    else:
        response.set_cookie(LANG_COOKIE, lang, max_age=365 * 24 * 3600, httponly=True, samesite="lax",
                            secure=is_https(request))
    return response


@app.post("/logout")
async def logout(request: Request):
    user = current_user(request)
    await check_csrf(request)
    security.delete_session(request.cookies.get(security.SESSION_COOKIE))
    audit.record("logout", user_id=user.id, username=user.username, ip=ip_of(request))
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(security.SESSION_COOKIE)
    return response


# -- Eigenes Konto ------------------------------------------------------------

def account_sessions(request: Request, user: UserContext) -> list[dict]:
    """Signed-in devices of the user, this device first, then by last use."""
    current = security.session_id(request.cookies.get(security.SESSION_COOKIE))
    with db.connect() as con:
        rows = con.execute("SELECT token_hash, created_at, last_seen, ip, user_agent, remember FROM sessions"
                           " WHERE user_id = ? ORDER BY last_seen DESC", (user.id,)).fetchall()
    devices = [{"id": r["token_hash"], "device": security.device_name(r["user_agent"]), "ip": r["ip"] or "",
                "created": fmt_dt(r["created_at"], settings.timezone), "seen": fmt_dt(r["last_seen"], settings.timezone),
                "remember": bool(r["remember"]), "current": r["token_hash"] == current} for r in rows]
    return sorted(devices, key=lambda d: not d["current"])


def account_context(user: UserContext, request: Request) -> dict:
    with db.connect() as con:
        me = con.execute("SELECT email, email_verified, notify_email, notify_events, no_email FROM users WHERE id = ?",
                         (user.id,)).fetchone()
        pending = con.execute("SELECT email FROM tokens WHERE purpose = 'verify' AND user_id = ? AND expires_at > ?",
                              (user.id, db.utcnow())).fetchone()
    return {"themes": themes.THEMES, "me": me, "pending_email": pending["email"] if pending else None,
            "devices": account_sessions(request, user), "remember_days": security.REMEMBER_DAYS,
            "remember_idle_days": security.REMEMBER_IDLE_DAYS,
            "mail_ready": mailer.load_config(vault).ready, "events": notify.events_for(user.is_owner), "audit_days": retention.audit_days(),
            "my_events": set((me["notify_events"] if me["notify_events"] is not None else ",".join(notify.EVENTS)).split(","))}


@app.get("/account", response_class=HTMLResponse)
async def account(request: Request):
    user = current_user(request)
    return render(request, "account.html", error=None, **account_context(user, request))


@app.post("/account/theme")
async def account_theme(request: Request, theme: str = Form("")):
    user = current_user(request)
    await check_csrf(request)
    chosen = themes.valid(theme)
    if chosen is None:
        return back("/account", "Unbekanntes Theme")
    with db.connect() as con:
        con.execute("UPDATE users SET theme = ? WHERE id = ?", (chosen, user.id))
    audit.record("theme.update", user_id=user.id, username=user.username, ip=ip_of(request), detail=chosen)
    name = next(t["name"] for t in themes.THEMES if t["key"] == chosen)
    return back("/account", i18n.t("Theme „{name}“ aktiviert", name=i18n.t(name)))


@app.post("/account/language")
async def account_language(request: Request, language: str = Form("")):
    user = current_user(request)
    await check_csrf(request)
    chosen = i18n.valid(language)
    if chosen is None:
        return back("/account", "Unbekannte Sprache")
    with db.connect() as con:
        con.execute("UPDATE users SET language = ? WHERE id = ?", (chosen, user.id))
    i18n.set_language(chosen)
    return back("/account", i18n.t("Sprache: {name}", name=i18n.LANGUAGES[chosen]))


@app.post("/account/sessions/{session_id}/revoke")
async def account_session_revoke(request: Request, session_id: str):
    user = current_user(request)
    await check_csrf(request)
    with db.connect() as con:
        row = con.execute("SELECT user_agent FROM sessions WHERE token_hash = ? AND user_id = ?",
                          (session_id, user.id)).fetchone()
        if row is None:
            return back("/account#geraete", "Diese Anmeldung gibt es nicht mehr")
        con.execute("DELETE FROM sessions WHERE token_hash = ? AND user_id = ?", (session_id, user.id))
    audit.record("session.revoke", user_id=user.id, username=user.username, ip=ip_of(request),
                 detail=security.device_name(row["user_agent"]) or "unbekanntes Gerät")
    if session_id == security.session_id(request.cookies.get(security.SESSION_COOKIE)):
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(security.SESSION_COOKIE)
        return response
    return back("/account#geraete", "Gerät abgemeldet")


@app.post("/account/sessions/revoke-others")
async def account_session_revoke_others(request: Request):
    user = current_user(request)
    await check_csrf(request)
    current = security.session_id(request.cookies.get(security.SESSION_COOKIE))
    with db.connect() as con:
        n = con.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", (user.id, current)).rowcount
    audit.record("session.revoke", user_id=user.id, username=user.username, ip=ip_of(request),
                 detail=f"alle anderen ({n})")
    return back("/account#geraete", i18n.t("{n} andere Geräte abgemeldet", n=n))


@app.post("/account/password")
async def account_password(request: Request, current: str = Form(""), new: str = Form(""), repeat: str = Form("")):
    user = current_user(request)
    await check_csrf(request)
    with db.connect() as con:
        row = con.execute("SELECT password_hash FROM users WHERE id = ?", (user.id,)).fetchone()
    if not security.verify_password(row["password_hash"], current):
        return render(request, "account.html", status=400, **account_context(user, request), error="Das aktuelle Passwort stimmt nicht.")
    if new != repeat:
        return render(request, "account.html", status=400, **account_context(user, request), error="Die neuen Passwörter stimmen nicht überein.")
    problem = security.password_message(new, user.username)
    if problem:
        return render(request, "account.html", status=400, **account_context(user, request), error=problem)
    with db.connect() as con:
        con.execute("UPDATE users SET password_hash = ? WHERE id = ?", (security.hash_password(new), user.id))
    security.delete_user_sessions(user.id)
    audit.record("password.change", user_id=user.id, username=user.username, ip=ip_of(request))
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(security.SESSION_COOKIE)
    return response
