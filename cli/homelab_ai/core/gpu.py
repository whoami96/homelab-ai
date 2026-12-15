"""GPU VRAM/GTT, system RAM, network IP, and process-release helpers."""

from pathlib import Path
import socket
import time
from typing import NamedTuple

from homelab_ai.core.shell import run


class VramInfo(NamedTuple):
    used_mb: int
    total_mb: int
    gtt_mb: int


class RamInfo(NamedTuple):
    used_mb: int
    total_mb: int


def get_vram_mb(drm_root: Path = Path("/sys/class/drm")) -> VramInfo:
    best_dev: Path | None = None
    best_total = 0
    for total_path in drm_root.glob("card*/device/mem_info_vram_total"):
        try:
            total = int(total_path.read_text().strip())
        except (OSError, ValueError):
            continue
        if total > best_total:
            best_total = total
            best_dev = total_path.parent
    if best_dev is None:
        return VramInfo(0, 1, 0)
    try:
        used = int((best_dev / "mem_info_vram_used").read_text().strip()) // 1048576
        total_mb = best_total // 1048576
        gtt = int((best_dev / "mem_info_gtt_used").read_text().strip()) // 1048576
        return VramInfo(used, total_mb, gtt)
    except (OSError, ValueError):
        return VramInfo(0, 1, 0)


def get_ram_mb(meminfo_path: Path = Path("/proc/meminfo")) -> RamInfo:
    total_kb = 0
    avail_kb = 0
    try:
        for line in meminfo_path.read_text().splitlines():
            if line.startswith("MemTotal:"):
                total_kb = int(line.split()[1])
            elif line.startswith("MemAvailable:"):
                avail_kb = int(line.split()[1])
    except (OSError, ValueError):
        return RamInfo(0, 1)
    return RamInfo((total_kb - avail_kb) // 1024, max(total_kb // 1024, 1))


def wait_gpu_release(timeout_s: float = 6.0) -> None:
    pattern = r"llamacpp-rocm/llama-server|comfyui/\.venv/bin/python"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        res = run(["pgrep", "-f", pattern], check=False, capture=True)
        if res.returncode != 0:
            break
        time.sleep(0.2)
    time.sleep(0.3)


def get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 80))
            return s.getsockname()[0]
    except OSError:
        return "localhost"
