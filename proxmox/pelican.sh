#!/usr/bin/env bash
# =============================================================================
#  Pelican (Panel + Wings) and Hatchtower on Proxmox VE for a home network, installed and connected with one command.
#
#  Creates three new machines: Pelican Panel and Hatchtower as containers, Wings as a VM (or container).
#  Existing containers and VMs are not touched. Always installs the latest releases.
#
#      bash pelican.sh                   asks for everything
#      TEST=1 YES=1 bash pelican.sh      no questions, test mode (admin/admin)
#
#  Every answer can be set beforehand and is then not asked for:
#    MODE=standard|advanced TEST=0|1 ADMIN_USER ADMIN_EMAIL ADMIN_PASS CREATE=0|1 (may Hatchtower create servers)
#    WINGS=vm|ct WINGS_CORES WINGS_RAM WINGS_DISK PORTS STORAGE BRIDGE VLAN PANEL_ID WINGS_ID HT_ID
#    NETWORK=dhcp|static PANEL_ADDR WINGS_ADDR HT_ADDR (with prefix, e.g. 192.168.1.50/24) GATEWAY
#    YES=1 takes the defaults for everything else
# =============================================================================
set -euo pipefail
export LC_ALL=C.UTF-8

YES="${YES:-0}"; QUIET=0
# --- Look: laid out like the Proxmox helper scripts, colours of Hatchtower's dark theme --------------------
exec 3>&1   # what the user sees; during the installation the output of all commands goes to the log
FANCY=0; [ -t 1 ] && [ "${TERM:-dumb}" != dumb ] && FANCY=1
COLS=$(tput cols 2>/dev/null || echo 80)
# The shell in the Proxmox web interface can show all colours but does not say so
[ -z "${SSH_CONNECTION:-}" ] && [ "${TERM:-}" = xterm-256color ] && COLORTERM="${COLORTERM:-truecolor}"
paint() { # r g b, 256-colour index, 16-colour code
  [ "$FANCY" = 1 ] && [ -z "${NO_COLOR:-}" ] || return 0
  if [[ "${COLORTERM:-}" = truecolor || "${COLORTERM:-}" = 24bit ]]; then printf '\033[38;2;%s;%s;%sm' "$1" "$2" "$3"
  elif [[ "$TERM" = *256color* ]]; then printf '\033[38;5;%sm' "$4"
  else printf '\033[%sm' "$5"; fi
}
ACC=$(paint 199 122 144 174 35); ROSE=$(paint 224 180 192 181 95); DEEP=$(paint 150 64 90 132 35)
OKC=$(paint 92 207 154 79 32); WARNC=$(paint 233 180 76 179 33); ERRC=$(paint 240 128 111 209 31); DIM=$(paint 156 140 147 246 37)
if [ -n "$ACC" ]; then B=$'\033[1m'; N=$'\033[0m'; else B=""; N=""; fi

header() {
  [ "$FANCY" = 1 ] && printf '\033[2J\033[H'
  echo
  if [ "$COLS" -ge 62 ]; then
    printf '%s\n' "${ROSE}      __  __      __       __    __" \
      "${ROSE}     / / / /___ _/ /______/ /_  / /_____ _      _____  _____" \
      "${ACC}    / /_/ / __ \`/ __/ ___/ __ \\/ __/ __ \\ | /| / / _ \\/ ___/" \
      "${ACC}   / __  / /_/ / /_/ /__/ / / / /_/ /_/ / |/ |/ /  __/ /" \
      "${DEEP}  /_/ /_/\\__,_/\\__/\\___/_/ /_/\\__/\\____/|__/|__/\\___/_/${N}"
  else printf '%s\n' "  ${B}${ACC}HATCHTOWER${N}"; fi
  printf '\n  %s\n' "${B}Pelican Panel + Wings + Hatchtower${N} ${DIM}for your home network on Proxmox${N}"
}
section() { [ "$YES" = 1 ] || [ "$QUIET" = 1 ] || printf '\n  %s\n' "${ACC}━━${N} ${B}$1${N}"; }
hint()    { [ "$YES" = 1 ] || [ "$QUIET" = 1 ] || printf '     %s\n' "${DIM}$1${N}"; }
warn()    { printf '  %s\n' "${WARNC}!${N} $*" >&3; }
bad()     { printf '     %s\n' "${ERRC}✕ $*${N}"; }

# Running step with spinner and time; without a terminal only the finished line
SPIN=""; STEP=0; STEPS=8; STEP_TEXT=""; STEP_T=0
dur() { if [ "$1" -ge 60 ]; then echo "$(($1 / 60)) min $(($1 % 60)) s"; else echo "$1 s"; fi; }
stop_spin() {
  if [ -n "$SPIN" ]; then kill "$SPIN" 2>/dev/null || true; wait "$SPIN" 2>/dev/null || true; SPIN=""; printf '\r\033[K' >&3; fi
  [ "$FANCY" = 0 ] || printf '\033[?25h' >&3
}
step() {
  STEP=$((STEP + 1)); STEP_TEXT=$1; STEP_T=$SECONDS
  [ "$FANCY" = 1 ] || return 0
  printf '\033[?25l' >&3
  (
    trap - EXIT INT TERM; set +e
    f=(⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏); i=0
    while :; do
      printf '\r  %s\033[K' "${ACC}${f[i++ % 10]}${N} ${DIM}$STEP/$STEPS${N} $STEP_TEXT ${DIM}$(dur $((SECONDS - STEP_T)))${N}"
      sleep 0.12
    done
  ) >&3 &
  SPIN=$!
}
step_ok() { stop_spin; printf '  %s\n' "${OKC}✓${N} ${DIM}$STEP/$STEPS${N} $STEP_TEXT ${DIM}$(dur $((SECONDS - STEP_T)))${N}" >&3; }
fail()    { stop_spin; printf '  %s\n' "${ERRC}✕ $*${N}" >&3; exit 1; }

