"""Short explanations of the words beginners stumble over (shown as "?" next to them and on /glossar).
German texts are the keys; the English ones are in locales/en.json."""

TERMS: dict[str, tuple[str, str]] = {
    "panel": ("Panel", "Die Verwaltung, in der deine Gameserver eigentlich angelegt sind: Pterodactyl, Pelican oder "
                       "Calagopus. Hatchtower liest von dort und steuert darüber."),
    "node": ("Node", "Ein Rechner, auf dem Gameserver laufen. Im Panel kann es einen oder mehrere geben; jeder Server "
                     "läuft auf genau einer Node."),
    "wings": ("Wings", "Das Programm auf jeder Node, das die Gameserver startet und stoppt und ihre Konsole und Dateien "
                       "bereitstellt. Hatchtower spricht dafür direkt mit Wings."),
    "egg": ("Egg", "Eine Vorlage für ein Spiel: wie der Server installiert und gestartet wird und welche Einstellungen es "
                   "gibt. Für jedes Spiel (oder jede Spielvariante wie Paper oder Forge) gibt es ein eigenes Egg."),
    "port": ("Port", "Eine Nummer, unter der ein Server im Netz erreichbar ist, z. B. 25565 bei Minecraft. Jeder Server "
                     "braucht eigene Ports; im Panel heißen sie Allocations. Damit Freunde von außen mitspielen, muss "
                     "der Port im Router freigegeben sein."),
    "image": ("Docker-Image", "Die Laufzeitumgebung, in der der Server läuft, z. B. mit einer bestimmten Java-Version. "
                              "Das Egg bringt passende Images mit."),
    "startvar": ("Startvariablen", "Einstellungen, die das Egg vorgibt, z. B. Spielversion, Servername oder Passwort. "
                                   "Sie gelten ab dem nächsten Start."),
    "apikey": ("API-Key", "Ein Schlüssel, mit dem Hatchtower im Panel lesen oder ändern darf. Was er darf, legst du beim "
                          "Erstellen im Panel fest; du kannst ihn dort jederzeit wieder löschen."),
    "adminkey": ("Admin-Key", "Ein API-Key mit Schreibrechten im Admin-Bereich des Panels. Nur damit kann Hatchtower "
                              "Server anlegen und ihre Einstellungen ändern."),
    "query": ("Query", "Ein Abfrageweg, über den ein Gameserver Name und Spielerzahl meldet. Manche Spiele brauchen dafür "
                       "einen eigenen Port."),
    "rcon": ("RCON", "Fernsteuerung eines Gameservers mit eigenem Passwort, z. B. für Admin-Befehle. Das Passwort nicht "
                     "weitergeben."),
    "eula": ("EULA", "Die Lizenzbedingungen eines Spiels. Minecraft startet erst, wenn sie akzeptiert sind."),
    "owner": ("Owner", "Rolle in Hatchtower, die alles darf: Benutzer verwalten, Server anlegen, Einstellungen ändern."),
}
