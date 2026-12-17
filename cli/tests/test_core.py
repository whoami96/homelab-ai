"""Unit tests for homelab-ai core functions (offline, zero GPU)."""

import json
from pathlib import Path

import pytest

from homelab_ai.core import config, gpu, render, secrets


def _sample_stack(tmp_path: Path) -> dict:
    return {
        "host": {"name": "testbox", "data_dir": str(tmp_path / "data"), "lan_api_url": "http://10.0.0.1:8080/v1"},
        "ports": {"llama_swap": 8080, "open_webui": 3000, "searxng": 8888, "tts": 8000, "comfyui": 8188},
        "gpu": {
            "vram_gb": 16,
            "rocm_arch": "gfx120X",
            "comfyui_env": {"TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL": "1"},
            "comfyui_args": ["--reserve-vram", "0.8"],
        },
        "memory_limits": {
            "gpu_high": "22G",
            "gpu_max": "25G",
            "open_webui_max": "4G",
            "tts_max": "2G",
            "searxng_max": "512M",
        },
        "containers": {
            "network": "local-ai",
            "open_webui_image": "ghcr.io/open-webui/open-webui:main",
            "open_webui_volume": "open-webui_open-webui-data",
            "searxng_image": "docker.io/searxng/searxng:latest",
            "tts_image": "ghcr.io/matatonic/openedai-speech:latest",
            "whisper_language": "pl",
            "whisper_model": "large-v3-turbo",
            "tts_voice": "gosia",
        },
        "secrets": {
            "openbao_addr": "https://bao.example",
            "openbao_path": "secret/test",
            "opencode_key_file": str(tmp_path / "opencode.key"),
        },
        "opencode": {"config_file": str(tmp_path / "opencode.json"), "default_model": "qwen4"},
        "ops": {
            "obsidian_wiki_dir": str(tmp_path / "wiki"),
            "obsidian_kb_name": "Wiki",
            "backup_dir": str(tmp_path / "bak"),
            "backup_keep": 14,
        },
    }


def test_get_vram_mb_picks_largest_card(tmp_path: Path) -> None:
    igpu = tmp_path / "card0" / "device"
    dgpu = tmp_path / "card1" / "device"
    igpu.mkdir(parents=True)
    dgpu.mkdir(parents=True)
    (igpu / "mem_info_vram_total").write_text(str(512 * 1048576))
    (igpu / "mem_info_vram_used").write_text(str(100 * 1048576))
    (igpu / "mem_info_gtt_used").write_text(str(50 * 1048576))

    (dgpu / "mem_info_vram_total").write_text(str(16304 * 1048576))
    (dgpu / "mem_info_vram_used").write_text(str(12000 * 1048576))
    (dgpu / "mem_info_gtt_used").write_text(str(900 * 1048576))

    info = gpu.get_vram_mb(tmp_path)
    assert info == gpu.VramInfo(12000, 16304, 900)


def test_get_ram_mb_parses_meminfo(tmp_path: Path) -> None:
    meminfo = tmp_path / "meminfo"
    meminfo.write_text("MemTotal:       32768000 kB\nMemFree:         1000000 kB\nMemAvailable:   16384000 kB\n")
    ram = gpu.get_ram_mb(meminfo)
    assert ram.total_mb == 32000
    assert ram.used_mb == 16000


def test_media_refcounts_protects_shared_files(tmp_path: Path) -> None:
    stack = _sample_stack(tmp_path)
    base = tmp_path / "data" / "models" / "comfyui"
    for rel in ("diffusion_models/a.safetensors", "diffusion_models/b.safetensors", "vae/shared.safetensors"):
        p = base / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x")

    models = {
        "llm": {},
        "media": {
            "m1": {"files": [{"path": "diffusion_models/a.safetensors"}, {"path": "vae/shared.safetensors"}]},
            "m2": {"files": [{"path": "diffusion_models/b.safetensors"}, {"path": "vae/shared.safetensors"}]},
        },
    }
    refs = render.media_file_refcounts(stack, models)
    assert sorted(refs["vae/shared.safetensors"]) == ["m1", "m2"]
    assert refs["diffusion_models/a.safetensors"] == ["m1"]


