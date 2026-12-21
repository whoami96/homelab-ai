"""GPU mode switching: local, media, switch, restart, off, unload, default."""

import shutil
import sys
from typing import Any

import httpx
import typer

from homelab_ai.core import gpu, paths, secrets
from homelab_ai.core.config import load_stack
from homelab_ai.core.shell import (
    console,
    err_console,
    is_dry_run,
    is_unit_active,
    is_unit_enabled,
    run,
    systemctl,
)

MODES = ("local", "media")


def target_unit(mode: str) -> str:
    return f"{mode}-ai.target"


def active_mode() -> str:
    for m in MODES:
        if is_unit_active(target_unit(m)):
            return m
    return "off"


def switch_mode(want: str) -> None:
    prev = active_mode()
    if prev == want:
        console.print(f"Mode [bold]{want}[/bold] is already running.")
    else:
        console.print(f"→ switching: [dim]{prev}[/dim] → [bold green]{want}[/bold green]")
        for m in MODES:
            if m != want:
                systemctl("stop", target_unit(m), check=False, mutating=True)
        if not is_dry_run():
            gpu.wait_gpu_release()
        systemctl("start", target_unit(want), mutating=True)

    res = systemctl("list-dependencies", "--plain", target_unit(want), check=False, capture=True)
    for line in res.stdout.splitlines()[1:]:
        unit = line.strip()
        if unit:
            state = systemctl("is-active", unit, check=False, capture=True).stdout.strip() or "inactive"
            color = "green" if state == "active" else "yellow"
            console.print(f"  {unit:<34} [{color}]{state}[/{color}]")
    vram = gpu.get_vram_mb()
    console.print(f"  VRAM: [bold]{vram.used_mb} / {vram.total_mb} MB[/bold] (GTT: {vram.gtt_mb} MB)")


def cmd_local() -> None:
    """Switch GPU to local mode (llama-swap + Open WebUI + SearXNG + TTS)."""
    switch_mode("local")


def cmd_media() -> None:
    """Switch GPU to media mode (ComfyUI ROCm :8188)."""
    switch_mode("media")


def cmd_restart() -> None:
    """Restart the active GPU service (reloads llama-swap.yaml or ComfyUI)."""
    cur = active_mode()
    if cur == "off":
        err_console.print(
            "No GPU mode is active. Run [bold]homelab-ai local[/bold] or [bold]homelab-ai media[/bold] first."
        )
        raise typer.Exit(1)
    svc = "local-ai-llama-swap.service" if cur == "local" else "media-ai-comfyui.service"
    console.print(f"→ restarting [bold]{svc}[/bold] ({cur} mode)...")
    systemctl("stop", svc, mutating=True)
    if not is_dry_run():
        gpu.wait_gpu_release()
    systemctl("start", svc, mutating=True)
    state = systemctl("is-active", svc, check=False, capture=True).stdout.strip()
    console.print(f"  {svc:<34} [green]{state}[/green]")
    vram = gpu.get_vram_mb()
    console.print(f"  VRAM: {vram.used_mb} / {vram.total_mb} MB (GTT: {vram.gtt_mb} MB)")


def cmd_off(
    all_services: bool = typer.Option(
        False, "--all", "-a", help="Also stop CPU containers (Open WebUI, SearXNG, TTS)."
    ),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Minimal output (ideal for Steam launch options)."),
) -> None:
    """Free the GPU (fast-path no-op if already off; ideal before gaming)."""
    cur = active_mode()
    if cur == "off" and not all_services:
        if not quiet:
            vram = gpu.get_vram_mb()
            console.print(f"GPU already idle (off). VRAM: {vram.used_mb} / {vram.total_mb} MB")
        return

    for m in MODES:
        if is_unit_active(target_unit(m)):
            systemctl("stop", target_unit(m), check=False, mutating=True)
    if not is_dry_run() and cur != "off":
        gpu.wait_gpu_release()

    if all_services:
        systemctl("stop", "local-ai-containers.target", check=False, mutating=True)
        if not quiet:
            console.print("Stopped all GPU modes and CPU containers (Open WebUI, SearXNG, TTS).")
    elif not quiet:
        console.print("Stopped GPU modes (CPU containers stay running; use [bold]--all[/bold] to stop them too).")

    if not quiet:
        vram = gpu.get_vram_mb()
        console.print(f"VRAM: {vram.used_mb} / {vram.total_mb} MB (GTT: {vram.gtt_mb} MB)")


