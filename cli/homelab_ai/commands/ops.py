"""Operational helpers: obsidian sync, Open WebUI backup, TTS cache cleanup."""

import os
import tarfile
import tempfile
import time
from datetime import datetime
from pathlib import Path

import typer

from homelab_ai.core import config
from homelab_ai.core.shell import console, err_console, is_dry_run, podman, run

obsidian_app = typer.Typer(help="Obsidian wiki sync into Open WebUI RAG & Notes.", no_args_is_help=True)
tts_app = typer.Typer(help="TTS cache maintenance.", no_args_is_help=True)

_OBSIDIAN_INNER_PY = r"""
import sys, os, tarfile, tempfile, sqlite3, urllib.request, json
for kv in open("/proc/1/environ", "rb").read().split(b"\0"):
    if kv.startswith(b"WEBUI_SECRET_KEY="):
        os.environ["WEBUI_SECRET_KEY"] = kv.split(b"=", 1)[1].decode()
        break
sys.path.insert(0, "/app/backend")
from open_webui.utils.auth import create_token

kb_name = sys.argv[1]
con = sqlite3.connect("/app/backend/data/webui.db")
user_row = con.execute(
    "SELECT u.id, a.session_stamp FROM user u JOIN auth a ON u.id = a.id WHERE u.role='admin' LIMIT 1"
).fetchone()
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

kbs = api("GET", "/api/v1/knowledge/")
items = kbs if isinstance(kbs, list) else kbs.get("items", [])
kb = next((k for k in items if k.get("name") == kb_name), None)
if not kb:
    kb = api("POST", "/api/v1/knowledge/create", {
        "name": kb_name,
        "description": "Technical notes from Obsidian wiki (synced via homelab-ai obsidian sync)",
        "access_control": None,
    })
    print(f"Created knowledge base: {kb_name} ({kb['id']})")
else:
    print(f"RAG knowledge base: {kb_name} ({kb['id']})")

kb_id = kb["id"]
existing_kb_files = {
    r[0] for r in con.execute(
        "SELECT f.filename FROM knowledge_file kf JOIN file f ON kf.file_id = f.id WHERE kf.knowledge_id = ?",
        (kb_id,),
    ).fetchall()
}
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

    kb_added = notes_added = notes_updated = 0
    for rel_name, note_title, full_path in md_files:
        content = open(full_path, "rb").read()
        if not content.strip():
            continue
        md_text = content.decode("utf-8", errors="replace")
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

print(
    f"Done: RAG Knowledge +{kb_added} (total {len(existing_kb_files) + kb_added}), "
    f"Notes +{notes_added} added / {notes_updated} updated."
)
"""


@obsidian_app.command("sync")
def cmd_obsidian_sync(
    wiki_dir: Path | None = typer.Argument(None, help="Path to Obsidian wiki folder (defaults to stack.yaml)."),
) -> None:
    """Sync Obsidian Markdown wiki into Open WebUI RAG Knowledge & Notes."""
    stack = config.load_stack()
    src = (wiki_dir or Path(stack["ops"]["obsidian_wiki_dir"])).expanduser()
    kb_name = stack["ops"]["obsidian_kb_name"]
    if not src.is_dir():
        err_console.print(f"[red]Wiki directory not found:[/red] {src}")
        raise typer.Exit(1)

    if is_dry_run():
        console.print(f"[dim]\\[dry-run][/dim] sync {src} -> open-webui ({kb_name})")
        return

    with tempfile.NamedTemporaryFile(suffix=".tar", delete=False) as tf:
        tmp_tar = Path(tf.name)
    try:
        with tarfile.open(tmp_tar, "w") as tar:
            tar.add(src, arcname=".")
        podman("cp", str(tmp_tar), "open-webui:/tmp/obsidian-wiki.tar")
        run(["podman", "exec", "-i", "open-webui", "python3", "-", kb_name], input_text=_OBSIDIAN_INNER_PY)
    finally:
        tmp_tar.unlink(missing_ok=True)


