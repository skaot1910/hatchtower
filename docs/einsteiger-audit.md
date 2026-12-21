# Einsteiger-Audit: „Ich will einen Minecraft-Server für meine Freunde“

Stand 21.12.2026, Hatchtower 0.43.2-pre.2. Durchgespielt auf der Test-Instanz (CT 102 am Demo-Pterodactyl CT 110):
Installer-Ausgabe und Assistent im Code gelesen, Formular „Server anlegen“ und alle Fehlerfälle per HTTP geprüft, einen
echten Paper-Server angelegt, installiert, gestartet und wieder gelöscht. Pelican und Calagopus nutzen dieselbe Vorlage
(Unterschiede nur bei Limits/Eggs) und wurden nicht einzeln durchgespielt.

Persona: betreibt zum ersten Mal einen Gameserver, kennt weder Nests, Eggs, Allocations, Docker-Images noch
Startvariablen.

## Was schon gut ist
- Installer: am Ende Adresse und Einrichtungscode, klar und kurz.
- Assistent: jeder Schritt mit „Warum?“-Kasten, Prüfbericht mit Stufen, Anleitungen für die API-Keys pro Panel.
- Ohne Admin-Key bleiben die Seiten sichtbar, mit Hinweis und Link zum Hinterlegen.
- Nach dem Anlegen erscheint auf der Übersicht eine Karte „Neuer Server“ (freigegeben für …, Statusseite/Neustart aus).
- Einladen per Link mit Vorschlags-Rechtegruppen ist einsteigertauglich.
- Kurzanleitung auf der Anlegen-Seite erklärt Ports öffnen, Router-Freigabe und DynDNS gut.

## Kritisch – Neuling kommt nicht weiter

### K1 Minecraft startet nicht: EULA wird nirgends abgefragt
Beobachtet: Server installiert, Start → Konsole „You need to agree to the EULA …“, Container beendet sich, Hatchtower
zeigt nur „offline“. Kein Hinweis, keine Lösung. Der Neuling müsste `eula.txt` im Dateimanager finden und ändern.
**Vorschlag:** Beim Anlegen eines Minecraft-Java-Eggs Pflicht-Häkchen „Ich akzeptiere die Minecraft-EULA (Link)“; nach
der Installation `eula.txt` mit `eula=true` über die Client-API schreiben. Zusätzlich auf der Serverseite die
Konsolenzeile erkennen und einen Hinweis mit Knopf „EULA akzeptieren und starten“ zeigen (hilft auch bei
bestehenden Servern).

### K2 Fehler im Formular löschen alle Eingaben
Jeder Fehler (Name leer, Variable ungültig, Zahl falsch, Panel-422) leitet per GET zurück auf ein leeres Formular. Name,
Ports, Ressourcen und Variablen sind weg.
**Vorschlag:** Fehler im selben Request rendern (Formular mit den gesendeten Werten neu anzeigen) und den Fehler am
betroffenen Feld zeigen; zusätzlich die häufigen Regeln schon im Browser prüfen (`required`, `max:`, `regex:`,
`in:`, `numeric`, `boolean`).

### K3 Panel-Fehler kommen roh und englisch an
Beispiele: „Pterodactyl responds with HTTP 422: The Server Jar File variable format is invalid.“, „… may not be
greater than 20 characters.“ Nur `required` prüft Hatchtower selbst; `regex`, `max`, `in`, `boolean` erst das Panel.
**Vorschlag:** Egg-Regeln vor dem Senden selbst prüfen und verständlich melden („Server-Jar-Datei muss auf .jar enden,
z. B. server.jar“). 422-Antworten des Panels auf das Feld abbilden (`meta.source_field` bzw. Variablenname), HTTP-Code
nur unter „Details“.

