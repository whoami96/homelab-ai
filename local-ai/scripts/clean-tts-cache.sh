#!/usr/bin/env bash
# Cleans cached TTS audio files ("Read Aloud") in Open WebUI.
# Run manually as needed — not part of the start/stop lifecycle.
set -euo pipefail

usage() {
    echo "Usage: $0 [-y] [-d DAYS]"
    echo "  -y        do not ask for confirmation"
    echo "  -d DAYS   only remove files older than DAYS days (default: all)"
    exit 1
}

ASSUME_YES=false
MIN_AGE_DAYS=""

while getopts "yd:h" opt; do
    case "$opt" in
        y) ASSUME_YES=true ;;
        d) MIN_AGE_DAYS="$OPTARG" ;;
        h|*) usage ;;
    esac
done

VOLUME="open-webui_open-webui-data"
MOUNTPOINT="$(podman volume inspect "$VOLUME" --format '{{.Mountpoint}}' 2>/dev/null || true)"

if [[ -z "$MOUNTPOINT" ]]; then
    echo "ERROR: volume '$VOLUME' not found (podman volume inspect failed)." >&2
    exit 1
fi

CACHE_DIR="${MOUNTPOINT}/cache/audio/speech"

if [[ ! -d "$CACHE_DIR" ]]; then
    echo "Cache directory does not exist (${CACHE_DIR}) - nothing to clean."
    exit 0
fi

FIND_ARGS=("$CACHE_DIR" -type f)
if [[ -n "$MIN_AGE_DAYS" ]]; then
    FIND_ARGS+=(-mtime "+${MIN_AGE_DAYS}")
fi

mapfile -t FILES < <(find "${FIND_ARGS[@]}")

if [[ ${#FILES[@]} -eq 0 ]]; then
    echo "No files to remove in ${CACHE_DIR}."
    exit 0
fi

TOTAL_SIZE="$(du -ch "${FILES[@]}" 2>/dev/null | tail -1 | cut -f1)"
echo "Found ${#FILES[@]} files (${TOTAL_SIZE}) in ${CACHE_DIR}"
if [[ -n "$MIN_AGE_DAYS" ]]; then
    echo "(older than ${MIN_AGE_DAYS} days)"
fi

if [[ "$ASSUME_YES" != true ]]; then
    read -rp "Delete these files? [y/N] " reply
    [[ "$reply" =~ ^[yY]$ ]] || { echo "Aborted."; exit 0; }
fi

rm -f -- "${FILES[@]}"
echo "Removed ${#FILES[@]} files, freed ${TOTAL_SIZE}."
