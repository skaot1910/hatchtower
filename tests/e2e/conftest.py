"""End-to-end tests: a real browser (Playwright) against a running Hatchtower.

Without further settings Hatchtower is started against tests/e2e/fakepanel.py, each with a throw-away data folder.
To test a real installation instead (e.g. one attached to a Pelican or Calagopus test panel):

    E2E_BASE_URL=http://127.0.0.1:8800 E2E_USER=... E2E_PASSWORD=... [E2E_SERVER=<identifier>] \
        HATCHTOWER_E2E=1 pytest tests/e2e -q

Without E2E_SERVER the first server on the overview is used.

On a real installation the tests only start/stop E2E_SERVER when E2E_POWER=1, and they create and delete a file
named e2e-*.txt in its top folder.
"""
from __future__ import annotations

import os
import secrets
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest

playwright_api = pytest.importorskip("playwright.sync_api")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OWNER_PASSWORD = "E2e-Owner-Passwort-" + secrets.token_hex(4)
FRIEND_PASSWORD = "E2e-Freund-Passwort-" + secrets.token_hex(4)

SEED = r"""
import os, sys
from pathlib import Path
from hatchtower import db, permissions, security, setup
db.init(Path(os.environ["HATCHTOWER_DATA_DIR"]) / "hatchtower.db")
vault = security.Vault(os.environ["HATCHTOWER_DATA_KEY"])
setup.save_values({"panel_type": "pterodactyl", "panel_url": sys.argv[1], "app_key": sys.argv[2],
                   "client_key": sys.argv[3], "mode": "read-write"}, vault, None)
with db.connect() as con:
    con.execute("INSERT INTO users (username, password_hash, role, created_at) VALUES ('e2e-owner', ?, 'owner', ?)",
                (security.hash_password(sys.argv[4]), db.utcnow()))
    friend = con.execute("INSERT INTO users (username, password_hash, role, created_at) VALUES ('e2e-friend', ?, 'user', ?)",
                         (security.hash_password(sys.argv[5]), db.utcnow())).lastrowid
permissions.save_assignments(friend, {"e2eval01": {"mode": "custom", "group_id": None,
    "keys": {"server.view", "server.password", "power.start", "power.restart"}}})
"""


@dataclass
class Target:
    url: str
    user: str
    password: str
    server: str                  # identifier of the server the tests work with
    local: bool                  # started here against the fake panel: everything may be changed
    power: bool                  # starting and stopping the server is allowed
    friend: tuple[str, str] | None = None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(url: str, proc: subprocess.Popen, seconds: float = 30) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"{url}: process ended with {proc.returncode}")
        try:
            if httpx.get(url, timeout=1).status_code < 500:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"{url} did not answer in time")


@pytest.fixture(scope="session")
def target(tmp_path_factory, browser):
    if os.environ.get("E2E_BASE_URL"):
        remote = Target(url=os.environ["E2E_BASE_URL"].rstrip("/"), user=os.environ["E2E_USER"],
                        password=os.environ["E2E_PASSWORD"], server=os.environ.get("E2E_SERVER", ""), local=False,
                        power=os.environ.get("E2E_POWER") == "1")
        if not remote.server:                    # the first server on the overview
            page = login(browser, remote, remote.user, remote.password)
            page.goto("/")
            remote.server = page.locator("[data-power-for]").first.get_attribute("data-power-for")
            page.context.close()
        yield remote
        return

    sys.path.insert(0, str(HERE))
    import fakepanel
    data = tmp_path_factory.mktemp("e2e-data")
    panel_port, app_port = _free_port(), _free_port()
    env = {**os.environ, "HATCHTOWER_SECRET_KEY": secrets.token_urlsafe(48),
           "HATCHTOWER_DATA_KEY": "ZmDfcTF7_60GrrY167zsiPd67pEvs0aGOv2oasOM1Pg=",
           "HATCHTOWER_DATA_DIR": str(data), "HATCHTOWER_TZ": "Europe/Berlin", "PYTHONPATH": str(ROOT / "app")}
    procs = []
    try:
        procs.append(subprocess.Popen([sys.executable, str(HERE / "fakepanel.py"), "--port", str(panel_port)],
                                      env=env))
        _wait(f"http://127.0.0.1:{panel_port}/api/client", procs[-1])
        subprocess.run([sys.executable, "-c", SEED, f"http://127.0.0.1:{panel_port}", fakepanel.APP_KEY,
                        fakepanel.CLIENT_KEY, OWNER_PASSWORD, FRIEND_PASSWORD], env=env, check=True)
        log = open(data / "hatchtower.log", "w")
        procs.append(subprocess.Popen([sys.executable, "-m", "uvicorn", "hatchtower.main:app", "--host", "127.0.0.1",
                                       "--port", str(app_port), "--log-level", "warning"],
                                      env=env, stdout=log, stderr=subprocess.STDOUT))
        _wait(f"http://127.0.0.1:{app_port}/login", procs[-1])
        yield Target(url=f"http://127.0.0.1:{app_port}", user="e2e-owner", password=OWNER_PASSWORD,
                     server="e2eval01", local=True, power=True, friend=("e2e-friend", FRIEND_PASSWORD))
    finally:
        for proc in reversed(procs):
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
        if (data / "hatchtower.log").exists() and os.environ.get("E2E_SHOW_LOG"):
            print((data / "hatchtower.log").read_text()[-4000:])


@pytest.fixture(scope="session")
def browser():
    with playwright_api.sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()


def login(browser, target: Target, user: str, password: str):
    context = browser.new_context(base_url=target.url, locale="de-DE")
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" else None)
    page.errors = errors
    page.on("dialog", lambda dialog: dialog.accept())
    page.goto("/login")
    page.fill("input[name=username]", user)
    page.fill("input[name=password]", password)
    page.click("form button[type=submit]")
    page.wait_for_url(lambda url: "/login" not in url)
    return page


@pytest.fixture
def owner(browser, target):
    page = login(browser, target, target.user, target.password)
    yield page
    page.context.close()
