"""Main menu, overview with few and many servers, and the first setup: language, time zone, address, expired draft."""
from __future__ import annotations

import re

import pytest

from hatchtower import db, diagnose, i18n, main, setup
from hatchtower.config import DB_KEYS, _valid_tz

from conftest import PASSWORD

APP = "ptla_" + "a" * 43


def _owner(world):
    return world.client(world.ids["olga"])


def _menu(html: str) -> list[str]:
    nav = html[html.index('<nav class="nav"'):]
    return re.findall(r'<a href="([^"]+)"', nav[:nav.index("</nav>")])


def _tabs(html: str) -> list[str]:
    nav = html[html.index('<nav class="subnav"'):]
    return re.findall(r'<a href="([^"]+)"', nav[:nav.index("</nav>")])


# -- Menu ----------------------------------------------------------------------------------------

def test_menue_hat_server_nur_einmal(world):
    c = _owner(world)
    page = c.get("/").text
    assert _menu(page) == ["/", "/admin/automation", "/admin/backups/stored", "/admin/users", "/admin/appearance",
                           "/admin/system"]
    assert 'href="/admin/servers/new">' in page
    for path in ("/servers/srv-a", "/admin/servers/new"):
        assert '<a href="/" class="active"' in c.get(path).text, path
    r = c.get("/admin/servers")                       # former list of all servers
    assert r.status_code == 303 and r.headers["location"] == "/"


def test_menue_fuehrt_ohne_recht_auf_gespeicherte_backups_zu_den_jobs(world):
    c = world.client(world.user("gast", grants={"srv-a": {"backups.view"}}))
    assert _menu(c.get("/").text) == ["/", "/admin/backups"]


def test_reiter_der_verwaltung(world):
    c = _owner(world)
    assert _tabs(c.get("/admin/users").text) == ["/admin/users", "/admin/users/new", "/admin/groups"]
    system = _tabs(c.get("/admin/audit").text)
    assert "/admin/audit" in system and "/admin/network" in system and "/admin/ports" not in system
    assert re.search(r'href="/admin/connection" class="active"', c.get("/admin/ports").text)


def test_sprache_und_zeit_stehen_unter_allgemein(world):
    c = _owner(world)
    assert 'id="sprache-zeit"' in c.get("/admin/network").text and 'id="email-pflicht"' in c.get("/admin/mail").text
    assert 'id="sprache-zeit"' not in c.get("/admin/appearance").text
    r = c.post("/admin/appearance/locale", data={"csrf": c.csrf, "default_language": "de", "timezone": "Europe/Vienna"})
    assert r.headers["location"].startswith("/admin/network") and r.headers["location"].endswith("#sprache-zeit")


def test_wiederherstellungen_stehen_unter_den_gespeicherten_backups(world):
    c = _owner(world)
    assert "Letzte Wiederherstellungen" not in c.get("/admin/backups/stored").text
    with db.connect() as con:
        for n in range(7):
            con.execute("INSERT INTO backup_restores (identifier, server_name, job_name, mode, dest, status, started_at,"
                        " finished_at) VALUES ('srv-a', 'Server srv-a', ?, 'overwrite', '/', 'ok', ?, ?)", (f"Welt{n}", db.utcnow(), db.utcnow()))
    page = c.get("/admin/backups/stored").text
    assert "Welt6" in page and "Welt2" in page and "Welt1" not in page and 'href="/admin/backups/restores"' in page
    assert "Welt0" in c.get("/admin/backups/restores").text


# -- Overview ------------------------------------------------------------------------------------

def _more_servers(n: int) -> None:
    with db.connect() as con:
        for i in range(n):
            con.execute("INSERT INTO servers (identifier, ptero_id, uuid, name, egg, primary_ip, primary_port, present)"
                        " VALUES (?, ?, ?, ?, 'Valheim', '10.0.0.1', ?, 1)", (f"x-{i}", 900 + i, f"uuid-x{i}", f"Extra {i}", 26000 + i))


def test_suche_und_filter_erst_ab_einigen_servern(world):
    c = _owner(world)
    page = c.get("/").text
    for part in ('id="server-search"', 'id="sort-select"', 'id="status-filter"', 'id="bulk-all"'):
        assert part not in page, part
    assert 'data-bulk="srv-a"' in page and 'id="bulk-bar"' in page       # picking single servers still works
    _more_servers(7)
    page = c.get("/").text
    for part in ('id="server-search"', 'id="sort-select"', 'id="status-filter"', 'id="bulk-all"', 'data-game="Valheim"'):
        assert part in page, part


def test_einfache_ansicht_zeigt_das_spiel(world):
    uid = world.user("nina", grants={"srv-a": {"server.view"}})
    with db.connect() as con:
        con.execute("UPDATE users SET view_mode = 'simple' WHERE id = ?", (uid,))
    c = world.client(uid)
    page = c.get("/").text
    card = page.split('data-ident="srv-a"')[1].split("</article>")[0]
    assert "simple-card" in page and re.search(r'card-game">[^<]*Minecraft', card)
    assert "Minecraft" in c.get("/servers/srv-a").text


