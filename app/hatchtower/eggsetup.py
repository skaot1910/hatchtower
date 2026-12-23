"""Guided server creation: turns what an egg already says into a form a beginner can fill in.

Works for every egg, whatever the game: the validation rules of the startup variables decide the kind of field
(switch, choice, number, text) and are checked here with clear messages, the variable names decide what comes first
(password, server name, version, player slots, world) and what goes under "Erweitert", and port variables are filled
from free ports of the node. A small table of well-known games only adds comfort: the usual port, the protocol for the
router and sizes with a rough player count. Unknown games get general sizes without a player count.

Pure functions, no panel access: routes_admin feeds the egg, the free ports and the node capacity in.
"""
from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, field

from .i18n import t

GB = 1024


# -- Well-known games -------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Game:
    key: str
    title: str
    match: tuple[str, ...]                 # lower-case parts of the egg (or nest) name
    port: int | None = None                # usual game port
    extra: tuple[int, ...] = ()            # further ports the game uses without its own variable (offset to port)
    protocol: str = "UDP"                  # for the router: "UDP", "TCP" or "TCP und UDP"
    sizes: tuple[tuple[float, int, int], ...] = ()   # (RAM in GB, disk in GB, players) for small, medium, large
    java: bool = False                     # Minecraft Java: EULA and Java version matter


GAMES: tuple[Game, ...] = (
    Game("minecraft-bedrock", "Minecraft Bedrock", ("bedrock", "pocketmine", "nukkit"), 19132, (), "UDP",
         ((1, 5, 5), (2, 10, 15), (4, 20, 30))),
    Game("minecraft-proxy", "Minecraft-Proxy", ("bungeecord", "velocity", "waterfall", "travertine"), 25565, (), "TCP",
         ((0.5, 2, 50), (1, 4, 150), (2, 8, 400))),
    Game("minecraft", "Minecraft", ("minecraft", "paper", "purpur", "spigot", "bukkit", "forge", "fabric", "sponge",
                                    "folia", "quilt", "mohist", "magma", "arclight", "pufferfish"), 25565, (), "TCP",
         ((2, 10, 5), (4, 20, 15), (8, 40, 40)), java=True),
    Game("valheim", "Valheim", ("valheim",), 2456, (1,), "UDP", ((4, 10, 4), (6, 15, 10), (8, 20, 10))),
    Game("enshrouded", "Enshrouded", ("enshrouded",), 15636, (1,), "UDP", ((6, 20, 4), (10, 30, 8), (16, 40, 16))),
    Game("palworld", "Palworld", ("palworld",), 8211, (), "UDP", ((8, 20, 8), (16, 30, 16), (32, 40, 32))),
    Game("terraria", "Terraria", ("terraria", "tmodloader", "tshock"), 7777, (), "TCP",
         ((1, 5, 8), (2, 10, 16), (4, 20, 32))),
    Game("rust", "Rust", ("rust",), 28015, (), "UDP", ((8, 20, 25), (12, 30, 50), (16, 40, 100))),
    Game("ark", "ARK", ("ark:", "ark survival", "ark - survival", "ark ascended"), 7777, (), "UDP",
         ((8, 40, 10), (12, 60, 20), (16, 80, 40))),
    Game("counter-strike", "Counter-Strike", ("counter-strike", "counter strike", "csgo", "cs2", "cs:"), 27015, (),
         "TCP und UDP", ((2, 40, 12), (4, 60, 24), (6, 80, 32))),
    Game("gmod", "Garry's Mod", ("garry", "gmod"), 27015, (), "TCP und UDP", ((2, 20, 12), (4, 30, 24), (6, 40, 48))),
    Game("factorio", "Factorio", ("factorio",), 34197, (), "UDP", ((2, 5, 8), (4, 10, 16), (8, 20, 32))),
    Game("zomboid", "Project Zomboid", ("zomboid",), 16261, (1,), "UDP", ((4, 10, 8), (8, 20, 16), (16, 30, 32))),
    Game("satisfactory", "Satisfactory", ("satisfactory",), 7777, (), "TCP und UDP",
         ((8, 20, 4), (12, 30, 8), (16, 40, 8))),
    Game("vrising", "V Rising", ("v rising", "v-rising", "vrising"), 9876, (1,), "UDP",
         ((6, 10, 10), (8, 20, 20), (12, 30, 40))),
    Game("7dtd", "7 Days to Die", ("7 days", "7days", "7dtd"), 26900, (), "TCP und UDP",
         ((8, 20, 8), (12, 30, 8), (16, 40, 16))),
    Game("teamspeak", "TeamSpeak", ("teamspeak",), 9987, (), "UDP", ((0.25, 1, 32), (0.5, 2, 128), (1, 4, 512))),
    Game("mumble", "Mumble", ("mumble",), 64738, (), "TCP und UDP", ((0.25, 1, 32), (0.5, 2, 128), (1, 4, 512))),
)