def test_render_llama_swap_and_merge_opencode_preserves_cloud(tmp_path: Path) -> None:
    stack = _sample_stack(tmp_path)
    mdir = tmp_path / "data" / "models" / "llm" / "qwen4"
    mdir.mkdir(parents=True)
    for fn in ("qwen4.gguf", "ngram.gguf", "fix.gguf", "mmproj.gguf"):
        (mdir / fn).write_bytes(b"ok")

    models = {
        "llm": {
            "qwen4": {
                "name": "[homelab] Qwen 4",
                "context": 65536,
                "output": 16384,
                "files": {
                    "model": {"filename": "qwen4.gguf"},
                    "ple": {"filename": "ngram.gguf"},
                    "lora": {"filename": "fix.gguf"},
                    "mmproj": {"filename": "mmproj.gguf"},
                },
                "args": ["-ngl", "99", "--spec-type", "draft-mtp"],
                "variants": {
                    "vision": {
                        "id": "qwen4-vision",
                        "name": "[homelab] Qwen 4 Vision",
                        "vision": True,
                        "context": 32768,
                        "args": ["-ngl", "99"],
                    },
                },
            }
        },
        "media": {},
    }

    ls = render.render_llama_swap_dict(stack, models, only_installed=True)
    assert "qwen4" in ls["models"]
    assert "qwen4-vision" in ls["models"]
    assert "--ple" in ls["models"]["qwen4"]["cmd"]
    assert "--lora" in ls["models"]["qwen4"]["cmd"]
    assert "--mmproj" not in ls["models"]["qwen4"]["cmd"]
    assert "--mmproj" in ls["models"]["qwen4-vision"]["cmd"]

    # Existing opencode.json with cloud provider must preserve cloud intact
    target = tmp_path / "opencode.json"
    target.write_text(
        json.dumps(
            {
                "$schema": "https://opencode.ai/config.json",
                "model": "local/old-model",
                "providers": {
                    "local": {"name": "local", "models": {"old-model": {}}},
                    "cloud": {"name": "cloud", "models": {"claude": {"name": "Claude"}}},
                },
            }
        )
    )
    merged = render.merge_opencode_config(target, stack, models, only_installed=True)
    assert "cloud" in merged["providers"]
    assert "claude" in merged["providers"]["cloud"]["models"]
    assert list(merged["providers"]["local"]["models"].keys()) == ["qwen4", "qwen4-vision"]
    assert merged["model"] == "local/qwen4"


def test_write_secrets_preserves_symlink_and_mirrors_openai_key(tmp_path: Path) -> None:
    stack = _sample_stack(tmp_path)
    real_key = tmp_path / "nextcloud_real.key"
    real_key.write_text("old")
    link_key = Path(stack["secrets"]["opencode_key_file"])
    link_key.symlink_to(real_key)

    secrets.write_secrets(stack, "my-llama-key", "my-searx-sec")
    assert link_key.is_symlink()
    assert real_key.read_text() == "my-llama-key"
    env_vals = secrets.read_env_file(tmp_path / "data" / ".env")
    assert env_vals["LLAMA_SWAP_API_KEY"] == "my-llama-key"
    assert env_vals["OPENAI_API_KEY"] == "my-llama-key"
    assert env_vals["SEARXNG_SECRET"] == "my-searx-sec"


def test_render_quadlets_and_systemd_units(tmp_path: Path) -> None:
    stack = _sample_stack(tmp_path)
    quadlets = render.render_quadlets(stack)
    assert set(quadlets.keys()) == {
        "local-ai.network",
        "openedai-speech.container",
        "searxng.container",
        "open-webui.container",
    }
    assert "AutoUpdate=registry" in quadlets["open-webui.container"]
    assert "Volume=open-webui_open-webui-data:/app/backend/data:Z" in quadlets["open-webui.container"]

    units = render.render_systemd_units(stack)
    assert "local-ai-containers.target" in units
    assert "MemorySwapMax=0" in units["local-ai-llama-swap.service"]
    assert "TORCH_ROCM_AOTRITON_ENABLE_EXPERIMENTAL=1" in units["media-ai-comfyui.service"]
    assert config.human_bytes(1536) == "1.5 KB"


def test_load_stack_missing_file_gives_helpful_hint(tmp_path: Path) -> None:
    (tmp_path / "stack.example.yaml").write_text("host:\n  name: example\n")
    with pytest.raises(FileNotFoundError, match="stack.example.yaml"):
        config.load_stack(tmp_path / "stack.yaml")
