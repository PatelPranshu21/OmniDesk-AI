#!/usr/bin/env bash
set -euo pipefail

# OmniDesk PostgreSQL Restore Script
if [ $# -lt 1 ]; then
  echo "Usage: $0 <path-to-backup.sql.gz>"
  exit 1
fi

BACKUP_FILE="$1"
echo "Restoring PostgreSQL database from ${BACKUP_FILE}..."
gunzip -c "$BACKUP_FILE" | docker compose exec -T postgres psql -U "${POSTGRES_USER:-omnidesk}" -d "${POSTGRES_DB:-omnidesk}"
echo "Restore complete."
