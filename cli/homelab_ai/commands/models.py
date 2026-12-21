"""Model catalog management: list, add, new, remove, sync, prune."""

import json
import shutil
from pathlib import Path
from typing import Any

import typer
from rich.markup import escape
from rich.table import Table

from homelab_ai.core import config, hf, paths, render, secrets
from homelab_ai.core.shell import console, err_console, is_dry_run, is_unit_active, systemctl

app = typer.Typer(help="Manage LLM and ComfyUI models from models.yaml.", no_args_is_help=True)


def sync_generated_configs(stack: dict[str, Any], models: dict[str, Any]) -> None:
    gen = paths.generated_dir(stack)
    llama_swap_path = gen / "llama-swap.yaml"
    opencode_gen_path = gen / "opencode.json"
    comfy_paths_file = gen / "extra_model_paths.yaml"
    opencode_user_path = paths.opencode_config_file(stack)

    llama_yaml = render.render_llama_swap_yaml(stack, models, only_installed=True)
    opencode_standalone = render.render_opencode_standalone(stack, models, only_installed=True)
    comfy_yaml = render.render_extra_model_paths_yaml(stack)
    merged_user = render.merge_opencode_config(opencode_user_path, stack, models, only_installed=True)

    if is_dry_run():
        console.print(f"[dim]\\[dry-run][/dim] write {llama_swap_path}")
        console.print(f"[dim]\\[dry-run][/dim] write {opencode_gen_path}")
        console.print(f"[dim]\\[dry-run][/dim] write {comfy_paths_file}")
        console.print(f"[dim]\\[dry-run][/dim] merge local models into {opencode_user_path}")
        return

    gen.mkdir(parents=True, exist_ok=True)
    llama_swap_path.write_text(llama_yaml, encoding="utf-8")
    opencode_gen_path.write_text(json.dumps(opencode_standalone, indent=2) + "\n", encoding="utf-8")
    comfy_paths_file.write_text(comfy_yaml, encoding="utf-8")

    # Preserve symlink (e.g. ~/.config/opencode/opencode.json -> Nextcloud)
    resolved = opencode_user_path.resolve() if opencode_user_path.is_symlink() else opencode_user_path
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_text(json.dumps(merged_user, indent=2) + "\n", encoding="utf-8")

    llm_count = len(opencode_standalone["providers"]["local"]["models"])
    console.print(f"[green]✓[/green] Synced configs ({llm_count} LLM endpoints → llama-swap.yaml & opencode.json)")


@app.command("list")
def cmd_list() -> None:
    """Show all catalog models (LLM & ComfyUI) with install status and disk sizes."""
    stack = config.load_stack()
    models = config.load_models()
    default_id = stack["opencode"]["default_model"]

    llm_tbl = Table(title=f"LLM Models ({paths.llm_models_dir(stack)})", show_lines=False)
    llm_tbl.add_column("ID", style="bold")
    llm_tbl.add_column("Status")
    llm_tbl.add_column("Context", justify="right")
    llm_tbl.add_column("Size", justify="right")
    llm_tbl.add_column("Variants / Notes")

    for mid, spec in models.get("llm", {}).items():
        installed = render.is_llm_installed(stack, mid, spec)
        status = "[green]installed[/green]" if installed else "[dim]available[/dim]"
        mdir = paths.llm_model_dir(stack, mid)
        sz = config.human_bytes(config.dir_size_bytes(mdir)) if mdir.exists() else "-"
        label = f"{mid} [cyan](default)[/cyan]" if mid == default_id else mid
        variants = list(spec.get("variants", {}).keys())
        note = spec.get("description", "")
        if variants:
            note = f"[magenta]+{', +'.join(variants)}[/magenta]  {note}"
        llm_tbl.add_row(label, status, f"{int(spec['context']) // 1024}K", sz, note)

    console.print(llm_tbl)

    media_tbl = Table(title=f"ComfyUI Models ({paths.comfyui_models_dir(stack)})", show_lines=False)
    media_tbl.add_column("Profile", style="bold")
    media_tbl.add_column("Status")
    media_tbl.add_column("Files", justify="right")
    media_tbl.add_column("Size", justify="right")
    media_tbl.add_column("Description")

    comfy_base = paths.comfyui_models_dir(stack)
    for mid, spec in models.get("media", {}).items():
        files = spec.get("files", [])
        present = [f for f in files if (comfy_base / f["path"]).is_file()]
        if len(present) == len(files) and files:
            status = "[green]installed[/green]"
        elif present:
            status = f"[yellow]partial ({len(present)}/{len(files)})[/yellow]"
        else:
            status = "[dim]available[/dim]"
        sz_bytes = sum((comfy_base / f["path"]).stat().st_size for f in present)
        sz = config.human_bytes(sz_bytes) if sz_bytes else "-"
        desc = escape(spec.get("description", ""))
        if spec.get("gated_repo"):
            desc += " [yellow](gated HF)[/yellow]"
        media_tbl.add_row(mid, status, f"{len(present)}/{len(files)}", sz, desc)

    console.print(media_tbl)
    total_llm = config.dir_size_bytes(paths.llm_models_dir(stack))
    total_media = config.dir_size_bytes(paths.comfyui_models_dir(stack))
    console.print(
        f"Disk usage: LLM [bold]{config.human_bytes(total_llm)}[/bold] + "
        f"ComfyUI [bold]{config.human_bytes(total_media)}[/bold] = "
        f"[bold cyan]{config.human_bytes(total_llm + total_media)}[/bold cyan]"
    )


