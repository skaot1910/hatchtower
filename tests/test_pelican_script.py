"""proxmox/pelican.sh sets up Hatchtower through its internal functions (no browser wizard). This keeps the part that
runs inside the container working when those functions change."""
from __future__ import annotations

import io
import json
import re

import pytest

from conftest import ROOT, PASSWORD
from hatchtower import db, diagnose, security, setup
from hatchtower.config import DB_KEYS

SCRIPT = (ROOT / "proxmox" / "pelican.sh").read_text(encoding="utf-8")
CONNECT = re.search(r"^part_connect\(\) \{ cat <<'PART'\n(.*?)^PART$", SCRIPT, re.S | re.M)[1]
APP_KEY, CLIENT_KEY = "papp_" + "a" * 43, "pacc_" + "b" * 43


@pytest.fixture
def connect(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_db_path", db._db_path)                 # put back after the test
    monkeypatch.setenv("HATCHTOWER_DATA_DIR", str(tmp_path))
    seen = {}

    async def run(settings, cand, **kw):
        seen.update(configured=settings.configured, mode=settings.manager_mode, admin=settings.admin_key)
        return diagnose.Report(panel_type=cand.panel.key, url=cand.url)

    monkeypatch.setattr(diagnose, "run", run)

    def start(**kw):
        data = {"url": "http://192.168.1.50", "app_key": APP_KEY, "client_key": CLIENT_KEY, "user": "chef",
                "password": PASSWORD, "test": False, "create": True} | kw
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(data)))
        with pytest.raises(SystemExit) as stop:
            exec(compile(CONNECT, "connect.py", "exec"), {"__name__": "__main__"})
        return stop.value.code, seen

    return start


def owner():
    with db.connect() as con:
        return con.execute("SELECT username, password_hash, role FROM users").fetchall()


def test_connects_without_the_wizard(connect):
    code, seen = connect()
    assert code == 0
    assert seen == {"configured": True, "mode": "read-write", "admin": APP_KEY}
    (row,) = owner()
    assert (row["username"], row["role"]) == ("chef", "owner") and security.verify_password(row["password_hash"], PASSWORD)
    assert not setup.is_open()
    assert APP_KEY not in db.get_setting(DB_KEYS["app_key"])         # stored encrypted only


def test_without_the_right_to_create_servers(connect):
    _, seen = connect(create=False)
    assert seen["admin"] == "" and setup.goal() == "control"


def test_weak_password_only_in_test_mode(connect):
    code, _ = connect(user="admin", password="admin")
    assert code not in (0, None) and not owner()
    code, _ = connect(user="admin", password="admin", test=True)
    assert code == 0 and security.verify_password(owner()[0]["password_hash"], "admin")
