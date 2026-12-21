"""Component updates: llama-swap, llamacpp-rocm, ComfyUI, and Podman Quadlet containers."""

import re
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path

import httpx
import typer

from homelab_ai.commands.modes import active_mode
from homelab_ai.core import gpu, hf, paths
from homelab_ai.core.config import load_stack
from homelab_ai.core.shell import console, err_console, is_dry_run, is_unit_active, podman, run, systemctl


def update_llama_swap() -> None:
    stack = load_stack()
    bin_path = paths.llama_swap_bin(stack)
    cur = "none"
    if bin_path.is_file():
        r = run([str(bin_path), "--version"], check=False, capture=True)
        parts = r.stdout.split()
        if len(parts) >= 2:
            cur = parts[1]

    with httpx.Client(timeout=20, follow_redirects=True) as client:
        data = client.get("https://api.github.com/repos/mostlygeek/llama-swap/releases/latest").json()
    latest = data.get("tag_name")
    url = next(
        (
            a["browser_download_url"]
            for a in data.get("assets", [])
            if re.search(r"linux.*amd64\.tar\.gz$", a["name"], re.I)
        ),
        None,
    )
    if not latest or not url:
        err_console.print("[red]✗ Could not resolve latest llama-swap release from GitHub API.[/red]")
        raise typer.Exit(1)
    if cur == latest:
        console.print(f"[green]✓[/green] llama-swap is already up to date ({cur})")
        return

    console.print(f"→ Updating llama-swap: [dim]{cur}[/dim] → [bold green]{latest}[/bold green]")
    if is_dry_run():
        console.print(f"[dim]\\[dry-run][/dim] download & install {url} -> {bin_path}")
        return

    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "llama-swap.tar.gz"
        hf.download_file(url, archive)
        with tarfile.open(archive) as tf:
            tf.extractall(tmp, filter="data")
        was_active = is_unit_active("local-ai-llama-swap.service")
        if was_active:
            systemctl("stop", "local-ai-llama-swap.service")
        bin_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(Path(tmp) / "llama-swap", bin_path)
        bin_path.chmod(0o755)
        docs_dir = paths.bin_dir(stack) / "llama-swap-docs"
        docs_dir.mkdir(parents=True, exist_ok=True)
        for doc in ("CHANGELOG.md", "LICENSE.md", "README.md"):
            src = Path(tmp) / doc
            if src.is_file():
                shutil.copy2(src, docs_dir / doc)
        if was_active:
            systemctl("start", "local-ai-llama-swap.service")
    console.print(f"[green]✓[/green] llama-swap updated to {latest}")


def update_llamacpp() -> None:
    stack = load_stack()
    arch = stack["gpu"]["rocm_arch"]
    target_dir = paths.llamacpp_dir(stack)
    ver_file = target_dir / ".version"
    cur = ver_file.read_text().strip() if ver_file.is_file() else "unknown"

    with httpx.Client(timeout=20, follow_redirects=True) as client:
        releases = client.get("https://api.github.com/repos/lemonade-sdk/llamacpp-rocm/releases?per_page=10").json()

    latest, url = None, None
    pat = re.compile(rf"ubuntu-rocm-{re.escape(arch)}.*\.zip$", re.I)
    for rel in releases:
        for asset in rel.get("assets", []):
            if pat.search(asset["name"]):
                latest = rel["tag_name"]
                url = asset["browser_download_url"]
                break
        if url:
            break

    if not latest or not url:
        err_console.print(f"[red]✗ Could not resolve latest llamacpp-rocm ({arch}) release.[/red]")
        raise typer.Exit(1)
    if cur == latest:
        console.print(f"[green]✓[/green] llamacpp-rocm is already up to date ({cur})")
        return

    console.print(f"→ Updating llamacpp-rocm: [dim]{cur}[/dim] → [bold green]{latest}[/bold green]")
    if is_dry_run():
        console.print(f"[dim]\\[dry-run][/dim] download & extract {url} -> {target_dir}")
        return

    new_dir = target_dir.with_name(target_dir.name + ".new")
    shutil.rmtree(new_dir, ignore_errors=True)
    new_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        zpath = Path(tmp) / "llamacpp.zip"
        hf.download_file(url, zpath)
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(new_dir)  # noqa: S202
    for exe in new_dir.iterdir():
        if exe.is_file() and (exe.name.startswith("llama-") or exe.name.startswith("ggml-")):
            exe.chmod(0o755)
    run([str(new_dir / "llama-server"), "--version"], capture=True)
    (new_dir / ".version").write_text(f"{latest}\n", encoding="utf-8")

    was_active = is_unit_active("local-ai-llama-swap.service")
    if was_active:
        systemctl("stop", "local-ai-llama-swap.service")
        gpu.wait_gpu_release()
    shutil.rmtree(target_dir, ignore_errors=True)
    new_dir.rename(target_dir)
    if was_active:
        systemctl("start", "local-ai-llama-swap.service")
    console.print(f"[green]✓[/green] llamacpp-rocm updated to {latest}")


