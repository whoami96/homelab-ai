"""Idempotent setup command: creates dirs, renders Quadlets & systemd units, syncs configs."""

import os
import shutil
from pathlib import Path

import typer

from homelab_ai.commands.models import sync_generated_configs
from homelab_ai.core import config, paths, render
from homelab_ai.core.shell import console, is_dry_run, run, systemctl


def _write_text(dest: Path, content: str) -> None:
    if is_dry_run():
        console.print(f"[dim]\\[dry-run][/dim] write {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_symlink():
        dest.unlink()
    dest.write_text(content, encoding="utf-8")


def cmd_init(
    install_completion: bool = typer.Option(True, "--completion/--no-completion", help="Install zsh completion file."),
) -> None:
    """Initialize / refresh runtime directories, Podman Quadlets, systemd units, and configs."""
    stack = config.load_stack()
    models = config.load_models()

    # 1. Runtime directories
    for d in (
        paths.bin_dir(stack),
        paths.generated_dir(stack),
        paths.llm_models_dir(stack),
        paths.tts_voices_dir(stack),
        paths.comfyui_root(stack) / "input",
        paths.comfyui_root(stack) / "output",
        paths.comfyui_root(stack) / "user",
        *[
            paths.comfyui_models_dir(stack) / sub
            for sub in (
                "checkpoints",
                "clip",
                "clip_vision",
                "controlnet",
                "diffusion_models",
                "embeddings",
                "latent_upscale_models",
                "loras",
                "text_encoders",
                "upscale_models",
                "vae",
            )
        ],
    ):
        if not is_dry_run():
            d.mkdir(parents=True, exist_ok=True)
    console.print(f"[green]✓[/green] Verified runtime directory structure in {paths.data_dir(stack)}")

    # 2. Render generated configs (llama-swap.yaml, opencode.json, extra_model_paths.yaml)
    sync_generated_configs(stack, models)

    # 3. Install Podman Quadlets
    qdir = paths.quadlets_dir()
    quadlets = render.render_quadlets(stack)
    for fname, content in quadlets.items():
        _write_text(qdir / fname, content)
    console.print(f"[green]✓[/green] Installed {len(quadlets)} Podman Quadlets in {qdir}")

    # 4. Install systemd --user units (replace any legacy symlinks from v1)
    sdir = paths.systemd_user_dir()
    legacy_old = sdir / "local-ai-containers.service"
    if legacy_old.is_symlink() or legacy_old.is_file():
        if is_dry_run():
            console.print(f"[dim]\\[dry-run][/dim] remove legacy {legacy_old}")
        else:
            legacy_old.unlink()

    units = render.render_systemd_units(stack)
    for fname, content in units.items():
        target = sdir / fname
        if target.is_symlink() and not is_dry_run():
            target.unlink()
        _write_text(target, content)
    console.print(f"[green]✓[/green] Installed {len(units)} systemd user units in {sdir}")

    # 5. Reload systemd & enable backup timer + linger
    systemctl("daemon-reload", mutating=True)
    systemctl("enable", "--now", "local-ai-backup.timer", check=False, mutating=True)
    user = os.environ.get("USER", "")
    if user and shutil.which("loginctl"):
        run(["loginctl", "enable-linger", user], check=False, mutating=True)

    # 6. Install zsh tab-completion
    if install_completion:
        comp_dir = Path.home() / ".oh-my-zsh" / "completions"
        if comp_dir.is_dir():
            r = run(["homelab-ai", "--show-completion", "zsh"], check=False, capture=True)
            if r.returncode == 0 and r.stdout.strip():
                _write_text(comp_dir / "_homelab-ai", r.stdout)
                console.print(f"[green]✓[/green] Updated zsh completion in {comp_dir / '_homelab-ai'}")

    console.print("\n[bold green]Init complete![/bold green] Run [bold]homelab-ai doctor[/bold] to verify everything.")
