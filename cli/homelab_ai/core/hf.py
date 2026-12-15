"""HuggingFace API listing and resumable downloads with Rich progress."""

from pathlib import Path
from typing import Any

import httpx
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)

from homelab_ai.core.shell import console, err_console, is_dry_run


def _auth_headers(url: str, token: str) -> dict[str, str]:
    if token and "huggingface.co" in url:
        return {"Authorization": f"Bearer {token}"}
    return {}


def list_repo_files(repo_id: str, token: str = "") -> tuple[bool, list[dict[str, Any]]]:
    url = f"https://huggingface.co/api/models/{repo_id}?blobs=true"
    with httpx.Client(timeout=20, follow_redirects=True) as client:
        resp = client.get(url, headers=_auth_headers(url, token))
        resp.raise_for_status()
        data = resp.json()
    gated = bool(data.get("gated", False))
    files = []
    for s in data.get("siblings", []):
        size = s.get("size") or (s.get("lfs") or {}).get("size") or 0
        files.append({"filename": s.get("rfilename", ""), "size": int(size)})
    return gated, files


def download_file(url: str, dest: Path, token: str = "", gated_repo: str = "") -> bool:
    if dest.is_file():
        console.print(f"[green]✓[/green] Already exists: [bold]{dest.name}[/bold]")
        return True
    if is_dry_run():
        console.print(f"[dim][dry-run][/dim] download {url} -> {dest}")
        return True

    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    resume_pos = part.stat().st_size if part.is_file() else 0
    headers = _auth_headers(url, token)
    if resume_pos > 0:
        headers["Range"] = f"bytes={resume_pos}-"

    with httpx.Client(timeout=httpx.Timeout(30.0, read=120.0), follow_redirects=True) as client:
        with client.stream("GET", url, headers=headers) as resp:
            if resp.status_code in (401, 403):
                repo_hint = gated_repo or url
                err_console.print(
                    f"[red]✗ Access denied (HTTP {resp.status_code}) for {dest.name}[/red]\n"
                    f"  1) Accept license at: {repo_hint}\n"
                    f"  2) Ensure HF token is set (HF_TOKEN or ~/.cache/huggingface/token)"
                )
                return False
            if resp.status_code == 416 and resume_pos > 0:
                part.replace(dest)
                dest.chmod(0o644)
                return True
            resp.raise_for_status()

            is_resumed = resp.status_code == 206 and resume_pos > 0
            content_len = int(resp.headers.get("content-length", "0"))
            total = (resume_pos + content_len) if is_resumed else content_len
            mode = "ab" if is_resumed else "wb"
            initial = resume_pos if is_resumed else 0

            with Progress(
                TextColumn("[cyan]{task.description}[/cyan]"),
                BarColumn(),
                DownloadColumn(),
                TransferSpeedColumn(),
                TimeRemainingColumn(),
                console=console,
            ) as progress:
                task = progress.add_task(dest.name, total=total or None, completed=initial)
                with part.open(mode) as f:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 1024):
                        f.write(chunk)
                        progress.update(task, advance=len(chunk))

    part.replace(dest)
    dest.chmod(0o644)
    return True
