<div align="center">

<img src="app/hatchtower/static/favicon.svg" width="88" alt="Hatchtower logo">

# Hatchtower

**English** · [Deutsch](README.de.md)

**A simple, safe web page for your game servers – for you and your friends,
without putting your server panel on the internet.**

*Hatchtower is a self-hosted game server web panel/dashboard for Pterodactyl, Pelican and Calagopus (Minecraft, Valheim and more). It is not related to Watchtower, the Docker container updater.*

**Hatchtower does not replace Pterodactyl, Pelican or Calagopus.** It sits on top of your existing panel and
controls it through the panel's API – your panel keeps running as before.

**Status: beta** – it works, but it is young and still changes quickly.

**A Claude project:** Hatchtower was written with [Claude](https://claude.ai) (Anthropic), guided and tested by me.

![Pterodactyl](https://img.shields.io/badge/Pterodactyl-1.15-5f545a)
![Pelican](https://img.shields.io/badge/Pelican-1.0-5f545a)
![Calagopus](https://img.shields.io/badge/Calagopus-1.2-5f545a)
![Languages](https://img.shields.io/badge/Languages-EN%20%7C%20DE-5f545a)
![License](https://img.shields.io/badge/License-AGPL--3.0-5f545a)

<img src="docs/screenshots/dashboard.png" alt="The Hatchtower overview with two game servers" width="100%">

</div>

---

## Contents

1. [What is Hatchtower?](#1-what-is-hatchtower)
2. [Features](#2-features)
3. [Screenshots](#3-screenshots)
4. [Requirements](#4-requirements)
5. [Installation](#5-installation)
6. [First-time setup](#6-first-time-setup)
7. [API keys](#7-api-keys)
8. [Users and permissions](#8-users-and-permissions)
9. [Backups](#9-backups)
10. [Updating](#10-updating)
11. [Troubleshooting](#11-troubleshooting)
12. [Security](#12-security)
13. [FAQ](#13-faq)
14. [License](#14-license)

---

## 1. What is Hatchtower?

Game server panels like [Pterodactyl](https://pterodactyl.io), [Pelican](https://pelican.dev) and
[Calagopus](https://calagopus.com) are made for admins. Giving friends access shows them too much and means
putting the panel on the internet.

**Hatchtower is a small website next to your panel.** It talks to the panel inside your network and shows
each person only what you allow: your friends get a simple page with status, address, password and a
restart button – you get console, files, backups, schedules and permissions. Your panel stays as it is.

**Why it exists:** I wanted my friends to manage our game servers from outside, so I made the Pterodactyl
panel reachable from the internet. The page loaded, but buttons did not react reliably and the console and
file transfers kept failing – despite reverse proxy and WebSocket tweaks. On top of that, the full panel
simply shows friends far too much. So instead of exposing the panel, Hatchtower became a small, safe front
door that keeps the panel inside the home network.

> One Hatchtower installation connects to **one** panel (with any number of Wings nodes).

## 2. Features

- **Simple view** for friends: status, address, join password, start/restart – also on phones
- **Overview** with live CPU, RAM and disk, favourites and tags; server page with history, uptime and **live console**
- **Save game in one click**: "Download save game" on the server page, as a ZIP of the current state
- **Players tab**: is anyone online? Read from the game's query (Steam, Minecraft) or console, otherwise estimated
  from network traffic – always showing which source decided, with a short history
- **File manager**: view, upload, download (also as ZIP), edit, rename, delete
- **Permissions per user and server**, permission groups compared side by side, and **invite links**
- **Automations**: restart after a crash, scheduled starts/stops/restarts with in-game warning, editable schedules
  and a history of every run
- **Backups** to a drive or SMB share, checked after writing and **restorable** in a few clicks; the panel's own
  backups can be downloaded too
- **Notifications** in the web interface (bell with filters), via Discord/webhook and email; **audit log**,
  optional **public status page**
- **Support report** without keys or passwords, for asking for help
- **Donate button** and supporter list (optional, e.g. with PayPal) to share server costs with your friends
- **Works as an app** on phones and tablets (add to home screen)
- **Create servers, guided** (optional, with an admin key): pick a game, a name and a size – node, ports, Docker
  image and startup variables are filled in from the egg; checks before creating, install progress, "how to
  connect" afterwards. Change resources, ports and startup parameters later; the full form stays as expert mode
- **Add a game**: more than 250 ready-made eggs from the pelican-eggs collections, or your own egg file
  (Pelican and Calagopus import it directly, Pterodactyl gets the file and the steps)
- **Help for beginners**: a "?" next to technical words, a first-steps checklist, plain error messages and hints
  for common start problems (EULA, Java version, port in use, memory, disk)
- **Read-only mode**, own name and logo, dark and light theme, English and German

## 3. Screenshots

All screenshots use a test panel with made-up servers and users.

**The simple view – what your friends see**

<img src="docs/screenshots/simple.png" alt="Simple view: status, address, password, restart and stop" width="100%">

**Server details** – status, resources, history; console and logs in the tabs.

<img src="docs/screenshots/server.png" alt="Server detail page" width="100%">

**Players** – who is online and how Hatchtower knows.

<img src="docs/screenshots/players.png" alt="Players tab: result, the three sources and the history" width="100%">

**Files**

<img src="docs/screenshots/files.png" alt="File manager" width="100%">

**Permissions per user and server**

<img src="docs/screenshots/user-permissions.png" alt="Permissions of a user on two servers" width="100%">

**Permission groups** side by side

<img src="docs/screenshots/permission-groups.png" alt="Permission groups compared in one table" width="100%">

**Backups** – stored, verified and ready to restore or download.

<img src="docs/screenshots/backups.png" alt="Stored backups with verification" width="100%">

<table>
  <tr>
    <td width="62%"><img src="docs/screenshots/restore.png" alt="Restoring a backup"><br>
      <sub>Restoring a backup.</sub></td>
    <td width="38%"><img src="docs/screenshots/mobile.png" alt="Hatchtower on a phone"><br>
      <sub>On a phone.</sub></td>
  </tr>
</table>

**Light theme** (switch at the bottom of the sidebar)

<img src="docs/screenshots/light-theme.png" alt="Overview in the light theme" width="60%">

## 4. Requirements

- **A panel** (Pterodactyl, Pelican or Calagopus) with an admin account to create the API keys
- **A small Linux machine**: Debian 12/13 (Ubuntu should work), e.g. a Proxmox container –
  1 CPU core, 512 MB RAM, 2 GB disk
- **Network access** from that machine to the panel and to **Wings** on each node (usually port `8080`;
  with Calagopus and its Wings proxy, the panel is enough)
- **Root access** for the installation, and internet access to GitHub for installing, updating and "Add a game"

## 5. Installation

### A) Proxmox – new container (recommended)

In the shell of your **Proxmox host**:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/skaot1910/hatchtower/main/proxmox/install.sh)"
```

Press **Enter** to accept the suggested values. The script creates a Debian container and installs
Hatchtower in it.

### B) Existing Debian or Ubuntu machine

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/skaot1910/hatchtower/main/installer/get.sh)"
```

<details>
<summary>Options</summary>

| Option | Meaning |
|---|---|
| `--port 8000` | Port of the web page (default 8000) |
| `--bind 127.0.0.1` | Only listen locally (reverse proxy on the same machine) |
| `--allow "192.168.1.5,192.168.1.10"` | Only these IPs may connect |

Usage: `bash -c "$(curl …)" _ --allow "192.168.1.5"`
</details>

<details>
<summary>Offline from a release package</summary>

Download `hatchtower-<version>.tar.gz` from **Releases**, then:

```bash
tar -xzf hatchtower-<version>.tar.gz && cd hatchtower-<version> && bash installer/install.sh
```
</details>

At the end the installer shows the **address** (`http://<ip>:8000/setup`) and a **setup code**
(valid 24 hours, new one with `hatchtower setup-token`).

## 6. First-time setup

Open the address from the installer. A wizard guides you through:

1. **Owner account** – setup code, username and password (at least 15 characters)
2. **Panel** – type, address and API key(s); the wizard shows where to find them, step by step for each panel
3. **Wings** – nodes are found and checked automatically
4. **Check and save** – everything is tested without changing anything on your panel
5. **Server administration** (optional) – asks whether you also want to create servers; then add the admin key
6. **Options** – mode, player address, time zone, default view
7. **Legal pages** (optional) – templates for imprint and privacy policy

> **Mode:** "Read and control" is recommended and preselected: start/stop, files and creating servers need it.
> "Read only" changes nothing in the panel – good for trying it out. Change it any time under
> **System → Panel → Mode**.

<img src="docs/screenshots/connection-wizard.png" alt="The connection wizard explains how to get the API key" width="80%">

## 7. API keys

**Pterodactyl and Pelican need two keys:**

1. **Application API key** (admin area → Application API / API Keys) with **all permissions on "Read"**. Pelican
   can limit it to an IP (**Allowed IPs**), Pterodactyl can't.
2. **Client API key** – status, console, files and start/stop only exist in the client API, so an application
   key can't replace it, whatever its permissions. Recommended: a **dedicated panel user** (e.g.
   `hatchtower-service`) as administrator, or as subuser of selected servers; the key of your own admin account
   works too. Pterodactyl: account icon → API Credentials. Pelican: user name at the bottom left → Profile →
   API Keys; Pelican makes a user root admin only on the command line
   (`php artisan p:user:make --admin` in `/var/www/pelican`). Set **Allowed IPs** to your Hatchtower machine.

**Calagopus needs one key** from a dedicated admin user: Admin – read nodes and servers; Server – everything
except `sftp` and `query-raw`; set **Allowed IPs**.

> **Important:** a client key can do everything its user can. Use a dedicated user, Allowed IPs and two-factor
> authentication.

**Optional admin key for server administration:** with a key that has write access (Pterodactyl/Pelican: Servers
and Allocations on "Read & Write", the rest on "Read"), owners can create servers in Hatchtower and change
resources, ports and startup parameters. If you gave the application key these rights already, it can serve as
admin key too – one key less. For **Add a game**, Pelican also needs Eggs on "Read & Write", Calagopus
`eggs.create` and `nests.read`. Without the admin key these features stay locked; add or remove it any time under
**System → Panel**.

Keys are stored encrypted and never shown again. Change them under **System → Panel**.

## 8. Users and permissions

- **Owner** may do everything; **users** only what you allow, **per server**.
- **Invite** people under **Users → By invitation link** – they choose their own password. You can attach a
  permission group and servers to the invitation.
- **Permissions**: open a user → *Permissions per server*, pick a group or single permissions.
  "All servers, including future ones" also covers new servers.
- **Permission groups**: *Create suggested groups* adds Viewer, Player and Moderator to start with.
- **Preview as user** shows the page exactly as that person sees it.

Every permission is checked on the server for every request – hiding a button is not the only protection.

## 9. Backups

1. **Backup target** (owners only): a drive under `/mnt`, `/media` or `/srv`, or an **SMB share**.
2. **Backup job**: what (whole server or folders), where and when (manually or on a schedule; every night and the
   last 7 are suggested).
   Optionally the server is stopped first and restarted afterwards, or a save command is sent first.
3. Each run writes **one ZIP per server**, verified right after writing. A list inside the ZIP
   (`HATCHTOWER-PATHS.txt`) shows where each file came from.

A job **without a target** is a **direct download**: it reads the current state from the server and stores
nothing – handy for friends who only want their save game. Backups made by the panel itself are listed
separately and can be downloaded through Hatchtower as well. Permissions decide who may see, download, start or
restore what.

**Restore** (*Backups → stored backup → Restore*): either **into a separate folder** (safe, overwrites
nothing) or **to the original place** (replaces files, deletes nothing).

Old backups are removed by **Keep: number / days**; the newest complete backup is always kept. Missed
schedules run late (up to 6 hours), failures send a notification.

**Hatchtower's own data** (users, permissions, settings) is backed up nightly to `/var/backups/hatchtower/` and kept
for 14 days – on the same disk. These copies only work together with `/etc/hatchtower/hatchtower.env`, which holds
the key for the stored API keys. For a backup you can keep elsewhere, use **System → Data → Data transfer: export**
(protected by a passphrase) and store the file on another machine.

Hatchtower's backups and your panel's own backups are separate things – Hatchtower does not replace them.

## 10. Updating

Under **System → Updates**, or on the machine:

```bash
hatchtower update
```

The database is backed up first; if the new version does not start, Hatchtower rolls back automatically.
**Back to the previous version** at any time under **System → Updates** or with `hatchtower rollback` – if the
update changed the database, the backup from before the update comes back (the page says so first).
Pre-releases are only offered if you switch on **Receive pre-releases** under **System → Updates**.
What changed is listed under [Releases](https://github.com/skaot1910/hatchtower/releases).

<details>
<summary>Uninstalling</summary>

In a Proxmox container made by the installer, simply delete the container. On another machine, as root:

```bash
systemctl disable --now hatchtower hatchtower-backup.timer hatchtower-update.path hatchtower-firewall 2>/dev/null
rm -f /etc/systemd/system/hatchtower* /usr/local/bin/hatchtower /usr/sbin/hatchtower && systemctl daemon-reload
nft delete table inet hatchtower 2>/dev/null
rm -rf /opt/hatchtower /etc/hatchtower /var/lib/hatchtower /var/lib/hatchtower-update /var/backups/hatchtower
userdel hatchtower
```

Then delete the Hatchtower API keys in your panel. Backups on your backup drive or SMB share are not touched.
</details>

## 11. Troubleshooting

| Problem | Solution |
|---|---|
| Page does not open | Check address/port, `systemctl status hatchtower`, `--allow` list |
| Setup code expired | `hatchtower setup-token` |
| No game to choose when creating a server | The panel has no egg yet – **Add a game** on the same page |
| Something broke after an update | **System → Updates → Back to the previous version** or `hatchtower rollback` |
| API key rejected (401/403) | Right key in the right field? Hatchtower IP in **Allowed IPs**? Repair under **System → Panel** |
| Console, files or backups don't work | Hatchtower cannot reach **Wings** (port `8080`) – check firewalls |
| Start/Stop buttons missing | "Read only" mode (the overview says so at the top) or missing permission |
| Backup target not writable | Run the `chown` command from the message on the **Proxmox host** |
| Forgot owner password | `hatchtower reset-password` |
| Anything else | `hatchtower selftest`, `journalctl -u hatchtower -f` |
| Asking for help | Attach a support report (**System → Status** or `hatchtower support`) – it contains no keys or passwords |

## 12. Security

- From the internet only via a **reverse proxy with HTTPS** (Caddy, Nginx, Pangolin …) and enter its IP
  under **System → Network → Reverse proxy IPs** – see [Reverse proxy and Pangolin](docs/reverse-proxy.md).
- Keep the **panel private**; only Hatchtower needs to be reachable.
- At home, downloads to the outside use your upload; cap them under **System → Network** if needed.
- Protect the client key (dedicated user, Allowed IPs, 2FA).
- Finish the setup right after installing and give people only the permissions they need.

Built in: Argon2id password hashing, login lockout, CSRF protection, strict CSP, server-side permission
checks, enforced read-only mode, encrypted storage of keys.

**Found a security problem?** Please report it privately, not as an issue – see [SECURITY.md](SECURITY.md).

## 13. FAQ

**Do my friends need a panel account?** No, only a Hatchtower account via invite link.

**Does it replace my panel?** No. Nodes and the panel's own settings stay in the panel. With an admin key you can
create servers and add games (eggs) from Hatchtower – they are created in the panel.

**Does it show player counts?** Yes, in the *Players* tab – exact where the game answers a query (Steam,
Minecraft) or logs joins in the console, otherwise as an estimate from network traffic. The source is always shown.

**Does Hatchtower phone home?** No, there is no telemetry. It only connects to your panel and Wings, to GitHub
(twice a day, to look for updates, and for the egg list when you open "Add a game"), to your game servers (Steam and Minecraft query, for the in-game server name and player count) and to the
webhooks and mail server you set up.

**Is it free?** Yes, under the AGPL-3.0.

<details>
<summary>Commands and paths</summary>

| Command | What it does |
|---|---|
| `hatchtower update` | Install the newest version (`--check` only checks) |
| `hatchtower rollback` | Back to the version before the last update |
| `hatchtower selftest` | Check the connection to panel and Wings |
| `hatchtower support` | Write a support report (addresses replaced, `--full` keeps them) |
| `hatchtower version` | Show the installed version |
| `hatchtower reset-password` | Reset a password and unlock the account |
| `hatchtower setup-token` | New setup code (only while no account exists) |

| Path | Contents |
|---|---|
| `/opt/hatchtower` | Program |
| `/etc/hatchtower/hatchtower.env` | Internal keys – **never share** |
| `/var/lib/hatchtower/hatchtower.db` | Database |
| `/var/backups/hatchtower/` | Database backups |
| `/var/lib/hatchtower-update/` | Status and log of updates started in the web interface, what a rollback needs |

</details>

**Reporting problems:** open a GitHub issue with your Hatchtower and panel version and what happened.
Never post API keys, passwords or `hatchtower.env`. Security problems go through [SECURITY.md](SECURITY.md).

## 14. License

Hatchtower is free software under the **GNU Affero General Public License v3.0**, see [`LICENSE`](LICENSE).
Copyright © 2026 skaot1910. Third-party licenses are listed in the interface under **Licenses**.

<div align="center">
<sub>Hatchtower is an independent project and is not affiliated with Pterodactyl, Pelican or Calagopus.</sub>
</div>
