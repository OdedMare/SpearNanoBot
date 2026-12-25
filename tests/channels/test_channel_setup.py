import subprocess
import sys

import pytest

import nanobot.channels.registry as registry_module
from nanobot.channels.plugin import ChannelPlugin
from nanobot.channels.registry import channel_default_enabled, discover_plugins

EXPECTED_CHANNELS = {"websocket"}

INTERNAL_CHANNEL_FIELDS = {
    "feishu": {"instanceId", "identityKey"},
    "signal": {"allowFrom"},
    "weixin": {"token"},
    "whatsapp": {"databasePath", "lidMappings"},
    "websocket": {
        "allowFrom",
        "host",
        "maxMessageBytes",
        "path",
        "pingIntervalS",
        "pingTimeoutS",
        "port",
        "publicWsUrl",
        "sslCertfile",
        "sslKeyfile",
        "streaming",
        "token",
        "tokenIssuePath",
        "tokenIssueSecret",
        "tokenTtlS",
        "trustedProxyAuth",
        "unixSocketPath",
        "websocketRequiresToken",
    },
}


def _flatten_channel_fields(value: object, prefix: str = "") -> set[str]:
    if not isinstance(value, dict):
        return {prefix} if prefix else set()
    if not value:
        return {prefix} if prefix else set()
    fields: set[str] = set()
    for key, nested in value.items():
        path = f"{prefix}.{key}" if prefix else key
        fields.update(_flatten_channel_fields(nested, path))
    return fields


def test_package_manifests_do_not_import_runtimes() -> None:
    code = f"""
import sys
from nanobot.channels.plugin import load_channel_package

for name in {sorted(EXPECTED_CHANNELS)!r}:
    plugin = load_channel_package(name)
    assert plugin is not None
    assert f"nanobot.channels.{{name}}.runtime" not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr


def test_channel_plugin_validation_and_default_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    plugin = ChannelPlugin(
        name="demo",
        display_name="Demo",
        runtime="example.demo.runtime:DemoChannel",
        webui="webui\\index.tsx",
    )
    assert plugin.webui == "webui/index.tsx"

    with pytest.raises(ValueError, match="letters, digits, or underscores"):
        ChannelPlugin(
            name="google-chat",
            display_name="Google Chat",
            runtime="example.google_chat.runtime:GoogleChatChannel",
        )

    with pytest.raises(ValueError, match="absolute import path"):
        ChannelPlugin(
            name="demo",
            display_name="Demo",
            runtime="../runtime:DemoChannel",
        )

    enabled_plugin = ChannelPlugin(
        name="demo",
        display_name="Demo",
        runtime="example.demo.runtime:DemoChannel",
        default_enabled=True,
    )
    monkeypatch.setattr(
        registry_module,
        "load_channel_plugin",
        lambda name: enabled_plugin if name == "demo" else (_ for _ in ()).throw(ImportError()),
    )
    assert channel_default_enabled("demo") is True
    assert channel_default_enabled("missing") is False


def test_airgap_build_ships_only_the_web_channel() -> None:

    assert set(discover_plugins()) == EXPECTED_CHANNELS
