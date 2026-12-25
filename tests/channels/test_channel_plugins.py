from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tomllib
from collections import OrderedDict
from importlib.metadata import PackageNotFoundError
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from nanobot.bus.events import OutboundMessage
from nanobot.bus.outbound_events import (
    StreamDeltaEvent,
    StreamedResponseEvent,
    StreamEndEvent,
    outbound_message_for_event,
)
from nanobot.bus.queue import MessageBus
from nanobot.channels.base import BaseChannel
from nanobot.channels.contracts import (
    ChannelFieldSpec,
    ChannelInstanceSpec,
    ChannelManagementSpec,
    ChannelSetupSpec,
    SetupRequirement,
)
from nanobot.channels.manager import ORIGIN_REPLY_FINGERPRINTS_MAX_SIZE, ChannelManager
from nanobot.channels.plugin import ChannelPlugin, load_channel_package
from nanobot.config.loader import save_config
from nanobot.config.schema import ChannelsConfig, Config
from nanobot.providers.transcription import GroqTranscriptionProvider as _GroqProvider
from nanobot.providers.transcription import OpenAITranscriptionProvider as _OpenAIProvider
from nanobot.utils.restart import RestartNotice


class _FakePlugin(BaseChannel):
    name = "fakeplugin"
    display_name = "Fake Plugin"

    def __init__(self, config, bus):
        super().__init__(config, bus)
        self.login_calls: list[bool] = []

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def send(self, msg: OutboundMessage) -> None:
        pass

    async def login(self, force: bool = False) -> bool:
        self.login_calls.append(force)
        return True


class _SetupPlugin(_FakePlugin):
    name = "setupplugin"
    display_name = "Setup Plugin"

    @staticmethod
    def _validate_setup(values, _context):
        token = str(values.get("token") or "")
        return {
            "status": "connected" if token.startswith("plugin-") else "invalid",
            "checks": [{
                "id": "plugin",
                "label": "Plugin validation",
                "status": "pass" if token.startswith("plugin-") else "fail",
            }],
        }


class _FakeLine(_FakePlugin):
    name = "line"
    display_name = "Line"


class _FakeMultiChannel(BaseChannel):
    name = "multi"
    display_name = "Multi"

    @classmethod
    def default_config(cls) -> dict:
        return {
            "instanceId": "default",
            "name": "nanobot",
            "enabled": False,
            "token": "",
        }

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def send(self, msg: OutboundMessage) -> None:
        pass


class _StubResponse:
    status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return {"text": "hello"}


class _ChannelWithAllowFrom(BaseChannel):
    name = "withallow"
    display_name = "With Allow"

    def __init__(self, config, bus, allow_from):
        super().__init__(config, bus)
        if isinstance(self.config, dict):
            self.config["allow_from"] = allow_from
        else:
            self.config.allow_from = allow_from

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def send(self, msg: OutboundMessage) -> None:
        pass


class _StartableChannel(BaseChannel):
    name = "startable"
    display_name = "Startable"

    def __init__(self, config, bus):
        super().__init__(config, bus)
        self.started = False
        self.stopped = False

    async def start(self) -> None:
        self.started = True

    async def stop(self) -> None:
        self.stopped = True

    async def send(self, msg: OutboundMessage) -> None:
        pass


def _fake_multi_instance_specs(section, *, enabled_only=True):
    instances = section.get("instances", []) if isinstance(section, dict) else []
    return [
        ChannelInstanceSpec(
            instance_id=item["id"],
            config=item,
        )
        for item in instances
        if not enabled_only or item.get("enabled", False)
    ]


def _fake_multi_update(section, values, *, instance_id="default"):
    updated = dict(section)
    instances = [dict(item) for item in section.get("instances", [])]
    for item in instances:
        if item.get("id") == instance_id:
            item.update(values)
            break
    updated["instances"] = instances
    return updated


def _fake_multi_management() -> ChannelManagementSpec:
    return ChannelManagementSpec(
        multi_instance=True,
        default_config=_FakeMultiChannel.default_config,
        instance_specs=_fake_multi_instance_specs,
        update_instance_config=_fake_multi_update,
        runtime_name=lambda name, instance_id: (
            name if instance_id == "default" else f"{name}.{instance_id}"
        ),
    )


def _channel_plugin(
    channel_cls: type[BaseChannel],
    *,
    setup: ChannelSetupSpec | None = None,
    dependencies: tuple[str, ...] = (),
    default_enabled: bool = False,
    management: ChannelManagementSpec | None = None,
) -> ChannelPlugin:
    runtime_attr = f"_runtime_{channel_cls.name.replace('-', '_')}"
    globals()[runtime_attr] = channel_cls
    if management is None:
        management = (
            _fake_multi_management()
            if issubclass(channel_cls, _FakeMultiChannel)
            else ChannelManagementSpec(default_config=channel_cls.default_config)
        )
    if setup is None and management.multi_instance:
        setup = ChannelSetupSpec(fields={})
    return ChannelPlugin(
        name=channel_cls.name,
        display_name=channel_cls.display_name,
        runtime=f"{__name__}:{runtime_attr}",
        setup=setup,
        management=management,
        dependencies=dependencies,
        default_enabled=default_enabled,
    )


_SETUP_PLUGIN_SPEC = ChannelSetupSpec(
    fields={
        "token": ChannelFieldSpec(kind="secret"),
        "region": ChannelFieldSpec(
            kind="enum",
            choices=frozenset({"us", "eu"}),
        ),
    },
    required=(SetupRequirement((("token",),)),),
    official_url="https://plugin.example/setup",
    validator=_SetupPlugin._validate_setup,
)


def _stub_channel_registry(
    monkeypatch: pytest.MonkeyPatch,
    *plugins: ChannelPlugin,
) -> None:
    by_name = {plugin.name: plugin for plugin in plugins}

    def discover(enabled_names=None):
        if enabled_names is None:
            return dict(by_name)
        return {name: plugin for name, plugin in by_name.items() if name in enabled_names}

    monkeypatch.setattr("nanobot.channels.registry.discover_plugins", discover)


def _stub_channel_packages(
    monkeypatch: pytest.MonkeyPatch,
    *names: str,
) -> None:
    plugins = [load_channel_package(name) for name in names]
    assert all(plugin is not None for plugin in plugins)
    _stub_channel_registry(monkeypatch, *(plugin for plugin in plugins if plugin is not None))


def _stub_optional_feature_cli(
    monkeypatch: pytest.MonkeyPatch,
    *,
    extras: dict[str, list[str] | None],
    installed: bool,
    commands: list[list[str]] | None = None,
    channels: list[str] | None = None,
    channel_cls: type[BaseChannel] | None = None,
) -> None:
    plugins = []
    if channel_cls is not None:
        plugins.append(
            _channel_plugin(
                channel_cls,
                dependencies=tuple(extras.get(channel_cls.name) or ()),
            )
        )
    assert not channels or {plugin.name for plugin in plugins} == set(channels)
    _stub_channel_registry(monkeypatch, *plugins)
    monkeypatch.setattr("nanobot.optional_features.optional_dependency_groups", lambda: extras)
    monkeypatch.setattr("nanobot.optional_features.extra_installed", lambda _name, _deps: installed)
    if commands is not None:
        monkeypatch.setattr(
            "nanobot.optional_features.run_install_command",
            lambda argv: commands.append(argv) or subprocess.CompletedProcess(argv, 0, "", ""),
        )


def _stub_async_client(captured: dict[str, object]):
    class _AsyncClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def post(self, url, headers=None, files=None, timeout=None):
            captured["files"] = files
            return _StubResponse()

    return _AsyncClient()


def _make_bare_manager(send_max_retries: int = 3) -> tuple[ChannelManager, SimpleNamespace]:
    fake_config = SimpleNamespace(
        channels=ChannelsConfig(send_max_retries=send_max_retries),
        providers=SimpleNamespace(groq=SimpleNamespace(api_key="")),
    )
    mgr = ChannelManager.__new__(ChannelManager)
    mgr.config = fake_config
    mgr.bus = MessageBus()
    mgr.channels = {}
    mgr._dispatch_task = None
    mgr._outbound_sends = asyncio.Semaphore(32)
    return mgr, fake_config


def test_channels_config_extras_and_delivery_defaults():
    cfg_extra = ChannelsConfig.model_validate({
        "myplugin": {"enabled": True, "token": "abc"},
    })
    extra = cfg_extra.model_extra
    assert extra is not None
    assert extra["myplugin"]["enabled"] is True
    assert extra["myplugin"]["token"] == "abc"

    cfg_getattr = ChannelsConfig.model_validate({"myplugin": {"enabled": True}})
    section = getattr(cfg_getattr, "myplugin", None)
    assert isinstance(section, dict)
    assert section["enabled"] is True

    defaults = ChannelsConfig()
    assert defaults.send_progress is True
    assert defaults.send_tool_hints is True

    opted_out = ChannelsConfig.model_validate({
        "sendToolHints": False,
    })
    assert opted_out.send_tool_hints is False


