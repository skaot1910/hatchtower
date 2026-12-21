#!/usr/bin/env bash
# =============================================================================
#  Hatchtower – back to the previous version (hatchtower rollback)
#
#  Every update keeps the previous program, its installer and a database backup from just before the update
#  (install.sh writes /var/lib/hatchtower-update/rollback.env). This script switches back to that version.
#  If the update changed the database schema (the older version would not understand it), the backup from
#  before the update is restored and everything changed since then is lost; otherwise the database stays.
#  The current database is always backed up first (vor-rollback-*.db).
#
#    hatchtower rollback            show what would happen and ask
#    hatchtower rollback --yes      without asking (used by the web interface)
#    hatchtower rollback --check    only print the facts as key=value lines
# =============================================================================
set -euo pipefail

APP_DIR=/opt/hatchtower
DATA_DIR=/var/lib/hatchtower
BACKUP_DIR=/var/backups/hatchtower
UPDATE_DIR=/var/lib/hatchtower-update
INFO="$UPDATE_DIR/rollback.env"
SERVICE=hatchtower
DB="$DATA_DIR/hatchtower.db"

YES=0; CHECK=0
for arg in "$@"; do
  case "$arg" in
    --yes) YES=1;;
    --check) CHECK=1;;
    *) echo "Unknown option: $arg (allowed: --yes, --check)"; exit 1;;
  esac
done

say()  { printf '\033[1;35m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }
value() { sed -n "s/^$1=//p" "$INFO" | tail -1; }

[ "$(id -u)" -eq 0 ] || fail "Please run as root."
[ -f "$INFO" ] && [ -d "$APP_DIR/app.old" ] && [ -d "$APP_DIR/installer.old" ] \
  || fail "No previous version is kept. A rollback becomes possible after the next update."
[ -L "$DB" ] && fail "$DB is a symbolic link – refusing to continue."

PREV="$(value version)"
PREV_SCHEMA="$(value schema)"
BACKUP="$(value backup)"
[[ "$PREV" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-(pre|rc)\.[0-9]+)?$ ]] || fail "The previous version in $INFO is not valid."
[[ "$PREV_SCHEMA" =~ ^[0-9]+$ ]] || fail "The database version in $INFO is not valid."
CURRENT="$(cat "$APP_DIR/VERSION" 2>/dev/null || echo ?)"
SCHEMA="$(sqlite3 -cmd ".timeout 30000" "$DB" "PRAGMA user_version" 2>/dev/null || echo 0)"
RESTORE=0
if [ "$SCHEMA" -gt "$PREV_SCHEMA" ]; then
  RESTORE=1
  case "$BACKUP" in "$BACKUP_DIR"/vor-update-*.db) ;; *) fail "The database backup in $INFO is not valid.";; esac
  [ -f "$BACKUP" ] && [ ! -L "$BACKUP" ] || fail "The database backup from before the update is missing ($BACKUP)."
fi

if [ "$CHECK" -eq 1 ]; then
  printf 'current=%s\nprevious=%s\nrestore=%s\nbackup=%s\n' "$CURRENT" "$PREV" "$RESTORE" "$BACKUP"
  exit 0
fi

echo "Installed: $CURRENT  →  back to: $PREV"
if [ "$RESTORE" -eq 1 ]; then
  echo "The update changed the database. The backup from before the update is restored ($BACKUP);"
  echo "everything changed since then (users, settings, schedules, logs) is lost. The current database is backed up first."
else
  echo "The database stays as it is."
fi
if [ "$YES" -ne 1 ]; then
  [ -t 0 ] || fail "Not asked interactively. Use: hatchtower rollback --yes"
  read -rp "Continue? [y/N] " answer
  case "$answer" in y|Y|j|J|yes|ja) ;; *) echo "Cancelled, nothing was changed."; exit 1;; esac
fi

mkdir -p "$BACKUP_DIR"
SAFE="$BACKUP_DIR/vor-rollback-$(date +%F_%H-%M).db"
say "Backing up the current database: $SAFE"
if ! sqlite3 -cmd ".timeout 30000" "$DB" ".backup '$SAFE'"; then
  rm -f -- "$SAFE"
  fail "Could not back up the database, nothing was changed."
fi
chown -h hatchtower:hatchtower "$SAFE"

install_tools() {
  # CLI and service units of the version that is now in place
  install -m 755 "$APP_DIR/installer/hatchtower" /usr/local/bin/hatchtower
  local unit
  for unit in "$SERVICE.service" "$SERVICE-backup.service" "$SERVICE-backup.timer" "$SERVICE-update.service" \
              "$SERVICE-update.path"; do
    [ -f "$APP_DIR/installer/$unit" ] && install -m 644 "$APP_DIR/installer/$unit" "/etc/systemd/system/$unit"
  done
  systemctl daemon-reload
  "$APP_DIR/venv/bin/pip" install --quiet --disable-pip-version-check -r "$APP_DIR/app/requirements.txt"
}

started() {
  local port code
  port="$(sed -n 's/^HATCHTOWER_PORT=//p' /etc/hatchtower/hatchtower.env | tail -1)"
  for _ in $(seq 1 30); do
    code=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${port:-8000}/login" || true)
    if [ "$code" = "200" ] || [ "$code" = "303" ]; then return 0; fi
    sleep 1
  done
  return 1
}

revert() {
  # The previous version can't be put in place or does not start: everything back to before this rollback
  say "Going back to $CURRENT"
  systemctl stop "$SERVICE.service" || true
  rm -rf "$APP_DIR/app.old" "$APP_DIR/installer.old"
  mv "$APP_DIR/app" "$APP_DIR/app.old"; mv "$APP_DIR/app.rolledback" "$APP_DIR/app"
  mv "$APP_DIR/installer" "$APP_DIR/installer.old"; mv "$APP_DIR/installer.rolledback" "$APP_DIR/installer"
  echo "$CURRENT" > "$APP_DIR/VERSION"
  install_tools || true
  sqlite3 "$DB" ".restore '$SAFE'" && chown -h hatchtower:hatchtower "$DB"
  systemctl start "$SERVICE.service" || true
  journalctl -u "$SERVICE" -n 30 --no-pager || true
  fail "$1 $CURRENT is running again with its database. See the log above."
}

say "Stopping Hatchtower"
systemctl stop "$SERVICE.service" || true

say "Switching the program back to $PREV"
rm -rf "$APP_DIR/app.rolledback" "$APP_DIR/installer.rolledback"
mv "$APP_DIR/app" "$APP_DIR/app.rolledback"; mv "$APP_DIR/app.old" "$APP_DIR/app"
mv "$APP_DIR/installer" "$APP_DIR/installer.rolledback"; mv "$APP_DIR/installer.old" "$APP_DIR/installer"
echo "$PREV" > "$APP_DIR/VERSION"
install_tools || revert "Version $PREV could not be set up."

if [ "$RESTORE" -eq 1 ]; then
  say "Restoring the database from before the update"
  sqlite3 "$DB" ".restore '$BACKUP'" || revert "The database backup could not be restored."
  chown -h hatchtower:hatchtower "$DB"
fi

say "Starting Hatchtower $PREV"
systemctl start "$SERVICE.service" || true
started || revert "Version $PREV does not start."
rm -f "$INFO"
rm -rf "$APP_DIR/app.rolledback" "$APP_DIR/installer.rolledback"
printf '\033[1;32mHatchtower is back on %s.\033[0m  %s is offered again as an update.\n' "$PREV" "$CURRENT"
echo "Database before the rollback: $SAFE"
