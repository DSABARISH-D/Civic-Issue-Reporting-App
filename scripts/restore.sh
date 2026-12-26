#!/usr/bin/env bash
# Restore a CivicConnect backup made by scripts/backup.sh.
# Usage: DATABASE_URL=postgres://... scripts/restore.sh backups/civicconnect-....dump
# WARNING: this replaces data in the target database. Restore into a
# fresh Neon branch/database first and verify before pointing the app at it.
set -euo pipefail

: "${DATABASE_URL:?Set DATABASE_URL (target Neon connection string) first}"
FILE="${1:?Pass the backup .dump file to restore}"
[ -f "$FILE" ] || { echo "No such file: $FILE" >&2; exit 1; }

pg_restore --clean --if-exists --no-owner --no-privileges \
  --dbname="$DATABASE_URL" "$FILE"
echo "Restore complete from $FILE"
echo "Now run: python manage.py migrate --check && check /api/v1/health/"
