<div align="center">

<img src="app/hatchtower/static/favicon.svg" width="88" alt="Hatchtower logo">

# Hatchtower

**English** · [Deutsch](README.de.md)

**A simple, safe web page for your game servers – for you and your friends,
without putting your server panel on the internet.**

Self-hosted, for [Pterodactyl](https://pterodactyl.io), [Pelican](https://pelican.dev) and [Calagopus](https://calagopus.com)

![Pterodactyl](https://img.shields.io/badge/Pterodactyl-1.15-5f545a)
![Pelican](https://img.shields.io/badge/Pelican-1.0-5f545a)
![Calagopus](https://img.shields.io/badge/Calagopus-1.2-5f545a)
![Languages](https://img.shields.io/badge/Languages-EN%20%7C%20DE-5f545a)
![License](https://img.shields.io/badge/License-AGPL--3.0-5f545a)

<img src="docs/screenshots/dashboard.png" alt="Server overview with two running game servers" width="100%">

[Features](#features) · [Screenshots](#screenshots) · [Installation](#installation) · [First setup](#first-setup) ·
[Invite friends](#invite-friends) · [Backups](#backups) · [Updating](#updating) · [Troubleshooting](#troubleshooting) ·
[Security](#security) · [FAQ](#faq)

</div>

> **Beta:** Hatchtower works, but it is young and still changes quickly. Written with [Claude](https://claude.ai)
> (Anthropic), guided and tested by me.

## What is Hatchtower?

Panels like Pterodactyl are made for admins. They show your friends far too much, and you would have to put the whole
panel on the internet just so they can restart a server.

**Hatchtower is the front door.** It talks to your panel inside your network and shows each person only what you
allow: friends see status, address, password and a start button, you also get console, files, backups, schedules and
permissions. It does not replace your panel, which keeps running as before and stays private.

It exists because our Pterodactyl panel never worked reliably from outside and showed friends too much anyway.

## Features

**For your friends**
- Simple view with game, status, address, password, start and restart, also as an app on the phone
- Download the save game with one click and see whether someone is online

**For you**
- Overview with CPU, RAM and disk, live console, history and file manager
- Schedules with a warning in the game, and an automatic restart after a crash
- Backups to a drive or network share, checked and restored in a few clicks
- New servers in three steps: game, name, size. Hatchtower fills in the rest. More than 250 games can be added
- Notifications in the interface, by Discord, webhook or email

**Who may do what**
- Permissions per person and server, permission groups, invitation links and a log of every action
- A "Read only" mode that blocks every change to the panel

**Also:** public status page, your own logo, donate button, light and dark theme, English and German, a "?" next to every
technical term.

## Screenshots

All pictures show a test installation.

<table>
  <tr>
    <td width="70%"><img src="docs/screenshots/simple.png" alt="Simple view: game, status, address, password and buttons"><br>
      <sub><b>Simple view</b> – what your friends see</sub></td>
    <td width="30%"><img src="docs/screenshots/mobile.png" alt="Simple view on a phone"><br>
      <sub><b>On the phone</b></sub></td>
  </tr>
</table>

**Server page** – state and history, everything else in the tabs

<img src="docs/screenshots/server.png" alt="Page of a server with resources and history" width="100%">

**Permissions per person and server**

<img src="docs/screenshots/user-permissions.png" alt="Permissions of one person on two servers" width="100%">

<details>
<summary><b>More pictures:</b> players, files, permission groups, backups, light theme</summary>

<br>

**Players** – whether someone is online and how Hatchtower knows

<img src="docs/screenshots/players.png" alt="Players tab" width="100%">

**Files**

<img src="docs/screenshots/files.png" alt="File manager" width="100%">

**Permission groups** compared

<img src="docs/screenshots/permission-groups.png" alt="Permission groups in a table" width="100%">

**Stored backups**

<img src="docs/screenshots/backups.png" alt="List of stored and checked backups" width="100%">

**Restoring a backup**

<img src="docs/screenshots/restore.png" alt="Choosing where a backup is restored to" width="100%">

**Light theme**

<img src="docs/screenshots/light-theme.png" alt="Server overview in the light theme" width="100%">

</details>

## Installation

You need a running panel with an admin account and a small machine or container with **Debian 12/13** (Ubuntu should
work): 1 CPU core, 512 MB RAM, 2 GB disk. It has to reach the panel and **Wings** on every node (usually port `8080`).

**Proxmox (recommended):** run this in the shell of the Proxmox host and confirm the suggestions with Enter. The script
creates a container of its own.

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/skaot1910/hatchtower/main/proxmox/install.sh)"
```

**Existing Debian or Ubuntu machine,** as root:

```bash
bash -c "$(curl -fsSL https://raw.githubusercontent.com/skaot1910/hatchtower/main/installer/get.sh)"
```

No panel yet? On Proxmox, `bash -c "$(curl -fsSL https://raw.githubusercontent.com/skaot1910/hatchtower/main/proxmox/pelican.sh)"` sets up Pelican,
Wings and Hatchtower together for your home network.

At the end you get the **address** (`http://<ip>:8000/setup`) and a **setup code**. It is valid for 24 hours, `hatchtower
setup-token` creates a new one.

<details>
<summary>Options and installing without internet</summary>

| Option | Meaning |
|---|---|
| `--port 8000` | Port of the web page (default 8000) |
| `--bind 127.0.0.1` | Only reachable locally, for a reverse proxy on the same machine |
| `--allow "192.168.1.5,192.168.1.10"` | Only these IPs may connect |

Add options after `_`: `bash -c "$(curl …)" _ --allow "192.168.1.5"`

Without internet: download `hatchtower-<version>.tar.gz` from
[Releases](https://github.com/skaot1910/hatchtower/releases), copy it to the machine, then:

```bash
tar -xzf hatchtower-<version>.tar.gz && cd hatchtower-<version> && bash installer/install.sh
```
</details>

## First setup

Open the address from the script. The wizard asks one thing after the other:

1. **Account** – setup code, name and password
2. **Purpose** – only look on, control servers (recommended) or create new servers, too
3. **Panel** and **client key** – address and API keys, with instructions and a link to the right page of your panel
4. **Check and save** – everything is tested, nothing changes on your panel
5. **For your friends** (optional) – address to connect to, and the simple or full view

You can stop at any time: the overview offers **Continue setup**.

<img src="docs/screenshots/setup.png" alt="The wizard asks what you want to do with Hatchtower" width="80%">

<details>
<summary>Which API keys does Hatchtower need?</summary>

<br>

| Panel | Keys |
|---|---|
| **Pterodactyl, Pelican** | **Application API key** with read permissions and **client API key** |
| **Calagopus** | one API key of a separate user with admin permissions |

- **Separate user:** a client key may do everything its user may do. Create a panel user just for Hatchtower, with a
  long password, two-factor login and Hatchtower's IP under **Allowed IPs**.
- **Creating servers:** give the application key "Read & Write" for **Servers** and **Allocations**. For "Add a game",
  Pelican also needs it for **Eggs**, Calagopus needs `eggs.create`. To keep write access apart, add a separate admin
  key under **System → Panel**.
- Keys are stored encrypted and never shown again. Change them under **System → Panel**.
</details>

## Invite friends

1. **Users → Invitations:** pick a permission group and servers, create the link and send it. Your friend chooses their own
   name and password and needs no panel account.
2. No permission groups yet? **Create suggested groups** makes Viewer, Player and Moderator.
3. **Preview as …** on the user's page shows you exactly what they see.

Owners may do everything, users only what you allow per server. "All servers, including future ones" covers new servers
automatically.

If friends should reach the page from outside your network, read [Security](#security) first.

## Backups

1. Create a **backup target**: a drive under `/mnt`, `/media` or `/srv`, or a network share (SMB).
2. **New job:** pick servers or single folders. Every night and the last 7 backups are suggested.

Each run writes one ZIP per server and checks it afterwards. The newest complete backup is never deleted automatically.
**Restore** into a separate folder, which overwrites nothing, or to the original place. Backups made by your panel are listed
separately and can be downloaded.

> **Hatchtower's own data** (users, permissions, settings) is saved to `/var/backups/hatchtower/` every night, but on the same
> disk. For a copy somewhere else use **System → Data → Data transfer: export**.

## Updating

Under **System → Updates** or on the machine:

```bash
hatchtower update
```

The database is saved first. If the new version does not start, Hatchtower goes back by itself. You can also return to the
previous version later, with the button on the same page or with `hatchtower rollback`. What changed is listed under
[Releases](https://github.com/skaot1910/hatchtower/releases).

<details>
<summary>Uninstalling</summary>

If you used the Proxmox script, simply delete the container. On any other machine, as root:

```bash
systemctl disable --now hatchtower hatchtower-backup.timer hatchtower-update.path hatchtower-firewall 2>/dev/null
rm -f /etc/systemd/system/hatchtower* /usr/local/bin/hatchtower /usr/sbin/hatchtower && systemctl daemon-reload
nft delete table inet hatchtower 2>/dev/null
rm -rf /opt/hatchtower /etc/hatchtower /var/lib/hatchtower /var/lib/hatchtower-update /var/backups/hatchtower
userdel hatchtower
```

Then delete Hatchtower's keys in the panel. Backups on the backup target are kept.
</details>

## Troubleshooting

| Problem | Solution |
|---|---|
| The page does not open | Check address and port, then `systemctl status hatchtower` |
| Setup code expired | `hatchtower setup-token` |
| Forgotten password | `hatchtower reset-password` |
| API key rejected (401/403) | Right key in the right field? Hatchtower's IP under **Allowed IPs**? Check under **System → Panel** |
| Console, files or backups do not work | Hatchtower cannot reach **Wings** (port `8080`): check the firewalls |
| Start buttons are missing | "Read only" mode or a missing permission |
| No game to choose when creating a server | **Add a game** on the same page |
| Backup target is not writable | Run the command from the message on the **Proxmox host** |
| Something broke after an update | `hatchtower rollback` |

None of this helps? `hatchtower selftest` checks the connection. For an
[issue](https://github.com/skaot1910/hatchtower/issues) please attach the **support report** (**System → Status** or
`hatchtower support`), it contains no keys or passwords. Never post API keys or `hatchtower.env`.

<details>
<summary>All commands and paths</summary>

| Command | What it does |
|---|---|
| `hatchtower update` | Install the newest version (`--check` only looks) |
| `hatchtower rollback` | Back to the version before the last update |
| `hatchtower selftest` | Check the connection to panel and Wings |
| `hatchtower support` | Write a support report (addresses replaced, `--full` keeps them) |
| `hatchtower reset-password` | Reset a password and unlock the account |
| `hatchtower setup-token` | New setup code, as long as there is no account |
| `hatchtower version` | Show the installed version |

| Path | Content |
|---|---|
| `/opt/hatchtower` | Program |
| `/etc/hatchtower/hatchtower.env` | Internal keys, **never share them**. Without them, copies of the database are worthless |
| `/var/lib/hatchtower/hatchtower.db` | Database |
| `/var/backups/hatchtower/` | Copies of the database, 14 days |
</details>

## Security

- **Keep the panel private.** Only Hatchtower has to be reachable.
- **From the internet only with HTTPS** through a reverse proxy (Caddy, Nginx, Pangolin …). Enter its IP under
  **System → General**. Guide: [Reverse proxy and Pangolin](docs/reverse-proxy.md).
- **Protect the client key:** separate user, Allowed IPs, two-factor login.
- **Finish the setup right away** and only give permissions someone needs.

Built in: Argon2id password hashes, a lock after failed logins, CSRF protection, a strict content security policy, encrypted
keys and a permission check on the server for every request.

**Found a vulnerability?** Please report it confidentially, not as an issue: [SECURITY.md](SECURITY.md).

## FAQ

**Does Hatchtower replace my panel?** No. Nodes, users and settings of the panel stay there. Servers you create in Hatchtower
are in the panel, too.

**Does it work with several panels or nodes?** One installation connects to one panel and any number of nodes.

**Where does the player count come from?** From the game's query (Steam, Minecraft) or the console, otherwise estimated from
network traffic. The source is always shown.

**Does Hatchtower phone home?** No, there is no telemetry. It only talks to your panel and Wings, your game servers, GitHub
(updates and the list of games) and the webhooks and mail server you set up.

**Is it related to Watchtower?** No, that is an updater for Docker containers.

## License

Free software under the [GNU AGPL v3.0](LICENSE), at no cost. Copyright © 2026 skaot1910. The licenses of the dependencies are
listed in the interface under **Licenses**.

<div align="center">
<sub>Hatchtower is an independent project and not affiliated with Pterodactyl, Pelican or Calagopus.</sub>
</div>
