"""Observability commands: status, top, logs, open, key."""

import os
import shutil
import time
from typing import Any

import httpx
import typer
from rich.live import Live
from rich.panel import Panel
from rich.table import Table

from homelab_ai.commands.modes import active_mode, default_mode, running_models, target_unit
from homelab_ai.core import gpu, paths, secrets
from homelab_ai.core.config import load_stack
from homelab_ai.core.shell import console, err_console, is_unit_active, run, systemctl


def _tool_versions(stack: dict[str, Any]) -> tuple[str, str, str]:
    ls_bin = paths.llama_swap_bin(stack)
    ls_ver = "?"
    if ls_bin.is_file():
        r = run([str(ls_bin), "--version"], check=False, capture=True)
        parts = r.stdout.split()
        if len(parts) >= 2:
            ls_ver = parts[1]

    lc_file = paths.llamacpp_dir(stack) / ".version"
    lc_ver = lc_file.read_text().strip() if lc_file.is_file() else "?"

    cf_repo = paths.comfyui_repo(stack)
    cf_ver = "?"
    if (cf_repo / ".git").exists():
        r = run(["git", "-C", str(cf_repo), "rev-parse", "--short", "HEAD"], check=False, capture=True)
        if r.returncode == 0:
            cf_ver = r.stdout.strip()
    return ls_ver, lc_ver, cf_ver


def _comfyui_ready(port: int) -> bool:
    try:
        with httpx.Client(timeout=1.5) as client:
            return client.get(f"http://127.0.0.1:{port}/system_stats").status_code == 200
    except Exception:
        return False


def cmd_status() -> None:
    """Show active mode, VRAM/RAM usage, loaded models, containers, and tool versions."""
    stack = load_stack()
    ports = stack["ports"]
    mode = active_mode()
    vram = gpu.get_vram_mb()
    ram = gpu.get_ram_mb()
    ip = gpu.get_lan_ip()

    tbl = Table.grid(padding=(0, 2))
    tbl.add_column(style="bold cyan", no_wrap=True)
    tbl.add_column()

    mode_color = "green" if mode != "off" else "dim"
    tbl.add_row("mode", f"[{mode_color}]{mode}[/{mode_color}] (default at login: {default_mode()})")
    vram_pct = int(vram.used_mb * 100 / max(vram.total_mb, 1))
    ram_pct = int(ram.used_mb * 100 / max(ram.total_mb, 1))
    tbl.add_row("VRAM", f"{vram.used_mb} / {vram.total_mb} MB ({vram_pct}%)   GTT: {vram.gtt_mb} MB")
    tbl.add_row("RAM", f"{ram.used_mb} / {ram.total_mb} MB ({ram_pct}%)")

    if mode == "local":
        loaded = running_models(stack) or "[dim]none loaded[/dim]"
        tbl.add_row("GPU model", loaded)
        tbl.add_row("API", f"http://127.0.0.1:{ports['llama_swap']}/v1  |  LAN: http://{ip}:{ports['llama_swap']}/v1")
    elif mode == "media":
        state = "[green]ready[/green]" if _comfyui_ready(ports["comfyui"]) else "[yellow]starting...[/yellow]"
        tbl.add_row("ComfyUI", f"{state} (http://127.0.0.1:{ports['comfyui']} | LAN: http://{ip}:{ports['comfyui']})")

    quadlet_svcs = [
        ("open-webui.service", f"WebUI http://127.0.0.1:{ports['open_webui']}"),
        ("searxng.service", f"SearXNG 127.0.0.1:{ports['searxng']}"),
        ("openedai-speech.service", f"TTS 127.0.0.1:{ports['tts']}"),
    ]
    active_c = [label for svc, label in quadlet_svcs if is_unit_active(svc)]
    if active_c:
        tbl.add_row("containers", "[green]active[/green] — " + " | ".join(active_c))
    else:
        tbl.add_row("containers", "[dim]inactive[/dim]")

    ls_ver, lc_ver, cf_ver = _tool_versions(stack)
    tbl.add_row("versions", f"llama-swap {ls_ver} | llamacpp {lc_ver} | ComfyUI {cf_ver}")
    console.print(Panel(tbl, title="[bold]homelab-ai status[/bold]", border_style="blue", expand=False))


