#!/usr/bin/env bash
set -euo pipefail

# OmniDesk PostgreSQL Backup Script
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
BACKUP_DIR="${BACKUP_DIR:-./backups}"
mkdir -p "$BACKUP_DIR"

OUTPUT_FILE="${BACKUP_DIR}/omnidesk_${TIMESTAMP}.sql.gz"
echo "Creating PostgreSQL backup at ${OUTPUT_FILE}..."

docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-omnidesk}" "${POSTGRES_DB:-omnidesk}" | gzip > "$OUTPUT_FILE"
echo "Backup complete: ${OUTPUT_FILE}"
