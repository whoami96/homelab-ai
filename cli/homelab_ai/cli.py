"""Main Typer entrypoint — wires all command modules together."""

import typer

from homelab_ai.commands import bench, doctor, init, models, modes, ops, secrets, status, update
from homelab_ai.core.shell import set_dry_run

app = typer.Typer(
    name="homelab-ai",
    help="Local AI stack orchestrator (ROCm / llama-swap, ComfyUI, Podman Quadlets).",
    no_args_is_help=False,
    add_completion=True,
)


@app.callback(invoke_without_command=True)
def _root_callback(
    ctx: typer.Context,
    dry_run: bool = typer.Option(False, "--dry-run", help="Print mutating commands without executing them."),
) -> None:
    set_dry_run(dry_run)
    if ctx.invoked_subcommand is None:
        status.cmd_status()


# Mode switching
app.command("local")(modes.cmd_local)
app.command("media")(modes.cmd_media)
app.command("switch")(modes.cmd_switch)
app.command("restart")(modes.cmd_restart)
app.command("reload", hidden=True)(modes.cmd_restart)
app.command("off")(modes.cmd_off)
app.command("stop", hidden=True)(modes.cmd_off)
app.command("unload")(modes.cmd_unload)
app.command("default")(modes.cmd_default)

# Observability
app.command("status")(status.cmd_status)
app.command("top")(status.cmd_top)
app.command("logs")(status.cmd_logs)
app.command("open")(status.cmd_open)
app.command("key")(status.cmd_key)

# Operations & maintenance
app.command("update")(update.cmd_update)
app.command("bench")(bench.cmd_bench)
app.command("doctor")(doctor.cmd_doctor)
app.command("init")(init.cmd_init)
app.command("backup")(ops.cmd_backup)

# Grouped subcommands (add a new feature = new file in commands/ + 1 line here)
app.add_typer(models.app, name="models")
app.add_typer(secrets.app, name="secrets")
app.add_typer(ops.obsidian_app, name="obsidian")
app.add_typer(ops.tts_app, name="tts")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