# Minecraft variants in plain words (lower-case name part → hint); the first match wins
MC_VARIANTS: tuple[tuple[str, str, bool], ...] = (
    ("paper", "Empfohlen: schnell und mit Plugins", True),
    ("purpur", "Wie Paper, mit mehr Einstellungen", False),
    ("folia", "Für sehr viele Spieler, nicht alle Plugins laufen", False),
    ("neoforge", "Für Mods (NeoForge)", False),
    ("forge", "Für Mods (Forge)", False),
    ("fabric", "Für Mods (Fabric)", False),
    ("quilt", "Für Mods (Quilt)", False),
    ("sponge", "Mit Sponge-Plugins", False),
    ("vanilla", "Das Original von Mojang, ohne Plugins und Mods", False),
    ("spigot", "Mit Plugins (älter, Paper ist schneller)", False),
    ("bukkit", "Mit Plugins (älter, Paper ist schneller)", False),
    ("mohist", "Mods und Plugins zugleich", False),
    ("bungeecord", "Verbindet mehrere Minecraft-Server (nur für Fortgeschrittene)", False),
    ("velocity", "Verbindet mehrere Minecraft-Server (nur für Fortgeschrittene)", False),
    ("waterfall", "Verbindet mehrere Minecraft-Server (nur für Fortgeschrittene)", False),
    ("bedrock", "Für Handy, Konsole und Windows-Edition", False),
)

# Eggs that are tools rather than games, or need know-how: listed under "Weitere" in the game list
EXPERT_WORDS = ("custom", "generic", "proxy", "bungeecord", "velocity", "waterfall", "bot", "database", "mariadb",
                "mysql", "postgres", "redis", "mongodb", "nodejs", "node.js", "python", "java ", "golang", "rust lang",
                "uptime", "sinusbot", "lavalink", "nginx", "caddy")


def find_game(name: str, group: str = "") -> Game | None:
    text = f"{name} {group}".lower()
    for game in GAMES:
        if any(part in text for part in game.match):
            return game
    return None


def is_expert_egg(name: str) -> bool:
    text = f" {name.lower()} "
    return any(word in text for word in EXPERT_WORDS)


def initials(title: str) -> str:
    words = re.findall(r"[A-Za-z0-9ÄÖÜäöü]+", title)
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def game_tiles(eggs: list[dict]) -> list[dict]:
    """Eggs grouped into game tiles: one tile per known game (all its eggs as variants, recommended first),
    one tile per other egg. Tiles of expert eggs come last and are marked."""
    tiles: dict[str, dict] = {}
    for egg in eggs:
        game = find_game(egg["name"], egg.get("group", ""))
        key = game.key if game else f"egg-{egg['id']}"
        title = game.title if game else egg["name"]
        tile = tiles.setdefault(key, {"key": key, "title": title, "initials": initials(title), "variants": [],
                                      "description": "", "expert": True, "known": game is not None})
        hint, recommended = "", False
        if game and game.key.startswith("minecraft"):
            low = egg["name"].lower()
            hint, recommended = next(((h, r) for part, h, r in MC_VARIANTS if part in low), ("", False))
        expert = is_expert_egg(egg["name"]) and not recommended
        tile["variants"].append({"id": egg["id"], "name": egg["name"], "group": egg.get("group", ""), "hint": hint,
                                 "recommended": recommended, "expert": expert})
        tile["expert"] = tile["expert"] and expert
        if not tile["description"] and egg.get("description"):
            tile["description"] = short_text(egg["description"])
    for tile in tiles.values():
        if len(tile["variants"]) > 1:              # several eggs of one game: the variants say enough
            tile["description"] = ""
        tile["variants"].sort(key=lambda v: (not v["recommended"], v["expert"], v["name"].lower()))
    return sorted(tiles.values(), key=lambda t: (t["expert"], not t["known"], t["title"].lower()))


