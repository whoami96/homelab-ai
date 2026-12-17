"""Offline health check: verifies binaries, models, configs, secrets, Quadlets, and disk space."""

import shutil

import typer
from rich.table import Table

from homelab_ai.core import config, paths, render, secrets
from homelab_ai.core.shell import console, run


def cmd_doctor() -> None:
    """Inspect homelab-ai health without touching the GPU."""
    stack = config.load_stack()
    models = config.load_models()
    issues = 0

    tbl = Table(title="homelab-ai doctor", show_lines=False)
    tbl.add_column("Check", style="bold")
    tbl.add_column("Status")
    tbl.add_column("Details")

    def ok(name: str, detail: str) -> None:
        tbl.add_row(name, "[green]OK[/green]", detail)

    def warn(name: str, detail: str) -> None:
        tbl.add_row(name, "[yellow]WARN[/yellow]", detail)

    def fail(name: str, detail: str) -> None:
        nonlocal issues
        issues += 1
        tbl.add_row(name, "[red]FAIL[/red]", detail)

    # 1. Binaries
    ls_bin = paths.llama_swap_bin(stack)
    if ls_bin.is_file():
        ok("llama-swap binary", str(ls_bin))
    else:
        fail("llama-swap binary", f"missing: {ls_bin}")

    lc_bin = paths.llamacpp_dir(stack) / "llama-server"
    if lc_bin.is_file():
        ok("llamacpp-rocm", str(lc_bin))
    else:
        fail("llamacpp-rocm", f"missing: {lc_bin}")

    cf_py = paths.comfyui_venv(stack) / "bin" / "python"
    if cf_py.is_file() and (paths.comfyui_repo(stack) / "main.py").is_file():
        ok("ComfyUI + venv", str(paths.comfyui_root(stack)))
    else:
        fail("ComfyUI + venv", f"missing repo or venv under {paths.comfyui_root(stack)}")

    # 2. Secrets & HF token
    env_p = paths.env_file(stack)
    if env_p.is_file():
        mode = oct(env_p.stat().st_mode & 0o777)[2:]
        vals = secrets.read_env_file(env_p)
        missing_keys = [k for k in ("LLAMA_SWAP_API_KEY", "OPENAI_API_KEY", "SEARXNG_SECRET") if not vals.get(k)]
        if mode != "600":
            warn(".env permissions", f"{env_p} is {mode} (expected 600)")
        elif missing_keys:
            fail(".env keys", f"missing {', '.join(missing_keys)}")
        else:
            ok("secrets (.env)", f"{env_p} (600, all 3 keys present)")
    else:
        fail("secrets (.env)", f"missing: {env_p} (run `homelab-ai secrets pull`)")

    if secrets.read_hf_token():
        ok("HuggingFace token", "present (gated repos accessible)")
    else:
        warn("HuggingFace token", "not found (needed for FLUX.3 / Ideogram 4.6)")

    # 3. Generated configs
    gen = paths.generated_dir(stack)
    for fname in ("llama-swap.yaml", "opencode.json", "extra_model_paths.yaml"):
        p = gen / fname
        if p.is_file():
            ok(f"generated/{fname}", f"{config.human_bytes(p.stat().st_size)}")
        else:
            fail(f"generated/{fname}", "missing (run `homelab-ai init` or `homelab-ai models sync`)")

    # 4. Quadlets & systemd units
    qdir = paths.quadlets_dir()
    expected_q = list(render.render_quadlets(stack).keys())
    missing_q = [q for q in expected_q if not (qdir / q).is_file()]
    if not missing_q:
        ok("Podman Quadlets", f"{len(expected_q)} files in {qdir}")
    else:
        fail("Podman Quadlets", f"missing: {', '.join(missing_q)} (run `homelab-ai init`)")

    # Dry-run quadlet generator if available
    qgen = shutil.which("quadlet") or "/usr/libexec/podman/quadlet"
    if shutil.which(qgen) or (qgen.startswith("/") and shutil.which("podman")):
        r = run([qgen, "--user", "--dryrun"], check=False, capture=True)
        if r.returncode == 0:
            ok("Quadlet syntax", "quadlet --user --dryrun passed")
        else:
            fail("Quadlet syntax", (r.stderr or r.stdout).strip()[:160])

    sdir = paths.systemd_user_dir()
    expected_u = list(render.render_systemd_units(stack).keys())
    missing_u = [u for u in expected_u if not (sdir / u).is_file()]
    if not missing_u:
        ok("systemd user units", f"{len(expected_u)} files in {sdir}")
    else:
        fail("systemd user units", f"missing: {', '.join(missing_u)} (run `homelab-ai init`)")

    # 5. Model files & orphans
    llm_ok = sum(1 for mid, spec in models["llm"].items() if render.is_llm_installed(stack, mid, spec))
    media_ok = sum(1 for spec in models["media"].values() if render.is_media_installed(stack, spec))
    ok("Installed models", f"{llm_ok}/{len(models['llm'])} LLM, {media_ok}/{len(models['media'])} ComfyUI")

    part_files = list(paths.llm_models_dir(stack).rglob("*.part")) + list(
        paths.comfyui_models_dir(stack).rglob("*.part")
    )
    if part_files:
        warn("Stale .part files", f"{len(part_files)} found (run `homelab-ai models prune`)")
    else:
        ok("Stale .part files", "none")

    # 6. Disk space
    ddir = paths.data_dir(stack)
    if ddir.exists():
        usage = shutil.disk_usage(ddir)
        free_gb = usage.free / (1024**3)
        if free_gb < 30:
            warn("Disk free", f"{free_gb:.1f} GB free on {ddir}")
        else:
            ok("Disk free", f"{free_gb:.1f} GB free on {ddir}")

    console.print(tbl)
    if issues:
        raise typer.Exit(1)
