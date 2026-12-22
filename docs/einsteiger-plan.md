# Plan: Hatchtower einsteigerfreundlich

Grundlage: `docs/einsteiger-audit.md`. Ziel: Wer zum ersten Mal einen Gameserver betreibt, legt ihn ohne Fachwissen
an – für jedes Egg (Minecraft, Enshrouded, Valheim, Palworld, ARK …), nicht nur für einzelne Spiele. Erfahrene
Nutzer behalten den vollen Zugriff über „Erweitert“.

Leitlinie: Was im Egg steht, wird ausgewertet (Variablenregeln, Variablennamen, Features wie `eula`/`java_version`,
Standardwerte). Eine kleine Tabelle bekannter Spiele ergänzt nur Komfort (Spielerzahl je Größe, Klartexte), nie
Pflicht. Keine Spiellogos im Repo (Initialen wie bei den Serverkarten), kein externer Portprüfdienst.

## Stand (22.12.2026, 0.43.2-pre.3)
Schritte 1–7 umgesetzt und auf den Test-Instanzen geprüft (Pterodactyl CT 102, Pelican CT 121, Calagopus CT 122:
anlegen, installieren, starten, löschen). Nicht umgesetzt: Links in Kurzmeldungen (M7), Installationsfortschritt als
Balken (die Konsole zeigt das Installationsprotokoll).

## Schritte (einzeln auslieferbar)

1. **Rollback auf die vorherige Version** – `hatchtower rollback` und Knopf unter System → Updates. Das Update hebt
   Programm, Installer und Datenbank-Sicherung der vorherigen Version auf; hat das Update das Datenbankschema
   geändert, wird die Sicherung von vor dem Update zurückgespielt (mit Warnung, was verloren geht), sonst bleibt die
   Datenbank.
2. **Egg-Auswertung** (`eggsetup.py`): Variablen nach Rolle (wichtig/erweitert/automatisch), Feldtyp aus den
   Regeln (Schalter, Auswahl, Zahl mit Grenzen, Text mit Länge/Muster), Prüfung aller gängigen Regeln in Hatchtower
   mit verständlichen Meldungen, Port-Variablen, Spielgruppen für Kacheln, Größen-Voreinstellungen.
3. **Geführtes Anlegen**: Spiel als Kacheln (gruppiert, Suche), Name, Größe klein/mittel/groß in GB mit Hinweis,
   wichtige Startvariablen vorne mit Klartext, Rest unter „Erweitert“ (Node, Ports, Image, Startbefehl, Limits,
   Besitzer). Node und Ports automatisch (Standardport des Eggs, Zusatzports für Query/RCON). Fehler bleiben am Feld,
   Eingaben gehen nicht verloren. Expertenmodus = bisheriges Formular.
4. **Vorabprüfung**: Admin-Key, Modus, freie Ports, freier RAM/Speicher der Node – mit Ursache und Knopf zur Lösung.
5. **Nach dem Anlegen**: Weiter zur Serverseite; Zustand „wird installiert“ (Start gesperrt) bzw. „Installation
   fehlgeschlagen“ (Neu installieren); Karte „So verbindest du dich“ (Adresse kopieren, Router-Freigabe mit Ports und
   Protokoll, nächste Schritte: Backups, Neustart nach Absturz, Freunde einladen).
6. **EULA und typische Startfehler**: EULA-Häkchen beim Anlegen (Egg-Feature `eula`), `eula.txt` nach der
   Installation; Hinweise auf der Serverseite für EULA, falsche Java-Version, Port belegt, zu wenig RAM,
   voller Speicher – mit Knopf zur Lösung, wo möglich.
7. **Erste Schritte und leere Zustände**: Checkliste für Owner auf der Übersicht, leere Übersicht mit „Ersten Server
   anlegen“, Sperrhinweise mit Links (Admin-Key, Modus), Backups-Standard 2.

## Später (freigegeben, umgesetzt in 0.43.2-pre.4)
- Assistent: Frage „Auch Server anlegen?“ steuert Admin-Key und Modus; prüfen, ob der Admin-Key den lesenden
  Application-Key ersetzen kann.
- Glossar-Tooltips (Egg, Node, Port, Image, Wings).
- Einfach-Ansicht der Serverseite entschlacken (Technik zur Spielererkennung nur in „Alles“).
- Bekannte Konfigurationsdateien im Dateimanager hervorheben.
- Rohe Panel-Fehler auch außerhalb des Anlegens in verständliche Sätze übersetzen.
