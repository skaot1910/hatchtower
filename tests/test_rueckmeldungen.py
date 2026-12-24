"""What people see when something did not work, is locked or was chosen before: messages, hints and preselections."""
from __future__ import annotations

from urllib.parse import unquote

import pytest

from hatchtower import db, main, permissions, routes_servers, setup
from hatchtower.config import DB_KEYS

from conftest import PASSWORD


def _owner(world):
    return world.client(world.ids["olga"])


def _set(sql: str, *args) -> None:
    with db.connect() as con:
        con.execute(sql, args)


# -- Messages ------------------------------------------------------------------------------------

def test_fehler_sind_rot_und_erfolg_gruen(world):
    c = _owner(world)
    r = c.post("/admin/network", data={"csrf": c.csrf, "public_host": "http://falsch", "base_url": "",
                                       "trusted_proxies": ""})
    assert "err=" in r.headers["location"] and "ok=" not in r.headers["location"]
    page = c.get(r.headers["location"]).text
    assert 'role="alert" data-flash-error' in page and 'class="flash" role="status"' not in page
    r = c.post("/admin/network", data={"csrf": c.csrf, "public_host": "play.example.com", "base_url": "",
                                       "trusted_proxies": ""})
    assert "ok=" in r.headers["location"]
    assert "data-flash-error" not in c.get(r.headers["location"]).text


def test_unbekannte_adresse_zeigt_eine_seite(world):
    for c in (_owner(world), world.anonymous_with_prelogin()[0]):
        r = c.get("/gibt-es-nicht")
        assert r.status_code == 404 and "<h1>" in r.text and r.headers["content-type"].startswith("text/html")
    assert _owner(world).get("/api/gibt-es-nicht").json()["detail"] == "Not Found"


def test_nach_der_anmeldung_zurueck_zur_gewuenschten_seite(world):
    c, token = world.anonymous_with_prelogin()
    assert c.get("/admin/backups?jserver=srv-a").headers["location"] == "/login?next=%2Fadmin%2Fbackups%3Fjserver%3Dsrv-a"
    assert c.get("/account/export").headers["location"] == "/login"          # a download is no place to land
    assert 'name="next" value="/admin/users"' in c.get("/login?next=/admin/users").text
    for wanted, target in (("/admin/users", "/admin/users"), ("//evil.example", "/"), ("https://evil.example", "/"),
                           ("/\\evil.example", "/")):
        c, token = world.anonymous_with_prelogin()
        r = c.post("/login", data={"username": "olga", "password": PASSWORD, "prelogin": token, "next": wanted})
        assert r.status_code == 303 and r.headers["location"] == target, wanted


# -- Read-only mode and checklist ----------------------------------------------------------------

def test_nur_lesen_wird_erklaert(world):
    friend = world.user("nina", grants={"srv-a": {"server.view", "power.start"}})
    assert "Ändern ist für alle ausgeschaltet" not in _owner(world).get("/").text
    world.read_only()
    for path in ("/", "/servers/srv-a"):
        assert 'href="/admin/connection#modus">Modus ändern' in _owner(world).get(path).text
        page = world.client(friend).get(path).text
        assert "Ein Owner kann das umstellen" in page and "/admin/connection" not in page


def test_checkliste_trennt_modus_und_admin_key(world, monkeypatch):
    def steps() -> dict:
        return {s["href"]: s["done"] for s in routes_servers.first_steps([{}]) or []}
    _set("DELETE FROM backup_jobs")
    _set("DELETE FROM backup_targets")
    assert steps()["/admin/connection#modus"] is True and steps()["/admin/backups/targets"] is False
    # a direct download stores nothing and does not count
    _set("INSERT INTO backup_jobs (name, created_at) VALUES ('Direkt', '2026-01-01')")
    assert steps()["/admin/backups/targets"] is False
    _set("INSERT INTO backup_targets (id, name, kind, path, created_at) VALUES (77, 'P', 'local', '/mnt/x', '2026-01-01')")
    assert steps()["/admin/backups/new"] is False
    _set("INSERT INTO backup_jobs (name, target_id, created_at) VALUES ('Nachts', 77, '2026-01-01')")
    assert steps()["/admin/backups/new"] is True
    # everything else done: the optional admin key alone does not keep the list
    monkeypatch.setattr(routes_servers.settings, "admin_key", "")
    db.set_setting("public_host", "play.example.com", None)
    assert routes_servers.first_steps([{}]) is None


