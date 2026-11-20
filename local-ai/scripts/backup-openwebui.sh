#!/usr/bin/env bash
# backup-openwebui.sh — backs up Open WebUI database (webui.db + vector_db) to /mnt/Data.
# The containers-whoami subvolume is excluded from Snapper snapshots, so this script protects chats, accounts, and knowledge bases.
set -euo pipefail

DEST_DIR="${1:-/mnt/Data/backups/open-webui}"
KEEP=14
STAMP=$(date +%Y%m%d-%H%M%S)

if [[ "$DEST_DIR" == /mnt/Data/* && ! -d /mnt/Data ]]; then
    echo "ERROR: /mnt/Data does not exist (is the disk mounted?)." >&2
    exit 1
fi
mkdir -p "$DEST_DIR"

TMP_DIR=$(mktemp -d)
trap 'rm -rf "$TMP_DIR"' EXIT

# Safe online SQLite backup (sqlite3 .backup inside the container)
podman exec open-webui python3 -c '
import sqlite3
src = sqlite3.connect("/app/backend/data/webui.db")
dst = sqlite3.connect("/app/backend/data/webui-backup-tmp.db")
src.backup(dst)
dst.close()
src.close()
'
podman cp open-webui:/app/backend/data/webui-backup-tmp.db "$TMP_DIR/webui.db"
podman exec open-webui rm -f /app/backend/data/webui-backup-tmp.db
podman cp open-webui:/app/backend/data/vector_db "$TMP_DIR/vector_db" 2>/dev/null || true

ARCHIVE="$DEST_DIR/open-webui-$STAMP.tar.zst"
tar -C "$TMP_DIR" --zstd -cf "$ARCHIVE" .
chmod 600 "$ARCHIVE"

# Rotation: keep the latest $KEEP backups
ls -1t "$DEST_DIR"/open-webui-*.tar.zst 2>/dev/null | tail -n +$((KEEP + 1)) | xargs -r rm -f
echo "Backup saved: $ARCHIVE ($(du -h "$ARCHIVE" | cut -f1))"
