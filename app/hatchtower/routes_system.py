"""Branding, system, updates and appearance (owner).

Imported at the end of main.py; uses its app and helpers."""
from __future__ import annotations


import asyncio

from fastapi import File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, Response

from . import (__version__, audit, db, i18n, logos,
               setup, themes, updates)
from .ptero import PteroClient, PteroError
from .views import fmt_dt
from .main import (BRAND_LOGOS, DISCORD_RE, VIEW_MODES, app, apply_connection, back, check_csrf, fail, ip_of, load_brand,
                   record_finished_update, render, require_owner, settings, vault)


@app.get("/branding/{filename}")
async def branding_file(filename: str):
    """Logos des Managers, auch ohne Anmeldung (Login-Seite). Nur die aktuell eingestellten Dateien."""
    brand = load_brand()
    if filename != brand["logo_login"]:
        return Response(status_code=404)
    path = settings.logo_dir / filename
    if not path.is_file():
        return Response(status_code=404)
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "public, max-age=86400"})


@app.post("/admin/branding")
async def admin_branding_save(request: Request, brand_name: str = Form(""), show_name: str = Form(""),
                              default_theme: str = Form(""), discord: str = Form(""),
                              default_view: str = Form("")):
    owner = require_owner(request)
    await check_csrf(request)
    name = " ".join(brand_name.split())
    if len(name) > 40:
        return fail("/admin/appearance", "Name: höchstens 40 Zeichen")
    old = load_brand()
    db.set_setting("brand_name", name, owner.id)
    db.set_setting("brand_show_name", "1" if show_name else "0", owner.id)
    if themes.valid(default_theme):
        db.set_setting("default_theme", default_theme, owner.id)
    if default_view in VIEW_MODES:
        db.set_setting("default_view", default_view, owner.id)
    discord = discord.strip()
    if discord and not discord.startswith("http"):
        discord = "https://discord.gg/" + discord      # nur der Einladungscode eingegeben
    if discord and not DISCORD_RE.match(discord):
        return fail("/admin/appearance",
                    "Discord: bitte einen Einladungslink wie https://discord.gg/abc123 oder nur den Code eingeben")
    db.set_setting("community_discord", discord, owner.id)
    audit.record("settings.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"eigener_name": [old["custom"], name], "name_neben_logo": bool(show_name),
                         "standard_theme": default_theme, "standard_ansicht": default_view})
    return back("/admin/appearance", "Erscheinungsbild gespeichert")


