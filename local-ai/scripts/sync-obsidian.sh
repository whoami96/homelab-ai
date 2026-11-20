#!/usr/bin/env bash
# sync-obsidian.sh — syncs Markdown notes from /home/whoami/Workdir/obsidian/wiki:
#   1) into the RAG knowledge base "Obsidian wiki" (Workspace -> Knowledge, referenced via #Obsidian wiki in chat)
#   2) into the "Notes" tab (/notes in the Open WebUI sidebar)
set -euo pipefail

WIKI_DIR="${1:-/home/whoami/Workdir/obsidian/wiki}"
KB_NAME="Obsidian wiki"

if [[ ! -d "$WIKI_DIR" ]]; then
    echo "Wiki directory not found: $WIKI_DIR" >&2
    exit 1
fi

TMP_TAR=$(mktemp --suffix=.tar)
trap 'rm -f "$TMP_TAR"' EXIT

tar -C "$WIKI_DIR" -cf "$TMP_TAR" .
podman cp "$TMP_TAR" open-webui:/tmp/obsidian-wiki.tar

podman exec -i open-webui python3 - "$KB_NAME" <<'PY'
import sys, os, tarfile, tempfile, sqlite3, urllib.request, json
for kv in open("/proc/1/environ", "rb").read().split(b"\0"):
    if kv.startswith(b"WEBUI_SECRET_KEY="):
        os.environ["WEBUI_SECRET_KEY"] = kv.split(b"=", 1)[1].decode()
        break
sys.path.insert(0, "/app/backend")
from open_webui.utils.auth import create_token

kb_name = sys.argv[1]
con = sqlite3.connect("/app/backend/data/webui.db")
user_row = con.execute("SELECT u.id, a.session_stamp FROM user u JOIN auth a ON u.id = a.id WHERE u.role='admin' LIMIT 1").fetchone()
if not user_row:
    raise SystemExit("No admin account found in Open WebUI")
user_id, session_stamp = user_row
token = create_token({"id": user_id, "session_stamp": session_stamp})
headers_json = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

def api(method, path, data=None):
    req = urllib.request.Request(
        f"http://127.0.0.1:8080{path}",
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers_json,
        method=method,
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode())

# 1. Find or create the "Obsidian wiki" knowledge collection
kbs = api("GET", "/api/v1/knowledge/")
items = kbs if isinstance(kbs, list) else kbs.get("items", [])
kb = next((k for k in items if k.get("name") == kb_name), None)
if not kb:
    kb = api("POST", "/api/v1/knowledge/create", {
        "name": kb_name,
        "description": "Technical notes from Obsidian wiki (synced via sync-obsidian.sh)",
        "access_control": None,
    })
    print(f"Created knowledge base: {kb_name} ({kb['id']})")
else:
    print(f"RAG knowledge base: {kb_name} ({kb['id']})")

kb_id = kb["id"]

# Fetch all files already linked to the knowledge base directly from SQLite (avoids API pagination limits)
existing_kb_files = {
    r[0] for r in con.execute(
        "SELECT f.filename FROM knowledge_file kf JOIN file f ON kf.file_id = f.id WHERE kf.knowledge_id = ?",
        (kb_id,),
    ).fetchall()
}

# Fetch existing notes in the "Notes" tab directly from SQLite
existing_notes = {
    r[0]: {"id": r[1], "data": json.loads(r[2]) if r[2] else {}}
    for r in con.execute("SELECT title, id, data FROM note WHERE user_id = ?", (user_id,)).fetchall()
}

with tempfile.TemporaryDirectory() as tmpdir:
    with tarfile.open("/tmp/obsidian-wiki.tar") as tf:
        tf.extractall(tmpdir)
    os.remove("/tmp/obsidian-wiki.tar")

    md_files = []
    for root, _, files in os.walk(tmpdir):
        for fn in sorted(files):
            if fn.endswith(".md") and not fn.startswith("."):
                full = os.path.join(root, fn)
                rel_path = os.path.relpath(full, tmpdir)
                rel_flat = rel_path.replace("/", "__")
                note_title = os.path.splitext(rel_path)[0].replace("/", " / ")
                md_files.append((rel_flat, note_title, full))

    kb_added = 0
    notes_added = 0
    notes_updated = 0
    for rel_name, note_title, full_path in md_files:
        with open(full_path, "rb") as f:
            content = f.read()
        if not content.strip():
            continue
        md_text = content.decode("utf-8", errors="replace")

        # A. Add to RAG knowledge base (Workspace -> Knowledge)
        if rel_name not in existing_kb_files:
            boundary = "----ObsidianSyncBoundary7MA4YWxkTrZu0gW"
            body = (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{rel_name}"\r\n'
                f"Content-Type: text/markdown\r\n\r\n"
            ).encode() + content + f"\r\n--{boundary}--\r\n".encode()

            req = urllib.request.Request(
                "http://127.0.0.1:8080/api/v1/files/?process=true&process_in_background=false",
                data=body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                uploaded = json.loads(resp.read().decode())

            api("POST", f"/api/v1/knowledge/{kb_id}/file/add", {"file_id": uploaded["id"]})
            kb_added += 1
            print(f"  + [RAG Knowledge] {rel_name}")

        # B. Create or update in the "Notes" tab (/notes)
        note_payload = {
            "title": note_title,
            "data": {"content": {"md": md_text, "html": "", "json": None}},
            "meta": {"source": "obsidian-wiki", "filename": rel_name},
            "access_control": None,
        }
        if note_title not in existing_notes:
            api("POST", "/api/v1/notes/create", note_payload)
            notes_added += 1
        else:
            note_id = existing_notes[note_title]["id"]
            old_md = ((existing_notes[note_title].get("data") or {}).get("content") or {}).get("md", "")
            if old_md != md_text:
                api("POST", f"/api/v1/notes/{note_id}/update", note_payload)
                notes_updated += 1

print(f"Done: RAG Knowledge +{kb_added} (total {len(existing_kb_files) + kb_added}), Notes +{notes_added} added / {notes_updated} updated.")
PY
