from __future__ import annotations

import io
import json
import threading
import zipfile
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from nanobot.agent.skills import SkillsLoader
from nanobot.config.loader import load_config, save_config
from nanobot.config.schema import Config
from nanobot.webui.skillhub import (
    SkillHubError,
    browse_hub_skills,
    hub_settings_payload,
    install_hub_skill,
    update_hub_settings,
)

SKILL = "---\nname: x\ndescription: from the hub\n---\nbody\n"


def _zip(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


class Hub:
    """The parts of SkillHub's ClawHub-compatible API that nanobot uses, under a sub-path."""

    def __init__(self) -> None:
        self.packages: dict[str, bytes] = {}
        self.blocked: set[str] = set()
        self.token = ""
        self.requests: list[tuple[str, str | None]] = []
        self.storage_url = ""

    def answer(self, target: str, auth: str | None) -> tuple[int, dict[str, str], bytes]:
        self.requests.append((target, auth))
        parsed = urlsplit(target)
        query = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        if parsed.path.startswith("/files/"):
            return 200, {}, self.packages[parsed.path.removeprefix("/files/")]
        if self.token and auth != f"Bearer {self.token}":
            return 401, {}, b"{}"
        path = parsed.path.removeprefix("/hub/api/v1/")

        def item(slug: str) -> dict[str, Any]:
            return {"slug": slug, "displayName": slug.title(), "summary": "s"}

        def ok(value: Any) -> tuple[int, dict[str, str], bytes]:
            return 200, {"Content-Type": "application/json"}, json.dumps(value).encode()

        if path == "skills":
            return ok({"items": [{**item(s), "latestVersion": {"version": "1.0.0"}} for s in self.packages]})
        if path == "search":
            return ok({"results": [{**item(s), "version": "1.0.0"} for s in self.packages if query["q"] in s]})
        if path.startswith("skills/"):
            slug = path.removeprefix("skills/")
            return ok({
                "skill": item(slug), "latestVersion": {"version": "1.0.0"},
                "moderation": {"isMalwareBlocked": slug in self.blocked},
            })
        if path == "download":
            return 302, {"Location": f"{self.storage_url}/files/{query['slug']}"}, b""
        return 404, {}, b"{}"


@pytest.fixture
def hub() -> Iterator[tuple[Hub, str]]:
    state = Hub()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            status, headers, body = state.answer(self.path, self.headers.get("Authorization"))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    # A different host name, so the download crosses origins as object storage does.
    state.storage_url = f"http://localhost:{server.server_port}"
    yield state, f"http://127.0.0.1:{server.server_port}/hub"
    server.shutdown()
    thread.join()
    server.server_close()


@pytest.fixture
def config_path(tmp_path: Path) -> Path:
    path = tmp_path / "config.json"
    save_config(Config(), path)
    return path


def test_settings_validate_address_and_never_return_or_misdirect_the_token(config_path: Path) -> None:
    for bad in ("ftp://hub", "hub.local", "https://user:pw@hub.local", "https://hub.local/?a=1", "https://hub:bad"):
        with pytest.raises(SkillHubError):
            update_hub_settings(config_path, url=bad, token=None)
    assert update_hub_settings(config_path, url=" https://hub.local/ ", token=" secret ") == {
        "url": "https://hub.local", "token_set": True,
    }
    update_hub_settings(config_path, url="https://hub.local/sub", token=None)
    assert load_config(config_path).tools.skillhub.token == "secret"
    update_hub_settings(config_path, url="https://other.local", token=None)
    assert hub_settings_payload(config_path) == {"url": "https://other.local", "token_set": False}


async def test_browse_and_install(hub: tuple[Hub, str], config_path: Path, tmp_path: Path) -> None:
    state, url = hub
    workspace = tmp_path / "workspace"
    state.token = "secret"
    state.packages = {
        "alpha": _zip({"SKILL.md": SKILL, "scripts/run.py": "print(1)"}),
        "team--beta": _zip({"beta/SKILL.md": SKILL}),
        "pdf": _zip({"SKILL.md": SKILL}),
        "../escape": b"",
    }
    with pytest.raises(SkillHubError, match="No SkillHub address"):
        await browse_hub_skills("", workspace, config_path)
    update_hub_settings(config_path, url=url, token="wrong")
    with pytest.raises(SkillHubError, match="token"):
        await browse_hub_skills("", workspace, config_path)
    update_hub_settings(config_path, url=url, token="secret")

    listed = await browse_hub_skills("", workspace, config_path)
    assert {row["slug"]: row["status"] for row in listed["skills"]} == {
        "alpha": "available", "team--beta": "available", "pdf": "conflict",
    }
    assert [row["slug"] for row in (await browse_hub_skills("bet", workspace, config_path))["skills"]] == ["team--beta"]

    for slug in ("alpha", "team--beta"):
        assert (await install_hub_skill(slug, workspace, config_path))["installed"]
    assert (workspace / "skills/alpha/scripts/run.py").is_file()
    assert "from the hub" in SkillsLoader(workspace).build_skills_summary()
    assert (await install_hub_skill("alpha", workspace, config_path))["already_installed"]
    with pytest.raises(SkillHubError, match="already exists"):
        await install_hub_skill("pdf", workspace, config_path)
    # The token goes to the hub only, never to the storage host it redirects to.
    assert all((auth is None) == target.startswith("/files/") for target, auth in state.requests[-6:])
    assert any(target.startswith("/files/") for target, _ in state.requests)


@pytest.mark.parametrize("files", [{"README.md": "x"}, {"SKILL.md": SKILL, "../evil": "x"}, {"SKILL.md": SKILL, "C:/evil": "x"}])
async def test_bad_packages_leave_nothing_behind(
    files: dict[str, str], hub: tuple[Hub, str], config_path: Path, tmp_path: Path,
) -> None:
    state, url = hub
    state.packages = {"bad": _zip(files), "broken": b"not a zip", "blocked": _zip({"SKILL.md": SKILL})}
    state.blocked = {"blocked"}
    update_hub_settings(config_path, url=url, token=None)
    for slug in ("bad", "broken", "blocked", "../x"):
        with pytest.raises(SkillHubError):
            await install_hub_skill(slug, tmp_path / "workspace", config_path)
    assert list((tmp_path / "workspace/skills").iterdir()) == []


async def test_unreachable_server_is_reported(config_path: Path, tmp_path: Path) -> None:
    update_hub_settings(config_path, url="http://127.0.0.1:1", token=None)
    with pytest.raises(SkillHubError, match="Could not reach"):
        await browse_hub_skills("", tmp_path, config_path)