@app.post("/admin/branding/logo/{kind}")
async def admin_branding_logo(request: Request, kind: str, logo: UploadFile = File(...)):
    owner = require_owner(request)
    await check_csrf(request)
    spec = BRAND_LOGOS.get(kind)
    if spec is None:
        return back("/admin/appearance")
    data = await logo.read(logos.MAX_UPLOAD_BYTES + 1)
    try:
        filename = logos.store_logo(data, settings.logo_dir, spec["box"])
    except logos.LogoError as exc:
        return fail("/admin/appearance", str(exc))
    old = db.get_setting(spec["key"])
    db.set_setting(spec["key"], filename, owner.id)
    logos.delete_logo(old, settings.logo_dir)
    audit.record("settings.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail=f"Logo {spec['label']} hochgeladen")
    return back("/admin/appearance", i18n.t("Logo für {ziel} gespeichert", ziel=i18n.t(spec["label"])))


@app.post("/admin/branding/logo/{kind}/delete")
async def admin_branding_logo_delete(request: Request, kind: str):
    owner = require_owner(request)
    await check_csrf(request)
    spec = BRAND_LOGOS.get(kind)
    if spec is None:
        return back("/admin/appearance")
    old = db.get_setting(spec["key"])
    db.set_setting(spec["key"], "", owner.id)
    logos.delete_logo(old, settings.logo_dir)
    audit.record("settings.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail=f"Logo {spec['label']} entfernt")
    return back("/admin/appearance", i18n.t("Logo für {ziel} entfernt", ziel=i18n.t(spec["label"])))


@app.get("/admin/system/support")
async def admin_support_report(request: Request, view: str = "", addresses: str = ""):
    """Support report as one text file (see support.py: nothing secret in it)."""
    owner = require_owner(request)
    from . import support
    text = await support.build(settings, vault, app.state, addresses=bool(addresses))
    audit.record("system.support", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"ansehen": bool(view), "adressen": bool(addresses)})
    disposition = "inline" if view else f'attachment; filename="{support.filename()}"'
    return Response(text, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": disposition, "Cache-Control": "no-store"})


@app.get("/admin/system", response_class=HTMLResponse)
async def admin_system(request: Request):
    require_owner(request)
    record_finished_update()
    ptero: PteroClient = app.state.ptero

    async def check(label: str, coro) -> dict:
        try:
            return {"label": label, "ok": True, "detail": await coro}
        except Exception as exc:
            return {"label": label, "ok": False, "detail": str(exc) or exc.__class__.__name__}

    async def app_api():
        nodes = await ptero.list_nodes()
        return i18n.t("{n} Node(s)", n=len(nodes)) + ": " + ", ".join(f"{n.get('name')} ({n.get('fqdn')})" for n in nodes)

    async def client_api():
        servers = await ptero.list_servers()
        if not servers:
            return i18n.t("keine Server")
        res = await ptero.resources(servers[0].identifier)
        return i18n.t("Status von „{name}“ lesbar: {state}", name=servers[0].name, state=res["state"])

    async def wings_nodes():
        try:
            return await setup.node_checks(ptero, settings.node_overrides) if settings.configured else []
        except PteroError:
            return []

    single = settings.panel.single_key
    # In parallel: with the panel down, each check would otherwise wait for its own connect timeout in turn
    app_check, client_check, node_list = await asyncio.gather(
        check("Admin-API (nur lesen)" if single else "Application-API (nur lesen)", app_api()),
        check("Server-API (nur lesen)" if single else "Client-API (nur lesen)", client_api()),
        wings_nodes())
    checks = [app_check, client_check]
    for n in node_list:
        checks.append({"label": f"Wings {n['name']}", "ok": n["daemon_ok"],
                       "detail": f"{n['host']}:{n['daemon_port']} " + i18n.t("erreichbar" if n["daemon_ok"] else "nicht erreichbar")})
    m = app.state.monitor
    return render(request, "admin_system.html", checks=checks, last_ok=fmt_dt(m.last_ok, settings.timezone),
                  wings_total=len(node_list), wings_ok=sum(1 for n in node_list if n["daemon_ok"]),
                  public_host=db.get_setting("public_host"),
                  last_sync=fmt_dt(m.last_sync, settings.timezone), last_error=m.last_error,
                  poll_every=round(m.poll_delay()), poll_throttled=m.poll_delay() > m.poll_interval,
                  rate_limit=ptero.rate[:2] if ptero.rate else None)


@app.get("/admin/updates", response_class=HTMLResponse)
async def admin_updates(request: Request):
    from .routes_extra import schema_version
    require_owner(request)
    record_finished_update()
    rollback = updates.rollback_info(schema_version())
    return render(request, "admin_updates.html",
                  upd=app.state.updates, upd_checked=fmt_dt(app.state.updates.checked_at, settings.timezone),
                  upd_cooldown=app.state.updates.cooldown_left(), upd_helper=updates.helper_installed(),
                  rollback=rollback, rollback_replaced=fmt_dt(rollback["replaced"], settings.timezone) if rollback else "",
                  upd_running=updates.read_state(settings.data_dir).get("state") in ("requested", "running"),
                  upd_notes=updates.notes_html(app.state.updates.notes) if app.state.updates.notes else "",
                  upd_published=fmt_dt(app.state.updates.published_at, settings.timezone) if app.state.updates.published_at else "",
                  installed_url=updates.release_url(app.state.updates.repo, __version__),
                  installed_pre=updates.is_prerelease(__version__),
                  changelog_url=updates.changelog_url(app.state.updates.repo))


@app.get("/admin/appearance", response_class=HTMLResponse)
async def admin_appearance(request: Request):
    require_owner(request)
    return render(request, "admin_appearance.html", themes=themes.THEMES,
                  default_theme=themes.valid(db.get_setting("default_theme")) or themes.DEFAULT,
                  default_view=db.get_setting("default_view", "full"),
                  default_language=i18n.valid(db.get_setting("default_language")) or i18n.DEFAULT,
                  timezones=setup.timezone_choices(), timezone=settings.timezone)


@app.post("/admin/appearance/locale")
async def admin_appearance_locale(request: Request, default_language: str = Form(""),
                                  timezone_: str = Form("", alias="timezone")):
    owner = require_owner(request)
    await check_csrf(request)
    zone = timezone_.strip()
    if not setup.valid_timezone(zone):
        return fail("/admin/appearance#sprache-zeit", "Bitte eine Zeitzone aus der Liste wählen")
    if i18n.valid(default_language):
        db.set_setting("default_language", default_language, owner.id)
    old_zone = settings.timezone
    setup.save_values({"timezone": zone}, vault, owner.id)
    await apply_connection()
    audit.record("settings.update", user_id=owner.id, username=owner.username, ip=ip_of(request),
                 detail={"standardsprache": default_language, "zeitzone": [old_zone, zone]})
    return back("/admin/appearance#sprache-zeit", "Sprache und Zeit gespeichert")