def short_text(text: str, limit: int = 140) -> str:
    text = " ".join(str(text).split())
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return first if len(first) <= limit else first[:limit - 1].rstrip() + "…"


# -- Validation rules → field ----------------------------------------------------------------------------------

def split_rules(rules) -> list[str]:
    """"required|regex:/^(a|b)$/|max:5" → ["required", "regex:/^(a|b)$/", "max:5"] (a "|" inside a regex stays)."""
    if isinstance(rules, (list, tuple)):
        return [str(r) for r in rules if str(r)]
    parts: list[str] = []
    current: str | None = None
    for part in str(rules or "").split("|"):
        if current is not None:
            current += "|" + part
        elif part.startswith(("regex:", "not_regex:")):
            current = part
        else:
            if part:
                parts.append(part)
            continue
        if _regex_closed(current.split(":", 1)[1]):
            parts.append(current)
            current = None
    if current:
        parts.append(current)
    return parts


def _regex_closed(body: str) -> bool:
    if len(body) < 2:
        return False
    delim = body[0]
    end = body.rfind(delim)
    return end > 0 and re.fullmatch(r"[a-zA-Z]*", body[end + 1:]) is not None


def php_regex(body: str) -> re.Pattern | None:
    """A PHP regex like "/^[a-z]+$/i" as a Python pattern; None if it can't be translated."""
    if len(body) < 2 or body[0].isalnum() or body[0] == "\\":
        return None
    delim = body[0]
    end = body.rfind(delim)
    if end <= 0:
        return None
    flags = 0
    for f in body[end + 1:]:
        flags |= {"i": re.I, "m": re.M, "s": re.S, "x": re.X, "u": 0}.get(f, 0)
    try:
        return re.compile(body[1:end].replace("(?<", "(?P<").replace("(?P<=", "(?<=").replace("(?P<!", "(?<!"), flags)
    except re.error:
        return None


BOOL_SETS = ({"0", "1"}, {"true", "false"}, {"yes", "no"}, {"on", "off"})


@dataclass
class Field:
    env: str
    name: str
    label: str
    description: str                 # from the egg (often English)
    explain: str                     # our own plain words for well-known variables ("" = none)
    value: str
    default: str
    kind: str = "text"               # text, password, bool, select, number
    role: str = "other"              # eula, password, secret, name, version, players, world, port, other
    important: bool = False
    required: bool = False
    nullable: bool = False
    options: list[str] = field(default_factory=list)
    on_value: str = "1"
    off_value: str = "0"
    min: int | None = None
    max: int | None = None
    maxlength: int | None = None
    minlength: int | None = None
    regex: re.Pattern | None = None
    digits: bool = False
    editable: bool = True
    rules: str = ""


ROLE_PATTERNS: tuple[tuple[str, str], ...] = (
    ("eula", r"EULA"),
    ("port", r"(^|_)PORT(_|$)|PORT$|^PORT"),
    ("secret", r"(ADMIN|RCON|SUPERUSER|OWNER|MOD|STEAM|API|SECRET|TOKEN).*(PASS|PASSWORD|PW|PWD|TOKEN|KEY)$"),
    ("password", r"(^|_)(PASS|PASSWORD|PW|PWD)$|^(SERVER|SRV|GAME|JOIN|WORLD)_?(PASS|PASSWORD|PW|PWD)$"),
    ("name", r"^(SERVER|SRV|SESSION|HOST|GAME)_?(NAME|HOSTNAME|TITLE)$|^(HOSTNAME|SERVERNAME|SERVER_HOSTNAME|NAME)$"),
    ("players", r"MAX_?PLAYERS|^PLAYERS$|^MAX_?SLOTS$|^SLOTS$|^MAXPLAYERS$|^PLAYER_?LIMIT$"),
    ("version", r"^(MINECRAFT_|MC_|GAME_|SERVER_|BEDROCK_)?VERSION$|^VERSION$|^(MC|GAME)_VER$"),
    ("world", r"^(WORLD|WORLD_?NAME|LEVEL_?NAME|SAVE_?NAME|SAVE|LEVEL)$|(^|_)SEED$"),
)

