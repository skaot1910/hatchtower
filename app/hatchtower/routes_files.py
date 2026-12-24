"""File manager: browse, search, upload, edit, move, delete, download.

Imported at the end of main.py; uses its app and helpers."""
from __future__ import annotations


import posixpath
import re
from datetime import datetime
from urllib.parse import quote

from fastapi import Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from starlette.datastructures import UploadFile as FormFile

from . import (audit, configfiles, downloads, fileindex, i18n, security, zipdownload)
from .ptero import PteroError
from .views import fmt_dt, fmt_size
from .main import (Forbidden, app, back, check_csrf, check_csrf_header, current_user, get_server_or_deny, ip_of, render,
                   require, settings)


def clean_path(path: str) -> str:
    return "/" + posixpath.normpath("/" + (path or "/").replace("\\", "/")).lstrip("/")


@app.get("/servers/{ident}/files", response_class=HTMLResponse)
async def files_page(request: Request, ident: str, dir: str = "/"):
    from . import routes_backup  # imported here: it imports from this module
    user = current_user(request)
    server = get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.view")
    directory = clean_path(dir)
    error = None
    try:
        files = await app.state.ptero.list_files(ident, directory)
    except PteroError as exc:
        files, error = [], str(exc)
    audit.record("files.list", user_id=user.id, username=user.username, ip=ip_of(request), server=ident,
                 detail=directory, result="ok" if error is None else "error")
    crumbs = []
    acc = ""
    for part in [p for p in directory.split("/") if p]:
        acc += "/" + part
        crumbs.append((part, acc))
    if error is None:
        fileindex.note_listing(ident, directory, files)
    for f in files:
        f["path"] = posixpath.join(directory, f["name"])
        f["size_text"] = fmt_size(f["size"]) if f["is_file"] else ""
        f["modified_text"] = fmt_dt(f["modified_at"], settings.timezone)
        f["editable"] = f["is_file"] and f["size"] <= MAX_EDIT_BYTES and looks_editable(f["name"], f.get("mimetype", ""))
        f["config"] = configfiles.describe(f["name"]) if f["is_file"] else None
    return render(request, "files.html", server=server, files=files, directory=directory, crumbs=crumbs,
                  config_files=[f for f in files if f["config"]],

                  parent=posixpath.dirname(directory) if directory != "/" else None, error=error,
                  can_download=user.can(ident, "sftp.download"), can_upload=user.can(ident, "sftp.upload"),
                  can_mkdir=user.can(ident, "sftp.create_directory"), can_rename=user.can(ident, "sftp.rename"),
                  can_delete=user.can(ident, "sftp.delete"), can_edit=user.can(ident, "sftp.edit"),
                  can_backup=user.can(ident, "backups.manage"),
                  backup_jobs=routes_backup.jobs_for_explorer(user, ident))