# -- First setup ---------------------------------------------------------------------------------

@pytest.mark.parametrize("given, expected", [
    ("panel.example.com", "https://panel.example.com"),
    ("192.168.1.10", "http://192.168.1.10"),
    ("192.168.1.10:8080/admin/api", "http://192.168.1.10:8080"),
    ("pelican.local", "http://pelican.local"),
    ("https://panel.example.com/admin/api?x=1", "https://panel.example.com"),
    ("http://panel.example.com/", "http://panel.example.com"),
    ("ftp://panel.example.com", "ftp://panel.example.com"),
    ("http://[abc", ""),
    ("", ""),
])
def test_adresse_wird_ergaenzt(given, expected):
    assert setup.tidy_url(given) == expected


def test_utc_heisst_utc():
    assert _valid_tz("Etc/UTC") == "UTC" and setup.valid_timezone(_valid_tz("Etc/UTC"))
    assert _valid_tz("Europe/Vienna") == "Europe/Vienna"


def test_erstes_konto_uebernimmt_sprache_und_zeitzone(world):
    with db.connect() as con:
        con.execute("DELETE FROM users")
    c, token = world.anonymous_with_prelogin()
    c.cookies.set(main.LANG_COOKIE, "en")
    r = c.post("/setup/owner", data={"token": setup.new_setup_token(), "username": "chef", "password": PASSWORD,
                                     "repeat": PASSWORD, "prelogin": token, "timezone": "America/New_York"})
    assert r.status_code == 303 and r.headers["location"] == "/setup?step=panel"
    with db.connect() as con:
        assert con.execute("SELECT language FROM users WHERE username = 'chef'").fetchone()[0] == "en"
    assert db.get_setting("default_language") == "en"
    assert db.get_setting(DB_KEYS["timezone"]) == "America/New_York"


def test_einladung_in_der_sprache_des_einladenden(world):
    owner = _owner(world)
    with db.connect() as con:
        con.execute("UPDATE users SET language = 'de' WHERE id = ?", (world.ids["olga"],))
    r = owner.post("/admin/users/invite", data={"csrf": owner.csrf, "days": "3", "uses": "1"})
    link = re.search(r'value="https?://[^"]*(/invite/[^"]+)"', r.text).group(1)
    assert '<html lang="de"' in world.client().get(link).text
    chosen = world.client()
    chosen.cookies.set(main.LANG_COOKIE, "en")
    assert '<html lang="en"' in chosen.get(link).text


@pytest.fixture
def first_setup(world, monkeypatch):
    """No panel connected yet, the check itself replaced."""
    async def fake(settings, c, **kw):
        report = diagnose.Report(panel_type=c.panel_type, url=c.url)
        report.add("app", diagnose.OK, diagnose.Msg("Gut"))
        return report
    monkeypatch.setattr(diagnose, "run", fake)
    for name in ("pterodactyl_url", "app_key", "client_key"):
        monkeypatch.setattr(main.settings, name, "")
    setup._drafts.clear()
    yield _owner(world)
    setup._drafts.clear()


def test_verfallener_entwurf_behaelt_panel_und_adresse(world, first_setup):
    c = first_setup
    c.post("/admin/connection/check", data={"csrf": c.csrf, "step": "panel", "panel_type": "pelican",
                                            "panel_url": "192.168.1.10/admin", "app_key": APP})
    assert "Verwendet wird http://192.168.1.10" in i18n.t(setup.draft_get(world.ids["olga"])["report"].checks[0].title)
    setup._drafts.clear()                               # 30 minutes later or after a restart
    r = c.post("/admin/connection/check", data={"csrf": c.csrf, "step": "client", "client_key": APP})
    assert r.headers["location"].startswith("/setup") and "verfallen" in r.headers["location"]
    page = c.get("/setup?step=panel").text
    assert 'value="http://192.168.1.10"' in page and re.search(r'value="pelican"[^>]*checked', page)
    assert APP not in page and APP not in str(db.get_setting(setup.DRAFT_PANEL_KEY))
    c.post("/admin/connection/discard", data={"csrf": c.csrf})
    assert setup.draft_start(world.ids["olga"], main.settings, main.vault)["url"] == ""


def test_letzter_schritt_nennt_das_naechste(world, monkeypatch):
    servers = {"n": 3}

    async def fake(settings, c, **kw):
        report = diagnose.Report(panel_type=c.panel_type, url=c.url)
        report.facts["servers"] = servers["n"]
        report.add("panel", diagnose.OK, diagnose.Msg("Gut"))
        return report
    monkeypatch.setattr(diagnose, "run", fake)
    c = _owner(world)
    page = c.get("/setup?step=done").text
    assert "zeigt 3 Server" in page and "Freund einladen" in page and "trotzdem speichern" not in page
    servers["n"] = 0
    page = c.get("/setup?step=done").text
    assert "Dort gibt es noch keinen Server" in page and "Freund einladen" not in page
