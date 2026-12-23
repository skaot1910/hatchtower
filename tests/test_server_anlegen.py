"""Guided server creation and what follows it.

- The start page lists games as tiles; without the admin key it says how to add it.
- The guided form picks node, port and size; errors keep everything entered and name the field.
- After creating: a waiting page, then the server page with "So verbindest du dich"; while the panel installs,
  starting is blocked. Hatchtower accepts the EULA and starts the server once the installation is done.
"""
import asyncio
from urllib.parse import unquote

from hatchtower import db, installwatch, main


def post(world, uid, path, data):
    c = world.client(uid)
    return c.post(path, data={"csrf": c.csrf, **data}, follow_redirects=False)


GUIDED = {"mode": "guided", "egg": "5", "name": "Freunde", "size": "klein", "var__GAME": "demo", "start": "1"}


def test_spiele_als_kacheln(world):
    page = world.client(world.ids["olga"]).get("/admin/servers/new").text
    assert "1. Spiel wählen" in page and 'href="/admin/servers/new?egg=5"' in page and "Expertenmodus" in page


def test_ohne_admin_key_mit_weg_zum_key(world, monkeypatch):
    monkeypatch.setattr(main.settings, "admin_key", "")
    page = world.client(world.ids["olga"]).get("/admin/servers/new?egg=5").text
    assert "Admin-Key hinterlegen" in page and "Name des Servers" not in page


def test_formular_waehlt_port_und_groesse(world):
    page = world.client(world.ids["olga"]).get("/admin/servers/new?egg=5").text
    assert "Name des Servers" in page and 'value="mittel" checked' in page
    assert '<option value="12" selected>' in page                                      # the only free port


def test_fehler_behalten_eingaben(world):
    r = post(world, world.ids["olga"], "/admin/servers/new", {**GUIDED, "name": "", "var__GAME": "x" * 25})
    assert r.status_code == 422 and world.ptero.writes == []
    assert "Bitte gib dem Server einen Namen." in r.text and "Höchstens 20 Zeichen." in r.text
    assert 'value="klein" checked' in r.text and "x" * 25 in r.text


def test_anlegen_geführt(world):
    r = post(world, world.ids["olga"], "/admin/servers/new", GUIDED)
    assert r.headers["location"] == "/admin/servers/new/done?ident=srv-new"
    method, path, _, body = world.ptero.writes[0]
    assert (method, path) == ("POST", "/api/application/servers")
    assert body["allocation"] == {"default": 12, "additional": []} and body["environment"] == {"GAME": "demo"}
    assert body["limits"]["memory"] == 2048 and body["feature_limits"]["backups"] == 2
    assert body["docker_image"] == "img:1" and body["start_on_completion"] is True
    assert installwatch.pending("srv-new") is None         # no EULA: the panel starts it itself


def test_vergebenes_limit_der_node_sperrt_nicht(world, monkeypatch):
    async def full(node_id):
        return {"memory": 32768, "disk": 409600, "memory_used": 49152, "disk_used": 512000}
    monkeypatch.setattr(world.ptero, "node_capacity", full)
    page = world.client(world.ids["olga"]).get("/admin/servers/new?egg=5").text
    assert "48 GB von 32 GB RAM, 500 GB von 400 GB Speicher" in page and "nicht der echte Verbrauch" in page
    assert "über dem Limit der Node" in page and "0 MB" not in page
    r = post(world, world.ids["olga"], "/admin/servers/new", GUIDED)
    assert r.headers["location"] == "/admin/servers/new/done?ident=srv-new"
    assert world.ptero.writes[0][1] == "/api/application/servers"


def test_warten_dann_serverseite(world):
    owner = world.client(world.ids["olga"])
    r = owner.get("/admin/servers/new/done?ident=srv-neu", follow_redirects=False)
    assert r.status_code == 200 and "Server angelegt" in r.text
    r = owner.get("/admin/servers/new/done?ident=srv-a", follow_redirects=False)
    assert r.headers["location"] == "/servers/srv-a?neu=1"
    page = owner.get("/servers/srv-a?neu=1").text
    assert "So verbindest du dich" in page and "Backups einrichten" in page


def test_waehrend_der_installation_kein_start(world):
    with db.connect() as con:
        con.execute("UPDATE servers SET install_state = 'installing' WHERE identifier = 'srv-a'")
    owner = world.client(world.ids["olga"])
    page = owner.get("/servers/srv-a").text
    assert "Wird installiert" in page and "wird installiert" in page and "So verbindest du dich" in page
    r = owner.post("/api/servers/srv-a/power", json={"signal": "start"}, headers={"X-CSRF-Token": owner.csrf})
    assert r.status_code == 409 and "installiert" in r.json()["error"]
    assert world.ptero.writes == []
    # Overview: the row keeps its buttons (hidden by state in the CSS) and its checkbox, but cannot be selected
    page = owner.get("/").text
    row = page.split('data-ident="srv-a"')[1].split("</article>")[0]
    assert 'data-state="installing"' in row and 'data-power="start"' in row
    assert 'data-bulk="srv-a" disabled' in row and 'data-filter="installing"' in page


def test_eula_akzeptieren(world):
    r = post(world, world.ids["olga"], "/servers/srv-a/eula", {})
    assert "EULA akzeptiert" in unquote(r.headers["location"])
    writes = [(m, p) for m, p, *_ in world.ptero.writes]
    assert ("POST", "/api/client/servers/srv-a/power") in writes