@app.command("add")
@app.command("get", hidden=True)
def cmd_add(
    name: str = typer.Argument(..., help="Model ID from models.yaml (LLM or ComfyUI profile)."),
    restart: bool = typer.Option(False, "--restart", help="Restart llama-swap if local mode is active."),
) -> None:
    """Download a model from models.yaml and sync configs."""
    stack = config.load_stack()
    models = config.load_models()
    token = secrets.read_hf_token()

    if name in models["llm"]:
        spec = models["llm"][name]
        mdir = paths.llm_model_dir(stack, name)
        gated = spec.get("gated_repo", "")
        for _role, fspec in spec.get("files", {}).items():
            ok = hf.download_file(fspec["url"], mdir / fspec["filename"], token=token, gated_repo=gated)
            if not ok:
                raise typer.Exit(1)
        sync_generated_configs(stack, models)
        if restart and is_unit_active("local-ai-llama-swap.service"):
            systemctl("restart", "local-ai-llama-swap.service", mutating=True)
            console.print("[green]✓[/green] Restarted local-ai-llama-swap.service")
        return

    if name in models["media"]:
        spec = models["media"][name]
        gated = spec.get("gated_repo", "")
        if gated and not token:
            err_console.print(
                f"[red]✗ {name} requires a HuggingFace token.[/red]\n"
                f"  1) Accept license at: {gated}\n"
                f"  2) Run `hf auth login` or set HF_TOKEN"
            )
            raise typer.Exit(1)
        base = paths.comfyui_models_dir(stack)
        for f in spec.get("files", []):
            ok = hf.download_file(f["url"], base / f["path"], token=token, gated_repo=gated)
            if not ok:
                raise typer.Exit(1)
        console.print(f"[green]✓[/green] Media profile [bold]{name}[/bold] is ready in ComfyUI.")
        return

    err_console.print(f"[red]Unknown model '{name}'.[/red] Run `homelab-ai models list` to see available IDs.")
    raise typer.Exit(1)


