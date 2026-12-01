"""A small stand-in for Pterodactyl and Wings, for the end-to-end tests.

It speaks just enough of the Application API, the Client API and the Wings endpoints (signed upload and
download URLs, console websocket) for Hatchtower to run against it unchanged. Everything lives in memory.

    python tests/e2e/fakepanel.py --port 8710
"""
from __future__ import annotations

import argparse
import asyncio
import json
import posixpath
import secrets
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import UploadFile

APP_KEY = "ptla_" + "e2e" * 15
CLIENT_KEY = "ptlc_" + "e2e" * 15
HOST = "127.0.0.1"

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
state: dict = {"port": 0}
tokens: dict[str, tuple[str, str]] = {}         # signed Wings token -> (identifier, file or "")
consoles: dict[str, list[asyncio.Queue]] = {}

SERVERS = [
    {"id": 1, "identifier": "e2eval01", "uuid": "e2eval01-0000-4000-8000-000000000001", "name": "Valheim E2E",
     "egg": "Valheim", "port": 2456, "memory": 4096, "disk": 20480, "cpu": 200},
    {"id": 2, "identifier": "e2emc002", "uuid": "e2emc002-0000-4000-8000-000000000002", "name": "Minecraft E2E",
     "egg": "Paper", "port": 25565, "memory": 6144, "disk": 30720, "cpu": 300},
]
power: dict[str, str] = {"e2eval01": "running", "e2emc002": "offline"}
files: dict[str, dict[str, bytes | None]] = {         # path -> content, None = folder
    s["identifier"]: {"/server.cfg": b"name=Hatchtower E2E\nmaxplayers=10\n", "/world": None,
                      "/world/level.dat": b"\x00level"} for s in SERVERS}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def check_key(request: Request, prefix: str) -> None:
    auth = request.headers.get("authorization", "")
    if auth != f"Bearer {APP_KEY if prefix == 'ptla' else CLIENT_KEY}":
        raise HTTPException(401, "Unauthenticated")


def server(ident: str) -> dict:
    for s in SERVERS:
        if s["identifier"] == ident:
            return s
    raise HTTPException(404, "Not found")


def page(items: list) -> dict:
    return {"object": "list", "data": items, "meta": {"pagination": {"total": len(items), "total_pages": 1}}}


def wings_base(scheme: str = "http") -> str:
    return f"{scheme}://{HOST}:{state['port']}/wings"


def broadcast(ident: str, event: str, *args: str) -> None:
    for queue in consoles.get(ident, []):
        queue.put_nowait({"event": event, "args": list(args)})


# -- Application API (read) -----------------------------------------------------------------------

@app.get("/api/application/nodes")
async def nodes(request: Request):
    check_key(request, "ptla")
    return page([{"object": "node", "attributes": {"id": 1, "name": "Node E2E", "fqdn": HOST, "scheme": "http",
                                                    "daemon_listen": state["port"], "memory": 32768, "disk": 512000}}])


@app.get("/api/application/servers")
async def app_servers(request: Request):
    check_key(request, "ptla")
    return page([{"object": "server", "attributes": {
        "id": s["id"], "identifier": s["identifier"], "uuid": s["uuid"], "name": s["name"], "node": 1,
        "allocation": s["id"], "suspended": False,
        "limits": {"memory": s["memory"], "disk": s["disk"], "cpu": s["cpu"]},
        "relationships": {
            "egg": {"object": "egg", "attributes": {"id": s["id"], "name": s["egg"]}},
            "allocations": {"object": "list", "data": [{"object": "allocation", "attributes": {
                "id": s["id"], "ip": "192.0.2.10", "ip_alias": None, "port": s["port"]}}]}}}} for s in SERVERS])


# -- Client API --------------------------------------------------------------------------------------

@app.get("/api/client")
async def client_servers(request: Request):
    check_key(request, "ptlc")
    return page([{"object": "server", "attributes": {"identifier": s["identifier"], "name": s["name"]}}
                 for s in SERVERS])


