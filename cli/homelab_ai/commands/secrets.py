"""OpenBao secret synchronization: status, pull, push."""

import json
import os
import shutil

import typer

from homelab_ai.core import paths, secrets
from homelab_ai.core.config import load_stack
from homelab_ai.core.shell import console, err_console, is_dry_run, run

app = typer.Typer(help="Sync .env & OpenCode API key with OpenBao (source of truth).", no_args_is_help=False)


def _require_bao() -> None:
    if not shutil.which("bao"):
        err_console.print("[red]'bao' command not found in PATH.[/red]")
        raise typer.Exit(1)


def _bao_env(stack: dict) -> dict[str, str]:
    env = dict(os.environ)
    env["BAO_ADDR"] = os.environ.get("BAO_ADDR") or stack["secrets"]["openbao_addr"]
    return env


@app.callback(invoke_without_command=True)
def cmd_default(ctx: typer.Context) -> None:
    if ctx.invoked_subcommand is None:
        cmd_status()


@app.command("status")
def cmd_status() -> None:
    """Check local secret files and OpenBao metadata."""
    stack = load_stack()
    env_path = paths.env_file(stack)
    key_path = paths.opencode_key_file(stack)
    bao_addr = stack["secrets"]["openbao_addr"]
    bao_path = stack["secrets"]["openbao_path"]

    console.print(f"OpenBao:      {bao_addr} ({bao_path})")
    for label, p in (("Local .env", env_path), ("OpenCode key", key_path)):
        if p.is_file():
            mode = oct(p.resolve().stat().st_mode & 0o777)[2:]
            console.print(f"{label + ':':<14}[green]OK[/green] ({mode}) — {p}")
        else:
            console.print(f"{label + ':':<14}[red]MISSING[/red] — {p}")

    if shutil.which("bao"):
        res = run(["bao", "kv", "metadata", "get", bao_path], env=_bao_env(stack), check=False, capture=True)
        for line in res.stdout.splitlines():
            if line.startswith(("current_version", "updated_time", "created_time")):
                console.print(line)


@app.command("pull")
@app.command("sync", hidden=True)
def cmd_pull() -> None:
    """Pull secrets from OpenBao and write local .env (600) + OpenCode key."""
    _require_bao()
    stack = load_stack()
    bao_path = stack["secrets"]["openbao_path"]
    res = run(["bao", "kv", "get", "-format=json", bao_path], env=_bao_env(stack), capture=True)
    data = json.loads(res.stdout).get("data", {}).get("data", {})
    llama_key = data.get("LLAMA_SWAP_API_KEY", "")
    searx_secret = data.get("SEARXNG_SECRET", "")
    if not llama_key or not searx_secret:
        err_console.print(f"[red]Incomplete secret data in OpenBao at {bao_path}[/red]")
        raise typer.Exit(1)

    if is_dry_run():
        console.print(
            f"[dim]\\[dry-run][/dim] write secrets to {paths.env_file(stack)} and {paths.opencode_key_file(stack)}"
        )
        return
    secrets.write_secrets(stack, llama_key, searx_secret)
    console.print(f"[green]✓[/green] Synced secrets from OpenBao ({bao_path}):")
    console.print(f"  - {paths.env_file(stack)} (600)")
    console.print(f"  - {paths.opencode_key_file(stack)} (600)")


@app.command("push")
def cmd_push() -> None:
    """Push local .env secrets to OpenBao."""
    _require_bao()
    stack = load_stack()
    env_vals = secrets.read_env_file(paths.env_file(stack))
    llama_key = env_vals.get("LLAMA_SWAP_API_KEY", "")
    searx_secret = env_vals.get("SEARXNG_SECRET", "")
    if not llama_key or not searx_secret:
        err_console.print(f"[red]Missing LLAMA_SWAP_API_KEY or SEARXNG_SECRET in {paths.env_file(stack)}[/red]")
        raise typer.Exit(1)
    payload = json.dumps({"LLAMA_SWAP_API_KEY": llama_key, "SEARXNG_SECRET": searx_secret})
    run(
        ["bao", "kv", "put", stack["secrets"]["openbao_path"], "-"],
        env=_bao_env(stack),
        input_text=payload,
        capture=True,
        mutating=True,
    )
    console.print(f"[green]✓[/green] Secrets pushed to OpenBao: {stack['secrets']['openbao_path']}")
