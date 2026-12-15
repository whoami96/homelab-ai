"""YAML config loading/saving and formatting helpers."""

from pathlib import Path
from typing import Any

import yaml

from homelab_ai.core import paths


def load_yaml(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_yaml(path: Path, data: dict[str, Any], header: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=120)
    if header:
        text = header.rstrip("\n") + "\n\n" + text
    path.write_text(text, encoding="utf-8")


def load_stack(path: Path | None = None) -> dict[str, Any]:
    target = path or paths.stack_file()
    if not target.is_file():
        example = target.with_name("stack.example.yaml")
        hint = f" Copy {example.name} to {target.name} and customize it for your host." if example.is_file() else ""
        raise FileNotFoundError(f"Missing stack config: {target}.{hint}")
    return load_yaml(target)


def load_models(path: Path | None = None) -> dict[str, Any]:
    data = load_yaml(path or paths.models_file())
    data.setdefault("llm", {})
    data.setdefault("media", {})
    return data


def save_models(data: dict[str, Any], path: Path | None = None) -> None:
    header = (
        "# Single source of truth for all LLM (llama-swap / OpenCode) and Media (ComfyUI) models.\n"
        "# Run `homelab-ai models sync` after editing to regenerate llama-swap.yaml and opencode.json."
    )
    save_yaml(path or paths.models_file(), data, header=header)


def human_bytes(num_bytes: int) -> str:
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024.0
    return f"{num_bytes} B"


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
