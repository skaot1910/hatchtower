"""Add a game: the catalogue of ready-made eggs (pelican-eggs on GitHub), preview, import or download.

- Only files listed in the catalogue can be fetched.
- Pelican imports through the application API, Pterodactyl gets the file and the steps for its admin area.
"""
from urllib.parse import unquote

from hatchtower import eggcatalog, main


def post(world, uid, path, data):
    c = world.client(uid)
    return c.post(path, data={"csrf": c.csrf, **data}, follow_redirects=False)


REPO, PATH = "pelican-eggs/games-steamcmd", "enshrouded/egg-pterodactyl-enshrouded.json"


def test_katalog_aus_dateiliste():
    paths = ["enshrouded/README.md", "enshrouded/egg-enshrouded.yaml", "enshrouded/egg-pterodactyl-enshrouded.json",
             "enshrouded/enshrouded_server.json", "rust/vanilla/egg-rust.json", "rust/vanilla/egg-pterodactyl-rust.json",
             "palworld/egg-palworld.yaml", "palworld/egg-pterodactyl-palworld.json",
             "palworld/egg-pterodactyl-palworld-proton.json", "only_pelican/egg-x.yaml"]
    entries = {e.title: e for e in eggcatalog.build("pelican-eggs/games-steamcmd", "Steam-Spiele", paths)}
    assert set(entries) == {"Enshrouded", "Rust Vanilla", "Palworld", "Palworld Proton"}
    assert entries["Enshrouded"].pelican_path == "enshrouded/egg-enshrouded.yaml"
    assert entries["Rust Vanilla"].category == "Steam-Spiele · Rust"
    assert entries["Palworld Proton"].pelican_path == ""


def test_liste_und_vorschau(world):
    owner = world.client(world.ids["olga"])
    page = owner.get("/admin/eggs").text
    assert "Enshrouded" in page and "MIT-Lizenz" in page and "kann Eggs nicht über die API" in page
    page = owner.get(f"/admin/eggs/view?repo={REPO}&path={PATH}").text
    assert "eggs@example.test" in page and "Egg-Datei herunterladen" in page and "Import Egg" in page
    r = owner.get(f"/admin/eggs/view?repo={REPO}&path=../../etc/passwd", follow_redirects=False)
    assert "nicht (mehr) im Katalog" in unquote(r.headers["location"])


def test_download_fuer_pterodactyl(world):
    r = world.client(world.ids["olga"]).get(f"/admin/eggs/download?repo={REPO}&path={PATH}")
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and b"Enshrouded" in r.content


def test_import_nur_wo_das_panel_es_kann(world, monkeypatch):
    r = post(world, world.ids["olga"], "/admin/eggs/import", {"repo": REPO, "path": PATH})
    assert "nicht über die API" in unquote(r.headers["location"]) and world.ptero.writes == []
    monkeypatch.setattr(main.settings, "panel_type", "pelican")
    r = post(world, world.ids["olga"], "/admin/eggs/import", {"repo": REPO, "path": PATH})
    assert unquote(r.headers["location"]).startswith("/admin/servers/new") and "ist jetzt im Panel" in unquote(r.headers["location"])
    method, path, _, _ = world.ptero.writes[0]
    assert (method, path) == ("POST", "/api/application/eggs/import")


def test_neu_laden_hoechstens_alle_paar_minuten(world):
    r = post(world, world.ids["olga"], "/admin/eggs/refresh", {})
    assert "gerade erst neu geladen" in unquote(r.headers["location"])
