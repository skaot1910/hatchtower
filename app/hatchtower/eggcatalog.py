"""Catalogue of ready-made eggs from the pelican-eggs collections on GitHub (MIT licence), for "Add a game".

Hatchtower ships no eggs itself: the list of files is read from the GitHub API (one request per collection, kept for
CACHE_SECONDS), and an egg is downloaded from GitHub only when an owner opens or imports it. Every collection keeps each
game in two formats: Pterodactyl (egg-pterodactyl-*.json, also read by Pelican and Calagopus) and Pelican
(egg-*.yaml or egg-*.json). Only paths found in the catalogue can be fetched.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass

import httpx

from . import __version__

REPOS: tuple[tuple[str, str], ...] = (
    ("pelican-eggs/games-steamcmd", "Steam-Spiele"),
    ("pelican-eggs/games-standalone", "Weitere Spiele"),
    ("pelican-eggs/minecraft", "Minecraft"),
)
BRANCH = "main"
CACHE_SECONDS = 12 * 3600
REFRESH_COOLDOWN = 5 * 60
MAX_EGG_BYTES = 1024 * 1024
LICENSE = "MIT"

PTERO_FILE = re.compile(r"^(?:egg-pterodactyl-|pterodactyl-egg-)(?P<slug>.+)\.json$", re.I)
PELICAN_FILE = re.compile(r"^(?:egg-|pelican-egg-)(?!pterodactyl-)(?P<slug>.+)\.(?:ya?ml|json)$", re.I)


@dataclass(frozen=True)
class Entry:
    repo: str
    path: str                  # Pterodactyl JSON (works on every panel)
    pelican_path: str          # Pelican file, "" if there is none
    title: str
    category: str

    @property
    def source_url(self) -> str:
        return f"https://github.com/{self.repo}/blob/{BRANCH}/{self.path}"

    @property
    def search(self) -> str:
        return f"{self.title} {self.category} {self.path}".lower()


def pretty(name: str) -> str:
    """"7_days_to_die" → "7 Days To Die", "PowerNukkitX" stays."""
    words = re.sub(r"[_\-]+", " ", name).split()
    return " ".join(w if any(c.isupper() for c in w) else w.capitalize() for w in words)


def build(repo: str, category: str, paths: list[str]) -> list[Entry]:
    """Entries from the file list of one collection: one per Pterodactyl egg, with the Pelican file of the same game."""
    folders: dict[str, dict[str, dict[str, str]]] = {}
    for path in paths:
        folder, _, name = path.rpartition("/")
        for kind, pattern in (("ptero", PTERO_FILE), ("pelican", PELICAN_FILE)):
            m = pattern.match(name)
            if m:
                slug = re.sub(r"[^a-z0-9]", "", m.group("slug").lower())
                folders.setdefault(folder, {}).setdefault(slug, {})[kind] = path
                break
    entries = []
    for folder, games in folders.items():
        parts = [p for p in folder.split("/") if p]
        base = pretty(parts[-1]) if parts else category
        cat = category if len(parts) < 2 else f"{category} · {pretty(parts[0])}"
        # "rust/vanilla" → "Rust Vanilla"; Minecraft folders ("java/paper") are named by the category already
        if len(parts) >= 2 and category != "Minecraft" and pretty(parts[-2]).lower() not in base.lower():
            base = f"{pretty(parts[-2])} {base}"
        with_ptero = {slug: files for slug, files in games.items() if "ptero" in files}
        for slug, files in with_ptero.items():
            title = base
            if len(with_ptero) > 1:
                variant = pretty(PTERO_FILE.match(files["ptero"].rpartition("/")[2]).group("slug"))
                title = variant if variant.lower().startswith(base.lower()) else f"{base} – {variant}"
            entries.append(Entry(repo, files["ptero"], files.get("pelican", ""), title, cat))
    return entries


class Catalog:
    def __init__(self) -> None:
        self.entries: list[Entry] = []
        self.loaded_at = 0.0
        self.error = ""

    async def load(self, force: bool = False) -> list[Entry]:
        if self.entries and not force and time.monotonic() - self.loaded_at < CACHE_SECONDS:
            return self.entries
        entries, errors = [], []
        headers = {"Accept": "application/vnd.github+json", "User-Agent": f"Hatchtower/{__version__}"}
        async with httpx.AsyncClient(timeout=20, headers=headers) as http:
            for repo, category in REPOS:
                try:
                    r = await http.get(f"https://api.github.com/repos/{repo}/git/trees/{BRANCH}", params={"recursive": "1"})
                    r.raise_for_status()
                    paths = [t["path"] for t in r.json().get("tree", []) if t.get("type") == "blob"]
                except (httpx.HTTPError, ValueError) as exc:
                    errors.append(f"{repo}: {exc.__class__.__name__}")
                    continue
                entries += build(repo, category, paths)
        if entries:
            self.entries = sorted(entries, key=lambda e: e.title.lower())
            self.loaded_at = time.monotonic()
        self.error = "; ".join(errors)
        return self.entries

    async def refresh(self) -> bool:
        """Load again right now, unless that happened less than REFRESH_COOLDOWN ago (GitHub allows 60 requests an
        hour without a key). False = too soon, nothing loaded."""
        if self.loaded_at and time.monotonic() - self.loaded_at < REFRESH_COOLDOWN:
            return False
        await self.load(force=True)
        return True

    def find(self, repo: str, path: str) -> Entry | None:
        return next((e for e in self.entries if e.repo == repo and e.path == path), None)


catalog = Catalog()


async def download(repo: str, path: str) -> bytes:
    """One file of a collection (only paths from the catalogue are passed in)."""
    url = f"https://raw.githubusercontent.com/{repo}/{BRANCH}/{path}"
    async with httpx.AsyncClient(timeout=30, headers={"User-Agent": f"Hatchtower/{__version__}"}) as http:
        async with http.stream("GET", url) as r:
            r.raise_for_status()
            data = b""
            async for chunk in r.aiter_bytes():
                data += chunk
                if len(data) > MAX_EGG_BYTES:
                    raise ValueError("egg file too large")
    return data


def summary(data: bytes) -> dict:
    """What the preview shows from a Pterodactyl egg (JSON)."""
    egg = json.loads(data)
    if not isinstance(egg, dict) or not egg.get("name") or not (egg.get("startup") or egg.get("startup_commands")):
        raise ValueError("not an egg")
    images = egg.get("docker_images") or {}
    return {"name": str(egg["name"]), "author": str(egg.get("author") or ""),
            "description": str(egg.get("description") or ""), "images": list(images) if isinstance(images, dict) else images,
            "variables": [str(v.get("name") or v.get("env_variable") or "") for v in egg.get("variables") or []],
            "format": str((egg.get("meta") or {}).get("version") or "")}


# -- Own egg files (uploaded by an owner) ------------------------------------------------------------------------

MAX_UPLOAD_BYTES = 512 * 1024      # eggs are 5–50 KB; the file goes back with the confirm form (base64)


def parse_upload(data: bytes, filename: str) -> dict:
    """Check an uploaded egg file and describe it for the preview. JSON (Pterodactyl, Pelican) is read completely,
    YAML (Pelican) only for name and author – the preview then shows the whole file. Raises ValueError."""
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError("too large")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError("not utf-8") from None
    if filename.lower().endswith((".yaml", ".yml")) or not text.lstrip().startswith("{"):
        if not re.search(r"^meta:\s*$", text, re.M) or not re.search(r"^\s+version:\s*['\"]?(PLCN|PTDL)_", text, re.M):
            raise ValueError("not an egg")
        name = re.search(r"^name:\s*['\"]?(.+?)['\"]?\s*$", text, re.M)
        author = re.search(r"^author:\s*['\"]?(.+?)['\"]?\s*$", text, re.M)
        if not name:
            raise ValueError("not an egg")
        return {"format": "yaml", "name": name.group(1), "author": author.group(1) if author else "", "description": "",
                "images": [], "variables": [], "script": "", "container": "", "text": text}
    try:
        egg = json.loads(text)
    except ValueError:
        raise ValueError("not an egg") from None
    version = str(((egg.get("meta") or {}) if isinstance(egg, dict) else {}).get("version") or "")
    if not version.startswith(("PTDL_", "PLCN_")):
        raise ValueError("not an egg")
    info = summary(data)
    install = ((egg.get("scripts") or {}).get("installation") or {})
    return {**info, "format": "json", "script": str(install.get("script") or ""),
            "container": str(install.get("container") or ""), "text": ""}
