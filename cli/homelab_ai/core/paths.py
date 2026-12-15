"""Centralized path resolution for repo configs and runtime data."""

from pathlib import Path
from typing import Any


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def stack_file() -> Path:
    return repo_root() / "stack.yaml"


def models_file() -> Path:
    return repo_root() / "models.yaml"


def stacks_dir() -> Path:
    return repo_root() / "stacks"


def data_dir(stack: dict[str, Any]) -> Path:
    return Path(stack["host"]["data_dir"]).expanduser()


def bin_dir(stack: dict[str, Any]) -> Path:
    return data_dir(stack) / "bin"


def llama_swap_bin(stack: dict[str, Any]) -> Path:
    return bin_dir(stack) / "llama-swap"


def llamacpp_dir(stack: dict[str, Any]) -> Path:
    return bin_dir(stack) / "llamacpp-rocm"


def comfyui_root(stack: dict[str, Any]) -> Path:
    return data_dir(stack) / "comfyui"


def comfyui_repo(stack: dict[str, Any]) -> Path:
    return comfyui_root(stack) / "repo"


def comfyui_venv(stack: dict[str, Any]) -> Path:
    return comfyui_root(stack) / ".venv"


def tts_voices_dir(stack: dict[str, Any]) -> Path:
    return data_dir(stack) / "tts" / "voices"


def generated_dir(stack: dict[str, Any]) -> Path:
    return data_dir(stack) / "generated"


def env_file(stack: dict[str, Any]) -> Path:
    return data_dir(stack) / ".env"


def llm_models_dir(stack: dict[str, Any]) -> Path:
    return data_dir(stack) / "models" / "llm"


def llm_model_dir(stack: dict[str, Any], model_id: str) -> Path:
    return llm_models_dir(stack) / model_id


def comfyui_models_dir(stack: dict[str, Any]) -> Path:
    return data_dir(stack) / "models" / "comfyui"


def quadlets_dir() -> Path:
    return Path.home() / ".config" / "containers" / "systemd"


def systemd_user_dir() -> Path:
    return Path.home() / ".config" / "systemd" / "user"


def opencode_key_file(stack: dict[str, Any]) -> Path:
    return Path(stack["secrets"]["opencode_key_file"]).expanduser()


def opencode_config_file(stack: dict[str, Any]) -> Path:
    return Path(stack["opencode"]["config_file"]).expanduser()