### K4 Installation ohne Rückmeldung
Nach „Server anlegen“ landet man wieder auf dem leeren Anlegen-Formular mit einer Meldung samt „Kennung 23ec1059“. Die
Installation dauerte ~2–3 Minuten (Image-Download); Hatchtower zeigte währenddessen „unbekannt“, danach „offline“, die
Knöpfe Start/Stopp waren die ganze Zeit aktiv. Panel-Status `installing`/`install_failed` wertet Hatchtower nirgends
aus; ein fehlgeschlagenes Install-Skript bliebe unbemerkt.
**Vorschlag:** Nach dem Anlegen direkt auf die neue Serverseite leiten. `status` aus der API übernehmen und als eigenen
Zustand „wird installiert …“ (mit Fortschrittsanzeige/Install-Log, Start gesperrt) bzw. „Installation fehlgeschlagen“
(mit „Neu installieren“ und Log) anzeigen; danach Karte „Fertig! So verbindest du dich“.

### K5 Java-Version passt nicht zur Spielversion – nur in der Konsole sichtbar
Beobachtet: Paper „latest“ mit Image Java 21 → „Minecraft 26.1 and newer requires … Java 25“, Server aus. Der Standard
(erstes Image der Liste) war zufällig richtig, aber das Docker-Image-Feld lädt zum Ändern ein, und alte
Minecraft-Versionen brauchen Java 8/17.
**Vorschlag:** Docker-Image unter „Erweitert“. Für Minecraft das Image aus der gewählten Version ableiten
(≤1.16 → 8/11, 1.17–1.20.4 → 17, 1.20.5–1.21.x → 21, neuer → 25); bekannte Startfehler in der Konsole erkennen
(Java-Version, EULA, Port belegt, zu wenig RAM) und als Hinweis mit Lösung auf der Serverseite zeigen.

## Hoch – Neuling scheitert wahrscheinlich oder rät

### H1 Egg-Liste statt Spielauswahl
17 Einträge wie „Minecraft · Bungeecord“, „Sponge (SpongeVanilla)“, „Source Engine · Custom Source Engine Game“, „Voice
Servers · Mumble“. Was Paper/Vanilla/Forge/Sponge unterscheidet, steht nirgends. Begriffe „Egg“ und „Node“ ohne
Erklärung im ersten Schritt.
**Vorschlag:** Kacheln mit bekannten Spielen (Logo, ein Satz). Bei Minecraft Unterauswahl in Klartext: „Paper –
empfohlen, schnell, Plugins“, „Vanilla – original“, „Forge – Mods“. Proxy-/Spezial-Eggs (Bungeecord, Custom Source)
nur im Expertenmodus. Zuordnung Egg → Spiel über eine kleine Tabelle bekannter Egg-Namen, Rest unter „Weitere“.

### H2 Kein Zugang, wenn das Spiel fehlt
Fehlt das Egg, verweist die Kurzanleitung auf GitHub-Repos und „im Panel importieren“ – für einen Neuling eine
Sackgasse (Panel-Admin-Bereich, JSON-Datei).
**Vorschlag:** Schritt-für-Schritt-Hinweis mit direktem Link in den Egg-Import des Panels und dem passenden Egg-Link
für das gesuchte Spiel; prüfen, ob Pelican/Calagopus einen Import über die API erlauben, dann Import aus Hatchtower.

### H3 Startvariablen technisch statt verständlich
Felder zeigen Name, Umgebungsvariable (`SERVER_JARFILE`), englische Egg-Beschreibung und „Regeln:
required|regex:/^([\w\d._-]+)(\.jar)$/“. Alle als Freitext, auch Ja/Nein- oder Auswahlwerte; Felder, die Benutzer im
Panel nicht sehen dürfen (`DL_PATH`), stehen gleichrangig daneben.
**Vorschlag:** Wichtige Variablen nach vorne (Version, Serverpasswort, Spielername/Weltname, max. Spieler), mit
deutschen/englischen Klartexten aus einer Tabelle für bekannte Variablen; `boolean`/`in:` als Schalter bzw.
Auswahlliste; technische Variablen (Jar-Datei, Download-Pfad, Build-Nummer) unter „Erweitert“; Regeln nicht roh
zeigen.

