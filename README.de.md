<div align="center">

<img src="app/hatchtower/static/favicon.svg" width="88" alt="Hatchtower-Logo">

# Hatchtower

[English](README.md) · **Deutsch**

**Eine einfache, sichere Webseite für deine Gameserver – für dich und deine Freunde,
ohne dein Server-Panel ins Internet zu stellen.**

Selbst gehostet, für [Pterodactyl](https://pterodactyl.io), [Pelican](https://pelican.dev) und [Calagopus](https://calagopus.com)

![Pterodactyl](https://img.shields.io/badge/Pterodactyl-1.15-5f545a)
![Pelican](https://img.shields.io/badge/Pelican-1.0-5f545a)
![Calagopus](https://img.shields.io/badge/Calagopus-1.2-5f545a)
![Sprachen](https://img.shields.io/badge/Sprachen-DE%20%7C%20EN-5f545a)
![Lizenz](https://img.shields.io/badge/Lizenz-AGPL--3.0-5f545a)

<img src="docs/screenshots/dashboard.png" alt="Serverübersicht mit zwei laufenden Gameservern" width="100%">

[Funktionen](#funktionen) · [Screenshots](#screenshots) · [Installation](#installation) · [Erste Einrichtung](#erste-einrichtung) ·
[Freunde einladen](#freunde-einladen) · [Backups](#backups) · [Aktualisieren](#aktualisieren) · [Hilfe](#hilfe-bei-problemen) ·
[Sicherheit](#sicherheit) · [Fragen](#häufige-fragen)

</div>

> **Beta:** Hatchtower funktioniert, ist aber jung und ändert sich noch schnell. Geschrieben mit
> [Claude](https://claude.ai) (Anthropic), von mir angeleitet und getestet.

## Was ist Hatchtower?

Panels wie Pterodactyl sind für Admins gemacht. Deine Freunde sehen dort viel zu viel, und du müsstest das ganze Panel
ins Internet stellen, damit sie einen Server neu starten können.

**Hatchtower ist die Haustür davor.** Es spricht im Heimnetz mit deinem Panel und zeigt jeder Person nur, was du
erlaubst: Freunde sehen Status, Adresse, Passwort und einen Startknopf, du bekommst dazu Konsole, Dateien, Backups,
Zeitpläne und Rechte. Dein Panel ersetzt es nicht. Es läuft weiter wie bisher und bleibt privat.

Entstanden ist es, weil unser Pterodactyl-Panel von unterwegs nie zuverlässig lief und Freunden ohnehin zu viel zeigte.

## Funktionen

**Für deine Freunde**
- Einfache Ansicht mit Spiel, Status, Adresse, Passwort, Start und Neustart, auch als App auf dem Handy
- Spielstand mit einem Klick herunterladen und sehen, ob gerade jemand online ist

**Für dich**
- Übersicht mit CPU, RAM und Speicher, Live-Konsole, Verlauf und Dateiverwaltung
- Zeitpläne mit Vorwarnung im Spiel und automatischer Neustart nach einem Absturz
- Backups auf ein Laufwerk oder eine Netzwerkfreigabe, geprüft und mit wenigen Klicks wiederhergestellt
- Neue Server in drei Schritten: Spiel, Name, Größe. Den Rest füllt Hatchtower aus. Über 250 Spiele lassen sich hinzufügen
- Meldungen in der Oberfläche, per Discord, Webhook oder E-Mail

**Wer darf was**
- Rechte pro Person und Server, Rechtegruppen, Einladungslinks und ein Protokoll aller Aktionen
- Modus „Nur lesen“, der jede Änderung am Panel sperrt

**Außerdem:** öffentliche Statusseite, eigenes Logo, Spenden-Knopf, helles und dunkles Farbschema, Deutsch und Englisch, ein
„?“ neben jedem Fachwort.

## Screenshots

Alle Bilder zeigen eine Testinstallation auf Englisch.

<table>
  <tr>
    <td width="70%"><img src="docs/screenshots/simple.png" alt="Einfache Ansicht: Spiel, Status, Adresse, Passwort und Knöpfe"><br>
      <sub><b>Einfache Ansicht</b> – das sehen deine Freunde</sub></td>
    <td width="30%"><img src="docs/screenshots/mobile.png" alt="Einfache Ansicht auf dem Handy"><br>
      <sub><b>Auf dem Handy</b></sub></td>
  </tr>
</table>

**Serverseite** – Zustand und Verlauf, alles Weitere in den Reitern

<img src="docs/screenshots/server.png" alt="Seite eines Servers mit Ressourcen und Verlauf" width="100%">

**Rechte pro Person und Server**

<img src="docs/screenshots/user-permissions.png" alt="Rechte einer Person auf zwei Servern" width="100%">

<details>
<summary><b>Weitere Bilder:</b> Spieler, Dateien, Rechtegruppen, Backups, helles Farbschema</summary>

<br>

**Spieler** – ob jemand online ist und woher Hatchtower das weiß

<img src="docs/screenshots/players.png" alt="Reiter Spieler" width="100%">

**Dateien**

<img src="docs/screenshots/files.png" alt="Dateiverwaltung" width="100%">

**Rechtegruppen** im Vergleich

<img src="docs/screenshots/permission-groups.png" alt="Rechtegruppen in einer Tabelle" width="100%">

**Gespeicherte Backups**

<img src="docs/screenshots/backups.png" alt="Liste gespeicherter und geprüfter Backups" width="100%">

**Backup wiederherstellen**

<img src="docs/screenshots/restore.png" alt="Auswahl, wohin ein Backup zurückgespielt wird" width="100%">

**Helles Farbschema**

<img src="docs/screenshots/light-theme.png" alt="Serverübersicht im hellen Farbschema" width="100%">

</details>

## Installation

Du brauchst ein laufendes Panel mit Admin-Konto und einen kleinen Rechner oder Container mit **Debian 12/13** (Ubuntu
sollte gehen): 1 CPU-Kern, 512 MB RAM, 2 GB Speicher. Er muss das Panel und **Wings** auf jedem Node erreichen (meist
Port `8080`).

**Proxmox (empfohlen):** In der Shell des Proxmox-Hosts ausführen und die Vorschläge mit Enter bestätigen. Das Skript
legt einen eigenen Container an.

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/skaot1910/hatchtower/main/proxmox/install.sh)"
```

**Vorhandener Debian- oder Ubuntu-Rechner,** als root:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/skaot1910/hatchtower/main/installer/get.sh)"
```

Noch kein Panel? Auf Proxmox richtet `bash -c "$(curl -fsSL https://raw.githubusercontent.com/skaot1910/hatchtower/main/proxmox/pelican.sh)"` Pelican,
Wings und Hatchtower zusammen für dein Heimnetz ein.

Am Ende stehen die **Adresse** (`http://<ip>:8000/setup`) und ein **Einrichtungscode**. Er gilt 24 Stunden, einen neuen gibt es
mit `hatchtower setup-token`.

<details>
<summary>Optionen und Installation ohne Internet</summary>

| Option | Bedeutung |
|---|---|
| `--port 8000` | Port der Webseite (Standard 8000) |
| `--bind 127.0.0.1` | Nur lokal erreichbar, für einen Reverse-Proxy auf demselben Rechner |
| `--allow "192.168.1.5,192.168.1.10"` | Nur diese IPs dürfen zugreifen |

Optionen hinter `_` anhängen: `bash -c "$(curl …)" _ --allow "192.168.1.5"`

Ohne Internet: `hatchtower-<version>.tar.gz` unter [Releases](https://github.com/skaot1910/hatchtower/releases)
herunterladen und auf den Rechner kopieren, dann:

```bash
tar -xzf hatchtower-<version>.tar.gz && cd hatchtower-<version> && bash installer/install.sh
```
</details>

## Erste Einrichtung

Öffne die Adresse aus dem Skript. Der Assistent fragt nacheinander:

1. **Konto** – Einrichtungscode, Name und Passwort
2. **Zweck** – nur ansehen, Server steuern (empfohlen) oder auch neue Server anlegen
3. **Panel** und **Client-Key** – Adresse und API-Keys, mit Anleitung und Link zur richtigen Seite im Panel
4. **Prüfen und speichern** – alles wird getestet, am Panel ändert sich dabei nichts
5. **Für deine Freunde** (optional) – Adresse zum Verbinden und einfache oder volle Ansicht

Du kannst jederzeit unterbrechen: Auf der Übersicht geht es mit **Einrichtung fortsetzen** weiter.

<img src="docs/screenshots/setup.png" alt="Der Assistent fragt, was du mit Hatchtower machen willst" width="80%">

<details>
<summary>Welche API-Keys braucht Hatchtower?</summary>

<br>

| Panel | Keys |
|---|---|
| **Pterodactyl, Pelican** | **Application-API-Key** mit Leserechten und **Client-API-Key** |
| **Calagopus** | ein API-Key eines eigenen Benutzers mit Admin-Rechten |

- **Eigener Benutzer:** Ein Client-Key darf alles, was sein Benutzer darf. Leg dafür einen Panel-Benutzer nur für
  Hatchtower an, mit langem Passwort, Zwei-Faktor-Anmeldung und der IP von Hatchtower bei **Allowed IPs**.
- **Server anlegen:** Gib dem Application-Key bei **Servers** und **Allocations** „Read & Write“. Für „Spiel hinzufügen“
  braucht Pelican das auch bei **Eggs**, Calagopus `eggs.create`. Wer die Schreibrechte trennen will, hinterlegt unter
  **System → Panel** einen eigenen Admin-Key.
- Die Keys werden verschlüsselt gespeichert und nie wieder angezeigt. Ändern kannst du sie unter **System → Panel**.
</details>

## Freunde einladen

1. **Benutzer → Einladungen:** Rechtegruppe und Server wählen, Link erstellen und verschicken. Dein Freund wählt Name und
   Passwort selbst und braucht kein Panel-Konto.
2. Noch keine Rechtegruppen? **Vorschlagsgruppen anlegen** erstellt Zuschauer, Spieler und Moderator.
3. **Vorschau als …** auf der Seite des Benutzers zeigt dir genau das, was er sieht.

Owner dürfen alles, Benutzer nur, was du pro Server freigibst. „Alle Server, auch künftige“ gilt automatisch für neue Server.

Damit Freunde von außerhalb deines Netzes auf die Seite kommen, lies zuerst [Sicherheit](#sicherheit).

## Backups

1. **Backup-Ziel** anlegen: ein Laufwerk unter `/mnt`, `/media` oder `/srv` oder eine Netzwerkfreigabe (SMB).
2. **Neuer Job:** Server oder einzelne Ordner wählen. Vorgeschlagen sind jede Nacht und die letzten 7 Backups.

Jeder Lauf schreibt ein ZIP pro Server und prüft es danach. Das neueste vollständige Backup wird nie automatisch gelöscht.
**Wiederherstellen** geht in einen eigenen Ordner, dann wird nichts überschrieben, oder an den ursprünglichen Ort. Backups, die
dein Panel selbst anlegt, stehen getrennt daneben und lassen sich herunterladen.

> **Hatchtowers eigene Daten** (Benutzer, Rechte, Einstellungen) werden jede Nacht nach `/var/backups/hatchtower/` gesichert,
> aber auf derselben Platte. Für eine Kopie an einem anderen Ort nutze **System → Daten → Datenumzug: Exportieren**.

## Aktualisieren

Unter **System → Updates** oder auf dem Rechner:

```bash
hatchtower update
```

Vorher wird die Datenbank gesichert. Startet die neue Version nicht, geht Hatchtower von selbst zurück. Zur vorherigen Version
kommst du auch später, mit dem Knopf auf derselben Seite oder mit `hatchtower rollback`. Was sich geändert hat, steht unter
[Releases](https://github.com/skaot1910/hatchtower/releases).

<details>
<summary>Deinstallieren</summary>

Hast du das Proxmox-Skript benutzt, lösche einfach den Container. Auf einem anderen Rechner als root:

```bash
systemctl disable --now hatchtower hatchtower-backup.timer hatchtower-update.path hatchtower-firewall 2>/dev/null
rm -f /etc/systemd/system/hatchtower* /usr/local/bin/hatchtower /usr/sbin/hatchtower && systemctl daemon-reload
nft delete table inet hatchtower 2>/dev/null
rm -rf /opt/hatchtower /etc/hatchtower /var/lib/hatchtower /var/lib/hatchtower-update /var/backups/hatchtower
userdel hatchtower
```

Danach die Hatchtower-Keys im Panel löschen. Backups auf dem Backup-Ziel bleiben erhalten.
</details>

## Hilfe bei Problemen

| Problem | Lösung |
|---|---|
| Seite öffnet sich nicht | Adresse und Port prüfen, dann `systemctl status hatchtower` |
| Einrichtungscode abgelaufen | `hatchtower setup-token` |
| Passwort vergessen | `hatchtower reset-password` |
| API-Key abgelehnt (401/403) | Richtiger Key im richtigen Feld? IP von Hatchtower bei **Allowed IPs**? Prüfen unter **System → Panel** |
| Konsole, Dateien oder Backups gehen nicht | Hatchtower erreicht **Wings** nicht (Port `8080`): Firewalls prüfen |
| Startknöpfe fehlen | Modus „Nur lesen“ oder fehlendes Recht |
| Kein Spiel zur Auswahl beim Anlegen | **Spiel hinzufügen** auf derselben Seite |
| Backup-Ziel nicht beschreibbar | Den Befehl aus der Meldung auf dem **Proxmox-Host** ausführen |
| Nach einem Update geht etwas nicht | `hatchtower rollback` |

Nichts davon hilft? `hatchtower selftest` prüft die Verbindung. Für ein
[Issue](https://github.com/skaot1910/hatchtower/issues) häng bitte den **Support-Bericht** an (**System → Zustand** oder
`hatchtower support`), er enthält keine Keys und Passwörter. Poste nie API-Keys oder `hatchtower.env`.

<details>
<summary>Alle Befehle und Pfade</summary>

| Befehl | Was er tut |
|---|---|
| `hatchtower update` | Neueste Version installieren (`--check` prüft nur) |
| `hatchtower rollback` | Zurück zur Version vor dem letzten Update |
| `hatchtower selftest` | Verbindung zu Panel und Wings prüfen |
| `hatchtower support` | Support-Bericht schreiben (Adressen ersetzt, `--full` behält sie) |
| `hatchtower reset-password` | Passwort zurücksetzen und Konto entsperren |
| `hatchtower setup-token` | Neuer Einrichtungscode, solange es kein Konto gibt |
| `hatchtower version` | Installierte Version anzeigen |

| Pfad | Inhalt |
|---|---|
| `/opt/hatchtower` | Programm |
| `/etc/hatchtower/hatchtower.env` | Interne Schlüssel, **nie weitergeben**. Ohne sie sind Sicherungen der Datenbank wertlos |
| `/var/lib/hatchtower/hatchtower.db` | Datenbank |
| `/var/backups/hatchtower/` | Sicherungen der Datenbank, 14 Tage |
</details>

## Sicherheit

- **Panel privat lassen.** Nur Hatchtower muss erreichbar sein.
- **Aus dem Internet nur mit HTTPS** über einen Reverse-Proxy (Caddy, Nginx, Pangolin …). Dessen IP trägst du unter
  **System → Allgemein** ein. Anleitung: [Reverse-Proxy und Pangolin](docs/reverse-proxy.de.md).
- **Den Client-Key schützen:** eigener Benutzer, Allowed IPs, Zwei-Faktor-Anmeldung.
- **Einrichtung gleich abschließen** und nur Rechte vergeben, die jemand braucht.

Eingebaut sind Argon2id-Passwort-Hashes, eine Sperre nach Fehlversuchen, CSRF-Schutz, eine strenge Content Security Policy,
verschlüsselte Keys und eine Rechteprüfung bei jeder Anfrage auf dem Server.

**Sicherheitslücke gefunden?** Bitte vertraulich melden, nicht als Issue: [SECURITY.md](SECURITY.md).

## Häufige Fragen

**Ersetzt Hatchtower mein Panel?** Nein. Nodes, Benutzer und Einstellungen des Panels bleiben dort. Auch Server, die du in
Hatchtower anlegst, liegen im Panel.

**Geht es mit mehreren Panels oder Nodes?** Eine Installation verbindet sich mit einem Panel und beliebig vielen Nodes.

**Woher kommt die Spielerzahl?** Aus der Abfrage des Spiels (Steam, Minecraft) oder der Konsole, sonst geschätzt aus dem
Netzwerkverkehr. Die Quelle steht immer dabei.

**Sendet Hatchtower Daten nach Hause?** Nein, es gibt keine Telemetrie. Es spricht nur mit deinem Panel und Wings, deinen
Gameservern, GitHub (Updates und Spieleliste) und den Webhooks und dem Mailserver, die du einrichtest.

**Hat es mit Watchtower zu tun?** Nein, das ist ein Updater für Docker-Container.

## Lizenz

Freie Software unter der [GNU AGPL v3.0](LICENSE), kostenlos. Copyright © 2026 skaot1910. Die Lizenzen der Abhängigkeiten stehen in
der Oberfläche unter **Lizenzen**.

<div align="center">
<sub>Hatchtower ist ein unabhängiges Projekt und gehört nicht zu Pterodactyl, Pelican oder Calagopus.</sub>
</div>