@app.command("new")
def cmd_new(
    repo: str = typer.Argument(..., help="HuggingFace GGUF repo, e.g. unsloth/Qwen4-27B-GGUF."),
    download: bool = typer.Option(True, "--download/--no-download", help="Download immediately after adding."),
) -> None:
    """Interactive wizard: inspect a HuggingFace GGUF repo, add to models.yaml, download & sync."""
    stack = config.load_stack()
    models = config.load_models()
    token = secrets.read_hf_token()
    vram_gb = float(stack["gpu"]["vram_gb"])

    console.print(f"→ Querying HuggingFace: [bold]{repo}[/bold]")
    try:
        gated, files = hf.list_repo_files(repo, token=token)
    except Exception as e:
        err_console.print(f"[red]✗ Failed to query HuggingFace API:[/red] {e}")
        raise typer.Exit(1) from e

    ggufs = [f for f in files if f["filename"].endswith(".gguf") and "mmproj" not in f["filename"].lower()]
    mmprojs = [f for f in files if f["filename"].endswith(".gguf") and "mmproj" in f["filename"].lower()]
    if not ggufs:
        err_console.print(f"[red]No .gguf files found in {repo}[/red]")
        raise typer.Exit(1)

    ggufs.sort(key=lambda x: x["size"])
    tbl = Table(title=f"GGUF files in {repo} (GPU budget: {vram_gb:.0f} GB VRAM)")
    tbl.add_column("#", justify="right", style="cyan")
    tbl.add_column("File", style="bold")
    tbl.add_column("Size", justify="right")
    tbl.add_column("Fit")
    for idx, f in enumerate(ggufs, 1):
        gb = f["size"] / (1024**3)
        fit = (
            "[green]fits[/green]"
            if gb <= vram_gb - 1.5
            else "[yellow]tight[/yellow]"
            if gb <= vram_gb
            else "[red]too big[/red]"
        )
        tbl.add_row(str(idx), f["filename"], f"{gb:.2f} GB", fit)
    console.print(tbl)

    pick = typer.prompt("Choose file #", type=int)
    if not (1 <= pick <= len(ggufs)):
        err_console.print("Invalid selection.")
        raise typer.Exit(1)
    chosen = ggufs[pick - 1]

    default_id = repo.split("/")[-1].lower().replace("-gguf", "").replace("_", "-")
    model_id = typer.prompt("Model ID (for llama-swap & OpenCode)", default=default_id)
    display_name = typer.prompt("Display name", default=f"[homelab] {model_id}")
    ctx = typer.prompt("Context window (tokens)", default=32768, type=int)

    entry_files: dict[str, dict[str, str]] = {
        "model": {
            "url": f"https://huggingface.co/{repo}/resolve/main/{chosen['filename']}",
            "filename": Path(chosen["filename"]).name,
        }
    }
    vision = False
    if mmprojs and typer.confirm(f"Found vision projector ({mmprojs[0]['filename']}). Include vision?", default=False):
        mp = mmprojs[0]
        entry_files["mmproj"] = {
            "url": f"https://huggingface.co/{repo}/resolve/main/{mp['filename']}",
            "filename": Path(mp["filename"]).name,
        }
        vision = True

    spec: dict[str, Any] = {
        "name": display_name,
        "description": f"Added from {repo}",
        "context": ctx,
        "output": 8192,
        "ttl": 300,
        "reasoning": True,
        "vision": vision,
        "tools": True,
        "files": entry_files,
        "args": ["-ngl", "99", "-lm", "none", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "--jinja"],
    }
    if gated:
        spec["gated_repo"] = f"https://huggingface.co/{repo}"

    models["llm"][model_id] = spec
    if is_dry_run():
        console.print(f"[dim]\\[dry-run][/dim] add {model_id} to models.yaml")
    else:
        config.save_models(models)
        console.print(f"[green]✓[/green] Added [bold]{model_id}[/bold] to models.yaml")

    if download:
        cmd_add(model_id, restart=False)


