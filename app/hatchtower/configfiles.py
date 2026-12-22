"""Well-known settings files of game servers: the file manager marks them and says in a few words what they do."""
from __future__ import annotations

import re

# lower-case file name → what it is for (German key, English in locales/en.json)
NAMES: dict[str, str] = {
    "server.properties": "Haupteinstellungen von Minecraft: Spielmodus, Schwierigkeit, Spielerzahl, Whitelist, Port",
    "eula.txt": "Zustimmung zur Minecraft-Lizenz (eula=true)",
    "ops.json": "Minecraft-Admins (Operatoren)",
    "whitelist.json": "Minecraft-Spieler, die beitreten dürfen, wenn die Whitelist an ist",
    "banned-players.json": "Gesperrte Minecraft-Spieler",
    "banned-ips.json": "Gesperrte IP-Adressen (Minecraft)",
    "bukkit.yml": "Plugin-Server-Einstellungen (Bukkit/Paper)",
    "spigot.yml": "Leistungs- und Spieleinstellungen (Spigot/Paper)",
    "paper-global.yml": "Paper-Einstellungen für den ganzen Server",
    "paper-world-defaults.yml": "Paper-Einstellungen für alle Welten",
    "purpur.yml": "Purpur-Einstellungen",
    "serverconfig.txt": "Einstellungen des Terraria-Servers: Welt, Spielerzahl, Passwort",
    "serverconfig.xml": "Einstellungen von 7 Days to Die",
    "server-settings.json": "Einstellungen des Factorio-Servers",
    "enshrouded_server.json": "Einstellungen von Enshrouded: Name, Passwort, Spielerzahl",
    "palworldsettings.ini": "Spieleinstellungen von Palworld",
    "gameusersettings.ini": "Spieleinstellungen (ARK, Palworld und andere Unreal-Spiele)",
    "game.ini": "Erweiterte Spieleinstellungen (Unreal-Spiele wie ARK)",
    "server.cfg": "Server-Einstellungen (Source-Spiele wie Counter-Strike, Garry's Mod)",
    "autoexec.cfg": "Befehle, die beim Start ausgeführt werden (Source-Spiele)",
    "adminlist.txt": "Valheim-Admins (Steam-IDs)",
    "bannedlist.txt": "Gesperrte Valheim-Spieler",
    "permittedlist.txt": "Valheim-Spieler, die beitreten dürfen",
    "servertest.ini": "Einstellungen von Project Zomboid",
    "ts3server.ini": "Einstellungen des TeamSpeak-Servers",
    "murmur.ini": "Einstellungen des Mumble-Servers",
    "mumble-server.ini": "Einstellungen des Mumble-Servers",
}
PATTERNS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"^servertest_sandboxvars\.lua$|_sandboxvars\.lua$"), "Spielregeln von Project Zomboid (Sandbox)"),
    (re.compile(r"^config\.(yml|yaml)$"), "Einstellungen des Plugins oder Mods in diesem Ordner"),
)


def describe(name: str) -> str | None:
    low = name.lower()
    if low in NAMES:
        return NAMES[low]
    for pattern, text in PATTERNS:
        if pattern.search(low):
            return text
    return None