def cmd_unload() -> None:
    """Unload any currently loaded model from VRAM via llama-swap (keeps local mode active)."""
    stack = load_stack()
    port = stack["ports"]["llama_swap"]
    key = secrets.read_api_key(stack)
    if is_dry_run():
        console.print(f"[dim]\\[dry-run][/dim] GET http://127.0.0.1:{port}/unload")
        return
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        with httpx.Client(timeout=15) as client:
            resp = client.get(f"http://127.0.0.1:{port}/unload", headers=headers)
            resp.raise_for_status()
    except httpx.HTTPError as e:
        err_console.print(f"[red]✗ Could not unload model via llama-swap:[/red] {e}")
        raise typer.Exit(1) from e
    gpu.wait_gpu_release(timeout_s=3.0)
    vram = gpu.get_vram_mb()
    console.print(
        f"[green]✓[/green] Unloaded GPU model. VRAM: {vram.used_mb} / {vram.total_mb} MB (GTT: {vram.gtt_mb} MB)"
    )


def cmd_switch() -> None:
    """Interactive mode selector (uses fzf if available, else numbered menu)."""
    cur = active_mode()
    options = [
        "local    — Chat (Open WebUI), opencode (Qwen4 64K), vision, voice, SearXNG",
        "media    — Image / video / audio (ComfyUI ROCm: Ideogram 4.6, FLUX.3, Wan 2.2)",
        "off      — Free GPU (keep CPU containers running)",
        "off-all  — Stop GPU modes and CPU containers",
    ]
    choice = ""
    if shutil.which("fzf") and sys.stdin.isatty():
        res = run(
            [
                "fzf",
                "--height=10",
                "--layout=reverse",
                "--border",
                f"--prompt=Active: {cur} > ",
                "--header=Select homelab-ai mode:",
            ],
            input_text="\n".join(options) + "\n",
            capture=True,
            check=False,
        )
        if res.returncode != 0:
            return
        choice = res.stdout.strip()
    else:
        console.print(f"Active mode: [bold]{cur}[/bold]")
        for i, opt in enumerate(options, 1):
            console.print(f"  {i}) {opt}")
        raw = typer.prompt("Select mode", default="1")
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            choice = options[int(raw) - 1]

    action = choice.split()[0] if choice else ""
    if action in ("local", "media"):
        switch_mode(action)
    elif action == "off":
        cmd_off(all_services=False, quiet=False)
    elif action == "off-all":
        cmd_off(all_services=True, quiet=False)


def cmd_default(
    mode: str = typer.Argument(..., help="Mode to start automatically at boot/login: local, media, or off."),
) -> None:
    """Set the default AI mode started automatically at login/boot."""
    if mode not in ("local", "media", "off"):
        err_console.print("Usage: homelab-ai default <local|media|off>")
        raise typer.Exit(1)
    wants_dir = paths.systemd_user_dir() / "default.target.wants"
    for m in MODES:
        link = wants_dir / target_unit(m)
        if link.is_symlink() or link.exists():
            if is_dry_run():
                console.print(f"[dim]\\[dry-run][/dim] unlink {link}")
            else:
                link.unlink()
    if mode != "off":
        systemctl("enable", "-q", target_unit(mode), mutating=True)
    systemctl("daemon-reload", mutating=True)
    console.print(f"Default at login: [bold]{mode}[/bold]")


def default_mode() -> str:
    for m in MODES:
        if is_unit_enabled(target_unit(m)):
            return m
    return "off"


def running_models(stack: dict[str, Any]) -> str:
    key = secrets.read_api_key(stack)
    if not key:
        return ""
    port = stack["ports"]["llama_swap"]
    try:
        with httpx.Client(timeout=2) as client:
            resp = client.get(
                f"http://127.0.0.1:{port}/running",
                headers={"Authorization": f"Bearer {key}"},
            )
            if resp.status_code != 200:
                return ""
            items = resp.json().get("running") or []
            return ", ".join(f"{x.get('model')} ({x.get('state')})" for x in items)
    except Exception:
        return ""