@app.command("remove")
@app.command("rm", hidden=True)
def cmd_remove(
    name: str = typer.Argument(..., help="Model ID to remove (LLM or ComfyUI profile)."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
    drop_catalog: bool = typer.Option(False, "--from-catalog", help="Also remove entry from models.yaml."),
) -> None:
    """Safely remove model files (respecting shared ComfyUI files) and sync configs."""
    stack = config.load_stack()
    models = config.load_models()

    if name in models["llm"]:
        mdir = paths.llm_model_dir(stack, name)
        sz = config.dir_size_bytes(mdir)
        if not mdir.exists():
            console.print(f"Model [bold]{name}[/bold] has no files on disk ({mdir}).")
        else:
            console.print(f"Will delete [bold red]{mdir}[/bold red] ({config.human_bytes(sz)})")
            if stack["opencode"]["default_model"] == name:
                console.print("[yellow]⚠ Warning: this is currently the default OpenCode model in stack.yaml.[/yellow]")
            if not yes and not is_dry_run() and not typer.confirm("Proceed?", default=False):
                console.print("Aborted.")
                return
            if is_dry_run():
                console.print(f"[dim]\\[dry-run][/dim] rm -rf {mdir}")
            else:
                shutil.rmtree(mdir)
                console.print(f"[green]✓[/green] Deleted {mdir} ({config.human_bytes(sz)} freed)")
        if drop_catalog:
            models["llm"].pop(name, None)
            if not is_dry_run():
                config.save_models(models)
        sync_generated_configs(stack, models)
        return

    if name in models["media"]:
        spec = models["media"][name]
        refs = render.media_file_refcounts(stack, models)
        base = paths.comfyui_models_dir(stack)
        to_delete: list[Path] = []
        kept_shared: list[tuple[str, list[str]]] = []

        for f in spec.get("files", []):
            rel = f["path"]
            full = base / rel
            if not full.is_file():
                continue
            others = [m for m in refs.get(rel, []) if m != name]
            if others:
                kept_shared.append((rel, others))
            else:
                to_delete.append(full)

        if not to_delete:
            console.print(f"No exclusive files to delete for [bold]{name}[/bold].")
        else:
            total_sz = sum(p.stat().st_size for p in to_delete)
            console.print(f"[bold red]Will delete ({config.human_bytes(total_sz)}):[/bold red]")
            for p in to_delete:
                console.print(f"  - {p.relative_to(base)} ({config.human_bytes(p.stat().st_size)})")
        if kept_shared:
            console.print("[bold green]Keeping shared files:[/bold green]")
            for rel, others in kept_shared:
                console.print(f"  - {rel} [dim](used by: {', '.join(others)})[/dim]")

        if to_delete:
            if not yes and not is_dry_run() and not typer.confirm("Proceed?", default=False):
                console.print("Aborted.")
                return
            for p in to_delete:
                if is_dry_run():
                    console.print(f"[dim]\\[dry-run][/dim] rm {p}")
                else:
                    p.unlink()
            if not is_dry_run():
                console.print(f"[green]✓[/green] Removed {len(to_delete)} file(s).")
        if drop_catalog:
            models["media"].pop(name, None)
            if not is_dry_run():
                config.save_models(models)
        return

    err_console.print(f"[red]Unknown model '{name}'.[/red]")
    raise typer.Exit(1)


@app.command("sync")
def cmd_sync() -> None:
    """Regenerate llama-swap.yaml, opencode.json, and extra_model_paths.yaml from models.yaml."""
    stack = config.load_stack()
    models = config.load_models()
    sync_generated_configs(stack, models)


@app.command("prune")
def cmd_prune(
    yes: bool = typer.Option(False, "--yes", "-y", help="Delete without confirmation."),
) -> None:
    """Find and remove orphaned model files and stale .part downloads not referenced in models.yaml."""
    stack = config.load_stack()
    models = config.load_models()

    known: set[Path] = set()
    for mid, spec in models.get("llm", {}).items():
        for p in render.llm_expected_files(stack, mid, spec).values():
            known.add(p.resolve())
    comfy_base = paths.comfyui_models_dir(stack)
    for spec in models.get("media", {}).values():
        for f in spec.get("files", []):
            known.add((comfy_base / f["path"]).resolve())

    orphans: list[Path] = []
    for root in (paths.llm_models_dir(stack), comfy_base):
        if not root.exists():
            continue
        for p in sorted(root.rglob("*")):
            if p.is_file() and p.resolve() not in known:
                orphans.append(p)

    if not orphans:
        console.print("[green]✓[/green] No orphaned files found.")
        return

    total = sum(p.stat().st_size for p in orphans)
    console.print(f"Found [bold]{len(orphans)}[/bold] orphaned file(s) ({config.human_bytes(total)}):")
    for p in orphans:
        console.print(f"  - {p} ({config.human_bytes(p.stat().st_size)})")

    if not yes and not is_dry_run() and not typer.confirm("Delete these files?", default=False):
        console.print("Aborted.")
        return

    for p in orphans:
        if is_dry_run():
            console.print(f"[dim]\\[dry-run][/dim] rm {p}")
        else:
            p.unlink()
    if not is_dry_run():
        console.print(f"[green]✓[/green] Removed {len(orphans)} file(s), freed {config.human_bytes(total)}.")