@app.get("/api/client/servers/{ident}/resources")
async def resources(request: Request, ident: str):
    check_key(request, "ptlc")
    server(ident)
    running = power[ident] == "running"
    return {"object": "stats", "attributes": {
        "current_state": power[ident], "is_suspended": False,
        "resources": {"cpu_absolute": 12.5 if running else 0, "memory_bytes": (1536 << 20) if running else 0,
                      "disk_bytes": 3 << 30, "uptime": 3_600_000 if running else 0,
                      "network_rx_bytes": 1 << 20, "network_tx_bytes": 2 << 20}}}


@app.get("/api/client/servers/{ident}/startup")
async def startup(request: Request, ident: str):
    check_key(request, "ptlc")
    s = server(ident)
    return page([{"object": "egg_variable", "attributes": {"name": "Server name", "env_variable": "SERVER_NAME",
                                                           "server_value": s["name"], "default_value": ""}},
                 {"object": "egg_variable", "attributes": {"name": "Password", "env_variable": "SERVER_PASS",
                                                           "server_value": "geheim123", "default_value": ""}}])


@app.get("/api/client/servers/{ident}/activity")
async def activity(request: Request, ident: str):
    check_key(request, "ptlc")
    return page([])


@app.get("/api/client/servers/{ident}/backups")
async def backups(request: Request, ident: str):
    check_key(request, "ptlc")
    return page([])


@app.post("/api/client/servers/{ident}/power")
async def set_power(request: Request, ident: str):
    check_key(request, "ptlc")
    server(ident)
    signal = (await request.json()).get("signal")
    power[ident] = {"start": "running", "restart": "running", "stop": "offline", "kill": "offline"}[signal]
    broadcast(ident, "status", power[ident])
    broadcast(ident, "console output", f"[E2E] power {signal}")
    return Response(status_code=204)


@app.post("/api/client/servers/{ident}/command")
async def command(request: Request, ident: str):
    check_key(request, "ptlc")
    server(ident)
    broadcast(ident, "console output", f"> {(await request.json()).get('command', '')}")
    return Response(status_code=204)


@app.get("/api/client/servers/{ident}/websocket")
async def websocket_credentials(request: Request, ident: str):
    check_key(request, "ptlc")
    server(ident)
    token = secrets.token_urlsafe(16)
    tokens[token] = (ident, "")
    return {"data": {"token": token, "socket": f"{wings_base('ws')}/api/servers/{ident}/ws"}}


# Files

def fs(ident: str) -> dict[str, bytes | None]:
    server(ident)
    return files[ident]


def norm(*parts: str) -> str:
    return posixpath.normpath("/" + "/".join(p.strip("/") for p in parts if p.strip("/")))


@app.get("/api/client/servers/{ident}/files/list")
async def list_files(request: Request, ident: str, directory: str = "/"):
    check_key(request, "ptlc")
    tree, directory = fs(ident), norm(directory)
    if directory != "/" and tree.get(directory, b"") is not None:
        raise HTTPException(404, "Not found")
    items = []
    for path, content in sorted(tree.items()):
        if posixpath.dirname(path) == directory:
            items.append({"object": "file_object", "attributes": {
                "name": posixpath.basename(path), "is_file": content is not None, "mode": "-rw-r--r--",
                "size": len(content or b""), "mimetype": "text/plain" if content is not None else "inode/directory",
                "created_at": now(), "modified_at": now()}})
    return page(items)


@app.get("/api/client/servers/{ident}/files/contents")
async def contents(request: Request, ident: str, file: str):
    check_key(request, "ptlc")
    content = fs(ident).get(norm(file))
    if content is None:
        raise HTTPException(404, "Not found")
    return Response(content, media_type="text/plain")


@app.post("/api/client/servers/{ident}/files/write")
async def write(request: Request, ident: str, file: str):
    check_key(request, "ptlc")
    fs(ident)[norm(file)] = await request.body()
    return Response(status_code=204)


