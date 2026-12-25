"""What the air-gapped build ships, without the shared-code unlock from ``conftest.py``."""

from __future__ import annotations

import json
from importlib.resources import files
from pathlib import Path

import pytest

from nanobot.agent.skills import SkillsLoader
from nanobot.agent.tools.context import ToolContext
from nanobot.agent.tools.loader import ToolLoader
from nanobot.agent.tools.registry import ToolRegistry
from nanobot.config.loader import load_config, save_config
from nanobot.config.schema import Config, ToolsConfig
from nanobot.providers.registry import OFFLINE_PROVIDERS
from nanobot.security.network import configure_ssrf_whitelist, validate_url_target

SITE = json.loads(files("nanobot").joinpath("site_defaults.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _unlock_online_code() -> None:
    """Keep the shipped restrictions in place."""


def _tools(config: ToolsConfig, workspace: Path) -> set[str]:
    registry = ToolRegistry()
    ToolLoader().load(ToolContext(config=config, workspace=str(workspace)), registry)
    return set(registry.tool_names)


def test_online_tools_never_load_and_shell_is_opt_in(tmp_path: Path) -> None:
    default = _tools(ToolsConfig(), tmp_path)
    assert {"read_file", "apply_patch"} <= default
    assert not {"exec", "web_search", "web_fetch", "generate_image", "run_cli_app"} & default

    everything = ToolsConfig.model_validate({
        "exec": {"enable": True}, "web": {"enable": True},
        "imageGeneration": {"enabled": True}, "cliApps": {"enable": True},
    })
    enabled = _tools(everything, tmp_path)
    assert "exec" in enabled
    assert not {"web_search", "web_fetch", "generate_image", "run_cli_app"} & enabled


def test_first_run_uses_the_site_model_server_through_the_claude_sdk() -> None:
    config = Config.for_new_profile()
    preset = config.resolve_preset()
    assert (preset.provider, preset.model) == ("anthropic", SITE["model"])
    assert config.get_provider_name(preset.model, preset=preset) == "anthropic"
    provider = config.get_provider(preset.model, preset=preset)
    assert provider is not None and provider.api_base == SITE["ollamaUrl"] and provider.api_key
    assert config.tools.skillhub.url == SITE["skillhubUrl"]
    assert config.tools.restrict_to_workspace is True
    assert config.tools.exec.enable is False


def test_a_file_beside_the_installer_replaces_the_built_in_addresses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    site = tmp_path / "site_defaults.json"
    monkeypatch.setenv("NANOBOT_SITE_DEFAULTS", str(site))
    # Notepad may save a byte order mark, and a site need not repeat every value.
    site.write_text(json.dumps({
        "ollamaUrl": "http://models.internal:11434", "skillhubUrl": "http://hub.internal",
        "allowedNetworks": ["10.20.0.0/16"],
    }), encoding="utf-8-sig")
    config = Config.for_new_profile()
    provider = config.get_provider(preset=config.resolve_preset())
    assert provider is not None and provider.api_base == "http://models.internal:11434"
    assert config.tools.skillhub.url == "http://hub.internal"
    assert config.resolve_preset().model == SITE["model"]

    path = tmp_path / "config.json"
    save_config(config, path)
    load_config(path)
    assert validate_url_target("http://10.20.1.5/mcp")[0] is True
    assert validate_url_target("http://10.99.1.5/mcp")[0] is False
    configure_ssrf_whitelist([])

    site.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="site_defaults.json is not valid JSON"):
        Config.for_new_profile()


def test_settings_page_lists_only_reachable_providers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from nanobot.webui.settings_api import settings_payload

    path = tmp_path / "config.json"
    save_config(Config.for_new_profile(), path)
    monkeypatch.setattr("nanobot.config.loader._current_config_path", path)
    payload = settings_payload()
    names = {row["name"] for row in payload["providers"]}
    assert names == set(OFFLINE_PROVIDERS)
    assert payload["agent"]["resolved_provider"] == "anthropic"
    assert payload["agent"]["has_api_key"] is True


def test_catalogs_that_download_are_empty() -> None:
    from nanobot.apps.cli import service

    presets = json.loads(files("nanobot").joinpath("webui/mcp_presets.json").read_text(encoding="utf-8"))
    assert presets == []
    assert service._CATALOG_SOURCES == ()


def test_only_the_local_web_channel_ships() -> None:
    from nanobot.channels.registry import discover_plugins

    assert set(discover_plugins()) == {"websocket"}


def test_bundled_skills_are_ready_without_a_download(tmp_path: Path) -> None:
    names = {entry["name"] for entry in SkillsLoader(tmp_path).list_skills(filter_unavailable=False)}
    assert {"brainstorming", "test-driven-development", "grill-me", "docx", "pdf", "xlsx"} <= names