def _render_top_panel(stack: dict[str, Any]) -> Panel:
    mode = active_mode()
    vram = gpu.get_vram_mb()
    ram = gpu.get_ram_mb()
    vram_pct = min(100, int(vram.used_mb * 100 / max(vram.total_mb, 1)))
    ram_pct = min(100, int(ram.used_mb * 100 / max(ram.total_mb, 1)))

    def bar(pct: int, width: int = 28) -> str:
        filled = pct * width // 100
        color = "red" if pct >= 90 else "yellow" if pct >= 75 else "green"
        return f"[{color}]{'█' * filled}[/{color}][dim]{'░' * (width - filled)}[/dim]"

    tbl = Table.grid(padding=(0, 2))
    tbl.add_column(style="bold cyan", no_wrap=True)
    tbl.add_column()
    tbl.add_row("Mode", f"[bold]{mode}[/bold]")
    tbl.add_row("VRAM", f"{bar(vram_pct)} {vram.used_mb:>5} / {vram.total_mb:>5} MB ({vram_pct:>3}%)")
    tbl.add_row("GTT", f"{vram.gtt_mb} MB")
    tbl.add_row("RAM", f"{bar(ram_pct)} {ram.used_mb:>5} / {ram.total_mb:>5} MB ({ram_pct:>3}%)")

    if mode == "media":
        st = "[green]ready[/green]" if _comfyui_ready(stack["ports"]["comfyui"]) else "[yellow]starting...[/yellow]"
        tbl.add_row("ComfyUI", st)
    elif mode == "local":
        tbl.add_row("GPU model", running_models(stack) or "[dim]none loaded[/dim]")
    else:
        tbl.add_row("Status", "[dim]GPU idle (off)[/dim]")

    return Panel(
        tbl, title="[bold]homelab-ai top[/bold] [dim](Ctrl+C to exit)[/dim]", border_style="cyan", expand=False
    )


def cmd_top() -> None:
    """Live VRAM / GTT / RAM and loaded model monitor."""
    stack = load_stack()
    try:
        with Live(_render_top_panel(stack), console=console, refresh_per_second=1) as live:
            while True:
                time.sleep(1)
                live.update(_render_top_panel(stack))
    except KeyboardInterrupt:
        pass


def cmd_logs(
    follow: bool = typer.Option(False, "--follow", "-f", help="Follow logs live."),
    lines: int = typer.Option(50, "--lines", "-n", help="Number of recent lines."),
) -> None:
    """Show journalctl logs for the active GPU mode (and its containers)."""
    mode = active_mode()
    if mode == "off":
        err_console.print("No active GPU mode.")
        raise typer.Exit(1)

    units: list[str] = []
    if mode == "local":
        units = ["local-ai-llama-swap.service", "open-webui.service", "searxng.service", "openedai-speech.service"]
    else:
        res = systemctl("list-dependencies", "--plain", target_unit(mode), check=False, capture=True)
        for line in res.stdout.splitlines()[1:]:
            u = line.strip()
            if u.endswith(".service"):
                units.append(u)

    cmd = ["journalctl", "--user", "-n", str(lines), "--no-pager"]
    for u in units:
        cmd += ["-u", u]
    if follow:
        cmd.append("-f")
    run(cmd, check=False)


def cmd_open() -> None:
    """Open the Web UI of the active mode in the default browser."""
    stack = load_stack()
    mode = active_mode()
    if mode == "local":
        url = f"http://localhost:{stack['ports']['open_webui']}"
        console.print(f"Opening Open WebUI: [link={url}]{url}[/link]")
        run(["xdg-open", url], check=False)
    elif mode == "media":
        url = f"http://localhost:{stack['ports']['comfyui']}"
        console.print(f"Opening ComfyUI: [link={url}]{url}[/link]")
        run(["xdg-open", url], check=False)
    else:
        console.print("No AI mode is active. Run [bold]homelab-ai local[/bold] or [bold]homelab-ai media[/bold] first.")


def cmd_key() -> None:
    """Print llama-swap API key (and copy to Wayland clipboard if available)."""
    stack = load_stack()
    key = secrets.read_api_key(stack)
    if not key:
        err_console.print(f"[red]API key not found[/red] ({paths.opencode_key_file(stack)} or {paths.env_file(stack)})")
        raise typer.Exit(1)
    console.print("llama-swap API key:")
    print(key)
    if shutil.which("wl-copy") and os.environ.get("WAYLAND_DISPLAY"):
        run(["wl-copy"], input_text=key, check=False)
        console.print("[dim](copied to Wayland clipboard)[/dim]")
