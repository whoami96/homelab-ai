"""Subprocess, systemd, podman, and dry-run helpers."""

import shlex
import subprocess
from collections.abc import Sequence
from pathlib import Path

from rich.console import Console

console = Console()
err_console = Console(stderr=True)

_DRY_RUN = False


def set_dry_run(enabled: bool) -> None:
    global _DRY_RUN
    _DRY_RUN = enabled


def is_dry_run() -> bool:
    return _DRY_RUN


def run(
    cmd: Sequence[str],
    *,
    check: bool = True,
    capture: bool = False,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    input_text: str | None = None,
    mutating: bool = False,
) -> subprocess.CompletedProcess[str]:
    if mutating and _DRY_RUN:
        console.print(f"[dim]\\[dry-run][/dim] {shlex.join(cmd)}")
        return subprocess.CompletedProcess(list(cmd), 0, "", "")
    return subprocess.run(
        list(cmd),
        check=check,
        capture_output=capture,
        text=True,
        cwd=cwd,
        env=env,
        input=input_text,
    )


def systemctl(
    *args: str,
    check: bool = True,
    capture: bool = False,
    mutating: bool = False,
) -> subprocess.CompletedProcess[str]:
    return run(
        ["systemctl", "--user", *args],
        check=check,
        capture=capture,
        mutating=mutating,
    )


def is_unit_active(unit: str) -> bool:
    res = systemctl("is-active", "-q", unit, check=False)
    return res.returncode == 0


def is_unit_enabled(unit: str) -> bool:
    res = systemctl("is-enabled", "-q", unit, check=False)
    return res.returncode == 0


def podman(
    *args: str,
    check: bool = True,
    capture: bool = False,
    mutating: bool = False,
) -> subprocess.CompletedProcess[str]:
    return run(
        ["podman", *args],
        check=check,
        capture=capture,
        mutating=mutating,
    )