@app.get("/api/servers/{ident}/folders")
async def api_folders(request: Request, ident: str, dir: str = "/"):
    """Unterordner eines Ordners – für die Ordnerauswahl beim Verschieben."""
    user = current_user(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.view")
    directory = clean_path(dir)
    try:
        files = await app.state.ptero.list_files(ident, directory)
    except PteroError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    audit.record("files.list", user_id=user.id, username=user.username, ip=ip_of(request), server=ident,
                 detail=directory)
    fileindex.note_listing(ident, directory, files)
    return {"dir": directory,
            "folders": sorted((f["name"] for f in files if not f["is_file"]), key=str.lower)}


def index_state_view(st: dict | None) -> dict:
    if st is None:
        return {"status": "none"}
    return {"status": st["status"], "dirs": st["dirs"], "entries": st["entries"], "truncated": bool(st["truncated"]),
            "finished": fmt_dt(st["finished_at"], settings.timezone) if st["finished_at"] else ""}


@app.get("/api/servers/{ident}/files/search")
async def api_files_search(request: Request, ident: str, q: str = ""):
    """Search a server's files and folders in the local index; starts (or refreshes) the index when needed."""
    user = current_user(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.view")
    st = fileindex.ensure(app.state.ptero, ident)
    rows, more = fileindex.search(ident, q.strip()[:200])
    can_edit = user.can(ident, "sftp.edit")
    results = []
    for r in rows:
        editable = (not r["is_dir"] and can_edit and r["size"] <= MAX_EDIT_BYTES
                    and r["name"].lower().endswith(TEXT_SUFFIXES))
        results.append({"name": r["name"], "dir": r["dir"], "path": r["path"], "is_dir": r["is_dir"],
                        "size": "" if r["is_dir"] else fmt_size(r["size"]), "editable": editable})
    return {"index": index_state_view(st), "results": results, "more": more}


@app.post("/api/servers/{ident}/files/reindex")
async def api_files_reindex(request: Request, ident: str):
    """Rebuild the search index now (at most once a minute per server; reading only)."""
    user = current_user(request)
    check_csrf_header(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.view")
    st = fileindex.state(ident)
    if st and st["status"] != "running" and fileindex.age(st) < 60:
        return JSONResponse({"error": i18n.t("Der Index wurde gerade erst aufgebaut. Bitte kurz warten.")},
                            status_code=429)
    st = fileindex.ensure(app.state.ptero, ident, force=True)
    audit.record("files.reindex", user_id=user.id, username=user.username, ip=ip_of(request), server=ident)
    return {"index": index_state_view(st)}


async def file_gone(ident: str, path: str) -> bool:
    """Some Wings versions answer 500 instead of 404 for a missing file: look at the folder to tell."""
    try:
        files = await app.state.ptero.list_files(ident, posixpath.dirname(path) or "/")
    except PteroError as exc:
        return exc.status == 404              # the folder is gone too
    return not any(f["name"] == posixpath.basename(path) for f in files)


@app.get("/servers/{ident}/files/download")
async def files_download(request: Request, ident: str, file: str):
    user = current_user(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.download")
    path = clean_path(file)
    part = request.headers.get("range")
    try:
        url = await app.state.ptero.download_url(ident, path)
        # part requests go on to Wings (Safari's download manager asks for parts, see ptero.wings_stream)
        status, wings_headers, stream = await app.state.ptero.wings_stream(url, part)
    except PteroError as exc:
        downloads.log.warning("Download Datei %s (%s) fehlgeschlagen: %s: %s", path, ident,
                              downloads.device(request.headers.get("user-agent")), exc.log_text)
        audit.record("files.download", result="error", user_id=user.id, username=user.username,
                     ip=ip_of(request), server=ident, detail=f"{path}: {exc}")
        if exc.status == 404 or await file_gone(ident, path):
            return render(request, "error.html", status=404, title="Datei nicht gefunden",
                          message=i18n.t("„{name}“ gibt es nicht (mehr) – vielleicht wurde die Datei gerade gelöscht"
                                         " oder umbenannt.", name=posixpath.basename(path) or path))
        return render(request, "error.html", status=502, title="Download fehlgeschlagen", message=str(exc))
    if downloads.counts(part):
        audit.record("files.download", user_id=user.id, username=user.username, ip=ip_of(request), server=ident,
                     detail=path)
    name = posixpath.basename(path) or "download"
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"}
    for key in ("content-length", "content-range", "accept-ranges"):
        if wings_headers.get(key):
            headers[key.title()] = wings_headers[key]
    status, headers, content = downloads.ranged(status, headers, stream, part)
    return StreamingResponse(downloads.tracked(content, f"Datei {name}", request.headers.get("user-agent"), status, part,
                                               int(headers.get("Content-Length") or 0) or None, ip_of(request)),
                             status_code=status, media_type="application/octet-stream", headers=headers)


# -- Dateien schreiben ------------------------------------------------------------

MAX_UPLOAD_BYTES = 200 * 1024 * 1024
MAX_EDIT_BYTES = 1024 * 1024
# Endungen, die immer als Text gelten, auch wenn das Panel sie anders erkennt (z. B. steam_appid.txt mit Null-Byte)
TEXT_SUFFIXES = (".txt", ".cfg", ".conf", ".ini", ".json", ".json5", ".properties", ".yml", ".yaml", ".toml", ".xml",
                 ".log", ".sh", ".bat", ".lua", ".js", ".csv", ".md", ".env", ".vdf", ".lst", ".list", ".acf")
BINARY_MIME_HINTS = ("executable", "sharedlib", "octet-stream", "zip", "gzip", "x-tar", "compressed", "x-7z", "x-rar",
                     "x-bzip", "x-xz", "zstd", "sqlite", "java-archive", "x-object", "x-mach", "msdownload", "pdf",
                     "x-dosexec", "wasm")


def looks_editable(name: str, mimetype: str) -> bool:
    """Ob sich eine Datei im Editor öffnen lässt: Text laut Endung oder kein Hinweis auf eine Binärdatei."""
    if name.lower().endswith(TEXT_SUFFIXES):
        return True
    mime = (mimetype or "").lower()
    if mime.startswith(("image/", "audio/", "video/", "font/")):
        return False
    return not any(hint in mime for hint in BINARY_MIME_HINTS)
BACKUP_SUFFIX = ".bak"


def valid_name(name: str) -> bool:
    return (
        bool(name) and len(name) <= 255 and name not in (".", "..")
        and not any(c in name for c in "/\\") and all(ord(c) >= 32 for c in name)
    )


def files_back(ident: str, directory: str, message: str, error: bool = False) -> RedirectResponse:
    return back(f"/servers/{ident}/files?dir={quote(directory)}", message, error)


def files_fail(ident: str, directory: str, message: str) -> RedirectResponse:
    return files_back(ident, directory, message, error=True)


async def existing_names(ident: str, directory: str) -> set[str]:
    """Names in a folder, to refuse a rename or move onto an existing entry before asking the panel: Pterodactyl
    refuses it, Pelican answers with a bare HTTP 500 and Calagopus reports success without doing anything.
    A folder that cannot be read (e.g. a move target that does not exist yet) counts as empty."""
    try:
        return {f["name"] for f in await app.state.ptero.list_files(ident, directory)}
    except PteroError:
        return set()


async def file_action(request: Request, ident: str, directory: str, action: str, detail: str, coro):
    """Führt eine Dateiaktion aus, protokolliert sie und leitet zurück."""
    user = request.state.user
    try:
        await coro
    except PteroError as exc:
        audit.record(action, result="error", user_id=user.id, username=user.username, ip=ip_of(request),
                     server=ident, detail=f"{detail}: {exc}")
        if "already exists" in str(exc):          # Wings: Ziel beim Umbenennen/Verschieben belegt
            return files_fail(ident, directory, i18n.t(
                "Am Ziel gibt es schon eine Datei oder einen Ordner mit diesem Namen. Es wurde nichts überschrieben;"
                " bei mehreren Einträgen können andere schon verschoben sein."))
        return files_fail(ident, directory, i18n.t("Fehlgeschlagen: {grund}", grund=exc))
    audit.record(action, user_id=user.id, username=user.username, ip=ip_of(request), server=ident, detail=detail)
    return None


@app.post("/servers/{ident}/files/upload")
async def files_upload(request: Request, ident: str, dir: str = "/"):
    user = current_user(request)
    # Rechte vor dem Einlesen prüfen: Ohne Recht werden die (bis zu 200 MB) gar nicht erst angenommen
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.upload")
    directory = clean_path(dir)
    length = int(request.headers.get("content-length") or 0)
    if not length or length > MAX_UPLOAD_BYTES:
        return files_fail(ident, directory, "Upload zu groß (max. 200 MB pro Vorgang)")
    form = await request.form(max_files=20, max_fields=5)
    if not security.csrf_ok(getattr(request.state, "csrf", None), form.get("csrf")):
        raise Forbidden("Die Sitzung ist abgelaufen oder das Formular ist ungültig. Lade die Seite neu.")
    uploads = [f for f in form.getlist("files") if isinstance(f, FormFile) and f.filename]
    names = [posixpath.basename(f.filename.replace("\\", "/")) for f in uploads]
    if not uploads or not all(valid_name(n) for n in names):
        return files_fail(ident, directory, "Keine gültigen Dateien ausgewählt")
    for f in uploads:
        f.file.seek(0)
    failed = await file_action(request, ident, directory, "files.upload",
                               f"{directory}: {', '.join(names)}",
                               app.state.ptero.upload(ident, directory, [(n, f.file) for n, f in zip(names, uploads)]))
    for f in uploads:
        await f.close()
    return failed or files_back(ident, directory, i18n.t("{n} Datei(en) hochgeladen", n=len(names)))


@app.post("/servers/{ident}/files/mkdir")
async def files_mkdir(request: Request, ident: str, dir: str = Form("/"), name: str = Form("")):
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.create_directory")
    directory, name = clean_path(dir), name.strip()
    if not valid_name(name):
        return files_fail(ident, directory, "Ungültiger Ordnername")
    failed = await file_action(request, ident, directory, "files.mkdir",
                               posixpath.join(directory, name), app.state.ptero.create_folder(ident, directory, name))
    return failed or files_back(ident, directory, i18n.t("Ordner „{name}“ angelegt", name=name))


@app.post("/servers/{ident}/files/rename")
async def files_rename(request: Request, ident: str, dir: str = Form("/"), old: str = Form(""), new: str = Form("")):
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.rename")
    directory, new = clean_path(dir), new.strip()
    if not valid_name(old) or not valid_name(new):
        return files_fail(ident, directory, "Ungültiger Name")
    if new != old and new in await existing_names(ident, directory):
        return files_fail(ident, directory, i18n.t("„{name}“ gibt es in diesem Ordner schon. Es wurde nichts"
                                                   " umbenannt.", name=new))
    failed = await file_action(request, ident, directory, "files.rename",
                               f"{posixpath.join(directory, old)} → {new}",
                               app.state.ptero.rename(ident, directory, old, new))
    return failed or files_back(ident, directory, i18n.t("„{old}“ heißt jetzt „{new}“", old=old, new=new))


@app.post("/servers/{ident}/files/delete")
async def files_delete(request: Request, ident: str, dir: str = Form("/"), name: str = Form("")):
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.delete")
    directory = clean_path(dir)
    if not valid_name(name):
        return files_fail(ident, directory, "Ungültiger Name")
    failed = await file_action(request, ident, directory, "files.delete",
                               posixpath.join(directory, name), app.state.ptero.delete_files(ident, directory, [name]))
    return failed or files_back(ident, directory, i18n.t("„{name}“ gelöscht", name=name))


MAX_SELECTED_FILES = 500


def selected_names(form) -> list[str] | None:
    """Ausgewählte Namen aus dem Formular (ohne Doppelte); None, wenn einer ungültig ist."""
    names = list(dict.fromkeys(str(n) for n in form.getlist("names")))[:MAX_SELECTED_FILES]
    return names if names and all(valid_name(n) for n in names) else None


@app.post("/servers/{ident}/files/delete-many")
async def files_delete_many(request: Request, ident: str, dir: str = Form("/")):
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.delete")
    directory = clean_path(dir)
    names = selected_names(await request.form())
    if names is None:
        return files_fail(ident, directory, "Nichts ausgewählt")
    failed = await file_action(request, ident, directory, "files.delete",
                               ", ".join(posixpath.join(directory, n) for n in names),
                               app.state.ptero.delete_files(ident, directory, names))
    return failed or files_back(ident, directory, i18n.t("„{name}“ gelöscht", name=names[0]) if len(names) == 1
                                else i18n.t("{n} Einträge gelöscht", n=len(names)))


@app.post("/servers/{ident}/files/move")
async def files_move(request: Request, ident: str, dir: str = Form("/"), target: str = Form("")):
    """Verschiebt ausgewählte Dateien und Ordner in einen anderen Ordner. Ein Ziel ohne „/“ am Anfang
    gilt relativ zum aktuellen Ordner („..“ geht eine Ebene hoch)."""
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.rename")
    directory = clean_path(dir)
    names = selected_names(await request.form())
    if names is None:
        return files_fail(ident, directory, "Nichts ausgewählt")
    target = target.strip()
    if not target or len(target) > 1000:
        return files_fail(ident, directory, "Bitte einen Zielordner angeben")
    dest = clean_path(target if target.startswith("/") else posixpath.join(directory, target))
    if dest == directory:
        return files_fail(ident, directory, "Die Auswahl liegt schon in diesem Ordner")
    moves = []
    for name in names:
        source = posixpath.join(directory, name)
        if dest == source or dest.startswith(source.rstrip("/") + "/"):
            return files_fail(ident, directory, i18n.t("„{name}“ kann nicht in sich selbst verschoben werden",
                                                       name=name))
        moves.append((source, posixpath.join(dest, name)))
    taken = [n for n in names if n in await existing_names(ident, dest)]
    if taken:
        return files_fail(ident, directory, i18n.t("„{name}“ gibt es am Ziel schon. Es wurde nichts verschoben.",
                                                   name=taken[0]))
    failed = await file_action(request, ident, directory, "files.move",
                               "; ".join(f"{a} → {b}" for a, b in moves), app.state.ptero.move(ident, moves))
    if failed:
        return failed
    text = i18n.t("„{name}“ nach {ziel} verschoben", name=names[0], ziel=dest) if len(names) == 1         else i18n.t("{n} Einträge nach {ziel} verschoben", n=len(names), ziel=dest)
    return files_back(ident, directory, text)


@app.get("/servers/{ident}/files/edit", response_class=HTMLResponse)
async def files_edit(request: Request, ident: str, file: str):
    user = current_user(request)
    server = get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.edit")
    path = clean_path(file)
    directory = posixpath.dirname(path) or "/"
    try:
        data = await app.state.ptero.read_file(ident, path)
    except PteroError as exc:
        return files_fail(ident, directory, i18n.t("Datei nicht lesbar: {grund}", grund=exc))
    if len(data) > MAX_EDIT_BYTES:
        return files_fail(ident, directory, "Datei ist zu groß zum Bearbeiten (max. 1 MB)")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = None
    if text is not None:
        # manche Spiele hängen Null-Bytes an (z. B. steam_appid.txt); am Ende sind sie harmlos
        text = text.rstrip("\x00")
    if text is None or "\x00" in text:
        return files_fail(ident, directory, "Das ist keine Textdatei und kann hier nicht bearbeitet werden")
    eol = "crlf" if "\r\n" in text else "lf"
    try:
        has_backup = any(f["is_file"] and f["name"] == posixpath.basename(path) + BACKUP_SUFFIX
                         for f in await app.state.ptero.list_files(ident, directory))
    except PteroError:
        has_backup = False
    return render(request, "file_edit.html", server=server, path=path, directory=directory,
                  content=text, eol=eol, has_backup=has_backup and not path.endswith(BACKUP_SUFFIX))


@app.post("/servers/{ident}/files/edit")
async def files_edit_save(request: Request, ident: str, file: str = Form(""), content: str = Form(""),
                          eol: str = Form("lf")):
    user = current_user(request)
    await check_csrf(request)
    get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.edit")
    path = clean_path(file)
    directory = posixpath.dirname(path) or "/"
    text = content.replace("\r\n", "\n")
    if eol == "crlf":
        text = text.replace("\n", "\r\n")
    data = text.encode("utf-8")
    if len(data) > MAX_EDIT_BYTES:
        return files_fail(ident, directory, "Inhalt zu groß (max. 1 MB)")

    async def save_with_backup():
        # Vorherige Fassung als <datei>.bak sichern, damit sie sich wiederherstellen lässt
        previous = await app.state.ptero.read_file(ident, path)
        if previous != data:
            await app.state.ptero.write_file(ident, path + BACKUP_SUFFIX, previous)
        await app.state.ptero.write_file(ident, path, data)

    failed = await file_action(request, ident, directory, "files.edit", path, save_with_backup())
    return failed or back(f"/servers/{ident}/files/edit?file={quote(path)}",
                          "Gespeichert. Die vorherige Fassung liegt als .bak daneben.")


@app.post("/servers/{ident}/files/zip")
async def files_zip(request: Request, ident: str, dir: str = Form("/")):
    user = current_user(request)
    await check_csrf(request)
    server = get_server_or_deny(request, user, ident)
    require(request, user, ident, "sftp.download")
    directory = clean_path(dir)
    names = [n for n in (await request.form()).getlist("names") if isinstance(n, str) and valid_name(n)]
    if not names:
        return files_fail(ident, directory, "Nichts ausgewählt")
    try:
        entries = await zipdownload.collect(app.state.ptero, ident, directory, names)
    except zipdownload.ZipLimit as exc:
        return files_fail(ident, directory, str(exc))
    except PteroError as exc:
        return files_fail(ident, directory, i18n.t("Auswahl nicht lesbar: {grund}", grund=exc))
    files = [e for e in entries if not e.is_dir]
    audit.record("files.download_zip", user_id=user.id, username=user.username, ip=ip_of(request), server=ident,
                 detail=f"{directory}: {', '.join(names)} ({len(files)} Dateien, {fmt_size(sum(e.size for e in files))})")
    base = re.sub(r"[^\w.-]+", "_", server["name"]).strip("_") or "server"
    if directory != "/":
        base += "-" + re.sub(r"[^\w.-]+", "_", posixpath.basename(directory))
    filename = f"{base}-{datetime.now().strftime('%Y-%m-%d_%H-%M')}.zip"
    return StreamingResponse(
        zipdownload.stream_zip(app.state.ptero, ident, entries, settings.timezone, server["name"], directory),
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"},
    )