def cmd_backup(
    list_only: bool = typer.Option(False, "--list", "-l", help="List existing backups instead of creating one."),
) -> None:
    """Back up Open WebUI SQLite database and vector_db (tar.zst with rotation)."""
    stack = config.load_stack()
    dest_dir = Path(stack["ops"]["backup_dir"]).expanduser()
    keep = int(stack["ops"]["backup_keep"])

    if list_only:
        archives = sorted(dest_dir.glob("open-webui-*.tar.zst"), reverse=True) if dest_dir.is_dir() else []
        if not archives:
            console.print(f"No backups found in {dest_dir}")
            return
        for a in archives:
            console.print(f"  {a.name}  ({config.human_bytes(a.stat().st_size)})")
        return

    if str(dest_dir).startswith("/mnt/Data/") and not Path("/mnt/Data").is_dir():
        err_console.print("[red]ERROR: /mnt/Data does not exist (is the disk mounted?).[/red]")
        raise typer.Exit(1)
    if is_dry_run():
        console.print(f"[dim]\\[dry-run][/dim] backup open-webui -> {dest_dir}")
        return

    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    archive = dest_dir / f"open-webui-{stamp}.tar.zst"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        podman(
            "exec",
            "open-webui",
            "python3",
            "-c",
            (
                "import sqlite3; "
                "src=sqlite3.connect('/app/backend/data/webui.db'); "
                "dst=sqlite3.connect('/app/backend/data/webui-backup-tmp.db'); "
                "src.backup(dst); dst.close(); src.close()"
            ),
        )
        podman("cp", "open-webui:/app/backend/data/webui-backup-tmp.db", str(tmp_path / "webui.db"))
        podman("exec", "open-webui", "rm", "-f", "/app/backend/data/webui-backup-tmp.db")
        podman("cp", "open-webui:/app/backend/data/vector_db", str(tmp_path / "vector_db"), check=False)
        run(["tar", "-C", str(tmp_path), "--zstd", "-cf", str(archive), "."])
        archive.chmod(0o600)

    archives = sorted(dest_dir.glob("open-webui-*.tar.zst"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in archives[keep:]:
        old.unlink(missing_ok=True)
    console.print(f"[green]✓[/green] Backup saved: {archive} ({config.human_bytes(archive.stat().st_size)})")


@tts_app.command("clean")
def cmd_tts_clean(
    yes: bool = typer.Option(False, "--yes", "-y", help="Do not ask for confirmation."),
    days: int | None = typer.Option(None, "--days", "-d", help="Only delete files older than DAYS days."),
) -> None:
    """Clean cached TTS Read Aloud audio files from the Open WebUI Podman volume."""
    stack = config.load_stack()
    vol = stack["containers"]["open_webui_volume"]
    res = podman("volume", "inspect", vol, "--format", "{{.Mountpoint}}", check=False, capture=True)
    mp = res.stdout.strip()
    if not mp:
        err_console.print(f"[red]Volume '{vol}' not found.[/red]")
        raise typer.Exit(1)

    cache_dir = Path(mp) / "cache" / "audio" / "speech"
    if not cache_dir.is_dir():
        console.print(f"Cache directory does not exist ({cache_dir}) — nothing to clean.")
        return

    cutoff = (time.time() - days * 86400) if days is not None else None
    files = [p for p in cache_dir.rglob("*") if p.is_file() and (cutoff is None or p.stat().st_mtime < cutoff)]
    if not files:
        console.print("No cached TTS audio files to remove.")
        return

    total = sum(p.stat().st_size for p in files)
    console.print(f"Found [bold]{len(files)}[/bold] file(s) ({config.human_bytes(total)}) in {cache_dir}")
    if not yes and not is_dry_run() and not typer.confirm("Delete these files?", default=False):
        console.print("Aborted.")
        return
    for p in files:
        if is_dry_run():
            console.print(f"[dim]\\[dry-run][/dim] rm {p}")
        else:
            os.unlink(p)
    if not is_dry_run():
        console.print(f"[green]✓[/green] Removed {len(files)} file(s), freed {config.human_bytes(total)}.")