def test_nach_installation_eula_und_start(world):
    installwatch.add("srv-a", True, True, world.ids["olga"], "olga")
    with db.connect() as con:
        con.execute("UPDATE servers SET install_state = 'installing', synced_at = '2999-01-01T00:00:00+00:00'"
                    " WHERE identifier = 'srv-a'")
    watcher = installwatch.InstallWatcher(main.app.state)
    asyncio.run(watcher.run_once())
    assert world.ptero.writes == [] and installwatch.pending("srv-a")                 # still installing
    with db.connect() as con:
        con.execute("UPDATE servers SET install_state = '' WHERE identifier = 'srv-a'")
    asyncio.run(watcher.run_once())
    writes = [(m, p) for m, p, *_ in world.ptero.writes]
    assert writes[-1] == ("POST", "/api/client/servers/srv-a/power") and len(writes) == 2
    assert installwatch.pending("srv-a") is None


def test_ports_anlegen_fuehrt_zurueck(world):
    r = post(world, world.ids["olga"], "/admin/ports", {"node": "1", "ip": "10.0.0.1", "ports": "25565",
                                                        "next": "/admin/servers/new?egg=5&node=1"})
    assert r.headers["location"].startswith("/admin/servers/new?egg=5&node=1")
    r = post(world, world.ids["olga"], "/admin/ports", {"node": "1", "ip": "10.0.0.1", "ports": "25566",
                                                        "next": "https://example.com/"})
    assert r.headers["location"].startswith("/admin/ports?node=1")


def test_erste_schritte_fuer_owner(world):
    owner = world.client(world.ids["olga"])
    page = owner.get("/").text
    assert "Erste Schritte" in page and 'href="/admin/network">' in page
    r = post(world, world.ids["olga"], "/dashboard/first-steps/hide", {})
    assert "ausgeblendet" in unquote(r.headers["location"])
    assert "Erste Schritte" not in owner.get("/").text


def test_einstellungsdateien_markiert(world, monkeypatch):
    async def listing(ident, directory):
        return [{"name": n, "is_file": True, "size": 10, "modified_at": None, "mimetype": "text/plain"}
                for n in ("server.properties", "latest.log")]
    monkeypatch.setattr(world.ptero, "list_files", listing)
    page = world.client(world.ids["olga"]).get("/servers/srv-a/files").text
    assert "Hier stellst du den Server ein:" in page and "Haupteinstellungen von Minecraft" in page
    assert page.count('class="tag tag-config"') == 1


def test_begriffe_und_fragezeichen(world):
    owner = world.client(world.ids["olga"])
    assert 'id="egg"' in owner.get("/glossar").text
    assert 'class="glossary"' in owner.get("/admin/servers/new?egg=5").text


def test_ohne_eggs_fuehrt_die_seite_zu_spiel_hinzufuegen(world, monkeypatch):
    """A fresh panel has no egg at all: the page must not end up empty but lead to "Add a game"."""
    async def no_eggs():
        return []
    monkeypatch.setattr(world.ptero, "admin_eggs", no_eggs)
    page = world.client(world.ids["olga"]).get("/admin/servers/new").text
    assert "Noch kein Spiel im Panel" in page and 'href="/admin/eggs"' in page


def test_erste_ports_auf_der_ip_der_node(world, monkeypatch):
    """Without any port on the node yet, the button creates them on the node's own IP, not on 0.0.0.0."""
    from hatchtower import routes_admin
    assert routes_admin.bind_address("192.168.178.166") == ("192.168.178.166", "")
    assert routes_admin.bind_address("node.example.com") == ("0.0.0.0", "node.example.com")

    async def nodes():
        return [{"id": "1", "name": "Node 1", "fqdn": "10.0.0.9"}]

    async def no_ports(node):
        return []
    monkeypatch.setattr(world.ptero, "admin_nodes", nodes)
    monkeypatch.setattr(world.ptero, "node_allocations", no_ports)
    page = world.client(world.ids["olga"]).get("/admin/servers/new?egg=5").text
    assert 'name="ip" value="10.0.0.9"' in page


def test_eigene_groesse_in_gb(world):
    """Next to small/medium/large: RAM and disk in GB and CPU cores typed in by hand (comma or point)."""
    page = world.client(world.ids["olga"]).get("/admin/servers/new?egg=5").text
    assert 'value="eigene"' in page and 'name="custom_ram"' in page
    r = post(world, world.ids["olga"], "/admin/servers/new",
             {**GUIDED, "size": "eigene", "custom_ram": "3,5", "custom_disk": "25", "custom_cpu": "1.5"})
    assert r.headers["location"].startswith("/admin/servers/new/done")
    body = world.ptero.writes[0][3]
    assert (body["limits"]["memory"], body["limits"]["disk"], body["limits"]["cpu"]) == (3584, 25600, 150)
    r = post(world, world.ids["olga"], "/admin/servers/new", {**GUIDED, "size": "eigene", "custom_ram": "viel"})
    assert r.status_code == 422 and "nur Zahlen" in r.text


def test_vorhandene_ports_werden_nicht_noch_einmal_angelegt(world):
    r = post(world, world.ids["olga"], "/admin/ports", {"node": "1", "ip": "10.0.0.1", "ports": "25570",
                                                        "next": "/admin/servers/new?egg=5&node=1"})
    assert "gibt es im Panel schon" in unquote(r.headers["location"]) and world.ptero.writes == []
