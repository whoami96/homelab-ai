"""Validation tests for repository YAML configs and CLI entrypoints (offline, zero GPU)."""

import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from homelab_ai.cli import app
from homelab_ai.core import config, gpu, paths, render, shell

runner = CliRunner()


@pytest.fixture(autouse=True)
def _reset_dry_run() -> Iterator[None]:
    yield
    shell.set_dry_run(False)


def test_stack_example_yaml_schema_and_renders() -> None:
    stack_path = paths.repo_root() / "stack.example.yaml"
    assert stack_path.is_file()

    stack = config.load_stack(stack_path)
    required_sections = {"host", "ports", "gpu", "memory_limits", "containers", "secrets", "opencode", "ops"}
    assert required_sections.issubset(stack.keys())

    ports = list(stack["ports"].values())
    assert all(isinstance(p, int) and 1 <= p <= 65535 for p in ports)
    assert len(ports) == len(set(ports)), "Duplicate ports in stack.example.yaml"

    quadlets = render.render_quadlets(stack)
    assert len(quadlets) == 4
    assert all(content.strip() for content in quadlets.values())

    units = render.render_systemd_units(stack)
    assert {"local-ai.target", "media-ai.target", "local-ai-containers.target"}.issubset(units.keys())
    assert all(content.strip() for content in units.values())

    extra_paths = yaml.safe_load(render.render_extra_model_paths_yaml(stack))
    assert stack["host"]["name"] in extra_paths


def test_models_yaml_schema_uniqueness_and_renders() -> None:
    stack = config.load_stack(paths.repo_root() / "stack.example.yaml")
    models = config.load_models(paths.models_file())

    assert models["llm"], "models.yaml must define at least one LLM model"
    assert models["media"], "models.yaml must define at least one media profile"

    seen_llm_ids: set[str] = set()
    for model_id, spec in models["llm"].items():
        assert model_id not in seen_llm_ids, f"Duplicate LLM model ID: {model_id}"
        seen_llm_ids.add(model_id)

        assert isinstance(spec.get("name"), str) and spec["name"].strip()
        assert isinstance(spec.get("context"), int) and spec["context"] > 0
        files = spec.get("files", {})
        assert "model" in files, f"{model_id} is missing required files.model entry"
        for role, fspec in files.items():
            assert fspec.get("url", "").startswith("https://"), f"{model_id}.files.{role} must use https://"
            assert fspec.get("filename"), f"{model_id}.files.{role} missing filename"
        assert all(isinstance(arg, str) for arg in spec.get("args", []))

        for vkey, vspec in spec.get("variants", {}).items():
            vid = vspec.get("id")
            assert isinstance(vid, str) and vid.strip(), f"{model_id}.variants.{vkey} missing id"
            assert vid not in seen_llm_ids, f"Duplicate LLM variant ID: {vid}"
            seen_llm_ids.add(vid)
            assert isinstance(vspec.get("name"), str) and vspec["name"].strip()
            if vspec.get("vision"):
                assert "mmproj" in files, f"Vision variant {vid} requires mmproj in {model_id}.files"

    assert stack["opencode"]["default_model"] in seen_llm_ids

    for profile_id, spec in models["media"].items():
        assert isinstance(spec.get("description"), str) and spec["description"].strip()
        files = spec.get("files", [])
        assert files, f"Media profile {profile_id} has no files"
        for fspec in files:
            rel = fspec.get("path", "")
            assert rel and not Path(rel).is_absolute() and ".." not in Path(rel).parts, (
                f"Invalid relative path in {profile_id}: {rel!r}"
            )
            assert fspec.get("url", "").startswith("https://"), f"Non-HTTPS URL in {profile_id}: {fspec.get('url')!r}"

    rendered_yaml = render.render_llama_swap_yaml(stack, models, only_installed=False)
    parsed = yaml.safe_load(rendered_yaml)
    assert set(parsed["models"].keys()) == seen_llm_ids

    opencode = render.render_opencode_standalone(stack, models, only_installed=False)
    assert set(opencode["providers"]["local"]["models"].keys()) == seen_llm_ids


@pytest.mark.parametrize(
    "args",
    [
        ["--help"],
        ["models", "--help"],
        ["secrets", "--help"],
        ["obsidian", "--help"],
        ["tts", "--help"],
    ],
)
def test_cli_help_entrypoints(args: list[str]) -> None:
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert "Usage:" in result.output


def test_cli_dry_run_local_mode_does_not_mutate(monkeypatch: pytest.MonkeyPatch) -> None:
    executed: list[list[str]] = []

    def _fake_subprocess_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        executed.append(list(cmd))
        if "is-active" in cmd:
            return subprocess.CompletedProcess(cmd, 3, "inactive\n", "")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", _fake_subprocess_run)
    monkeypatch.setattr(gpu, "get_vram_mb", lambda *_a, **_kw: gpu.VramInfo(0, 16304, 0))

    result = runner.invoke(app, ["--dry-run", "local"])
    assert result.exit_code == 0, result.output
    assert "[dry-run]" in result.output
    assert not any("start" in cmd or "stop" in cmd for cmd in executed)