@app.put("/api/client/servers/{ident}/files/rename")
async def rename(request: Request, ident: str):
    check_key(request, "ptlc")
    tree, body = fs(ident), await request.json()
    for item in body.get("files", []):
        old, new = norm(body.get("root", "/"), item["from"]), norm(body.get("root", "/"), item["to"])
        for path in [p for p in tree if p == old or p.startswith(old + "/")]:
            tree[new + path[len(old):]] = tree.pop(path)
    return Response(status_code=204)


@app.post("/api/client/servers/{ident}/files/create-folder")
async def create_folder(request: Request, ident: str):
    check_key(request, "ptlc")
    body = await request.json()
    fs(ident)[norm(body.get("root", "/"), body["name"])] = None
    return Response(status_code=204)


@app.post("/api/client/servers/{ident}/files/delete")
async def delete(request: Request, ident: str):
    check_key(request, "ptlc")
    tree, body = fs(ident), await request.json()
    for name in body.get("files", []):
        target = norm(body.get("root", "/"), name)
        for path in [p for p in tree if p == target or p.startswith(target + "/")]:
            del tree[path]
    return Response(status_code=204)


@app.get("/api/client/servers/{ident}/files/download")
async def download_url(request: Request, ident: str, file: str):
    check_key(request, "ptlc")
    token = secrets.token_urlsafe(16)
    tokens[token] = (ident, norm(file))
    return {"object": "signed_url", "attributes": {"url": f"{wings_base()}/download/file?token={token}"}}


@app.get("/api/client/servers/{ident}/files/upload")
async def upload_url(request: Request, ident: str):
    check_key(request, "ptlc")
    token = secrets.token_urlsafe(16)
    tokens[token] = (ident, "")
    return {"object": "signed_url", "attributes": {"url": f"{wings_base()}/upload/file?token={token}"}}


# -- Wings ---------------------------------------------------------------------------------------------

@app.get("/wings/download/file")
async def wings_download(token: str):
    ident, path = tokens.pop(token, (None, None))
    content = files.get(ident or "", {}).get(path or "")
    if content is None:
        return JSONResponse({"error": "not found"}, status_code=404)
    return Response(content, media_type="application/octet-stream")


@app.post("/wings/upload/file")
async def wings_upload(request: Request, token: str, directory: str = "/"):
    ident, _ = tokens.pop(token, (None, None))
    if ident is None:
        return JSONResponse({"error": "bad token"}, status_code=401)
    form = await request.form()
    for item in form.getlist("files"):
        if isinstance(item, UploadFile):
            files[ident][norm(directory, item.filename or "upload")] = await item.read()
    return Response(status_code=200)


@app.websocket("/wings/api/servers/{ident}/ws")
async def wings_console(ws: WebSocket, ident: str):
    await ws.accept()
    queue: asyncio.Queue = asyncio.Queue()
    consoles.setdefault(ident, []).append(queue)

    async def reader():
        async for raw in ws.iter_text():
            msg = json.loads(raw)
            if msg.get("event") == "auth":
                ok = tokens.get((msg.get("args") or [""])[0], ("",))[0] == ident
                queue.put_nowait({"event": "auth success" if ok else "jwt error", "args": []})
            elif msg.get("event") == "send logs":
                queue.put_nowait({"event": "status", "args": [power.get(ident, "offline")]})
                for line in ("[E2E] Server ready", "[E2E] Listening on port 2456"):
                    queue.put_nowait({"event": "console output", "args": [line]})

    task = asyncio.create_task(reader())
    try:
        while not task.done():
            try:
                msg = await asyncio.wait_for(queue.get(), 1)
            except asyncio.TimeoutError:
                continue
            await ws.send_text(json.dumps(msg))
    except Exception:
        pass
    finally:
        task.cancel()
        consoles[ident].remove(queue)


def main() -> None:
    import uvicorn
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8710)
    args = parser.parse_args()
    state["port"] = args.port
    uvicorn.run(app, host=HOST, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