# -- Wizard: preselections -----------------------------------------------------------------------

def _checked(page: str, name: str) -> str:
    for part in page.split("<input ")[1:]:
        tag = part.split(">", 1)[0]
        if f'name="{name}"' in tag and " checked" in tag:
            return tag.split('value="')[1].split('"')[0]
    return ""


def test_zweck_empfiehlt_steuern_und_zeigt_danach_das_gespeicherte(world, monkeypatch):
    monkeypatch.setattr(main.settings, "admin_key", "")
    c = _owner(world)
    _set("DELETE FROM app_settings WHERE key = ?", setup.GOAL_KEY)
    assert _checked(c.get("/setup?step=goal").text, "goal") == "control"
    assert c.post("/setup/goal", data={"csrf": c.csrf, "goal": "?"}).headers["location"].startswith("/setup?step=goal")
    c.post("/setup/goal", data={"csrf": c.csrf, "goal": "view"})
    assert db.get_setting(DB_KEYS["mode"]) == "read-only" and _checked(c.get("/setup?step=goal").text, "goal") == "view"
    c.post("/setup/goal", data={"csrf": c.csrf, "goal": "create"})
    assert db.get_setting(DB_KEYS["mode"]) == "read-write"


def test_ansicht_fuer_freunde_zeigt_das_gespeicherte(world):
    c = _owner(world)
    setup.set_open(True)
    _set("DELETE FROM app_settings WHERE key = 'default_view'")
    assert _checked(c.get("/setup?step=friends").text, "default_view") == "simple"
    r = c.post("/setup/friends", data={"csrf": c.csrf, "public_host": "http://falsch", "default_view": "full"})
    assert r.headers["location"].startswith("/setup?step=friends") and db.get_setting("default_view") == ""
    c.post("/setup/friends", data={"csrf": c.csrf, "public_host": "play.example.com", "default_view": "full"})
    assert db.get_setting("public_host") == "play.example.com"
    assert _checked(c.get("/setup?step=friends").text, "default_view") == "full"


def test_meldung_nach_dem_starten_ist_uebersetzt(world):
    _set("UPDATE users SET language = 'en' WHERE id = ?", world.ids["olga"])
    c = _owner(world)
    for ident, signal, word in (("srv-a", "stop", "Stop for "), ("srv-b", "restart", "Restart for ")):
        r = c.post(f"/api/servers/{ident}/power", json={"signal": signal}, headers={"X-CSRF-Token": c.csrf})
        assert r.json().get("message", "").startswith(word), r.json()


# -- Preview, server page ------------------------------------------------------------------------

def test_vorschau_zeigt_ansicht_knoepfe_und_menue_der_person(world):
    uid = world.user("nina", grants={"srv-a": {"server.view", "power.start"}})
    _set("UPDATE users SET view_mode = 'simple' WHERE id = ?", uid)
    page = _owner(world).get(f"/?als={uid}").text
    assert "simple-card" in page and 'class="pbtn pbtn-start" disabled' in page
    assert 'href="/admin/system"' not in page and f'href="/admin/users/{uid}">Vorschau beenden' in page


def test_serverseite_fuehrt_zu_backups_zeitplaenen_und_einstellungen(world):
    c = _owner(world)
    page = c.get("/servers/srv-a").text
    for href in ("/servers/srv-a/files", "/admin/backups/stored?server=srv-a&amp;from=server",
                 "/admin/automation?server=srv-a&amp;from=server",
                 "/servers/srv-a/settings"):
        assert f'<a href="{href}">' in page, href
    assert 'aria-current="page">Dateien' in c.get("/servers/srv-a/files").text
    page = c.get("/admin/automation/new?server=srv-a").text
    assert 'value="srv-a" data-actions' in page and "selected" in page.split('value="srv-a"')[1].split(">")[0]
    assert 'href="/servers/srv-a">←' in c.get("/admin/automation?server=srv-a").text
    # someone who may only look gets only what is allowed
    friend = world.client(world.user("nina", grants={"srv-a": {"server.view"}}))
    page = friend.get("/servers/srv-a").text
    assert "/admin/backups" not in page and "/admin/automation" not in page and "/settings" not in page