ROLE_LABELS = {"password": "Server-Passwort", "name": "Servername im Spiel", "players": "Höchstzahl Spieler",
               "version": "Spielversion", "world": "Welt", "secret": "Admin-Passwort"}


def role_of(env: str) -> str:
    env = env.upper()
    for role, pattern in ROLE_PATTERNS:
        if re.search(pattern, env):
            return role
    return "other"


def explain_text(f: Field) -> str:
    if f.role == "password":
        return (t("Passwort zum Beitreten. Gib es deinen Mitspielern.") if f.required else
                t("Passwort zum Beitreten. Gib es deinen Mitspielern – leer lassen heißt: ohne Passwort."))
    if f.role == "secret":
        return t("Passwort für Admin-Befehle. Nicht weitergeben. Leer gelassene Pflichtfelder füllt Hatchtower zufällig.")
    if f.role == "name":
        return t("So erscheint der Server in der Serverliste des Spiels.")
    if f.role == "players":
        return t("Wie viele Spieler gleichzeitig mitspielen können.")
    if f.role == "version":
        return t("Welche Spielversion installiert wird. „latest“ ist die neueste; für Mods oder Freunde mit älterer Version eine feste Nummer.")
    if f.role == "world":
        return t("Name oder Startwert (Seed) der Spielwelt. Leer lassen ist meist in Ordnung.")
    if f.role == "port":
        return t("Wird automatisch auf einen freien Port gesetzt.")
    return ""


def make_field(v: dict) -> Field:
    rules = split_rules(v.get("rules", ""))
    names = {r.split(":", 1)[0] for r in rules}
    f = Field(env=v["env"], name=v["name"] or v["env"], label=v["name"] or v["env"], description=v.get("description", ""),
              explain="", value=v.get("value", ""), default=v.get("default", ""), rules=v.get("rules", ""),
              required="required" in names, nullable="nullable" in names, editable=v.get("editable", True))
    options: list[str] = []
    for rule in rules:
        name, _, arg = rule.partition(":")
        if name == "in":
            options = [o for o in arg.split(",") if o != ""]
        elif name in ("max", "min", "size") and re.fullmatch(r"-?\d+", arg):
            number = int(arg)
            if name in ("max", "size"):
                f.max, f.maxlength = number, number
            if name in ("min", "size"):
                f.min, f.minlength = number, number
        elif name == "between" and re.fullmatch(r"-?\d+,-?\d+", arg):
            low, high = (int(x) for x in arg.split(","))
            f.min, f.max, f.minlength, f.maxlength = low, high, low, high
        elif name in ("digits", "digits_between"):
            f.digits = True
        elif name == "regex":
            f.regex = php_regex(arg)
    numeric = bool(names & {"integer", "numeric"}) or f.digits
    if not numeric:
        f.min = f.max = None
    if "boolean" in names:
        f.kind = "bool"
        f.on_value, f.off_value = ("true", "false") if f.default.lower() in ("true", "false") else ("1", "0")
    elif options and {o.lower() for o in options} in BOOL_SETS:
        f.kind = "bool"
        low = {o.lower(): o for o in options}
        on_key = next(k for k in ("1", "true", "yes", "on") if k in low)
        f.on_value, f.off_value = low[on_key], next(o for k, o in low.items() if k != on_key)
    elif options:
        f.kind, f.options = "select", options
    elif numeric:
        f.kind = "number"
        f.maxlength = f.minlength = None
    f.role = role_of(f.env)
    if f.role in ("password", "secret") and f.kind == "text":
        f.kind = "password"
    if f.role in ROLE_LABELS:
        f.label = t(ROLE_LABELS[f.role])
    f.explain = explain_text(f)
    f.important = (f.role in ("eula", "password", "name", "players", "version", "world")
                   or (f.required and not f.default.strip() and f.role not in ("port", "secret")))
    if not f.editable and f.role not in ("eula",):
        f.important = False
    return f


def fields_for(variables: list[dict]) -> list[Field]:
    return [make_field(v) for v in variables]