### H4 Ressourcen in MiB, ohne Bezug zur Spielerzahl, mit Widerspruch bei Backups
RAM/Swap/Speicher in MiB, „Block-IO-Gewicht“, „CPU (%)“, „CPU-Kerne“, „OOM-Killer“. Standard Backups = 1, die
Kurzanleitung sagt „mindestens 2“. „Ports, die Benutzer selbst hinzufügen dürfen“ und „Datenbanken“ ohne Erklärung.
**Vorschlag:** Größen klein/mittel/groß pro Spiel mit Angabe in GB und „reicht für ca. X Spieler“; Einzelwerte unter
„Erweitert“ (in GB eingeben). Backups-Standard 2 (oder 3). Swap/IO/Threads/OOM/Datenbanken/Zeitpläne nur im
Expertenmodus.

### H5 Keine Prüfung, ob die Node den Server tragen kann
Hatchtower liest von Nodes nur ID und Name. Freier RAM/Speicher der Node wird weder angezeigt noch geprüft; bei
Überbuchung startet der Server später nicht oder bremst andere aus.
**Vorschlag:** Node-Daten (memory, disk, overallocate, allocated_resources) lesen, vor dem Anlegen vergleichen und
klar melden („Auf ‚Homeserver‘ sind noch 3 GB RAM frei, ‚Mittel‘ braucht 4 GB – wähle ‚Klein‘ oder gib RAM frei“).

### H6 Ports: Auswahl statt Automatik, Strg/⌘-Mehrfachauswahl, kein Bezug zum Spiel
Hauptport ist der erste freie Port (hier 2456, ein Valheim-Port), nicht der Standardport des Spiels (25565 war frei).
„Weitere Ports (Mehrfachauswahl mit Strg/⌘)“ geht auf dem iPad schlecht. Ohne freie Ports: Link zur Portseite, die eine
IP-Adresse („0.0.0.0 oder 192.168.1.20“) verlangt.
**Vorschlag:** Standardport des Spiels (Tabelle, sonst Egg-Variable `SERVER_PORT`/Startbefehl) automatisch wählen,
sonst nächsten freien in der Nähe; Zusatzports (Query/RCON) nach Spiel automatisch. Fehlt ein Port: Knopf „Port
25565 anlegen“ mit vorausgefüllter IP der Node. Portauswahl nur unter „Erweitert“.

### H7 Drei API-Keys für Pterodactyl
Application-Key (lesen), Client-Key und Admin-Key werden an verschiedenen Stellen im Panel erstellt. „Server anlegen“
braucht außerdem den Modus „Lesen und steuern“ (Standard „Nur lesen“). Wer im Assistenten „Überspringen“ wählt,
merkt erst beim Anlegen, dass es gesperrt ist.
**Vorschlag:** Im Assistenten fragen „Willst du mit Hatchtower auch neue Server anlegen?“ – Ja führt zu Admin-Key
und „Lesen und steuern“. Prüfen, ob ein Admin-Key den lesenden Application-Key ersetzen kann (gleicher Key-Typ, mehr
Rechte), dann nur noch zwei Keys. Die Sperrmeldung beim Anlegen nennt beide Ursachen mit je einem Knopf.

### H8 Startbefehl als offenes Textfeld im Hauptformular
Der Startbefehl (`java -Xms128M … -jar {{SERVER_JARFILE}}`) steht editierbar mitten im Formular; ein Tippfehler macht
den Server unstartbar.
**Vorschlag:** Nur unter „Erweitert“, mit „Auf Standard des Eggs zurücksetzen“.

## Mittel – verwirrend, aber lösbar

### M1 „Besitzer im Panel“
Auswahl eines Panel-Benutzers; der Neuling versteht den Unterschied zu Hatchtower-Benutzern nicht.
**Vorschlag:** Standard = Panel-Benutzer des Admin-Keys bzw. erster Admin, Feld unter „Erweitert“.

### M2 Node-Auswahl auch bei nur einer Node
Ein eigener Formularschritt („Weiter zum Formular“, ganzer Seitenwechsel) nur für Node und Egg.
**Vorschlag:** Bei einer Node gar nicht fragen; bei mehreren automatisch die mit den meisten freien Ressourcen
vorschlagen.

