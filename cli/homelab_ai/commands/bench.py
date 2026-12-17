"""Live benchmark command: measures prefill/decode tok/s, Polish hygiene, and VRAM/GTT."""

import time

import httpx
import typer
from rich.table import Table

from homelab_ai.commands.modes import active_mode
from homelab_ai.core import gpu, secrets
from homelab_ai.core.config import load_stack
from homelab_ai.core.shell import console, err_console


def cmd_bench(
    model: str | None = typer.Argument(None, help="Model ID in llama-swap (defaults to stack.yaml default_model)."),
    max_tokens: int = typer.Option(256, "--max-tokens", "-m", help="Max output tokens per prompt."),
) -> None:
    """Benchmark a local LLM through llama-swap (EN coding + Polish prompt, tok/s & VRAM)."""
    if active_mode() != "local":
        err_console.print("[red]Local mode is not active.[/red] Run `homelab-ai local` first.")
        raise typer.Exit(1)

    stack = load_stack()
    model_id = model or stack["opencode"]["default_model"]
    port = stack["ports"]["llama_swap"]
    key = secrets.read_api_key(stack)
    headers = {"Authorization": f"Bearer {key}"} if key else {}

    prompts = [
        (
            "Code (EN)",
            "Write a concise Python function implementing binary search with type hints and edge-case handling.",
        ),
        (
            "Polski (PL)",
            "Wyjaśnij w 4 krótkich zdaniach po polsku, jak działa pamięć VRAM i GTT na kartach AMD w Linuksie.",
        ),
    ]

    tbl = Table(title=f"Benchmark: {model_id}")
    tbl.add_column("Test", style="bold cyan")
    tbl.add_column("Prefill", justify="right")
    tbl.add_column("Decode", justify="right")
    tbl.add_column("Tokens", justify="right")
    tbl.add_column("VRAM / GTT", justify="right")

    with httpx.Client(timeout=180) as client:
        for label, prompt in prompts:
            console.print(f"→ Running [bold]{label}[/bold] on {model_id}...")
            t0 = time.perf_counter()
            resp = client.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                headers=headers,
                json={
                    "model": model_id,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": max_tokens,
                },
            )
            dt = time.perf_counter() - t0
            if resp.status_code >= 400:
                err_console.print(f"[red]✗ HTTP {resp.status_code}:[/red] {resp.text[:300]}")
                raise typer.Exit(1)
            data = resp.json()
            timings = data.get("timings") or {}
            usage = data.get("usage") or {}
            comp_tok = usage.get("completion_tokens", 0)
            pp_tps = timings.get("prompt_per_second")
            tg_tps = timings.get("predicted_per_second") or (comp_tok / dt if dt > 0 else 0.0)
            vram = gpu.get_vram_mb()

            tbl.add_row(
                label,
                f"{pp_tps:.1f} tok/s" if pp_tps else "-",
                f"[bold green]{tg_tps:.1f} tok/s[/bold green]",
                str(comp_tok),
                f"{vram.used_mb} / {vram.gtt_mb} MB",
            )
            msg = data["choices"][0]["message"]
            preview = (msg.get("content") or "").strip().replace("\n", " ")[:140]
            console.print(f"  [dim]{preview}[/dim]")

    console.print(tbl)
