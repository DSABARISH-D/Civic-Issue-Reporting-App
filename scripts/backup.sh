#!/usr/bin/env bash
# Back up the CivicConnect database with pg_dump.
# Usage: DATABASE_URL=postgres://... scripts/backup.sh [output-dir]
# The URL comes from the environment only — never commit credentials.
set -euo pipefail

: "${DATABASE_URL:?Set DATABASE_URL (Neon connection string) first}"
OUT_DIR="${1:-backups}"
mkdir -p "$OUT_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"
FILE="$OUT_DIR/civicconnect-$STAMP.dump"

pg_dump --format=custom --no-owner --no-privileges \
  --file="$FILE" "$DATABASE_URL"
echo "Backup written: $FILE ($(du -h "$FILE" | cut -f1))"
echo "Keep a copy outside this machine (cloud drive / object storage)."
