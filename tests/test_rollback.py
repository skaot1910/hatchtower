"""Back to the previous version (System → Updates, hatchtower rollback).

- The card only offers a rollback if install.sh kept the previous version (rollback.env).
- If the update changed the database schema, the page warns that the backup from before the update comes back.
- Starting needs an owner, the confirmation and the update helper; the request file only says "rollback".
"""
from urllib.parse import unquote

from hatchtower import db, updates


def setup_rollback(monkeypatch, tmp_path, version="0.43.1", schema=None, helper=True):
    status = tmp_path / "update-status"
    status.mkdir(exist_ok=True)
    monkeypatch.setattr(updates, "STATUS_DIR", status)
    monkeypatch.setattr(updates, "helper_installed", lambda: helper)
    if schema is None:
        with db.connect() as con:
            schema = con.execute("PRAGMA user_version").fetchone()[0]
    (status / "rollback.env").write_text(f"version={version}\nschema={schema}\n"
                                         "backup=/var/backups/hatchtower/vor-update-x.db\n"
                                         "replaced=2026-12-20T10:00:00+00:00\n")
    return status


def test_info_nur_mit_gueltiger_datei(monkeypatch, tmp_path):
    monkeypatch.setattr(updates, "STATUS_DIR", tmp_path)
    assert updates.rollback_info(5) is None
    (tmp_path / "rollback.env").write_text("version=kaputt; rm -rf /\nschema=3\n")
    assert updates.rollback_info(5) is None
    (tmp_path / "rollback.env").write_text(f"version={updates.__version__}\nschema=3\n")
    assert updates.rollback_info(5) is None                         # nothing to go back to
    (tmp_path / "rollback.env").write_text("version=0.40.0-pre.1\nschema=3\n")
    info = updates.rollback_info(5)
    assert info["version"] == "0.40.0-pre.1" and info["restore"] and info["prerelease"]
    assert updates.rollback_info(3)["restore"] is False


def test_seite_zeigt_angebot_und_warnung(world, monkeypatch, tmp_path):
    owner = world.client(world.ids["olga"])
    assert "Es ist keine vorherige Version gespeichert" in owner.get("/admin/updates").text
    setup_rollback(monkeypatch, tmp_path)
    page = owner.get("/admin/updates").text
    assert "Auf 0.43.1 zurückgehen" in page and "Die Datenbank bleibt, wie sie ist" in page
    setup_rollback(monkeypatch, tmp_path, schema=0)
    assert "Sicherung von vor dem Update eingespielt" in owner.get("/admin/updates").text


def test_starten_braucht_bestaetigung(world, monkeypatch, tmp_path):
    setup_rollback(monkeypatch, tmp_path)
    owner = world.client(world.ids["olga"])
    r = owner.post("/admin/system/rollback", data={"csrf": owner.csrf}, follow_redirects=False)
    assert "bestätige" in unquote(r.headers["location"])
    assert not (tmp_path / "update.request").exists()
    r = owner.post("/admin/system/rollback", data={"csrf": owner.csrf, "confirm": "1"}, follow_redirects=False)
    assert r.headers["location"] == "/admin/system/update"
    assert (tmp_path / "update.request").read_text().strip() == "rollback"
    assert updates.read_state(tmp_path)["kind"] == "rollback"
    assert "zur vorherigen Version zurück" in owner.get("/admin/system/update").text
    with db.connect() as con:
        detail = con.execute("SELECT detail FROM audit_log WHERE action = 'system.rollback_start'").fetchone()[0]
    assert "0.43.1" in detail


def test_ohne_vorherige_version_oder_helfer_nichts(world, monkeypatch, tmp_path):
    owner = world.client(world.ids["olga"])
    monkeypatch.setattr(updates, "STATUS_DIR", tmp_path / "leer")
    r = owner.post("/admin/system/rollback", data={"csrf": owner.csrf, "confirm": "1"}, follow_redirects=False)
    assert "keine vorherige Version" in unquote(r.headers["location"])
    setup_rollback(monkeypatch, tmp_path, helper=False)
    r = owner.post("/admin/system/rollback", data={"csrf": owner.csrf, "confirm": "1"}, follow_redirects=False)
    assert "keine vorherige Version" in unquote(r.headers["location"])
    assert not (tmp_path / "update.request").exists()