def test_channels_config_retries_and_transcription_language_validation():
    from pydantic import ValidationError

    cfg = ChannelsConfig()
    assert hasattr(cfg, "send_max_retries")
    assert cfg.send_max_retries == 3

    for invalid_retries in (100, -1, 11):
        with pytest.raises(ValidationError):
            ChannelsConfig(send_max_retries=invalid_retries)
    assert ChannelsConfig(send_max_retries=0).send_max_retries == 0
    assert ChannelsConfig(send_max_retries=10).send_max_retries == 10

    assert ChannelsConfig(transcription_language="en").transcription_language == "en"
    assert ChannelsConfig(transcription_language="kor").transcription_language == "kor"
    assert ChannelsConfig(transcription_language=None).transcription_language is None
    for invalid_lang in ("EN", "english", "en-US"):
        with pytest.raises(ValidationError):
            ChannelsConfig(transcription_language=invalid_lang)


def test_discover_plugins_and_discover_all_package_filtering():
    from nanobot.channels.registry import discover_all, discover_plugins

    plugin = _channel_plugin(_FakeLine)
    with (
        patch("nanobot.channels.registry._channel_package_names", return_value=["line"]),
        patch("nanobot.channels.registry.load_channel_package", return_value=plugin),
    ):
        result = discover_plugins()
    assert "line" in result
    assert isinstance(result["line"], ChannelPlugin)

    loaded: list[str] = []

    def _load_disabled(_name: str):
        loaded.append("disabled")
        return _channel_plugin(_FakePlugin)

    with (
        patch("nanobot.channels.registry._channel_package_names", return_value=["disabled"]),
        patch("nanobot.channels.registry.load_channel_package", side_effect=_load_disabled),
    ):
        assert discover_plugins({"enabled"}) == {}
    assert loaded == []

    def _boom(_name: str):
        raise RuntimeError("broken")

    with (
        patch("nanobot.channels.registry._channel_package_names", return_value=["broken"]),
        patch("nanobot.channels.registry.load_channel_package", side_effect=_boom),
    ):
        assert "broken" not in discover_plugins()

    available = discover_plugins()
    assert "_setup" not in available
    for name in discover_all():
        assert name in available


def test_discover_enabled_imports_only_enabled_and_warns_on_errors():
    from nanobot.channels.registry import discover_enabled

    class _EnabledPlugin(_FakePlugin):
        name = "enabled"

    plugins = {
        "enabled": _channel_plugin(_EnabledPlugin),
        "disabled": ChannelPlugin(
            name="disabled",
            display_name="Disabled",
            runtime="missing.disabled.runtime:DisabledPlugin",
        ),
    }
    assert discover_enabled({"enabled"}, _plugins=plugins) == {"enabled": _EnabledPlugin}

    missing_plugin = ChannelPlugin(
        name="matrix",
        display_name="Matrix",
        runtime="missing.matrix.runtime:MatrixChannel",
    )
    with patch("nanobot.channels.registry.logger.warning") as warning:
        result = discover_enabled(
            {"matrix"},
            _plugins={"matrix": missing_plugin},
            warn_import_errors=True,
        )
    assert result == {}
    warning.assert_called_once()
    assert warning.call_args.args[0] == "Enabled channel '{}' runtime is not available: {}"
    assert warning.call_args.args[1] == "matrix"
    assert "missing" in str(warning.call_args.args[2])


def test_channel_manager_initialization_expansion_and_disabled_skipping(
    monkeypatch: pytest.MonkeyPatch,
):
    with monkeypatch.context() as mp:
        _stub_channel_registry(mp, _channel_plugin(_FakeMultiChannel))
        cfg = Config.model_validate({
            "channels": {
                "multi": {
                    "enabled": True,
                    "instances": [
                        {"id": "default", "enabled": True, "token": "default"},
                        {"id": "product", "enabled": True, "token": "product"},
                        {"id": "off", "enabled": False, "token": "off"},
                    ],
                }
            }
        })
        manager = ChannelManager(cfg, MessageBus())
        assert set(manager.channels) == {"multi", "multi.product"}
        assert manager.channels["multi"].name == "multi"
        assert manager.channels["multi.product"].name == "multi.product"

    with monkeypatch.context() as mp:
        load_calls: list[str] = []
        plugin = ChannelPlugin(
            name="fakeplugin",
            display_name="Fake Plugin",
            runtime="missing.fakeplugin.runtime:FakePlugin",
        )
        config = Config.model_validate({
            "channels": {
                "fakeplugin": {
                    "enabled": False,
                    "instances": [{"enabled": True}],
                }
            }
        })
        mp.setattr("nanobot.channels.registry._channel_package_names", lambda: ["fakeplugin"])
        mp.setattr(
            "nanobot.channels.registry.load_channel_package",
            lambda _name: load_calls.append("descriptor") or plugin,
        )
        manager = ChannelManager(config, MessageBus())
        assert manager.channels == {}
        assert load_calls == ["descriptor"]

    with monkeypatch.context() as mp:
        _stub_channel_registry(mp, _channel_plugin(_FakePlugin))
        config = Config.model_validate({
            "channels": {
                "fakeplugin": {
                    "enabled": True,
                    "instances": ["plugin-owned-value"],
                }
            }
        })
        manager = ChannelManager(config, MessageBus())
        assert set(manager.channels) == {"fakeplugin"}
        assert manager.channels["fakeplugin"].config["instances"] == ["plugin-owned-value"]

    for proxy in ("", "http://127.0.0.1:7890"):
        with monkeypatch.context() as mp:
            fake_config = Config.model_validate({
                "network": {"proxy": proxy},
                "channels": {
                    "fakeplugin": {"enabled": True, "allowFrom": ["*"]},
                },
            })
            _stub_channel_registry(mp, _channel_plugin(_FakePlugin))
            mgr = ChannelManager(fake_config, MessageBus())
            assert "fakeplugin" in mgr.channels, f"proxy={proxy!r}"
            assert isinstance(mgr.channels["fakeplugin"], _FakePlugin)

    with monkeypatch.context() as mp:
        fake_config = SimpleNamespace(
            channels=ChannelsConfig.model_validate({"fakeplugin": {"enabled": False}}),
            providers=SimpleNamespace(groq=SimpleNamespace(api_key="")),
        )
        _stub_channel_registry(mp, _channel_plugin(_FakePlugin))
        mgr = ChannelManager.__new__(ChannelManager)
        mgr.config = fake_config
        mgr.bus = MessageBus()
        mgr.channels = {}
        mgr._dispatch_task = None
        mgr._init_channels()
        assert "fakeplugin" not in mgr.channels


def test_channel_manager_manifest_dependency_install_and_failure_status(
    monkeypatch: pytest.MonkeyPatch,
):
    from nanobot.optional_features import InstallResult

    config = Config.model_validate({
        "channels": {
            "websocket": {"enabled": False},
            "fakeplugin": {"enabled": True},
        }
    })
    plugin = _channel_plugin(_FakePlugin, dependencies=("fake-sdk>=1",))

    with monkeypatch.context() as mp:
        _stub_channel_registry(mp, plugin)
        installed = False
        installs: list[tuple[str, list[str]]] = []

        def extra_installed(_name: str, _dependencies: list[str] | None) -> bool:
            return installed

        def install_extra(name: str, dependencies: list[str], *, runner):
            nonlocal installed
            installs.append((name, dependencies))
            installed = True
            return InstallResult(True, name, ["pip"])

        mp.setattr("nanobot.optional_features.extra_installed", extra_installed)
        mp.setattr("nanobot.optional_features.install_extra", install_extra)

        manager = ChannelManager(config, MessageBus())
        assert installs == [("fakeplugin", ["fake-sdk>=1"])]
        assert "fakeplugin" in manager.channels

    with monkeypatch.context() as mp:
        _stub_channel_registry(mp, plugin)
        mp.setattr("nanobot.optional_features.extra_installed", lambda _name, _deps: False)
        mp.setattr(
            "nanobot.optional_features.install_extra",
            lambda name, _deps, *, runner: InstallResult(False, name, ["pip"]),
        )

        manager = ChannelManager(config, MessageBus())
        assert manager.channels == {}
        assert manager.get_status()["fakeplugin"] == {
            "enabled": True,
            "running": False,
            "state": "failed",
            "owner": "fakeplugin",
            "instance_id": "default",
            "error": "Channel dependencies could not be installed. Check gateway logs.",
        }


