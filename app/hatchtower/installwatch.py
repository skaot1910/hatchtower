"""After a server was created in Hatchtower: wait until the panel has installed it, then accept the EULA (if the
owner ticked it while creating) and start the server (if wanted).

The panel can't do this itself: it would start the server before the EULA is accepted (Minecraft stops right away),
and eula.txt can only be written once the installation is done. The tasks are stored in install_tasks, so a restart
of Hatchtower continues them. While a task waits, the server list is read every SYNC_EVERY seconds so the install
state (installing, failed, done) is current.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone

from . import audit, db
from .ptero import PteroError

log = logging.getLogger("hatchtower.installwatch")

CHECK_EVERY = 10
SYNC_EVERY = 20
GIVE_UP_AFTER = 3 * 3600          # an installation (SteamCMD downloads) can take long, but not forever
EULA_FILE = "/eula.txt"
EULA_TEXT = b"# Accepted in Hatchtower while creating the server (https://aka.ms/MinecraftEULA)\neula=true\n"


def add(identifier: str, accept_eula: bool, start: bool, user_id: int | None, username: str) -> None:
    if not (accept_eula or start):
        return
    with db.connect() as con:
        con.execute("INSERT OR REPLACE INTO install_tasks (identifier, accept_eula, start, user_id, username, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?)", (identifier, int(accept_eula), int(start), user_id, username,
                                                    db.utcnow()))


def pending(identifier: str) -> dict | None:
    with db.connect() as con:
        row = con.execute("SELECT * FROM install_tasks WHERE identifier = ?", (identifier,)).fetchone()
    return dict(row) if row else None


def _age(created_at: str) -> float:
    try:
        then = datetime.fromisoformat(created_at)
    except ValueError:
        return GIVE_UP_AFTER + 1
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - then).total_seconds()


class InstallWatcher:
    def __init__(self, state) -> None:
        self.state = state                # app.state: ptero, monitor
        self._task: asyncio.Task | None = None
        self._last_sync = 0.0

    def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="hatchtower-installwatch")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()

    async def _run(self) -> None:
        while True:
            try:
                await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:                       # never stop watching because of one bad answer
                log.exception("Install watch failed")
            await asyncio.sleep(CHECK_EVERY)

    async def run_once(self) -> None:
        with db.connect() as con:
            tasks = [dict(r) for r in con.execute(
                "SELECT t.*, s.present, s.install_state, s.synced_at FROM install_tasks t"
                " LEFT JOIN servers s ON s.identifier = t.identifier")]
        if not tasks:
            return
        if time.monotonic() - self._last_sync > SYNC_EVERY:
            self.state.monitor.request_sync()
            self._last_sync = time.monotonic()
        for task in tasks:
            await self._handle(task)

    async def _handle(self, task: dict) -> None:
        ident = task["identifier"]
        if _age(task["created_at"]) > GIVE_UP_AFTER:
            self._done(ident)
            log.warning("Gave up waiting for the installation of %s", ident)
            return
        # Not synced since the server was created, still installing or gone from the panel: wait
        if not task["present"] or task["install_state"] == "installing" or (task["synced_at"] or "") < task["created_at"]:
            return
        if task["install_state"] == "failed":
            self._done(ident)
            audit.record("server.install", result="error", user_id=task["user_id"], username=task["username"] or "System",
                         ip="intern", server=ident, detail={"fehler": "Installation fehlgeschlagen"})
            return
        client = self.state.ptero
        detail: dict = {}
        try:
            if task["accept_eula"]:
                await client.write_file(ident, EULA_FILE, EULA_TEXT)
                detail["eula"] = True
            if task["start"]:
                await client.power(ident, "start")
                detail["gestartet"] = True
        except PteroError as exc:
            if exc.status == 409:             # Wings still busy with the installation: try again later
                return
            self._done(ident)
            audit.record("server.install", result="error", user_id=task["user_id"], username=task["username"] or "System",
                         ip="intern", server=ident, detail={**detail, "fehler": str(exc)[:300]})
            return
        self._done(ident)
        audit.record("server.install", user_id=task["user_id"], username=task["username"] or "System", ip="intern",
                     server=ident, detail=detail)

    @staticmethod
    def _done(identifier: str) -> None:
        with db.connect() as con:
            con.execute("DELETE FROM install_tasks WHERE identifier = ?", (identifier,))
