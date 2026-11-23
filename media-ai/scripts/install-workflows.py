#!/usr/bin/env python3
"""Generate pre-configured ComfyUI user workflows tuned for RX 9070 XT (16 GB VRAM / 32 GB RAM)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TPL_DIR = (
    ROOT
    / "media-ai/.venv/lib/python3.12/site-packages/comfyui_workflow_templates_json/templates"
)
OUT_DIR = ROOT / "media-ai/user/default/workflows"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def switch_to_tiled_vae(data: dict) -> None:
    """Wire the active VAEDecode (id 8) output to VAEDecodeTiled (id 120) with low-VRAM tile sizes."""
    vae_plain = next((n for n in data["nodes"] if n.get("id") == 8 and n.get("type") == "VAEDecode"), None)
    vae_tiled = next((n for n in data["nodes"] if n.get("id") == 120 and n.get("type") == "VAEDecodeTiled"), None)
    if not vae_plain or not vae_tiled:
        return
    out_links = list(vae_plain["outputs"][0].get("links") or [])
    vae_plain["mode"] = 4
    vae_plain["outputs"][0]["links"] = []
    vae_tiled["mode"] = 0
    vae_tiled["widgets_values"] = [256, 64, 16, 4]
    vae_tiled["outputs"][0]["links"] = out_links
    for link in data.get("links", []):
        if link[0] in out_links and link[1] == vae_plain["id"]:
            link[1] = vae_tiled["id"]


def build_hunyuan_i2v() -> Path:
    data = json.loads((TPL_DIR / "video_hunyuan_video_1.5_720p_i2v.json").read_text())
    for node in data["nodes"]:
        t = node.get("type")
        if t == "DualCLIPLoader":
            # Keep Qwen2.5-VL FP8 on CPU so it never hogs 8.3 GB VRAM during sampling
            node["widgets_values"][3] = "cpu"
        elif t == "UNETLoader" and node.get("mode", 0) == 0:
            node["widgets_values"][0] = (
                "hunyuanvideo1.5_720p_i2v_cfg_distilled_fp8_scaled.safetensors"
            )
            node.get("properties", {}).pop("models", None)
        elif t == "CFGGuider" and node.get("mode", 0) == 0:
            node["widgets_values"][0] = 1
        elif t == "HunyuanVideo15ImageToVideo":
            # Safe, fast 16 GB VRAM default (bump to 1280x720x121 once verified)
            node["widgets_values"] = [960, 544, 73, 1]
    switch_to_tiled_vae(data)
    out = OUT_DIR / "hunyuan15_i2v_ultradev.json"
    out.write_text(json.dumps(data, indent=2) + "\n")
    return out


def build_hunyuan_t2v() -> Path:
    data = json.loads((TPL_DIR / "video_hunyuan_video_1.5_720p_t2v.json").read_text())
    for node in data["nodes"]:
        t = node.get("type")
        if t == "DualCLIPLoader":
            node["widgets_values"][3] = "cpu"
        elif t == "UNETLoader" and node.get("mode", 0) == 0:
            node["widgets_values"][0] = (
                "hunyuanvideo1.5_480p_t2v_cfg_distilled_fp8_scaled.safetensors"
            )
            node.get("properties", {}).pop("models", None)
        elif t == "CFGGuider" and node.get("mode", 0) == 0:
            node["widgets_values"][0] = 1
        elif t == "ModelSamplingSD3" and node.get("mode", 0) == 0:
            node["widgets_values"][0] = 5
        elif t and t.startswith("EmptyHunyuan"):
            node["widgets_values"] = [832, 480, 73, 1]
    switch_to_tiled_vae(data)
    out = OUT_DIR / "hunyuan15_t2v_ultradev.json"
    out.write_text(json.dumps(data, indent=2) + "\n")
    return out


if __name__ == "__main__":
    for path in (build_hunyuan_i2v(), build_hunyuan_t2v()):
        print(f"✓ Installed workflow: {path}")