def test_channel_manager_websocket_default_enabled_and_explicit_disable():
    class _FakeWebSocket(_FakePlugin):
        name = "websocket"
        display_name = "WebSocket"

        def __init__(self, config, bus, *, gateway):
            super().__init__(config, bus)
            self.gateway = gateway

        @classmethod
        def default_config(cls):
            return {"enabled": True, "host": "127.0.0.1"}

    plugin = _channel_plugin(_FakeWebSocket, default_enabled=True)
    with patch("nanobot.channels.registry.discover_plugins", return_value={"websocket": plugin}):
        mgr = ChannelManager(Config(), MessageBus(), webui_static_dist=False)
    assert "websocket" in mgr.channels
    assert mgr.channels["websocket"].config["enabled"] is True
    assert mgr.channels["websocket"].config["host"] == "127.0.0.1"

    disabled_config = Config.model_validate({"channels": {"websocket": {"enabled": False}}})
    missing_plugin = ChannelPlugin(
        name="websocket",
        display_name="WebSocket",
        runtime="missing.websocket.runtime:WebSocketChannel",
        default_enabled=True,
    )
    with patch(
        "nanobot.channels.registry.discover_plugins",
        return_value={"websocket": missing_plugin},
    ):
        mgr = ChannelManager(disabled_config, MessageBus(), webui_static_dist=False)
    assert "websocket" not in mgr.channels


def test_plugin_setup_contract_drives_feature_payload_and_isolates_errors(
    monkeypatch: pytest.MonkeyPatch,
):
    from nanobot.optional_features import optional_features_payload

    with monkeypatch.context() as mp:
        config = Config.model_validate({
            "channels": {
                "setupplugin": {
                    "enabled": False,
                    "token": "plugin-secret",
                    "region": "eu",
                }
            }
        })
        _stub_channel_registry(mp, _channel_plugin(_SetupPlugin, setup=_SETUP_PLUGIN_SPEC))
        mp.setattr("nanobot.optional_features.optional_dependency_groups", lambda: {})

        payload = optional_features_payload(config=config)
        feature = payload["features"][0]
        assert feature["configured"] is True
        assert feature["setup"] == {
            "fields": [
                {
                    "key": "channels.setupplugin.token",
                    "field": "token",
                    "kind": "secret",
                    "choices": [],
                    "required": True,
                },
                {
                    "key": "channels.setupplugin.region",
                    "field": "region",
                    "kind": "enum",
                    "choices": ["eu", "us"],
                    "required": False,
                },
            ],
            "requirements": [
                {"alternatives": [["channels.setupplugin.token"]]},
            ],
            "official_url": "https://plugin.example/setup",
        }
        assert feature["configured_fields"] == [
            "channels.setupplugin.token",
            "channels.setupplugin.region",
        ]
        assert feature["config_values"] == {"channels.setupplugin.region": "eu"}

    with monkeypatch.context() as mp:
        class _BrokenPlugin(_FakePlugin):
            name = "broken"
            display_name = "Broken"

        def broken_instance_specs(section, *, enabled_only=True):
            raise ValueError("malformed plugin instance config")

        config = Config.model_validate({
            "channels": {
                "broken": {"enabled": True},
                "setupplugin": {"enabled": False, "token": "plugin-secret"},
            }
        })
        _stub_channel_registry(
            mp,
            _channel_plugin(
                _BrokenPlugin,
                management=ChannelManagementSpec(
                    multi_instance=True,
                    instance_specs=broken_instance_specs,
                    update_instance_config=lambda section, values, *, instance_id="default": values,
                ),
            ),
            _channel_plugin(_SetupPlugin, setup=_SETUP_PLUGIN_SPEC),
        )
        mp.setattr("nanobot.optional_features.optional_dependency_groups", lambda: {})

        payload = optional_features_payload(config=config)
        features = {item["name"]: item for item in payload["features"]}
        assert features["broken"] == {
            "name": "broken",
            "display_name": "Broken",
            "type": "channel",
            "capabilities": [],
            "settings_visible": True,
            "setup": {"fields": [], "requirements": []},
            "enabled": False,
            "configured": False,
            "installed": True,
            "requires_dependencies": False,
            "ready": False,
            "status": "invalid_config",
            "install_supported": True,
            "requires_restart": True,
            "error": "Channel configuration could not be inspected.",
        }
        assert features["setupplugin"]["configured"] is True


@pytest.mark.asyncio
async def test_base_channel_transcription_config_reload_and_disable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    from nanobot.providers import transcription as transcription_mod

    with monkeypatch.context() as mp:
        case_dir = tmp_path / "reload"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        config = Config()
        config.transcription.enabled = True
        config.transcription.provider = "openai"
        config.transcription.model = "whisper-custom"
        config.transcription.language = "en"
        config.providers.openai.api_key = "openai-key"
        config.providers.openai.api_base = "http://openai.local/v1/audio/transcriptions"
        save_config(config, config_path)
        mp.setattr("nanobot.config.loader._current_config_path", config_path)

        channel = _FakePlugin({"enabled": True, "allowFrom": ["*"]}, MessageBus())
        calls: list[dict[str, object]] = []

        class _StubOpenAI:
            def __init__(self, api_key=None, api_base=None, language=None, model=None):
                calls.append({
                    "provider": "openai",
                    "api_key": api_key,
                    "api_base": api_base,
                    "language": language,
                    "model": model,
                })

            async def transcribe(self, file_path):
                return "openai-ok"

        class _StubGroq:
            def __init__(self, api_key=None, api_base=None, language=None, model=None):
                calls.append({
                    "provider": "groq",
                    "api_key": api_key,
                    "api_base": api_base,
                    "language": language,
                    "model": model,
                })

            async def transcribe(self, file_path):
                return "groq-ok"

        with (
            patch.object(transcription_mod, "OpenAITranscriptionProvider", _StubOpenAI),
            patch.object(transcription_mod, "GroqTranscriptionProvider", _StubGroq),
        ):
            assert await channel.transcribe_audio("/tmp/does-not-matter.wav") == "openai-ok"

            config.transcription.provider = "groq"
            config.transcription.model = "whisper-large-v3-turbo"
            config.transcription.language = "ko"
            config.providers.groq.api_key = "groq-key"
            config.providers.groq.api_base = "http://groq.local/v1/audio/transcriptions"
            save_config(config, config_path)

            assert await channel.transcribe_audio("/tmp/does-not-matter.wav") == "groq-ok"

        assert calls == [
            {
                "provider": "openai",
                "api_key": "openai-key",
                "api_base": "http://openai.local/v1/audio/transcriptions",
                "language": "en",
                "model": "whisper-custom",
            },
            {
                "provider": "groq",
                "api_key": "groq-key",
                "api_base": "http://groq.local/v1/audio/transcriptions",
                "language": "ko",
                "model": "whisper-large-v3-turbo",
            },
        ]

    with monkeypatch.context() as mp:
        case_dir = tmp_path / "disabled"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        config = Config()
        config.transcription.enabled = False
        config.providers.groq.api_key = "groq-key"
        save_config(config, config_path)
        mp.setattr("nanobot.config.loader._current_config_path", config_path)

        channel = _FakePlugin({"enabled": True, "allowFrom": ["*"]}, MessageBus())
        with patch("nanobot.providers.transcription.GroqTranscriptionProvider") as provider:
            assert await channel.transcribe_audio("/tmp/does-not-matter.wav") == ""
        provider.assert_not_called()


@pytest.mark.asyncio
async def test_transcription_providers_api_base_and_language_handling(tmp_path: Path):
    default_provider = _OpenAIProvider(api_key="k")
    assert default_provider.api_url == "https://api.openai.com/v1/audio/transcriptions"

    custom_provider = _OpenAIProvider(
        api_key="k",
        api_base="http://override/v1/audio/transcriptions",
    )
    assert custom_provider.api_url == "http://override/v1/audio/transcriptions"

    for idx, (provider_cls, language, field) in enumerate(
        [(_GroqProvider, "ko", "language"), (_OpenAIProvider, "en", "languages[]")]
    ):
        case_dir = tmp_path / f"with_lang_{idx}"
        case_dir.mkdir()
        audio = case_dir / "sample.wav"
        audio.write_bytes(b"audio")
        captured: dict[str, object] = {}

        with patch(
            "nanobot.providers.transcription.httpx.AsyncClient",
            return_value=_stub_async_client(captured),
        ):
            result = await provider_cls(api_key="k", language=language).transcribe(audio)

        assert result == "hello", f"{provider_cls.__name__} language={language}"
        assert captured["files"][field] == (None, language)

    for idx, provider_cls in enumerate([_GroqProvider, _OpenAIProvider]):
        case_dir = tmp_path / f"no_lang_{idx}"
        case_dir.mkdir()
        audio = case_dir / "sample.wav"
        audio.write_bytes(b"audio")
        captured = {}

        with patch(
            "nanobot.providers.transcription.httpx.AsyncClient",
            return_value=_stub_async_client(captured),
        ):
            result = await provider_cls(api_key="k").transcribe(audio)

        assert result == "hello", f"{provider_cls.__name__} without language"
        assert "language" not in captured["files"]
        assert "languages[]" not in captured["files"]