@pytest.mark.parametrize(("state", "shown"), [("installing", True), ("failed", False)])
def test_verbindungskarte_nicht_bei_fehlgeschlagener_installation(world, state, shown):
    _set("UPDATE servers SET install_state = ? WHERE identifier = 'srv-a'", state)
    page = _owner(world).get("/servers/srv-a?neu=1").text
    assert ("So verbindest du dich" in page) is shown and f'data-install="{state}"' in page


def test_verbindungskarte_bleibt_bis_sie_erledigt_ist(world):
    c = _owner(world)
    assert "So verbindest du dich" not in c.get("/servers/srv-a").text
    _set("UPDATE servers SET review_pending = 1 WHERE identifier = 'srv-a'")
    assert "So verbindest du dich" in c.get("/servers/srv-a").text
    r = c.post("/admin/servers/srv-a/reviewed", data={"csrf": c.csrf, "next": "/servers/srv-a"})
    assert r.headers["location"] == "/servers/srv-a" and "So verbindest du dich" not in c.get("/servers/srv-a").text


# -- New backup job ------------------------------------------------------------------------------

def test_neuer_backup_job_mit_ziel_bekommt_zeitplan_und_aufbewahrung(world):
    c = _owner(world)
    _set("INSERT INTO backup_targets (id, name, kind, path, created_at) VALUES (78, 'Platte', 'local', '/mnt/x', '2026-01-01')")
    page = c.get("/admin/backups/new?server=srv-a").text
    select = page.split('name="target_id"')[1].split("</select>")[0]
    assert select.index('value="78"') < select.index('value=""')                 # the target comes first
    assert " checked" in page.split('name="servers" value="srv-a"')[1].split(">")[0]
    form = {"csrf": c.csrf, "name": "Nachts", "target_id": "78", "servers": "srv-a", "schedule": "1",
            "weekdays": list("0123456"), "time": "04:00", "keep_count": "7"}
    c.post("/admin/backups/jobs", data=form)
    with db.connect() as con:
        job = con.execute("SELECT * FROM backup_jobs WHERE name = 'Nachts'").fetchone()
    assert (job["target_id"], job["weekdays"], job["time"], job["keep_count"], job["enabled"]) == (78, "0123456", "04:00", 7, 1)
    # without a target nothing is stored, so there is nothing to schedule or keep
    c.post("/admin/backups/jobs", data={**form, "name": "Direkt", "target_id": ""})
    with db.connect() as con:
        job = con.execute("SELECT * FROM backup_jobs WHERE name = 'Direkt'").fetchone()
    assert (job["target_id"], job["weekdays"], job["time"], job["keep_count"]) == (None, "", None, None)
    r = c.post("/admin/backups/jobs", data={**form, "name": "Falsch", "time": "25:99", "weekdays": []})
    assert "mindestens einen Wochentag" in unquote(r.headers["location"]) and "err=" in r.headers["location"]


def test_leeres_backup_ist_als_leer_erkennbar(world):
    _set("INSERT INTO backup_runs (id, batch, job_name, identifier, server_name, kind, status, file, files, size, verified_at,"
         " verify_ok, queued_at, finished_at) VALUES (901, 'b', 'Nachts', 'srv-a', 'A', 'target', 'partial', 'x.zip', 0, 211,"
         " '2026-01-01T00:00:00+00:00', 1, '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')")
    page = _owner(world).get("/admin/backups/stored?server=srv-a").text
    assert ">leer</span>" in page and "/admin/backups/runs/901/restore" not in page


def test_statusseite_nennt_die_zahl_der_tage(world):
    db.set_setting("status_enabled", "1", None)
    db.set_setting("status_fields", "name,status,uptime", None)
    _set("INSERT OR IGNORE INTO server_meta (identifier) VALUES ('srv-a')")
    _set("UPDATE server_meta SET on_status = 1 WHERE identifier = 'srv-a'")
    assert "30 days" in _owner(world).get("/status").text or "30 Tage" in _owner(world).get("/status").text


def test_rechte_editor_meldet_ungespeichertes(world):
    uid = world.user("nina", grants={"srv-a": {"server.view"}})
    assert 'class="save-bar"' in _owner(world).get(f"/admin/users/{uid}").text
    assert permissions.load_grants(uid)["srv-a"] == {"server.view"}