BOX=76
line()    { local s; printf -v s '%*s' "$1" ''; echo "${s// /─}"; }
box_top() { if [ "$COLS" -ge $((BOX + 4)) ]; then printf '\n  %s\n' "${ACC}╭─ ${B}$1${N}${ACC} $(line $((BOX - ${#1} - 3)))╮${N}"; else printf '\n  %s\n' "${ACC}${B}$1${N}"; fi; }
box_end() { if [ "$COLS" -ge $((BOX + 4)) ]; then printf '  %s\n' "${ACC}╰$(line "$BOX")╯${N}"; fi; }
row() { # label value [colour]
  local label=$1 value=$2 pad
  printf -v pad '%*s' $((15 - ${#label})) ''
  if [ "$COLS" -lt $((BOX + 4)) ]; then printf '  %s\n' "${DIM}$label${N}$pad${3:-}$value${N}"; return; fi
  local rest=$((BOX - 18 - ${#value})) right; [ "$rest" -ge 0 ] || rest=0
  printf -v right '%*s' "$rest" ''
  printf '  %s\n' "${ACC}│${N}  ${DIM}$label${N}$pad ${3:-}$value${N}$right${ACC}│${N}"
}

[ "$(id -u)" -eq 0 ] || fail "Please run as root."
command -v pct >/dev/null && command -v qm >/dev/null || fail "This is not a Proxmox host (pct and qm are missing)."
[ "$(dpkg --print-architecture)" = amd64 ] || fail "amd64 only."

if [ "$YES" != 1 ]; then
  { exec 4</dev/tty; } 2>/dev/null || fail "No terminal for the questions. To run without questions, set YES=1."
fi

# --- Questions ---------------------------------------------------------------------------
QUIET=0   # 1 = skip these questions and take the defaults (standard mode)
preset() { # already set or not to be asked: only check
  local name=$1 def=$2 check=$3 value msg
  [ -n "${!name:-}" ] || [ "$YES" = 1 ] || [ "$QUIET" = 1 ] || return 1
  value="${!name:-$def}"
  msg="$($check "$value")" || fail "$name=$value: ${msg:-invalid}"
  printf -v "$name" '%s' "$value"
}
prompt() { printf '  %s' "${ACC}❯${N} $1${2:+ ${DIM}[$2]${N}}: ${ROSE}"; }
answer() { local rc=0; read -r "$1" <&4 || rc=1; printf '%s' "$N"; [ "$rc" = 0 ] || fail "Cancelled."; }
# ask VARIABLE "question" "default" check_function
ask() {
  local name=$1 text=$2 def=$3 check=${4:-true} value msg
  preset "$name" "$def" "$check" && return
  while :; do
    prompt "$text" "$def"; answer value; value="${value:-$def}"
    msg="$($check "$value")" && break
    bad "${msg:-Invalid input.}"
  done
  printf -v "$name" '%s' "$value"
}
# pick VARIABLE "question" default check_function "value|name|explanation" …   (takes the number or the value)
pick() {
  local name=$1 text=$2 def=$3 check=$4 value msg i=0 o v l d p num=1; shift 4
  preset "$name" "$def" "$check" && return
  printf '  %s\n' "${ACC}❯${N} $text"
  for o in "$@"; do
    i=$((i + 1)); IFS='|' read -r v l d <<<"$o"; [ "$v" = "$def" ] && num=$i
    printf -v p '%*s' $((12 > ${#l} ? 12 - ${#l} : 1)) ''
    printf '     %s\n' "${B}${ACC}$i${N}  $l$p${DIM}$d${N}"
  done
  while :; do
    printf '     %s' "Choice ${DIM}[$num]${N}: ${ROSE}"; answer value; value="${value:-$num}"
    if [[ "$value" =~ ^[0-9]+$ ]] && [ "$value" -ge 1 ] && [ "$value" -le $# ]; then value="${!value%%|*}"; fi
    msg="$($check "$value")" && break
    bad "${msg:-Please enter one of the numbers.}"
  done
  printf -v "$name" '%s' "$value"
}
# yesno VARIABLE "question" 0|1   result 0 or 1
yesno() {
  local name=$1 text=$2 def=$3 a
  if [ -n "${!name:-}" ]; then [[ "${!name}" = [01] ]] || fail "$name must be 0 or 1."; return; fi
  if [ "$YES" = 1 ] || [ "$QUIET" = 1 ]; then printf -v "$name" '%s' "$def"; return; fi
  while :; do
    prompt "$text" "$([ "$def" = 1 ] && echo Y/n || echo y/N)"; answer a
    case "${a,,}" in
      '') a=$def; break;; j|ja|y|yes) a=1; break;; n|nein|no) a=0; break;; *) bad "Please enter y or n.";;
    esac
  done
  printf -v "$name" '%s' "$a"
}
ok_mode() { [[ "$1" = standard || "$1" = advanced ]] || { echo "Please enter 1 or 2."; return 1; }; }
ok_user()  { [[ "$1" =~ ^[a-z0-9][a-z0-9_.-]{1,30}[a-z0-9]$ ]] || { echo "3 to 32 characters: lowercase letters, digits, - _ ."; return 1; }; }
ok_mail()  { [[ "$1" =~ ^[^@[:space:]]+@[^@[:space:]]+\.[A-Za-z]{2,}$ ]] || { echo "This is not an email address."; return 1; }; }
ok_wings() { [[ "$1" = vm || "$1" = ct ]] || { echo "Please enter 1 (vm) or 2 (ct)."; return 1; }
             [ "$1" = ct ] || [ "$KVM" = 1 ] || { echo "This machine cannot run VMs (no KVM), please choose ct."; return 1; }; }
ok_num()   { [[ "$1" =~ ^[1-9][0-9]{0,6}$ ]] && [ "$1" -ge "$2" ] && [ "$1" -le "$3" ] || { echo "Please enter a number from $2 to $3."; return 1; }; }
ok_cores() { ok_num "$1" 1 "$(nproc)"; }
ok_ram()   { ok_num "$1" 2048 "$HOST_RAM"; }
ok_disk()  { ok_num "$1" 15 100000; }
ok_storage() { storages | awk '{print $1}' | grep -qxF -- "$1" || { echo "This storage does not exist or is not suitable."; return 1; }; }
ok_bridge() { [ -n "$1" ] && [ -d "/sys/class/net/$1/bridge" ] || ovs-vsctl br-exists "$1" 2>/dev/null || { echo "This bridge does not exist."; return 1; }; }
ok_vlan()  { [ -z "$1" ] || ok_num "$1" 1 4094; }
ok_network()  { [[ "$1" = dhcp || "$1" = static ]] || { echo "Please enter 1 (dhcp) or 2 (static)."; return 1; }; }
ok_ip()    { python3 -c 'import ipaddress,sys; ipaddress.IPv4Address(sys.argv[1])' "$1" 2>/dev/null || { echo "This is not an IPv4 address."; return 1; }; }
ok_addr()  {
  python3 - "$1" <<'P' 2>/dev/null || { echo "Please add the prefix, e.g. 192.168.1.50/24."; return 1; }
import ipaddress, sys
i = ipaddress.IPv4Interface(sys.argv[1]); n = i.network
sys.exit(0 if "/" in sys.argv[1] and n.prefixlen <= 30 and i.ip not in (n.network_address, n.broadcast_address) else 1)
P
  local ip=${1%/*}
  [[ " $OTHERS " != *" $ip "* ]] || { echo "You already used this address."; return 1; }
  ping -c1 -W1 "$ip" >/dev/null 2>&1 && { echo "A device already answers at $ip."; return 1; }
  return 0
}
ok_ports() {
  python3 - "$1" <<'P' || return 1
import re, sys
total = 0
for part in sys.argv[1].replace(" ", "").split(","):
    m = re.fullmatch(r"(\d{1,5})(?:-(\d{1,5}))?", part)
    a, b = (int(m[1]), int(m[2] or m[1])) if m else (0, 0)
    if not 1024 <= a <= b <= 65535 or b - a >= 1000:
        print("Please enter ports or ranges from 1024 up, e.g. 25565-25575,27015 (at most 1000 per range)."); sys.exit(1)
    if a <= 8080 <= b or a <= 2022 <= b:
        print("Wings itself needs 8080 and 2022."); sys.exit(1)
P
}
ok_pass()  { # same rules as Hatchtower (security.password_problems)
  local p=$1 miss=()
  [ "${#p}" -ge 15 ] || miss+=("at least 15 characters")
  [[ "$p" =~ [a-z] ]] || miss+=("a lowercase letter"); [[ "$p" =~ [A-Z] ]] || miss+=("an uppercase letter")
  [[ "$p" =~ [0-9] ]] || miss+=("a digit"); [[ "$p" =~ [^A-Za-z0-9] ]] || miss+=("a special character")
  [ "${#miss[@]}" -eq 0 ] || { printf -v p "%s, " "${miss[@]}"; echo "The password still needs ${p%, }."; return 1; }
  [[ "${p,,}" != *"${ADMIN_USER,,}"* ]] || { echo "The password must not contain the username."; return 1; }
}

# --- Parts that run inside the machines ------------------------------------------------
part_panel() { cat <<'PART'
#!/bin/bash
set -euo pipefail
PASS=$(cat)   # the password comes via stdin
export DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8 LC_ALL=C.UTF-8 COMPOSER_ALLOW_SUPERUSER=1
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
IP=$(ip -4 -o addr show eth0 | awk '{print $4}' | cut -d/ -f1)

echo "== Packages"
apt-get -qq update
apt-get -qq install -y curl ca-certificates tar unzip git cron nginx \
  php8.4-{cli,common,gd,mysql,mbstring,bcmath,xml,fpm,curl,zip,intl,sqlite3}
curl -fsS https://getcomposer.org/installer | php -- --quiet --install-dir=/usr/local/bin --filename=composer

echo "== Panel"
mkdir -p /var/www/pelican && cd /var/www/pelican
curl -fsSL https://github.com/pelican/panel/releases/latest/download/panel.tar.gz | tar -xz
composer install -q --no-dev --optimize-autoloader
[ -f .env ] || cp .env.example .env
php artisan p:environment:setup -n --url="http://$IP" -q
for kv in DB_CONNECTION=sqlite QUEUE_CONNECTION=database CACHE_STORE=file SESSION_DRIVER=file \
          "APP_TIMEZONE=$APP_TZ"; do
  grep -q "^${kv%%=*}=" .env || echo "$kv" >> .env
done
touch database/database.sqlite
php artisan migrate --seed --force -q
php artisan p:user:make -n --email="$ADMIN_EMAIL" --username="$ADMIN_USER" --password="$PASS" --admin=1 -q
if grep -q '^APP_INSTALLED=' .env; then sed -i 's/^APP_INSTALLED=.*/APP_INSTALLED=true/' .env
else echo 'APP_INSTALLED=true' >> .env; fi
php artisan optimize:clear -q
chown -R www-data:www-data /var/www/pelican
chmod -R 755 storage/* bootstrap/cache/
chmod 640 .env
echo "* * * * * php /var/www/pelican/artisan schedule:run >> /dev/null 2>&1" | crontab -u www-data -

cat > /etc/systemd/system/pelican-queue.service <<'EOF'
[Unit]
Description=Pelican Queue Worker

[Service]
User=www-data
Group=www-data
Restart=always
ExecStart=/usr/bin/php /var/www/pelican/artisan queue:work --tries=3
RestartSec=5s

[Install]
WantedBy=multi-user.target
EOF
cat > /etc/nginx/sites-available/pelican.conf <<'EOF'
server {
    listen 80 default_server;
    server_name _;
    root /var/www/pelican/public;
    index index.php;
    client_max_body_size 100m;
    client_body_timeout 120s;
    sendfile off;

    location / {
        try_files $uri $uri/ /index.php?$query_string;
    }

    location ~ \.php$ {
        fastcgi_split_path_info ^(.+\.php)(/.+)$;
        fastcgi_pass unix:/run/php/php8.4-fpm.sock;
        fastcgi_index index.php;
        include fastcgi_params;
        fastcgi_param PHP_VALUE "upload_max_filesize = 100M \n post_max_size=100M";
        fastcgi_param SCRIPT_FILENAME $document_root$fastcgi_script_name;
        fastcgi_param HTTP_PROXY "";
        fastcgi_buffer_size 16k;
        fastcgi_buffers 4 16k;
    }

    location ~ /\.ht {
        deny all;
    }
}
EOF
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/pelican.conf /etc/nginx/sites-enabled/pelican.conf

systemctl daemon-reload
systemctl enable -q --now pelican-queue
systemctl restart nginx php8.4-fpm
PART
}
part_wings() { cat <<'PART'
#!/bin/bash
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive LANG=C.UTF-8 LC_ALL=C.UTF-8
apt-get -qq update
apt-get -qq install -y curl ca-certificates tar unzip $EXTRA
curl -fsSL https://get.docker.com | sh
mkdir -p /etc/pelican
curl -fsSLo /usr/local/bin/wings https://github.com/pelican/wings/releases/latest/download/wings_linux_amd64
chmod 755 /usr/local/bin/wings
cat > /etc/systemd/system/wings.service <<'EOF'
[Unit]
Description=Pelican Wings Daemon
After=docker.service
Requires=docker.service
PartOf=docker.service

[Service]
User=root
WorkingDirectory=/etc/pelican
LimitNOFILE=4096
ExecStart=/usr/local/bin/wings
Restart=on-failure
RestartSec=5s

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable -q --now docker
PART
}
part_node() { cat <<'PART'
#!/bin/bash
set -euo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
cd /var/www/pelican
runuser -u www-data -- php artisan p:node:make -n --name=Node1 --description="Wings" --fqdn="$WINGS_IP" \
  --public=1 --scheme=http --proxy=0 --maintenance=0 --maxMemory="$NODE_RAM" --overallocateMemory=0 \
  --maxDisk="$NODE_DISK" --overallocateDisk=0 --maxCpu=0 --overallocateCpu=0 --uploadSize=100 \
  --daemonListeningPort=8080 --daemonConnectingPort=8080 --daemonSFTPPort=2022 --daemonSFTPAlias="" \
  --daemonBase=/var/lib/pelican/volumes -q
cat > /root/ports.php <<'EOF'
<?php
chdir('/var/www/pelican');
require 'vendor/autoload.php';
$app = require 'bootstrap/app.php';
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
app(App\Services\Allocations\AssignmentService::class)->handle(App\Models\Node::findOrFail(1),
    ['allocation_ip' => $argv[1], 'allocation_ports' => explode(',', $argv[2])]);
EOF
runuser -u www-data -- php /dev/stdin "$WINGS_IP" "$PORTS" < /root/ports.php
rm -f /root/ports.php
PART
}
part_keys() { cat <<'PART'
<?php
use App\Models\ApiKey;
use App\Services\Api\KeyCreationService;
chdir('/var/www/pelican');
require 'vendor/autoload.php';
$app = require 'bootstrap/app.php';
$app->make(Illuminate\Contracts\Console\Kernel::class)->bootstrap();
$admin = App\Models\User::where('username', $argv[1])->firstOrFail();
$keys = app(KeyCreationService::class);
$a = $keys->setKeyType(ApiKey::TYPE_APPLICATION)->handle(['user_id' => $admin->id, 'memo' => 'Hatchtower (Application)',
    'allowed_ips' => [], 'permissions' => array_fill_keys(ApiKey::getPermissionList(), (int) $argv[3])]);
$c = $keys->setKeyType(ApiKey::TYPE_ACCOUNT)->handle(['user_id' => $admin->id, 'memo' => 'Hatchtower (Client)',
    'allowed_ips' => [$argv[2]]]);
echo json_encode(["app_key" => $a->identifier.$a->token, "client_key" => $c->identifier.$c->token]);
PART
}
part_connect() { cat <<'PART'
"""Set up Hatchtower without the browser wizard. JSON from stdin."""
import asyncio
import json
import sys

from hatchtower import audit, db, diagnose, security, setup
from hatchtower.config import apply_db_values, load_settings

d = json.load(sys.stdin)
settings = load_settings()
db.init(settings.db_path)
vault = security.Vault(settings.data_key)
problem = security.password_message(d["password"], d["user"])
if problem and not d.get("test"):
    sys.exit(problem)
with db.connect() as con:
    row = con.execute("SELECT id FROM users WHERE username = ?", (d["user"],)).fetchone()
    uid = row["id"] if row else con.execute(
        "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, 'owner', ?)",
        (d["user"], security.hash_password(d["password"]), db.utcnow())).lastrowid
setup.clear_setup_token()
audit.record("setup.owner", user_id=uid, username=d["user"], ip="lokal")
db.set_setting(setup.GOAL_KEY, "create" if d["create"] else "control", uid)
setup.save_values({"mode": "read-write", "panel_type": "pelican", "panel_url": d["url"], "app_key": d["app_key"],
                   "client_key": d["client_key"], "admin_key": d["app_key"] if d["create"] else "", "node_overrides": {}}, vault, uid)
setup.set_open(False)
with db.connect() as con:
    values = {r["key"]: r["value"] for r in con.execute("SELECT key, value FROM app_settings")}
apply_db_values(settings, values, vault.decrypt)
report = asyncio.run(diagnose.run(settings, diagnose.candidate_from_settings(settings)))
db.set_setting("connection_last_check", json.dumps(diagnose.summary(report)), uid)
print("Errors:", report.errors, "warnings:", report.warnings, "connection ok:", report.ok_to_save)
for c in report.checks:
    print(" ", c.area, c.level, c.title)
sys.exit(0 if report.ok_to_save else 1)
PART
}

# --- Checks beforehand ---------------------------------------------------------------------
KVM=0; grep -qE '(vmx|svm)' /proc/cpuinfo && [ -e /dev/kvm ] && KVM=1
HOST_RAM=$(awk '/^MemTotal/ {print int($2/1024)}' /proc/meminfo)
HOST_TZ="$(timedatectl show -p Timezone --value 2>/dev/null || true)"; HOST_TZ="${HOST_TZ:-Europe/Berlin}"
for u in https://api.github.com/repos/pelican/panel/releases/latest https://raw.githubusercontent.com/skaot1910/hatchtower/main/proxmox/install.sh; do
  curl -fsS -m 20 -o /dev/null "$u" || fail "$u cannot be reached. The installation needs internet access."
done
TPL_STORAGE="$(pvesm status -content vztmpl 2>/dev/null | awk 'NR>1 && $3=="active" {print $1; exit}')"
[ -n "$TPL_STORAGE" ] || fail "No active storage for container templates (content vztmpl)."
storages() { # name and free GB, most first; with Wings as a VM the storage has to hold both kinds
  { pvesm status -content rootdir; [ "$WINGS" = ct ] || pvesm status -content images; } 2>/dev/null \
    | awk -v n="$([ "$WINGS" = ct ] && echo 1 || echo 2)" '$3=="active" {c[$1]++; f[$1]=int($6/1048576)} END {for (s in c) if (c[s]>=n) print s, f[s]}' \
    | sort -k2 -rn
}

header
section "Settings"
hint "Enter takes the default in brackets. Nothing is created before the summary."
pick MODE "How do you want to install?" standard ok_mode \
  "standard|Standard|only asks for the login, picks sensible values for the rest" \
  "advanced|Advanced|choose size, storage, ports and static addresses yourself"

# --- Login ---
section "Login"
yesno TEST "Test mode with admin/admin (only for trying it out)?" 0
GENERATED=0
if [ "$TEST" = 1 ]; then ADMIN_USER="admin"; ADMIN_PASS="admin"; ADMIN_EMAIL="${ADMIN_EMAIL:-admin@example.com}"
else
  ask ADMIN_USER "Username for Pelican and Hatchtower" admin ok_user
  ask ADMIN_EMAIL "Email address" admin@example.com ok_mail
  if [ -n "${ADMIN_PASS:-}" ]; then msg="$(ok_pass "$ADMIN_PASS")" || fail "$msg"
  elif [ "$YES" != 1 ]; then
    hint "At least 15 characters with upper and lower case, a digit and a special character."
    hint "Leave empty: the script creates a password and shows it at the end."
    while :; do
      prompt "Password (not shown)" ""; read -rs ADMIN_PASS <&4 || fail "Cancelled."; echo
      [ -n "$ADMIN_PASS" ] || break
      msg="$(ok_pass "$ADMIN_PASS")" || { bad "$msg"; continue; }
      prompt "Repeat password" ""; read -rs again <&4 || fail "Cancelled."; echo
      [ "$again" = "$ADMIN_PASS" ] && break
      bad "The passwords do not match."
    done
  fi
  while [ -z "${ADMIN_PASS:-}" ] || ! ok_pass "$ADMIN_PASS" >/dev/null; do
    GENERATED=1; ADMIN_PASS="$(head -c 96 /dev/urandom | base64 -w0 | tr -dc A-Za-z0-9 | cut -c1-20)-7xK"
  done
fi
[ "$MODE" = advanced ] || QUIET=1
yesno CREATE "May Hatchtower also create servers and change their size?" 1

# --- Wings ---
section "Wings (this is where the game servers run)"
pick WINGS "Where should Wings run?" "$([ "$KVM" = 1 ] && echo vm || echo ct)" ok_wings \
  "vm|VM|recommended: officially supported and better isolated" "ct|Container|needs a little less RAM"
ask WINGS_CORES "CPU cores" "$(n=$(nproc); echo $((n < 4 ? n : 4)))" ok_cores
ask WINGS_RAM "Memory (RAM) in MB" "$((HOST_RAM >= 24000 ? 8192 : HOST_RAM >= 12000 ? 6144 : 4096))" ok_ram
ask WINGS_DISK "Disk size in GB" 60 ok_disk
ask PORTS "Ports for game servers" "7777-7787,25565-25575,27015-27025" ok_ports
PORTS="${PORTS// /}"

# --- Proxmox and network ---
section "Storage and network"
LIST="$(storages)"; [ -n "$LIST" ] || fail "No suitable storage found."
mapfile -t OPTS < <(awk '{printf "%s|%s|%s GB free\n", $1, $1, $2}' <<<"$LIST")
pick STORAGE "Which storage?" "$(awk 'NR==1 {print $1}' <<<"$LIST")" ok_storage "${OPTS[@]}"
ask BRIDGE "Network bridge" "$(ip -4 route show default | grep -oP 'dev \Kvmbr\S+' | head -1 | grep . || echo vmbr0)" ok_bridge
VLAN="${VLAN:-}"; ok_vlan "$VLAN" || fail "Invalid VLAN."
pick NETWORK "Where do the addresses come from?" dhcp ok_network \
  "dhcp|DHCP|your router assigns them, make them permanent there afterwards" "static|Static|you enter three free addresses"
if [ "$NETWORK" = static ]; then
  OTHERS=""
  ask PANEL_ADDR "Address for Pelican Panel (e.g. 192.168.1.50/24)" "" ok_addr; OTHERS="${PANEL_ADDR%/*}"
  ask WINGS_ADDR "Address for Wings" "" ok_addr; OTHERS="$OTHERS ${WINGS_ADDR%/*}"
  ask HT_ADDR "Address for Hatchtower" "" ok_addr
  ask GATEWAY "Gateway (Router)" "$(ip -4 route show default | awk '{print $3; exit}')" ok_ip
else PANEL_ADDR=dhcp; WINGS_ADDR=dhcp; HT_ADDR=dhcp; GATEWAY=""; fi

# Free IDs: the next three used by neither a container nor a VM
next_id() { local i; i="$(pvesh get /cluster/nextid)"; while [[ " $* " == *" $i "* ]] || ! pvesh get /cluster/nextid --vmid "$i" >/dev/null 2>&1; do i=$((i + 1)); done; echo "$i"; }
PANEL_ID="${PANEL_ID:-$(next_id "${WINGS_ID:-}" "${HT_ID:-}")}"
WINGS_ID="${WINGS_ID:-$(next_id "$PANEL_ID" "${HT_ID:-}")}"
HT_ID="${HT_ID:-$(next_id "$PANEL_ID" "$WINGS_ID")}"
[ "$PANEL_ID" != "$WINGS_ID" ] && [ "$PANEL_ID" != "$HT_ID" ] && [ "$WINGS_ID" != "$HT_ID" ] || fail "The three IDs must be different."
for i in "$PANEL_ID" "$WINGS_ID" "$HT_ID"; do
  pvesh get /cluster/nextid --vmid "$i" >/dev/null 2>&1 || fail "ID $i is already in use or invalid."
done

# --- Summary ---
FREE_GB="$(storages | awk -v s="$STORAGE" '$1==s {print $2}')"; NEED_GB=$((WINGS_DISK + 14))
FREE_RAM=$(awk '/^MemAvailable/ {print int($2/1024)}' /proc/meminfo)
WTYPE="$([ "$WINGS" = vm ] && echo VM || echo container)"
gb() { if [ $(($1 % 1024)) = 0 ]; then echo "$(($1 / 1024)) GB"; else echo "$1 MB"; fi; }
where() { [ "$1" = dhcp ] && echo DHCP || echo "${1%/*}"; }
box_top "Summary"
row "Pelican Panel" "CT $PANEL_ID · 2 cores · 2 GB RAM · 10 GB · $(where "$PANEL_ADDR")"
row "Pelican Wings" "$([ "$WINGS" = vm ] && echo VM || echo CT) $WINGS_ID · $WINGS_CORES core$([ "$WINGS_CORES" = 1 ] || echo s) · $(gb "$WINGS_RAM") RAM · $WINGS_DISK GB · $(where "$WINGS_ADDR")"
row "Hatchtower" "CT $HT_ID · 1 core · 512 MB RAM · 4 GB · $(where "$HT_ADDR")"
row "Proxmox" "Storage $STORAGE · bridge $BRIDGE${VLAN:+ · VLAN $VLAN}"
row "Ports" "${PORTS//,/, }"
if [ "$TEST" = 1 ]; then row "Login" "admin / admin (test mode)" "$WARNC"
else row "Login" "$ADMIN_USER$([ "$GENERATED" = 1 ] && echo " · password will be created")"; fi
box_end
[ "$FREE_GB" -ge "$NEED_GB" ] || warn "Only $FREE_GB GB are free on $STORAGE, up to $NEED_GB GB are planned."
[ "$FREE_RAM" -ge $((WINGS_RAM + 2560)) ] || warn "Only $FREE_RAM MB of RAM are free right now, up to $((WINGS_RAM + 2560)) MB are planned."
QUIET=0
if [ "$YES" != 1 ]; then echo; START=""; yesno START "Install now?" 1; [ "$START" = 1 ] || { echo "  Nothing created."; exit 0; }; fi

# --- From here on things are created ------------------------------------------------------------
WORK="$(mktemp -d /var/tmp/pelican-hatchtower.XXXXXX)"
LOG="/root/pelican-hatchtower-$PANEL_ID.log"; OUT="/root/pelican-hatchtower-$PANEL_ID.txt"
install -m 600 /dev/null "$LOG"
CREATED=(); T0=$SECONDS
remove() { # only what this run created itself
  local e t i
  for e in "${CREATED[@]}"; do t=${e%:*}; i=${e#*:}; "$t" stop "$i" >/dev/null 2>&1 || true; "$t" destroy "$i" --purge >/dev/null 2>&1 && echo "  ${OKC}✓${N} $i deleted" || warn "$i could not be deleted."; done
}
claim() { # note an ID only if it is really free; only noted ones are ever deleted
  if pct status "$2" >/dev/null 2>&1 || qm status "$2" >/dev/null 2>&1; then fail "ID $2 has been taken in the meantime."; fi
  CREATED+=("$1:$2")
}
finish() {
  local rc=$?; trap - EXIT; set +e; stop_spin; exec >&3 2>&3
  rm -rf "$WORK"
  if [ "$rc" -ne 0 ]; then
    [ "$rc" = 130 ] && echo "  ${WARNC}! Cancelled${N}"
    printf '\n  %s\n' "${DIM}Last lines of $LOG:"; tail -n 10 "$LOG" | cut -c1-$((COLS - 6)) | sed 's/^/    /'; printf '%s' "$N"
    if [ "${#CREATED[@]}" -gt 0 ]; then
      printf '\n  %s\n' "Created so far: ${B}${CREATED[*]#*:}${N}"
      if [ "$YES" != 1 ]; then UNDO=""; yesno UNDO "Delete these again?" 1; [ "$UNDO" = 1 ] && remove
      else echo "  Delete with: $(printf '%s; ' "${CREATED[@]/%/ --purge}" | sed -E 's/(pct|qm):([0-9]+)/\1 stop \2; \1 destroy \2/g')"; fi
    fi
  fi
  exit "$rc"
}
trap finish EXIT
trap 'exit 130' INT TERM

header
printf '\n  %s\n' "${ACC}━━${N} ${B}Installation${N} ${DIM}takes about 5 minutes${N}"
# Important: pct exec now and then fails with 129 if one of its outputs is a terminal
exec >>"$LOG" 2>&1 </dev/null
# VMs and containers started here must not keep the terminal open
pct() { command pct "$@" 3>&- 4>&-; }
qm()  { command qm "$@" 3>&- 4>&-; }

NET="bridge=$BRIDGE${VLAN:+,tag=$VLAN}"
new_ct() { # id name cores ram disk address
  local ip="ip=$6"; [ "$6" = dhcp ] || ip="$ip,gw=$GATEWAY"
  claim pct "$1"
  pct create "$1" "$TPL_STORAGE:vztmpl/$TEMPLATE" --hostname "$2" --cores "$3" --memory "$4" --swap 512 \
    --rootfs "$STORAGE:$5" --net0 "name=eth0,$NET,$ip" --unprivileged 1 --features nesting=1,keyctl=1 \
    --onboot 1 --timezone host --tags pelican-hatchtower >>"$LOG" 2>&1 || fail "Container $1 could not be created."
  pct start "$1" >>"$LOG" 2>&1 || fail "Container $1 does not start."
  local _; for _ in $(seq 1 60); do pct exec "$1" -- getent hosts github.com >/dev/null 2>&1 </dev/null && return; sleep 2; done
  fail "Container $1 has no internet access (check network, gateway or DNS)."
}
ip_ct() { pct exec "$1" -- ip -4 -o addr show eth0 </dev/null | awk '{print $4; exit}' | cut -d/ -f1; }
in_ct() { local id=$1; shift; pct exec "$id" -- env "$@" >>"$LOG" 2>&1; }

step "Prepare the Debian 13 template"
pveam update >>"$LOG" 2>&1 || true
TEMPLATE="$(pveam available --section system | awk '{print $2}' | grep -E '^debian-13-standard_.*amd64' | sort -V | tail -1)"
[ -n "$TEMPLATE" ] || fail "No Debian 13 template found."
pveam list "$TPL_STORAGE" | grep -q "$TEMPLATE" || pveam download "$TPL_STORAGE" "$TEMPLATE" >>"$LOG" 2>&1 || fail "The template could not be downloaded."

step_ok

step "Create container $PANEL_ID for the panel"
new_ct "$PANEL_ID" pelican-panel 2 2048 10 "$PANEL_ADDR"
step_ok
step "Install Pelican Panel"
part_panel > "$WORK/panel.sh"; pct push "$PANEL_ID" "$WORK/panel.sh" /root/panel.sh
printf '%s' "$ADMIN_PASS" | in_ct "$PANEL_ID" ADMIN_EMAIL="$ADMIN_EMAIL" ADMIN_USER="$ADMIN_USER" APP_TZ="$HOST_TZ" bash /root/panel.sh \
  || fail "Installing the panel failed."
PANEL_IP="$(ip_ct "$PANEL_ID")"

step_ok

step "Create $WTYPE $WINGS_ID for Wings"
part_wings > "$WORK/wings.sh"
if [ "$WINGS" = vm ]; then
  IMG=debian-13-genericcloud-amd64.qcow2; URL=https://cloud.debian.org/images/cloud/trixie/latest
  curl -fsSL "$URL/$IMG" -o "$WORK/$IMG" 2>>"$LOG" && curl -fsSL "$URL/SHA512SUMS" 2>>"$LOG" | grep " $IMG\$" > "$WORK/sum" || fail "The Debian image could not be downloaded."
  (cd "$WORK" && sha512sum -c --status sum) || fail "The checksum of the Debian image does not match."
  ssh-keygen -q -t ed25519 -N '' -C pelican-installer -f "$WORK/key"
  IPCFG="ip=$WINGS_ADDR"; [ "$WINGS_ADDR" = dhcp ] || IPCFG="$IPCFG,gw=$GATEWAY"
  claim qm "$WINGS_ID"
  { qm create "$WINGS_ID" --name pelican-wings --cores "$WINGS_CORES" --memory "$WINGS_RAM" --cpu host --ostype l26 \
      --scsihw virtio-scsi-single --net0 "virtio,$NET" --agent 1 --onboot 1 --tags pelican-hatchtower --serial0 socket --vga serial0 \
    && qm set "$WINGS_ID" --scsi0 "$STORAGE:0,import-from=$WORK/$IMG,discard=on,iothread=1" --boot order=scsi0 \
      --ide2 "$STORAGE:cloudinit" --ciuser root --sshkeys "$WORK/key.pub" --ipconfig0 "$IPCFG" --ciupgrade 0 \
    && qm disk resize "$WINGS_ID" scsi0 "${WINGS_DISK}G" && qm start "$WINGS_ID"; } >>"$LOG" 2>&1 || fail "VM $WINGS_ID could not be created."
  # Reached from the panel container, which is in the same network (and VLAN). With DHCP the IPv4 is not known yet,
  # so the link-local IPv6 address is used, which follows from the MAC.
  if [ "$WINGS_ADDR" = dhcp ]; then
    TARGET="$(qm config "$WINGS_ID" | sed -n 's/^net0://p' | grep -oiE '([0-9A-F]{2}:){5}[0-9A-F]{2}' | python3 -c '
b = [int(x, 16) for x in input().split(":")]; b[0] ^= 2; b[3:3] = [0xff, 0xfe]
print("fe80::" + ":".join("%02x%02x" % tuple(b[i:i + 2]) for i in (0, 2, 4, 6)))')%eth0"
  else TARGET="${WINGS_ADDR%/*}"; fi
  pct push "$PANEL_ID" "$WORK/key" /root/.wings-key --perms 600
  w() { pct exec "$PANEL_ID" -- ssh -q -i /root/.wings-key -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=3 "root@$TARGET" "$@"; }
  UP=0; for _ in $(seq 1 90); do w "getent hosts github.com" >/dev/null 2>&1 </dev/null && UP=1 && break; sleep 2; done
  [ "$UP" = 1 ] || fail "VM $WINGS_ID cannot be reached or has no internet access."
  step_ok; step "Install Docker and Pelican Wings"
  w "timedatectl set-timezone $HOST_TZ" </dev/null >>"$LOG" 2>&1 || true
  w "cat > /root/wings.sh" < "$WORK/wings.sh"
  w "EXTRA=qemu-guest-agent bash /root/wings.sh && rm /root/wings.sh" </dev/null >>"$LOG" 2>&1 || fail "Installing Wings failed."
  w "systemctl start qemu-guest-agent" </dev/null >>"$LOG" 2>&1 || true
  WINGS_IP="$(w "ip -4 route get 1.1.1.1" </dev/null | grep -oP 'src \K\S+')"
else
  new_ct "$WINGS_ID" pelican-wings "$WINGS_CORES" "$WINGS_RAM" "$WINGS_DISK" "$WINGS_ADDR"
  step_ok; step "Install Docker and Pelican Wings"
  w() { pct exec "$WINGS_ID" -- bash -c "$*"; }
  pct push "$WINGS_ID" "$WORK/wings.sh" /root/wings.sh
  w "EXTRA= bash /root/wings.sh && rm /root/wings.sh" </dev/null >>"$LOG" 2>&1 || fail "Installing Wings failed."
  WINGS_IP="$(ip_ct "$WINGS_ID")"
fi
[ -n "$PANEL_IP" ] && [ -n "$WINGS_IP" ] || fail "An IP address is missing."

step_ok

step "Add Wings to the panel"
part_node > "$WORK/node.sh"; pct push "$PANEL_ID" "$WORK/node.sh" /root/node.sh
in_ct "$PANEL_ID" WINGS_IP="$WINGS_IP" PORTS="$PORTS" NODE_RAM=$((WINGS_RAM - 768)) NODE_DISK=$(((WINGS_DISK - 10) * 1000)) \
  bash /root/node.sh </dev/null || fail "Wings could not be added to the panel."
pct exec "$PANEL_ID" -- php /var/www/pelican/artisan p:node:configuration 1 --format=yaml </dev/null > "$WORK/config.yml" 2>>"$LOG" || fail "The configuration for Wings is missing."
w "umask 077; cat > /etc/pelican/config.yml; systemctl enable -q --now wings" < "$WORK/config.yml" >>"$LOG" 2>&1 || fail "Wings does not start."

step_ok

step "Install Hatchtower in container $HT_ID"
curl -fsSL https://raw.githubusercontent.com/skaot1910/hatchtower/main/proxmox/install.sh -o "$WORK/ht.sh" 2>>"$LOG" || fail "The Hatchtower installer could not be downloaded."
claim pct "$HT_ID"
HT_YES=1 HT_CTID="$HT_ID" HT_STORAGE="$STORAGE" HT_BRIDGE="$BRIDGE" HT_VLAN="$VLAN" HT_IP="$HT_ADDR" HT_GW="$GATEWAY" \
  bash "$WORK/ht.sh" </dev/null 2>&1 3>&- 4>&- | sed -E 's/([A-Z0-9]{4}-){3}[A-Z0-9]{4}/…/' >>"$LOG" || fail "Installing Hatchtower failed."
HT_IP_NOW="$(ip_ct "$HT_ID")"

step_ok

step "Connect Hatchtower to Pelican"
part_keys > "$WORK/keys.php"; part_connect > "$WORK/connect.py"; chmod 644 "$WORK/connect.py"
pct push "$PANEL_ID" "$WORK/keys.php" /root/keys.php; pct push "$HT_ID" "$WORK/connect.py" /tmp/connect.py --perms 644
pct exec "$PANEL_ID" -- php /root/keys.php "$ADMIN_USER" "$HT_IP_NOW" "$([ "$CREATE" = 1 ] && echo 3 || echo 1)" </dev/null > "$WORK/keys.json" 2>>"$LOG" || fail "The API keys could not be created."
P="$ADMIN_PASS" U="$ADMIN_USER" T="$TEST" A="$CREATE" URL="http://$PANEL_IP" python3 - "$WORK/keys.json" > "$WORK/connect.json" <<'P'
import json, os, sys
d, e = json.load(open(sys.argv[1])), os.environ
d.update(url=e["URL"], user=e["U"], password=e["P"], test=e["T"] == "1", create=e["A"] == "1")
print(json.dumps(d))
P
pct exec "$HT_ID" -- bash -c 'set -a; . /etc/hatchtower/hatchtower.env; set +a; cd /opt/hatchtower/app
  export HOME=/var/lib/hatchtower PYTHONPATH=/opt/hatchtower/app
  exec setpriv --reuid=hatchtower --regid=hatchtower --init-groups /opt/hatchtower/venv/bin/python /tmp/connect.py' \
  < "$WORK/connect.json" >>"$LOG" 2>&1 || fail "Hatchtower could not be connected to Pelican."
pct exec "$HT_ID" -- systemctl restart hatchtower </dev/null

pct exec "$PANEL_ID" -- rm -f /root/keys.php /root/node.sh /root/panel.sh </dev/null; pct exec "$HT_ID" -- rm -f /tmp/connect.py </dev/null
if [ "$WINGS" = vm ]; then   # the key was only for the installation
  w "sed -i '/pelican-installer/d' /root/.ssh/authorized_keys" </dev/null >>"$LOG" 2>&1 || warn "The installation key was left in the VM."
  pct exec "$PANEL_ID" -- rm -f /root/.wings-key </dev/null; qm set "$WINGS_ID" --delete sshkeys >>"$LOG" 2>&1 || true
fi

# Note and tag, so Proxmox shows what belongs together
NOTE="Pelican Panel: http://$PANEL_IP
Hatchtower: http://$HT_IP_NOW:8000
Pelican Wings: $WINGS_IP

Created on $(date +%F) by the Pelican + Hatchtower script ($PANEL_ID, $WINGS_ID and $HT_ID belong together)."
{ pct set "$PANEL_ID" --description "$NOTE"; pct set "$HT_ID" --description "$NOTE" --tags pelican-hatchtower
  if [ "$WINGS" = vm ]; then qm set "$WINGS_ID" --description "$NOTE"; else pct set "$WINGS_ID" --description "$NOTE"; fi; } >>"$LOG" 2>&1 || true
step_ok

install -m 600 /dev/null "$OUT"
{
  echo "Pelican Panel   http://$PANEL_IP   (Container $PANEL_ID)"
  echo "Hatchtower      http://$HT_IP_NOW:8000   (Container $HT_ID)"
  echo "Pelican Wings   $WINGS_IP   ($WTYPE $WINGS_ID)"
  echo
  if [ "$TEST" = 1 ]; then echo "Login for both: admin / admin"
  elif [ "$GENERATED" = 1 ]; then echo "Login for both: $ADMIN_USER / $ADMIN_PASS"
  else echo "Login for both: $ADMIN_USER with your password"; fi
} > "$OUT"
exec >&3 2>&3
box_top "Done after $(dur $((SECONDS - T0)))"
row "Pelican Panel" "http://$PANEL_IP" "$ROSE"
row "Hatchtower" "http://$HT_IP_NOW:8000" "$ROSE"
row "Pelican Wings" "$WINGS_IP ($WTYPE $WINGS_ID)"
if [ "$TEST" = 1 ]; then row "Login" "admin / admin" "$WARNC"
elif [ "$GENERATED" = 1 ]; then row "Login" "$ADMIN_USER / $ADMIN_PASS"
else row "Login" "$ADMIN_USER with your password"; fi
box_end
echo
if [ "$TEST" = 1 ]; then
  warn "Test mode: change the password in both web interfaces before real use."
  echo "    ${DIM}Do not delete the admins, the API keys belong to them.${N}"
fi
if [ "$NETWORK" = dhcp ]; then
  warn "Give all three machines a permanent address in your router."
  echo "    ${DIM}Otherwise the connection breaks when an address changes.${N}"
fi
printf '\n  %s\n\n' "${DIM}Login: $OUT · log: $LOG${N}"