### M3 Leere Übersicht ohne nächsten Schritt
Owner ohne Server sieht „Noch keine Server sichtbar … Lade die Seite in ein paar Sekunden neu.“ – kein Hinweis auf
„Server anlegen“. „Server anlegen“ ist nur über Server → Knopf erreichbar.
**Vorschlag:** Leerer Zustand mit Knopf „Ersten Server anlegen“ (oder Hinweis auf fehlenden Admin-Key).

### M4 „So verbindest du dich“ fehlt nach dem Anlegen
Die Serverseite zeigt „Adresse play.example.com:25566“ nur, wenn unter Netzwerk eine öffentliche Adresse eingetragen
ist; sonst „intern 192.168.178.97:25566“. Dass Freunde von außen den Port im Router freigegeben brauchen, steht nur in
der eingeklappten Kurzanleitung.
**Vorschlag:** Fertig-Karte auf der Serverseite: Adresse zum Kopieren, Spielanleitung („Minecraft → Multiplayer →
Server hinzufügen“), Ampel „von außen erreichbar?“ (falls prüfbar) bzw. Hinweis Router-Freigabe mit Port und
Protokoll.

### M5 „Freunde einladen“ ist doppeldeutig
Zum Mitspielen brauchen Freunde nur Adresse (+ ggf. Passwort/Whitelist); zum Mitverwalten einen Hatchtower-Zugang. Die
Oberfläche erklärt nur Letzteres.
**Vorschlag:** In der Fertig-Karte beides trennen: „Zum Mitspielen: Adresse teilen“ und „Zum Starten/Verwalten:
einladen“ (Link auf Einladung mit Gruppe „Spieler“ und diesem Server vorausgewählt).

### M6 Start während der Installation
Start/Neustart sind während `installing` aktiv; das Panel antwortet dann mit HTTP 409 (nicht getestet, Pterodactyl-
Verhalten), Hatchtower würde den Rohtext zeigen.
**Vorschlag:** Mit K4 erledigt (Knöpfe gesperrt, Erklärung).

### M7 Fehlermeldung bei fehlendem Admin-Key im POST
„Für diese Funktion braucht Hatchtower einen Admin-Key mit Schreibrechten.“ – ohne Link.
**Vorschlag:** Link „Admin-Key hinterlegen“ ergänzen (wie im Hinweiskasten).

## Niedrig – Feinschliff

- N1 Begriffe ohne Erklärung, auch im Expertenteil: Egg, Node, Allocation (nur in Klammern auf der Portseite),
  Docker-Image, OOM-Killer, Block-IO. Vorschlag: kleines Glossar (Tooltip „?“ mit einem Satz, DE/EN).
- N2 Beschreibungen der Egg-Variablen sind immer englisch (kommen aus dem Egg). Vorschlag: eigene Texte für bekannte
  Variablen (siehe H3), sonst Egg-Text.
- N3 Meldung nach dem Anlegen nennt die „Kennung“ statt eines Links. Vorschlag: mit K4 erledigt.
- N4 „Nach der Installation automatisch starten“ ist aus. Vorschlag: im geführten Ablauf an, wenn alle Pflichtangaben
  (EULA) da sind.
- N5 Die Kurzanleitung ist ein langer eingeklappter Block oben. Vorschlag: Inhalte an die passenden Schritte verteilen.
- N6 Anlegen-Formular nicht für das iPad optimiert (Mehrfachauswahl, lange Selects). Vorschlag: mit H1/H6 erledigt.

## Nicht geprüft
- Pelican und Calagopus einzeln (gleiche Vorlage; Calagopus ohne Threads/OOM, mit Zeitplänen, ein Key).
- Volle Node (Pterodactyl prüft bei fester Port-Zuweisung keine Überbuchung; Verhalten von Pelican/Calagopus offen).
- Install-Skript, das fehlschlägt (`install_failed`).