def update_comfyui() -> None:
    stack = load_stack()
    repo = paths.comfyui_repo(stack)
    py = paths.comfyui_venv(stack) / "bin" / "python"
    if not (repo / ".git").exists():
        err_console.print(f"[red]ComfyUI repo not found at {repo}[/red]")
        raise typer.Exit(1)

    before = run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], capture=True).stdout.strip()
    console.print(f"→ Updating ComfyUI (current: {before})...")
    run(["git", "-C", str(repo), "pull", "--ff-only"], mutating=True)
    if is_dry_run():
        return
    after = run(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], capture=True).stdout.strip()
    if before == after:
        console.print(f"[green]✓[/green] ComfyUI is already up to date ({after})")
        return

    # Exclude torch* so PyPI never overwrites PyTorch ROCm 7.2
    req_lines = [
        line
        for line in (repo / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if not re.match(r"^(torch|torchvision|torchaudio)([=<>!~ ]|$)", line, re.I)
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as tf:
        tf.write("\n".join(req_lines) + "\n")
        tmp_req = Path(tf.name)
    try:
        run(["uv", "pip", "install", "--python", str(py), "-r", str(tmp_req)], mutating=True)
    finally:
        tmp_req.unlink(missing_ok=True)

    if is_unit_active("media-ai-comfyui.service"):
        systemctl("restart", "media-ai-comfyui.service", mutating=True)
    console.print(f"[green]✓[/green] ComfyUI updated: {before} → {after}")


def update_containers() -> None:
    stack = load_stack()
    c = stack["containers"]
    console.print("→ Updating Podman container images (Quadlets)...")
    for img in (c["tts_image"], c["searxng_image"], c["open_webui_image"]):
        podman("pull", img, mutating=True)
    if active_mode() == "local" or is_unit_active("open-webui.service"):
        console.print("→ Running podman auto-update for active Quadlets...")
        podman("auto-update", check=False, mutating=True)
    podman("image", "prune", "-f", check=False, capture=True, mutating=True)
    console.print("[green]✓[/green] Container images updated")


UPDATERS = {
    "llama-swap": update_llama_swap,
    "llamacpp": update_llamacpp,
    "comfyui": update_comfyui,
    "containers": update_containers,
}


def cmd_update(
    component: str = typer.Argument("all", help="Component: all, llama-swap, llamacpp, comfyui, containers."),
) -> None:
    """Update llama-swap, llamacpp-rocm, ComfyUI, and Podman containers."""
    if component == "all":
        for fn in UPDATERS.values():
            fn()
    elif component in UPDATERS:
        UPDATERS[component]()
    else:
        err_console.print(f"Unknown component '{component}'. Choose from: all, {', '.join(UPDATERS)}")
        raise typer.Exit(1)