def test_cli_plugins_enable_channel_extras_logs_and_already_installed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from typer.testing import CliRunner

    from nanobot.cli import commands as cli_commands
    from nanobot.cli.commands import app

    runner = CliRunner()

    with monkeypatch.context() as mp:
        class _WeixinChannel(_FakePlugin):
            name = "weixin"
            display_name = "Weixin"

            @classmethod
            def default_config(cls):
                return {"enabled": False, "token": "", "allowFrom": []}

        commands: list[list[str]] = []
        case_dir = tmp_path / "enable_channel"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        config_path.write_text(
            json.dumps({"channels": {"weixin": {"enabled": False, "token": "keep"}}}),
            encoding="utf-8",
        )
        _stub_optional_feature_cli(
            mp,
            extras={"weixin": ["qrcode[pil]>=8.0", "pycryptodome>=3.20.0"]},
            installed=False,
            commands=commands,
            channels=["weixin"],
            channel_cls=_WeixinChannel,
        )

        result = runner.invoke(
            app,
            ["plugins", "enable", "weixin", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert commands == [
            [sys.executable, "-m", "pip", "install", "qrcode[pil]>=8.0", "pycryptodome>=3.20.0"]
        ]
        data = json.loads(config_path.read_text(encoding="utf-8"))
        assert data["channels"]["weixin"]["enabled"] is True
        assert data["channels"]["weixin"]["token"] == "keep"
        assert data["channels"]["weixin"]["allowFrom"] == []

    with monkeypatch.context() as mp:
        commands = []
        log_flags: list[bool] = []
        case_dir = tmp_path / "enable_extra"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        original_set_logs = cli_commands._set_nanobot_logs

        def _record_logs(enabled: bool) -> None:
            log_flags.append(enabled)
            original_set_logs(enabled)

        _stub_optional_feature_cli(
            mp,
            extras={"bedrock": ["boto3>=1.43.0"]},
            installed=False,
            commands=commands,
        )
        mp.setattr("nanobot.cli.commands._set_nanobot_logs", _record_logs)

        result = runner.invoke(
            app,
            ["plugins", "enable", "bedrock", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert log_flags == [False]
        assert commands == [[sys.executable, "-m", "pip", "install", "boto3>=1.43.0"]]
        assert "Installing optional feature" not in result.output
        assert not config_path.exists()

    with monkeypatch.context() as mp:
        log_flags = []
        case_dir = tmp_path / "enable_logs"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        original_set_logs = cli_commands._set_nanobot_logs

        def _record_logs_on(enabled: bool) -> None:
            log_flags.append(enabled)
            original_set_logs(enabled)

        _stub_optional_feature_cli(
            mp,
            extras={"bedrock": ["boto3>=1.43.0"]},
            installed=False,
            commands=[],
        )
        mp.setattr("nanobot.cli.commands._set_nanobot_logs", _record_logs_on)

        result = runner.invoke(
            app,
            ["plugins", "enable", "bedrock", "--logs", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert log_flags == [True]
        assert "Enabled feature 'bedrock'" in result.output

    with monkeypatch.context() as mp:
        commands = []
        case_dir = tmp_path / "already_installed"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        _stub_optional_feature_cli(
            mp,
            extras={"bedrock": ["boto3>=1.43.0"]},
            installed=True,
            commands=commands,
        )

        result = runner.invoke(
            app,
            ["plugins", "enable", "bedrock", "--config", str(config_path)],
        )
        assert result.exit_code == 0
        assert commands == []
        assert not config_path.exists()


def test_repository_dependency_installer_cli_selection_and_error_reporting(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    from scripts import install_channel_dependencies as dependencies

    with monkeypatch.context() as mp:
        plugins = {
            "second": ChannelPlugin(
                name="second",
                display_name="Second",
                runtime="missing.second.runtime:SecondChannel",
                dependencies=("second-sdk>=2",),
            ),
            "first": ChannelPlugin(
                name="first",
                display_name="First",
                runtime="missing.first.runtime:FirstChannel",
                dependencies=("first-sdk>=1",),
            ),
        }
        prepared: list[tuple[set[str], dict[str, ChannelPlugin]]] = []
        mp.setattr(dependencies, "discover_plugins", lambda: plugins)
        mp.setattr(
            dependencies,
            "ensure_repository_channel_dependencies",
            lambda names, discovered: prepared.append((names, discovered)) or {},
        )
        assert dependencies.main(["--all-channels"]) == 0
        assert prepared == [(set(plugins), plugins)]
        capsys.readouterr()

    with monkeypatch.context() as mp:
        mp.setattr(dependencies, "discover_plugins", lambda: {})
        assert dependencies.main(["missing"]) == 2
        assert "Unknown channels: missing" in capsys.readouterr().err

    with monkeypatch.context() as mp:
        plugin = ChannelPlugin(
            name="demo",
            display_name="Demo",
            runtime="missing.demo.runtime:DemoChannel",
        )
        mp.setattr(dependencies, "discover_plugins", lambda: {"demo": plugin})
        mp.setattr(
            dependencies,
            "ensure_repository_channel_dependencies",
            lambda _names, _plugins: {"demo": "dependency install failed"},
        )
        assert dependencies.main(["demo"]) == 1
        assert "demo: dependency install failed" in capsys.readouterr().err


def test_repository_dependency_installer_batch_recheck_fallback_and_conflicts(
    monkeypatch: pytest.MonkeyPatch,
):
    from nanobot.optional_features import InstallResult
    from scripts import install_channel_dependencies as dependencies

    with monkeypatch.context() as mp:
        plugins = {
            "second": ChannelPlugin(
                name="second",
                display_name="Second",
                runtime="missing.second.runtime:SecondChannel",
                dependencies=("shared-sdk>=1", "second-sdk>=2"),
            ),
            "first": ChannelPlugin(
                name="first",
                display_name="First",
                runtime="missing.first.runtime:FirstChannel",
                dependencies=("first-sdk>=1", "shared-sdk>=1"),
            ),
            "ready": ChannelPlugin(
                name="ready",
                display_name="Ready",
                runtime="missing.ready.runtime:ReadyChannel",
                dependencies=("ready-sdk>=1",),
            ),
        }
        batch_installed = False
        installs: list[tuple[str, list[str]]] = []

        def extra_installed(name: str, _requirements: list[str]) -> bool:
            return name == "ready" or batch_installed

        def install_extra(name: str, requirements: list[str]) -> InstallResult:
            nonlocal batch_installed
            installs.append((name, requirements))
            batch_installed = True
            return InstallResult(True, name, ["pip"])

        mp.setattr(dependencies, "extra_installed", extra_installed)
        mp.setattr(dependencies, "install_extra", install_extra)
        mp.setattr(
            dependencies,
            "ensure_enabled_channel_dependencies",
            lambda _names, _plugins: pytest.fail("verified batch must not use the fallback"),
        )

        failures = dependencies.ensure_repository_channel_dependencies(set(plugins), plugins)
        assert failures == {}
        assert installs == [
            (
                "channel-dependencies",
                ["first-sdk>=1", "shared-sdk>=1", "second-sdk>=2"],
            )
        ]

    two_plugins = {
        name: ChannelPlugin(
            name=name,
            display_name=name.title(),
            runtime=f"missing.{name}.runtime:Channel",
            dependencies=(f"{name}-sdk>=1",),
        )
        for name in ("first", "second")
    }

    with monkeypatch.context() as mp:
        fallbacks: list[set[str]] = []
        fallback_finished = False

        def extra_installed_fb(name: str, _requirements: list[str]) -> bool:
            return fallback_finished and name == "first"

        def fallback_fail(names: set[str], _plugins: dict[str, ChannelPlugin]) -> dict[str, str]:
            nonlocal fallback_finished
            fallbacks.append(names)
            fallback_finished = True
            return {"second": "install failed"}

        mp.setattr(dependencies, "extra_installed", extra_installed_fb)
        mp.setattr(
            dependencies,
            "install_extra",
            lambda name, _requirements: InstallResult(False, name, ["pip"]),
        )
        mp.setattr(dependencies, "ensure_enabled_channel_dependencies", fallback_fail)

        failures = dependencies.ensure_repository_channel_dependencies(
            set(two_plugins),
            two_plugins,
        )
        assert failures == {"second": "install failed"}
        assert fallbacks == [set(two_plugins)]

    with monkeypatch.context() as mp:
        batch_finished = False
        fallback_finished = False
        fallbacks = []

        def extra_installed_recheck(name: str, _requirements: list[str]) -> bool:
            if fallback_finished:
                return True
            if batch_finished:
                return name == "second"
            return name == "first"

        def install_extra_batch(name: str, _requirements: list[str]) -> InstallResult:
            nonlocal batch_finished
            batch_finished = True
            return InstallResult(True, name, ["pip"])

        def fallback_ok(names: set[str], _plugins: dict[str, ChannelPlugin]) -> dict[str, str]:
            nonlocal fallback_finished
            fallbacks.append(names)
            fallback_finished = True
            return {}

        mp.setattr(dependencies, "extra_installed", extra_installed_recheck)
        mp.setattr(dependencies, "install_extra", install_extra_batch)
        mp.setattr(dependencies, "ensure_enabled_channel_dependencies", fallback_ok)

        failures = dependencies.ensure_repository_channel_dependencies(
            set(two_plugins),
            two_plugins,
        )
        assert failures == {}
        assert fallbacks == [{"first"}]

    with monkeypatch.context() as mp:
        fallback_finished = False

        def extra_installed_conflict(name: str, _requirements: list[str]) -> bool:
            return fallback_finished and name == "second"

        def fallback_silent(
            _names: set[str],
            _plugins: dict[str, ChannelPlugin],
        ) -> dict[str, str]:
            nonlocal fallback_finished
            fallback_finished = True
            return {}

        mp.setattr(dependencies, "extra_installed", extra_installed_conflict)
        mp.setattr(
            dependencies,
            "install_extra",
            lambda name, _requirements: InstallResult(False, name, ["pip"]),
        )
        mp.setattr(dependencies, "ensure_enabled_channel_dependencies", fallback_silent)

        failures = dependencies.ensure_repository_channel_dependencies(
            set(two_plugins),
            two_plugins,
        )
        assert failures == {
            "first": "Channel dependencies could not be installed. Check gateway logs."
        }


@pytest.mark.asyncio
async def test_webui_features_actions_multi_instance_install_only_and_hot_reload(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from nanobot.config import loader
    from nanobot.optional_features import InstallResult
    from nanobot.webui.nanobot_features_api import nanobot_features_action

    with monkeypatch.context() as mp:
        class _ManagedMultiPlugin(_FakeMultiChannel):
            name = "managedmulti"

        case_dir = tmp_path / "multi_action"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        config_path.write_text(
            json.dumps({
                "channels": {
                    "managedmulti": {
                        "enabled": True,
                        "instances": [
                            {"id": "default", "enabled": True, "token": "default"},
                            {"id": "product", "enabled": True, "token": "product"},
                        ],
                    }
                }
            }),
            encoding="utf-8",
        )
        mp.setattr(loader, "_current_config_path", config_path)
        _stub_channel_registry(
            mp,
            _channel_plugin(_ManagedMultiPlugin, management=_fake_multi_management()),
        )
        mp.setattr("nanobot.optional_features.optional_dependency_groups", lambda: {})

        disabled = nanobot_features_action("disable", {"name": ["managedmulti"]})
        saved = json.loads(config_path.read_text(encoding="utf-8"))["channels"]["managedmulti"]
        assert saved["enabled"] is True
        assert [item["enabled"] for item in saved["instances"]] == [False, True]
        assert disabled["features"][0]["enabled"] is True

        enabled = nanobot_features_action("enable", {"name": ["managedmulti"]})
        saved = json.loads(config_path.read_text(encoding="utf-8"))["channels"]["managedmulti"]
        assert saved["enabled"] is True
        assert [item["enabled"] for item in saved["instances"]] == [True, True]
        assert enabled["features"][0]["enabled"] is True

        explicit = nanobot_features_action(
            "disable",
            {"name": ["managedmulti"], "instance_id": ["default"]},
        )
        saved = json.loads(config_path.read_text(encoding="utf-8"))["channels"]["managedmulti"]
        assert saved["enabled"] is True
        assert [item["enabled"] for item in saved["instances"]] == [False, True]
        assert explicit["features"][0]["enabled"] is True

    with monkeypatch.context() as mp:
        class _SingleDefaultsPlugin(_FakePlugin):
            name = "singleplugin"

            @classmethod
            def default_config(cls):
                return {
                    "enabled": False,
                    "endpoint": "https://plugin.example/api",
                    "retries": 3,
                }

            def __init__(self, config, bus):
                super().__init__(config, bus)
                self.endpoint = config["endpoint"]
                self.retries = config["retries"]

        case_dir = tmp_path / "single_hot_reload"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        config_path.write_text(
            json.dumps({"channels": {"singleplugin": {"enabled": False}}}),
            encoding="utf-8",
        )
        mp.setattr(loader, "_current_config_path", config_path)
        _stub_channel_registry(mp, _channel_plugin(_SingleDefaultsPlugin))
        mp.setattr("nanobot.optional_features.optional_dependency_groups", lambda: {})
        manager = ChannelManager(
            Config.model_validate({"channels": {"singleplugin": {"enabled": False}}}),
            MessageBus(),
        )

        payload = nanobot_features_action("enable", {"name": ["singleplugin"]})
        hot_reload = await manager.apply_channel_feature_action("enable", "singleplugin")

        saved = json.loads(config_path.read_text(encoding="utf-8"))["channels"]["singleplugin"]
        assert saved == {
            "enabled": True,
            "endpoint": "https://plugin.example/api",
            "retries": 3,
        }
        assert payload["features"][0]["enabled"] is True
        assert hot_reload["ok"] is True
        assert hot_reload["requires_restart"] is False
        assert set(manager.channels) == {"singleplugin"}
        assert manager.channels["singleplugin"].endpoint == "https://plugin.example/api"
        assert manager.channels["singleplugin"].retries == 3

    with monkeypatch.context() as mp:
        case_dir = tmp_path / "install_only"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        config_path.write_text(
            json.dumps({"channels": {"fakeplugin": {"enabled": False, "marker": "keep"}}}),
            encoding="utf-8",
        )
        before = config_path.read_bytes()
        _stub_channel_registry(
            mp,
            _channel_plugin(_FakePlugin, dependencies=("fake-sdk>=1",)),
        )
        mp.setattr("nanobot.optional_features.optional_dependency_groups", lambda: {})
        installed = False

        def extra_installed(_name: str, _dependencies: list[str] | None) -> bool:
            return installed

        def install_extra(name: str, dependencies: list[str], *, runner) -> InstallResult:
            nonlocal installed
            installed = True
            return InstallResult(True, f"{name} support", ["pip", *dependencies])

        mp.setattr("nanobot.optional_features.extra_installed", extra_installed)
        mp.setattr("nanobot.optional_features.install_extra", install_extra)

        payload = nanobot_features_action(
            "enable",
            {"name": ["fakeplugin"], "install_only": ["true"]},
            config_path=config_path,
        )
        feature = payload["features"][0]
        assert config_path.read_bytes() == before
        assert feature["installed"] is True
        assert feature["enabled"] is False
        assert payload["requires_restart"] is True


def test_desktop_and_disallowed_optional_feature_install_guards(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from nanobot.optional_features import (
        OptionalFeatureError,
        enable_optional_feature,
        ensure_enabled_channel_dependencies,
    )

    for bundled in (False, True):
        with monkeypatch.context() as mp:
            case_dir = tmp_path / f"desktop_{'bundled' if bundled else 'missing'}"
            case_dir.mkdir()
            (case_dir / "nanobot-application").touch()
            mp.setattr(sys, "prefix", str(case_dir))
            config_path = case_dir / "config.json"
            dependency = "packaging" if bundled else "nanobot-test-missing-sdk"
            plugin = _channel_plugin(_FakePlugin, dependencies=(dependency,))
            _stub_channel_registry(mp, plugin)

            def no_install(*args, **kwargs):
                pytest.fail("A channel must not start a package manager in the desktop runtime")

            failures = ensure_enabled_channel_dependencies(
                {plugin.name},
                {plugin.name: plugin},
                runner=no_install,
            )
            if bundled:
                assert not failures
                result = enable_optional_feature(
                    plugin.name,
                    config_path=config_path,
                    runner=no_install,
                )
                assert result["last_action"]["enabled"]
                assert json.loads(config_path.read_text())["channels"][plugin.name]["enabled"]
            else:
                assert "desktop app" in failures[plugin.name]
                with pytest.raises(OptionalFeatureError, match="desktop app") as exc:
                    enable_optional_feature(
                        plugin.name,
                        config_path=config_path,
                        runner=no_install,
                    )
                assert exc.value.status == 409
                assert not config_path.exists()

    with monkeypatch.context() as mp:
        case_dir = tmp_path / "disallowed"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        mp.setattr("nanobot.config.loader._current_config_path", config_path)
        _stub_channel_registry(mp)
        mp.setattr(
            "nanobot.optional_features.optional_dependency_groups",
            lambda: {"bedrock": ["boto3>=1.43.0"]},
        )
        mp.setattr("nanobot.optional_features.extra_installed", lambda _name, _deps: False)

        with pytest.raises(OptionalFeatureError) as exc:
            enable_optional_feature("bedrock", config_path=config_path, allow_install=False)
        assert exc.value.status == 403
        assert "remote WebUI is disabled" in exc.value.message
        assert not config_path.exists()


def test_enable_optional_feature_restart_semantics_and_install_failure(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from nanobot.optional_features import (
        InstallResult,
        OptionalFeatureError,
        enable_optional_feature,
    )

    for already_installed in (True, False):
        with monkeypatch.context() as mp:
            case_dir = tmp_path / f"bedrock_{'present' if already_installed else 'new'}"
            case_dir.mkdir()
            config_path = case_dir / "config.json"
            install_calls: list[str] = []
            mp.setattr("nanobot.config.loader._current_config_path", config_path)
            _stub_channel_registry(mp)
            mp.setattr(
                "nanobot.optional_features.optional_dependency_groups",
                lambda: {"bedrock": ["boto3>=1.43.0"]},
            )
            mp.setattr(
                "nanobot.optional_features.extra_installed",
                lambda _name, _deps, present=already_installed, calls=install_calls: (
                    present or bool(calls)
                ),
            )

            def _install_extra(
                name: str,
                deps: list[str] | None,
                *,
                runner,
                calls: list[str] = install_calls,
            ) -> InstallResult:
                calls.append(name)
                return InstallResult(
                    True,
                    f"{name} support",
                    ["python", "-m", "pip", "install", name],
                )

            mp.setattr("nanobot.optional_features.install_extra", _install_extra)

            payload = enable_optional_feature(
                "bedrock",
                config_path=config_path,
                allow_install=not already_installed,
            )
            assert install_calls == ([] if already_installed else ["bedrock"])
            assert payload["last_action"]["message"] == "Enabled feature 'bedrock'"
            assert payload["requires_restart"] is (not already_installed)
            assert not config_path.exists()

    with monkeypatch.context() as mp:
        case_dir = tmp_path / "install_fail"
        case_dir.mkdir()
        config_path = case_dir / "config.json"
        mp.setattr("nanobot.config.loader._current_config_path", config_path)
        _stub_channel_registry(mp)
        mp.setattr(
            "nanobot.optional_features.optional_dependency_groups",
            lambda: {"bedrock": ["boto3>=1.43.0"]},
        )
        mp.setattr("nanobot.optional_features.extra_installed", lambda _name, _deps: False)
        mp.setattr(
            "nanobot.optional_features.install_extra",
            lambda _name, _deps, *, runner: InstallResult(
                False,
                "bedrock support",
                ["python", "-m", "pip", "install", "boto3>=1.43.0"],
                failed_cmd=["python", "-m", "pip", "install", "boto3>=1.43.0"],
                output="network unavailable",
            ),
        )

        with pytest.raises(OptionalFeatureError) as exc:
            enable_optional_feature("bedrock", config_path=config_path)
        assert exc.value.status == 500
        assert "Failed:" in exc.value.message
        assert "network unavailable" in exc.value.message
        assert not config_path.exists()


def test_install_extra_uv_fallback_ensurepip_logging_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
):
    from nanobot import optional_features

    for index_url in ("", "https://mirror.example/simple"):
        with monkeypatch.context() as mp:
            calls: list[list[str]] = []
            call_envs: list[dict[str, str] | None] = []

            def _run_uv(
                argv: list[str],
                *,
                env: dict[str, str] | None = None,
                recorded_calls: list[list[str]] = calls,
                recorded_envs: list[dict[str, str] | None] = call_envs,
            ) -> subprocess.CompletedProcess[str]:
                recorded_calls.append(argv)
                recorded_envs.append(env)
                if len(recorded_calls) == 1:
                    return subprocess.CompletedProcess(
                        argv, 1, stdout="", stderr="No module named pip"
                    )
                if argv[0] == "uv":
                    return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
                return subprocess.CompletedProcess(
                    argv, 1, stdout="", stderr="No module named ensurepip"
                )

            mp.setattr("shutil.which", lambda name: "uv" if name == "uv" else None)
            mp.setenv("HTTPS_PROXY", "http://proxy.example:8080")
            mp.delenv("UV_INDEX_URL", raising=False)
            if index_url:
                mp.setenv("PIP_INDEX_URL", index_url)
            else:
                mp.delenv("PIP_INDEX_URL", raising=False)

            assert (
                optional_features.install_extra("feishu", ["lark-oapi>=1.5.0"], runner=_run_uv).ok
                is True
            )
            assert calls == [
                [sys.executable, "-m", "pip", "install", "lark-oapi>=1.5.0"],
                [
                    "uv",
                    "pip",
                    "install",
                    "--python",
                    sys.executable,
                    "lark-oapi>=1.5.0",
                ],
            ]
            assert call_envs[0] is None
            assert call_envs[1] is not None
            assert call_envs[1]["HTTPS_PROXY"] == "http://proxy.example:8080"
            if index_url:
                assert call_envs[1]["UV_INDEX_URL"] == index_url
            else:
                assert "UV_INDEX_URL" not in call_envs[1]

    with monkeypatch.context() as mp:
        calls = []

        def _run_ensurepip(argv: list[str]) -> subprocess.CompletedProcess[str]:
            calls.append(argv)
            if len(calls) == 1:
                return subprocess.CompletedProcess(argv, 1, stdout="", stderr="No module named pip")
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

        mp.setattr("shutil.which", lambda _name: None)
        assert optional_features.install_extra("bedrock", None, runner=_run_ensurepip).ok is True
        assert calls == [
            [sys.executable, "-m", "pip", "install", "nanobot-ai[bedrock]"],
            [sys.executable, "-m", "ensurepip", "--upgrade"],
            [sys.executable, "-m", "pip", "install", "nanobot-ai[bedrock]"],
        ]

    with monkeypatch.context() as mp:
        records: list[str] = []

        class _Logger:
            def info(self, message: str, *args: object) -> None:
                records.append(message.format(*args))

        mp.setattr(optional_features, "logger", _Logger())
        result = optional_features.install_extra(
            "weixin",
            ["qrcode[pil]>=8.0"],
            runner=lambda argv: subprocess.CompletedProcess(
                argv, 0, stdout="install ok", stderr=""
            ),
        )
        assert result.ok is True
        assert any("Installing optional feature 'weixin':" in record for record in records)
        assert any(
            "Optional feature 'weixin' install exited with code 0" in record
            for record in records
        )
        assert any("install ok" in record for record in records)

    with monkeypatch.context() as mp:
        def _timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired(
                ["pip"], 300, output="partial", stderr=b"still running"
            )

        mp.setattr(optional_features.subprocess, "run", _timeout)
        result = optional_features.run_install_command(["pip"])
        assert result.returncode == 124
        assert result.stdout == "partial"
        assert result.stderr == "still running\nTimed out after 300s"


def test_optional_dependency_metadata_fallback_markers_validation_and_extras(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
):
    from packaging.requirements import InvalidRequirement

    from nanobot import optional_features

    with monkeypatch.context() as mp:
        class _FallbackMetadata:
            def get_all(self, key: str):
                assert key == "Provides-Extra"
                return ["api", "bedrock", "dev", "sample"]

        mp.setattr(optional_features, "load_pyproject", lambda _path: {})
        mp.setattr("importlib.metadata.metadata", lambda _name: _FallbackMetadata())
        mp.setattr(
            "importlib.metadata.requires",
            lambda _name: [
                "packaging>=24.0",
                "boto3>=1.43.0; extra == 'bedrock'",
                "sample-lib>=5; extra == 'sample'",
                "pytest>=8.0; extra == 'dev'",
            ],
        )

        deps = optional_features.optional_dependency_groups()
        assert deps == {"sample": ["sample-lib>=5; extra == 'sample'"]}
        assert optional_features.install_args_for_extra("sample", deps["sample"]) == (
            ["sample-lib>=5"],
            "sample support",
        )

    bad_toml = tmp_path / "pyproject.toml"
    bad_toml.write_text("[project\nname = 'nanobot'", encoding="utf-8")
    with pytest.raises(tomllib.TOMLDecodeError):
        optional_features.load_pyproject(bad_toml)

    with monkeypatch.context() as mp:
        class _BadReqMetadata:
            def get_all(self, key: str):
                assert key == "Provides-Extra"
                return ["bedrock"]

        mp.setattr("importlib.metadata.metadata", lambda _name: _BadReqMetadata())
        mp.setattr(
            "importlib.metadata.requires",
            lambda _name: ["not a valid requirement ???"],
        )
        with pytest.raises(InvalidRequirement):
            optional_features.optional_dependency_groups_from_metadata()

    marker_deps = [
        f"current-platform-package>=1.0; sys_platform == '{sys.platform}' and extra == 'matrix'",
        "other-platform-package>=1.0; sys_platform == 'never' and extra == 'matrix'",
    ]
    assert optional_features.install_args_for_extra("matrix", marker_deps) == (
        ["current-platform-package>=1.0"],
        "matrix support",
    )

    with monkeypatch.context() as mp:
        class _ExtrasMetadata:
            def __init__(self, extras: list[str] | None = None) -> None:
                self._extras = extras or []

            def get_all(self, key: str):
                assert key == "Provides-Extra"
                return self._extras

        class _Distribution:
            def __init__(
                self,
                version: str,
                *,
                requires: list[str] | None = None,
                extras: list[str] | None = None,
            ) -> None:
                self.version = version
                self.requires = requires or []
                self.metadata = _ExtrasMetadata(extras)

        installed: dict[str, _Distribution] = {
            "qrcode": _Distribution(
                "8.2",
                requires=["pillow>=9.1; extra == 'pil'"],
                extras=["pil"],
            ),
        }

        def _distribution(name: str) -> _Distribution:
            normalized = name.lower()
            if normalized not in installed:
                raise PackageNotFoundError(name)
            return installed[normalized]

        mp.setattr(optional_features, "distribution", _distribution)

        assert optional_features.requirement_installed("qrcode>=8.0") is True
        assert optional_features.requirement_installed("qrcode[pil]>=8.0") is False
        installed["pillow"] = _Distribution("10.0")
        assert optional_features.requirement_installed("qrcode[pil]>=8.0") is True


@pytest.mark.asyncio
async def test_send_with_retry_attempts_backoff_and_cancellation():
    ok_calls = 0

    class _OkChannel(BaseChannel):
        name = "ok"
        display_name = "Ok"

        async def start(self) -> None:
            pass

        async def stop(self) -> None:
            pass

        async def send(self, msg: OutboundMessage) -> None:
            nonlocal ok_calls
            ok_calls += 1

    mgr, cfg = _make_bare_manager(send_max_retries=3)
    ch_ok = _OkChannel(cfg, mgr.bus)
    mgr.channels = {"ok": ch_ok}
    await mgr._send_with_retry(ch_ok, OutboundMessage(channel="ok", chat_id="123", content="test"))
    assert ok_calls == 1

    for max_retries, expected_calls, expected_sleeps in ((3, 3, 2), (0, 1, 0)):
        fail_calls = 0

        class _FailingChannel(BaseChannel):
            name = "failing"
            display_name = "Failing"

            async def start(self) -> None:
                pass

            async def stop(self) -> None:
                pass

            async def send(self, msg: OutboundMessage) -> None:
                nonlocal fail_calls
                fail_calls += 1
                raise RuntimeError("simulated failure")

        mgr, cfg = _make_bare_manager(send_max_retries=max_retries)
        ch_fail = _FailingChannel(cfg, mgr.bus)
        mgr.channels = {"failing": ch_fail}
        msg = OutboundMessage(channel="failing", chat_id="123", content="test")
        with patch("nanobot.channels.manager.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await mgr._send_with_retry(ch_fail, msg)
        assert fail_calls == expected_calls, f"max_retries={max_retries}"
        assert mock_sleep.call_count == expected_sleeps, f"max_retries={max_retries}"

    class _CancellingChannel(BaseChannel):
        name = "cancelling"
        display_name = "Cancelling"

        async def start(self) -> None:
            pass

        async def stop(self) -> None:
            pass

        async def send(self, msg: OutboundMessage) -> None:
            raise asyncio.CancelledError("simulated cancellation")

    mgr, cfg = _make_bare_manager(send_max_retries=3)
    ch_cancel = _CancellingChannel(cfg, mgr.bus)
    mgr.channels = {"cancelling": ch_cancel}
    with pytest.raises(asyncio.CancelledError):
        await mgr._send_with_retry(
            ch_cancel,
            OutboundMessage(channel="cancelling", chat_id="123", content="test"),
        )

    sleep_cancel_calls = 0

    class _FailThenCancelChannel(BaseChannel):
        name = "failing"
        display_name = "Failing"

        async def start(self) -> None:
            pass

        async def stop(self) -> None:
            pass

        async def send(self, msg: OutboundMessage) -> None:
            nonlocal sleep_cancel_calls
            sleep_cancel_calls += 1
            raise RuntimeError("simulated failure")

    mgr, cfg = _make_bare_manager(send_max_retries=3)
    ch_sleep_cancel = _FailThenCancelChannel(cfg, mgr.bus)
    mgr.channels = {"failing": ch_sleep_cancel}

    async def cancel_during_sleep(_):
        raise asyncio.CancelledError("cancelled during sleep")

    with patch("nanobot.channels.manager.asyncio.sleep", side_effect=cancel_during_sleep):
        with pytest.raises(asyncio.CancelledError):
            await mgr._send_with_retry(
                ch_sleep_cancel,
                OutboundMessage(channel="failing", chat_id="123", content="test"),
            )
    assert sleep_cancel_calls == 1


@pytest.mark.asyncio
async def test_send_with_retry_streaming_deltas_and_streamed_skip():
    delta_calls: list[tuple[str, str, str | None, bool, bool, bool]] = []
    send_called = False
    send_delta_called = False

    class _StreamingChannel(BaseChannel):
        name = "streaming"
        display_name = "Streaming"

        async def start(self) -> None:
            pass

        async def stop(self) -> None:
            pass

        async def send(self, msg: OutboundMessage) -> None:
            nonlocal send_called
            send_called = True

        async def send_delta(
            self,
            chat_id: str,
            delta: str,
            metadata: dict | None = None,
            *,
            stream_id: str | None = None,
            stream_end: bool = False,
            resuming: bool = False,
            merge_next: bool = False,
        ) -> None:
            nonlocal send_delta_called
            send_delta_called = True
            delta_calls.append((chat_id, delta, stream_id, stream_end, resuming, merge_next))

    mgr, cfg = _make_bare_manager(send_max_retries=3)
    ch = _StreamingChannel(cfg, mgr.bus)
    mgr.channels = {"streaming": ch}

    delta_msg = outbound_message_for_event(
        channel="streaming",
        chat_id="123",
        event=StreamDeltaEvent(content="test delta", stream_id="s1"),
    )
    end_msg = outbound_message_for_event(
        channel="streaming",
        chat_id="123",
        event=StreamEndEvent(
            content="",
            stream_id="s1",
            resuming=True,
            merge_next=True,
        ),
    )
    await mgr._send_with_retry(ch, delta_msg)
    await mgr._send_with_retry(ch, end_msg)
    assert delta_calls == [
        ("123", "test delta", "s1", False, False, False),
        ("123", "", "s1", True, True, True),
    ]

    send_called = False
    send_delta_called = False
    streamed_msg = outbound_message_for_event(
        channel="streaming",
        chat_id="123",
        event=StreamedResponseEvent(),
        content="test",
    )
    await mgr._send_with_retry(ch, streamed_msg)
    assert send_called is False
    assert send_delta_called is False


def test_outbound_duplicate_suppression_scoping_and_lru_bound() -> None:
    mgr, _ = _make_bare_manager(send_max_retries=3)
    mgr._origin_reply_fingerprints = OrderedDict()

    first = OutboundMessage(
        channel="feishu",
        chat_id="chat123",
        content="Done",
        metadata={"message_id": "msg-1"},
    )
    duplicate = OutboundMessage(
        channel="feishu",
        chat_id="chat123",
        content="  Done  ",
        metadata={"origin_message_id": "msg-1"},
    )
    separate_turn = OutboundMessage(
        channel="feishu",
        chat_id="chat123",
        content="Done",
        metadata={"message_id": "msg-2"},
    )
    new_origin_content = OutboundMessage(
        channel="feishu",
        chat_id="chat123",
        content="Done with extra details",
        metadata={"origin_message_id": "msg-1"},
    )

    assert mgr._should_suppress_outbound(first) is False
    assert mgr._should_suppress_outbound(duplicate) is True
    assert mgr._should_suppress_outbound(separate_turn) is False
    assert mgr._should_suppress_outbound(new_origin_content) is False

    bounded_mgr = ChannelManager.__new__(ChannelManager)
    bounded_mgr._origin_reply_fingerprints = OrderedDict()

    for index in range(ORIGIN_REPLY_FINGERPRINTS_MAX_SIZE):
        msg = OutboundMessage(
            channel="feishu",
            chat_id="chat123",
            content="Done",
            metadata={"message_id": f"msg-{index}"},
        )
        assert bounded_mgr._should_suppress_outbound(msg) is False

    duplicate_zero = OutboundMessage(
        channel="feishu",
        chat_id="chat123",
        content="Done",
        metadata={"origin_message_id": "msg-0"},
    )
    newest = OutboundMessage(
        channel="feishu",
        chat_id="chat123",
        content="Done",
        metadata={"message_id": f"msg-{ORIGIN_REPLY_FINGERPRINTS_MAX_SIZE}"},
    )

    assert bounded_mgr._should_suppress_outbound(duplicate_zero) is True
    assert bounded_mgr._should_suppress_outbound(newest) is False
    assert len(bounded_mgr._origin_reply_fingerprints) == ORIGIN_REPLY_FINGERPRINTS_MAX_SIZE
    assert ("feishu", "chat123", "msg-0") in bounded_mgr._origin_reply_fingerprints
    assert ("feishu", "chat123", "msg-1") not in bounded_mgr._origin_reply_fingerprints


def test_channel_manager_validate_allow_from_variants():
    class _NoAllowFromChannel(BaseChannel):
        name = "noallow"
        display_name = "No Allow"

        async def start(self) -> None:
            pass

        async def stop(self) -> None:
            pass

        async def send(self, msg: OutboundMessage) -> None:
            pass

    for allow_from in ([], ["*"]):
        mgr, cfg = _make_bare_manager()
        mgr.channels = {"test": _ChannelWithAllowFrom(cfg, None, allow_from)}
        mgr._validate_allow_from()
        assert list(mgr.channels) == ["test"]
        assert mgr.channels["test"].config.allow_from == allow_from

    mgr, _ = _make_bare_manager()
    mgr.channels = {"test": _ChannelWithAllowFrom({"enabled": True}, None, [])}
    mgr._validate_allow_from()
    assert list(mgr.channels) == ["test"]
    assert mgr.channels["test"].config["allow_from"] == []

    mgr, _ = _make_bare_manager()
    mgr.channels = {"test": _NoAllowFromChannel({"enabled": True}, None)}
    mgr._validate_allow_from()
    assert list(mgr.channels) == ["test"]
    assert "allow_from" not in mgr.channels["test"].config


def test_channel_manager_inspection_accessors():
    mgr, cfg = _make_bare_manager()
    telegram = _StartableChannel(cfg, mgr.bus)
    slack = _StartableChannel(cfg, mgr.bus)
    mgr.channels = {"telegram": telegram, "slack": slack}

    assert mgr.get_channel("telegram") is telegram
    assert mgr.get_channel("nonexistent") is None

    status = mgr.get_status()
    assert status["telegram"]["enabled"] is True
    assert status["telegram"]["running"] is False

    enabled = mgr.enabled_channels
    assert "telegram" in enabled
    assert "slack" in enabled
    assert len(enabled) == 2


@pytest.mark.asyncio
async def test_channel_manager_start_and_stop_lifecycle_handling():
    def _new_manager():
        fake_config = SimpleNamespace(
            channels=ChannelsConfig(),
            providers=SimpleNamespace(groq=SimpleNamespace(api_key="")),
        )
        mgr = ChannelManager(
            Config.model_validate({"channels": {"websocket": {"enabled": False}}}),
            MessageBus(),
        )
        mgr.config = fake_config
        mgr._channel_tasks = {}
        mgr._outbound_tasks = {}
        mgr._stopping_channels = set()
        mgr._dispatch_task = None
        return mgr, fake_config

    mgr, cfg = _new_manager()
    ch = _StartableChannel(cfg, mgr.bus)
    mgr.channels = {"startable": ch}

    async def dummy_task():
        while True:
            await asyncio.sleep(1)

    dispatch_task = asyncio.create_task(dummy_task())
    mgr._dispatch_task = dispatch_task
    await mgr.stop_all()
    assert dispatch_task.cancelled()
    assert ch.stopped is True

    class _FailingStartChannel(BaseChannel):
        name = "failing"
        display_name = "Failing"

        async def start(self) -> None:
            raise RuntimeError("connection failed")

        async def stop(self) -> None:
            pass

        async def send(self, msg: OutboundMessage) -> None:
            pass

    bare_mgr, bare_cfg = _make_bare_manager()
    await bare_mgr._start_channel("failing", _FailingStartChannel(bare_cfg, bare_mgr.bus))
    assert bare_mgr.channels == {}
    assert bare_mgr._dispatch_task is None

    class _StopFailingChannel(BaseChannel):
        name = "stopfailing"
        display_name = "Stop Failing"

        async def start(self) -> None:
            pass

        async def stop(self) -> None:
            raise RuntimeError("stop failed")

        async def send(self, msg: OutboundMessage) -> None:
            pass

    mgr, cfg = _new_manager()
    mgr.channels = {"stopfailing": _StopFailingChannel(cfg, mgr.bus)}
    await mgr.stop_all()
    assert list(mgr.channels) == ["stopfailing"]
    assert mgr._dispatch_task is None

    class _StopCancelledChannel(BaseChannel):
        name = "stopcancelled"
        display_name = "Stop Cancelled"

        async def start(self) -> None:
            pass

        async def stop(self) -> None:
            raise asyncio.CancelledError("server task cancelled")

        async def send(self, msg: OutboundMessage) -> None:
            pass

    mgr, cfg = _new_manager()
    next_channel = _StartableChannel(cfg, mgr.bus)
    mgr.channels = {
        "stopcancelled": _StopCancelledChannel(cfg, mgr.bus),
        "next": next_channel,
    }
    await mgr.stop_all()
    assert next_channel.stopped is True

    mgr, _ = _new_manager()
    mgr.channels = {}
    await mgr.start_all()
    assert mgr._dispatch_task is None

    mgr, cfg = _new_manager()
    mgr.channels = {"startable": _StartableChannel(cfg, mgr.bus)}

    async def cancel_after_start():
        await asyncio.sleep(0.01)
        if mgr._dispatch_task:
            mgr._dispatch_task.cancel()

    cancel_task = asyncio.create_task(cancel_after_start())
    try:
        await mgr.start_all()
    except asyncio.CancelledError:
        pass
    finally:
        cancel_task.cancel()
        try:
            await cancel_task
        except asyncio.CancelledError:
            pass
    assert mgr._dispatch_task is not None


@pytest.mark.asyncio
async def test_channel_manager_restart_notice_delivery_and_retries():
    mgr, cfg = _make_bare_manager()
    channel = _StartableChannel(cfg, mgr.bus)
    mgr.channels = {"feishu": channel}
    mgr._send_with_retry = AsyncMock()

    notice = RestartNotice(channel="feishu", chat_id="oc_123", started_at_raw="100.0")
    with patch("nanobot.channels.manager.consume_restart_notice_from_env", return_value=notice):
        task = mgr._notify_restart_done_if_needed()

    await asyncio.sleep(0)
    mgr._send_with_retry.assert_not_awaited()

    channel._running = True
    assert task is not None
    await asyncio.wait_for(task, timeout=1.0)

    mgr._send_with_retry.assert_awaited_once()
    sent_channel, sent_msg = mgr._send_with_retry.await_args.args
    assert sent_channel is channel
    assert sent_msg.channel == "feishu"
    assert sent_msg.chat_id == "oc_123"
    assert sent_msg.event.command == "/restart"
    assert sent_msg.content == ""

    mgr, cfg = _make_bare_manager()
    ws_channel = _StartableChannel(cfg, mgr.bus)
    ws_channel._running = True
    mgr.channels = {"websocket": ws_channel}
    mgr._send_with_retry = AsyncMock()

    await mgr._send_restart_notice_when_started(
        RestartNotice(channel="websocket", chat_id="chat", started_at_raw="100.0")
    )
    mgr._send_with_retry.assert_not_awaited()

    class _EventuallyDeliverableChannel(_StartableChannel):
        def __init__(self, config, bus):
            super().__init__(config, bus)
            self.attempts = 0
            self.sent: OutboundMessage | None = None

        async def send(self, msg: OutboundMessage) -> None:
            self.attempts += 1
            if self.attempts == 1:
                raise RuntimeError("transport not ready")
            self.sent = msg

    mgr, cfg = _make_bare_manager(send_max_retries=1)
    discord_channel = _EventuallyDeliverableChannel(cfg, mgr.bus)
    discord_channel._running = True
    mgr.channels = {"discord": discord_channel}

    with patch("nanobot.channels.manager._SEND_RETRY_DELAYS", (0,)):
        async with asyncio.timeout(3):
            await mgr._send_restart_notice_when_started(
                RestartNotice(channel="discord", chat_id="123", started_at_raw="")
            )

    assert discord_channel.attempts == 2
    assert discord_channel.sent is not None
    assert discord_channel.sent.content == "Restart completed."
