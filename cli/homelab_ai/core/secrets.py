"""Local secrets reading/writing (OpenBao-synced .env, API key, HF token)."""

import os
from pathlib import Path
import tempfile
from typing import Any

from homelab_ai.core import paths


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        values[k.strip()] = v.strip()
    return values


def read_api_key(stack: dict[str, Any]) -> str:
    key_file = paths.opencode_key_file(stack)
    if key_file.is_file():
        return key_file.read_text(encoding="utf-8").strip()
    env_vals = read_env_file(paths.env_file(stack))
    return env_vals.get("LLAMA_SWAP_API_KEY", "")


def read_hf_token() -> str:
    tok = os.environ.get("HF_TOKEN", "").strip()
    if tok:
        return tok
    token_path = Path.home() / ".cache" / "huggingface" / "token"
    if token_path.is_file():
        return token_path.read_text(encoding="utf-8").strip()
    return ""


def _atomic_write_secret(target: Path, content: str) -> None:
    # Preserve symlink targets (e.g. ~/.config/opencode/llama-swap.key -> Nextcloud)
    resolved = target.resolve() if target.is_symlink() else target
    resolved.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=resolved.parent, prefix=f".{resolved.name}.")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp_name, resolved)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def write_secrets(stack: dict[str, Any], llama_key: str, searx_secret: str) -> None:
    # OPENAI_API_KEY mirrors LLAMA_SWAP_API_KEY so Open WebUI Quadlet reads it directly via EnvironmentFile
    env_text = (
        f"LLAMA_SWAP_API_KEY={llama_key}\n"
        f"OPENAI_API_KEY={llama_key}\n"
        f"SEARXNG_SECRET={searx_secret}\n"
    )
    _atomic_write_secret(paths.env_file(stack), env_text)
    _atomic_write_secret(paths.opencode_key_file(stack), llama_key)