def check_value(f: Field, value: str) -> str | None:
    """Error message for a value, or None. Same checks the panel makes, in words a beginner understands."""
    value = str(value)
    empty = value.strip() == ""
    if empty:
        if f.required:
            return t("Bitte ausfüllen.")
        return None
    if f.kind == "bool":
        if value not in (f.on_value, f.off_value) and value.lower() not in ("0", "1", "true", "false"):
            return t("Bitte ein- oder ausschalten.")
        return None
    if f.options and value not in f.options:
        return t("Bitte einen der Werte wählen: {werte}", werte=", ".join(f.options))
    if f.kind == "number":
        if not re.fullmatch(r"-?\d+", value.strip()):
            return t("Bitte eine ganze Zahl eingeben.")
        number = int(value)
        if f.min is not None and number < f.min:
            return t("Mindestens {n}.", n=f.min)
        if f.max is not None and number > f.max:
            return t("Höchstens {n}.", n=f.max)
    else:
        if f.maxlength is not None and len(value) > f.maxlength:
            return t("Höchstens {n} Zeichen.", n=f.maxlength)
        if f.minlength is not None and len(value) < f.minlength:
            return t("Mindestens {n} Zeichen.", n=f.minlength)
    if f.regex is not None and not f.regex.search(value):
        if f.env.upper().endswith("JARFILE") or ".jar" in f.rules:
            return t("Muss ein Dateiname sein, der auf .jar endet, z. B. server.jar.")
        return t("Dieses Format passt nicht. Erlaubt laut Egg: {regel}", regel=f.rules.split("regex:", 1)[-1][:80])
    return None


def random_password() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(16))


def environment(fields: list[Field], form, server_name: str, ports: dict[str, int], eula: bool
                ) -> tuple[dict[str, str], dict[str, str]]:
    """Values for all variables from the form, with automatic values: ports, EULA, the server name for a name
    variable left at its default, random admin passwords for empty required ones. Returns (env, errors)."""
    env, errors = {}, {}
    for f in fields:
        raw = form.get(f"var__{f.env}")
        if f.kind == "bool" and raw is None and form.get(f"has__{f.env}") == "1":
            raw = f.off_value                   # an unticked checkbox sends nothing
        value = f.value if raw is None else str(raw)
        if f.role == "port" and f.env in ports and (raw is None or value.strip() in ("", f.default)):
            value = str(ports[f.env])
        if f.role == "eula":
            value = (f.on_value if f.kind == "bool" else "true") if eula else (f.off_value if f.kind == "bool" else "false")
        if f.role == "name" and server_name and value.strip() in ("", f.default.strip()):
            value = server_name[: f.maxlength or 64]
        if f.role == "secret" and f.required and not value.strip():
            value = random_password()[: f.maxlength or 16]
        if f.kind == "bool" and value.lower() in ("1", "true", "yes", "on", "0", "false", "no", "off") \
                and value not in (f.on_value, f.off_value):
            value = f.on_value if value.lower() in ("1", "true", "yes", "on") else f.off_value
        problem = check_value(f, value)
        if problem:
            errors[f.env] = problem
        env[f.env] = value
    return env, errors


# -- Sizes -----------------------------------------------------------------------------------------------------

SIZE_KEYS = ("klein", "mittel", "gross")
SIZE_LABELS = {"klein": "Klein", "mittel": "Mittel", "gross": "Groß"}
GENERAL_SIZES = ((2, 10), (4, 20), (8, 40))
STEAM_SIZES = ((4, 30), (8, 50), (12, 80))
CPU = (100, 200, 400)


def uses_steam(egg: dict) -> bool:
    text = " ".join([egg.get("startup", ""), *egg.get("images", {}).values(), *[v["env"] for v in egg.get("variables", [])]])
    return bool(re.search(r"steamcmd|SRCDS_APPID|STEAM_|wine|proton", text, re.I)) or "steam_disk_space" in egg.get("features", [])


def sizes(egg: dict, game: Game | None) -> list[dict]:
    """Small, medium, large with RAM/disk/CPU in MiB and %; a rough player count only for well-known games."""
    result = []
    for i, key in enumerate(SIZE_KEYS):
        if game and game.sizes:
            ram, disk, players = game.sizes[i]
        else:
            ram, disk = (STEAM_SIZES if uses_steam(egg) else GENERAL_SIZES)[i]
            players = None
        result.append({"key": key, "label": t(SIZE_LABELS[key]), "memory": int(ram * GB), "disk": int(disk * GB),
                       "cpu": CPU[i], "players": players,
                       "memory_text": fmt_gb(ram * GB), "disk_text": fmt_gb(disk * GB), "cores": CPU[i] // 100})
    return result


CUSTOM_RANGES = {"custom_ram": (0.25, 1024), "custom_disk": (1, 10000), "custom_cpu": (0.25, 128)}


def custom_size(values, default: dict) -> tuple[dict, str]:
    """"Eigene Größe": RAM and disk in GB and CPU in cores as typed (comma or point), next to the presets.
    Returns the size like the presets and an error text ("" = fine); missing values come from default."""
    error = ""
    numbers = {}
    for name, fallback in (("custom_ram", default["memory"] / GB), ("custom_disk", default["disk"] / GB),
                           ("custom_cpu", default["cpu"] / 100)):
        raw = str(values.get(name) or "").strip().replace(",", ".")
        low, high = CUSTOM_RANGES[name]
        try:
            value = float(raw) if raw else fallback
        except ValueError:
            value, error = fallback, t("Eigene Größe: bitte nur Zahlen eingeben, z. B. 4 oder 1,5.")
        if not low <= value <= high:
            value, error = fallback, t("Eigene Größe: RAM 0,25–1024 GB, Speicher 1–10000 GB, CPU 0,25–128 Kerne.")
        numbers[name] = value
    ram, disk, cores = numbers["custom_ram"], numbers["custom_disk"], numbers["custom_cpu"]
    return ({"key": "eigene", "label": t("Eigene Größe"), "memory": int(ram * GB), "disk": int(disk * GB),
             "cpu": int(round(cores * 100)), "players": None, "memory_text": fmt_gb(ram * GB),
             "disk_text": fmt_gb(disk * GB), "cores": cores, "ram_gb": ram, "disk_gb": disk}, error)


def fmt_gb(mib: float) -> str:
    if mib < GB:
        return f"{int(mib)} MB"
    gb = mib / GB
    return (f"{gb:.1f}".rstrip("0").rstrip(".") if gb < 10 else str(round(gb))).replace(".", ",") + " GB"


# -- Ports -----------------------------------------------------------------------------------------------------

def port_fields(fields: list[Field]) -> list[Field]:
    return [f for f in fields if f.role == "port"]


def plan_ports(free: list[dict], game: Game | None, fields: list[Field]) -> dict:
    """Pick the main port and the extra ports from the free ports of the node.
    free: [{"id", "ip", "alias", "port"}]. Main port: the usual port of the game if free, else the nearest free one
    above it with room for the extra ports, else the lowest free one. Each port variable gets its default port if
    free, the main port if its default is the game's usual port (query on the same port), else the next free port.
    Returns {"primary", "additional", "env" {VAR: port}, "missing" [port numbers to create], "ip"}."""
    plan: dict = {"primary": None, "additional": [], "env": {}, "missing": [], "ip": ""}
    by_ip: dict[str, dict[int, dict]] = {}
    for a in free:
        by_ip.setdefault(a["ip"], {})[a["port"]] = a
    wanted = game.port if game and game.port else None
    offsets = game.extra if game else ()
    variables = port_fields(fields)
    # port variables use the game's extra ports first, so only what goes beyond them counts on top
    need = max(len(offsets), sum(1 for f in variables if not _same_as_main(f, wanted)))

    def fits(ip: str, port: int) -> bool:
        ports = by_ip[ip]
        return all(port + o in ports for o in offsets) and len(ports) - 1 >= need

    candidates = sorted(free, key=lambda a: (a["port"] < (wanted or 0), abs(a["port"] - (wanted or 0)), a["port"]))
    for a in candidates:
        if fits(a["ip"], a["port"]):
            plan["primary"] = a
            break
    if plan["primary"] is None and candidates:
        plan["primary"] = candidates[0]
    if plan["primary"] is None:
        plan["missing"] = [wanted or 25565] + [(wanted or 25565) + o for o in offsets]
        base = wanted or 25565
        spare = len(offsets)                     # extra ports of the game that port variables can use
        for f in variables:
            if _same_as_main(f, wanted) or _default_port(f) in plan["missing"]:
                continue
            if spare and _default_port(f) is None:
                spare -= 1
                continue
            base += 1
            plan["missing"].append(_default_port(f) or base)
        return plan

    primary = plan["primary"]
    plan["ip"] = primary["ip"]
    taken = {primary["id"]}
    ports = by_ip[primary["ip"]]
    for offset in offsets:
        a = ports.get(primary["port"] + offset)
        if a and a["id"] not in taken:
            plan["additional"].append(a)
            taken.add(a["id"])
        else:
            plan["missing"].append(primary["port"] + offset)
    unmapped = [primary["port"] + o for o in offsets]
    for f in variables:
        if _same_as_main(f, wanted):
            plan["env"][f.env] = primary["port"]
            continue
        default = _default_port(f)
        # The game's own extra ports (e.g. query = game port + 1) serve its port variables first: by default port,
        # else in order – an egg's QUERY_PORT often has no default at all
        offset = default if default in unmapped else (unmapped[0] if unmapped and default is None else None)
        if offset is not None:
            unmapped.remove(offset)
            if offset not in plan["missing"]:
                plan["env"][f.env] = offset
            continue
        a = ports.get(default) if default else None
        if a is None or a["id"] in taken:
            a = next((ports[p] for p in sorted(ports, key=lambda p: (p < primary["port"], abs(p - primary["port"])))
                      if ports[p]["id"] not in taken), None)
        if a is None:
            plan["missing"].append(default or primary["port"] + len(plan["missing"]) + 1)
            continue
        plan["additional"].append(a)
        plan["env"][f.env] = a["port"]
        taken.add(a["id"])
    return plan


def _default_port(f: Field) -> int | None:
    value = f.default.strip()
    return int(value) if re.fullmatch(r"\d{2,5}", value) and 1024 <= int(value) <= 65535 else None


def _same_as_main(f: Field, wanted: int | None) -> bool:
    """A port variable whose default is the game's own port (e.g. Steam query on the game port) or a variable
    that is the game port itself (SERVER_PORT, GAME_PORT)."""
    env = f.env.upper()
    if re.fullmatch(r"(SERVER|GAME|SRV|MAIN)_?PORT|PORT", env):
        return True
    return wanted is not None and _default_port(f) == wanted


# -- Docker image ----------------------------------------------------------------------------------------------

def java_of(image: str, label: str = "") -> int | None:
    m = re.search(r"java[_ :-]?(\d{1,2})\b", f"{label} {image}", re.I)
    return int(m.group(1)) if m else None


def java_for_minecraft(version: str) -> int | None:
    """Java version a Minecraft (Java Edition) version needs; None = unknown (e.g. "latest")."""
    m = re.match(r"^\s*(\d+)\.(\d+)(?:\.(\d+))?", version or "")
    if not m:
        return None
    major, minor, patch = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    if major >= 26:                 # year-based versions from 2026 on
        return 25
    if major != 1:
        return None
    if minor >= 21 or (minor == 20 and patch >= 5):
        return 21
    if minor >= 18:
        return 17
    if minor == 17:
        return 16
    if minor >= 12:
        return 11 if minor == 16 else 8
    return 8


def pick_image(images: dict[str, str], game: Game | None, version: str) -> str:
    """The egg's first image, except for Minecraft Java: the Java version that fits the game version
    (the newest Java for "latest" or an unknown version)."""
    if not images:
        return ""
    first = next(iter(images.values()))
    if not (game and game.java):
        return first
    javas = {image: java_of(image, label) for label, image in images.items()}
    javas = {image: j for image, j in javas.items() if j}
    if not javas:
        return first
    need = java_for_minecraft(version)
    if need is None:
        return max(javas, key=javas.get)
    fitting = [image for image, j in javas.items() if j >= need]
    return min(fitting, key=javas.get) if fitting else max(javas, key=javas.get)


def needs_eula(egg: dict, game: Game | None, fields: list[Field]) -> bool:
    """The server only starts after accepting a licence (Minecraft Java): egg feature "eula" or a known Minecraft
    egg. An EULA variable is a normal switch then and handled through the same checkbox."""
    if any(f.role == "eula" for f in fields):
        return True
    if "eula" in [str(x).lower() for x in egg.get("features") or []]:
        return True
    return bool(game and game.java and not is_expert_egg(egg.get("name", "")))


def done_text(egg: dict) -> str:
    return str(egg.get("done") or "")
