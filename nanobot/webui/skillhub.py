"""Browse and install skills from the organization's own SkillHub server.

Speaks the ClawHub-compatible API that a self-hosted SkillHub exposes under ``/api/v1``.
Only the configured address is contacted; there is no public default.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import ssl
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, cast
from urllib.parse import quote, urlsplit

import httpx
from loguru import logger

from nanobot.agent.skills import SkillsLoader
from nanobot.config.loader import load_config, resolve_config_env_vars, save_config
from nanobot.config.schema import SkillHubConfig
from nanobot.security.workspace_policy import WorkspaceBoundaryError, require_path_within
from nanobot.utils.atomic_file import atomic_write_text

# Team skills are addressed as ``team--skill``.
_SLUG_RE = re.compile(r"^[a-z0-9]+(?:--?[a-z0-9]+)*$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
_MAX_DOWNLOAD_BYTES = 25 * 1024 * 1024
_MAX_UNPACKED_BYTES = 100 * 1024 * 1024
_MAX_FILES = 1_000
_ORIGIN_FILE = ".nanobot-origin.json"


class SkillHubError(Exception):
    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def normalize_hub_url(value: str) -> str:
    url = value.strip().rstrip("/")
    if not url:
        return ""
    try:
        parsed = urlsplit(url)
        valid = (
            parsed.scheme in {"http", "https"} and bool(parsed.hostname)
            and not (parsed.username or parsed.password or parsed.query or parsed.fragment)
        )
        _ = parsed.port
    except ValueError:
        valid = False
    if not valid:
        raise SkillHubError("Enter the SkillHub address, for example https://skillhub.company.local")
    return url


def hub_settings_payload(config_path: Path | None = None) -> dict[str, Any]:
    hub = load_config(config_path).tools.skillhub
    return {"url": hub.url, "token_set": bool(hub.token)}


def update_hub_settings(config_path: Path | None, *, url: str, token: str | None) -> dict[str, Any]:
    config = load_config(config_path)
    hub = config.tools.skillhub
    normalized = normalize_hub_url(url)
    if token is None and urlsplit(normalized)[:2] != urlsplit(hub.url)[:2]:
        token = ""  # Never hand a saved token to a different server.
    hub.url = normalized
    if token is not None:
        hub.token = token.strip()
    save_config(config, config_path)
    return hub_settings_payload(config_path)


def _hub(config_path: Path | None) -> SkillHubConfig:
    hub = load_config(config_path).tools.skillhub
    if not hub.url:
        raise SkillHubError("No SkillHub address is configured", status=409)
    return resolve_config_env_vars(hub, config_path=config_path)


def _client(hub: SkillHubConfig) -> httpx.AsyncClient:
    # The system trust store holds the organization's own certificate authority.
    # httpx drops the Authorization header when a download redirects to another host.
    return httpx.AsyncClient(
        base_url=f"{normalize_hub_url(hub.url)}/api/v1/",
        headers={"Authorization": f"Bearer {hub.token}"} if hub.token else {},
        verify=ssl.create_default_context(),
        timeout=httpx.Timeout(30.0, connect=10.0),
        follow_redirects=True,
        max_redirects=5,
        trust_env=False,
    )


def _failure(exc: Exception) -> SkillHubError:
    logger.warning("SkillHub request failed: {}", type(exc).__name__)
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if code in {401, 403}:
            return SkillHubError("SkillHub refused access. Check the token and its permissions.", status=502)
        return SkillHubError(f"SkillHub answered with an error ({code})", status=502)
    return SkillHubError("Could not reach SkillHub. Check the address and the network.", status=502)


async def _get_json(client: httpx.AsyncClient, path: str, **params: str | int) -> dict[str, Any]:
    response = await client.get(path, params=params or None)
    response.raise_for_status()
    payload = cast(object, response.json())
    if not isinstance(payload, dict):
        raise ValueError("unexpected response")
    return cast(dict[str, Any], payload)


async def browse_hub_skills(query: str, workspace: Path, config_path: Path | None = None) -> dict[str, Any]:
    normalized = " ".join(query.split())[:100]
    hub = _hub(config_path)
    try:
        async with _client(hub) as client:
            if normalized:
                rows: object = (await _get_json(client, "search", q=normalized, limit=50)).get("results")
            else:
                rows = (await _get_json(client, "skills", limit=50)).get("items")
    except (httpx.HTTPError, ValueError) as exc:
        raise _failure(exc) from exc
    installed = _installed_origins(workspace)
    skills: list[dict[str, Any]] = []
    for row in cast(list[object], rows) if isinstance(rows, list) else []:
        if isinstance(row, dict) and (skill := _skill_row(cast(dict[str, Any], row), installed)):
            skills.append(skill)
    return {"query": normalized, "skills": skills}


def _skill_row(row: dict[str, Any], installed: dict[str, bool]) -> dict[str, Any] | None:
    slug = row.get("slug")
    if not isinstance(slug, str) or not _valid_slug(slug):
        return None
    latest = row.get("latestVersion")
    version = cast(dict[str, Any], latest).get("version") if isinstance(latest, dict) else row.get("version")
    name, summary = row.get("displayName"), row.get("summary")
    status = "available"
    if slug in installed:
        status = "installed" if installed[slug] else "conflict"
    return {
        "slug": slug,
        "name": name.strip() if isinstance(name, str) and name.strip() else slug,
        "summary": summary.strip() if isinstance(summary, str) else "",
        "version": version if isinstance(version, str) and _VERSION_RE.fullmatch(version) else "",
        "status": status,
    }


async def install_hub_skill(slug: str, workspace: Path, config_path: Path | None = None) -> dict[str, Any]:
    if not _valid_slug(slug):
        raise SkillHubError("invalid skill name")
    installed = _installed_origins(workspace)
    if slug in installed:
        if installed[slug]:
            return {"installed": True, "already_installed": True, "name": slug}
        raise SkillHubError("a skill with this name already exists", status=409)
    hub = _hub(config_path)
    target = _install_target(workspace, slug)
    try:
        async with _client(hub) as client:
            detail = await _get_json(client, f"skills/{quote(slug, safe='')}")
            moderation = detail.get("moderation")
            if isinstance(moderation, dict) and cast(dict[str, Any], moderation).get("isMalwareBlocked") is True:
                raise SkillHubError("SkillHub blocked this skill as unsafe", status=403)
            latest = detail.get("latestVersion")
            version = cast(dict[str, Any], latest).get("version") if isinstance(latest, dict) else None
            if not isinstance(version, str) or not _VERSION_RE.fullmatch(version):
                raise SkillHubError("This skill has no published version", status=404)
            with tempfile.TemporaryDirectory(prefix=".skillhub-install-", dir=target.parent) as temporary:
                archive, stage = Path(temporary) / "skill.zip", Path(temporary) / "stage"
                await _download(client, slug, version, archive)
                _extract(archive, stage)
                atomic_write_text(stage / _ORIGIN_FILE, json.dumps({
                    "provider": "skillhub", "source": hub.url, "skill_id": slug, "version": version,
                }))
                if os.path.lexists(target):
                    raise SkillHubError("a skill with this name already exists", status=409)
                stage.rename(target)
    except zipfile.BadZipFile as exc:
        raise SkillHubError("SkillHub returned a damaged package", status=502) from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise _failure(exc) from exc
    return {"installed": True, "already_installed": False, "name": slug, "version": version}


async def _download(client: httpx.AsyncClient, slug: str, version: str, destination: Path) -> None:
    received = 0
    async with client.stream("GET", "download", params={"slug": slug, "version": version}) as response:
        response.raise_for_status()
        with destination.open("wb") as output:
            async for chunk in response.aiter_bytes():
                received += len(chunk)
                if received > _MAX_DOWNLOAD_BYTES:
                    raise SkillHubError("The skill package is too large", status=413)
                output.write(chunk)


def _extract(archive_path: Path, destination: Path) -> None:
    with zipfile.ZipFile(archive_path) as archive:
        entries: dict[PurePosixPath, zipfile.ZipInfo] = {}
        unpacked = 0
        for info in archive.infolist():
            path = PurePosixPath(info.filename.replace("\\", "/"))
            kind = stat.S_IFMT(info.external_attr >> 16)
            if (
                not path.parts or path.is_absolute() or ".." in path.parts or "\x00" in info.filename
                or any(":" in part for part in path.parts) or kind not in {0, stat.S_IFREG, stat.S_IFDIR}
            ):
                raise SkillHubError("The skill package contains an unsafe path", status=422)
            if info.is_dir() or "__MACOSX" in path.parts:
                continue
            if path in entries:
                raise SkillHubError("The skill package contains a duplicate path", status=422)
            unpacked += info.file_size
            if len(entries) >= _MAX_FILES or unpacked > _MAX_UNPACKED_BYTES:
                raise SkillHubError("The skill package is too large", status=413)
            entries[path] = info
        # Some publishers wrap the skill in one top-level folder.
        roots = {path.parts[0] for path in entries}
        if PurePosixPath("SKILL.md") not in entries and len(roots) == 1:
            entries = {PurePosixPath(*path.parts[1:]): info for path, info in entries.items() if len(path.parts) > 1}
        if PurePosixPath("SKILL.md") not in entries:
            raise SkillHubError("The skill package has no SKILL.md", status=422)
        destination.mkdir()
        for path, info in entries.items():
            target = destination.joinpath(*path.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)


def _valid_slug(value: str) -> bool:
    return len(value) <= 128 and _SLUG_RE.fullmatch(value) is not None


def _installed_origins(workspace: Path) -> dict[str, bool]:
    """Map each installed skill name to whether it came from SkillHub."""
    installed: dict[str, bool] = {}
    for entry in SkillsLoader(workspace, installed_only=True).list_skills(filter_unavailable=False):
        installed[entry["name"]] = False
        if entry["source"] != "workspace":
            continue
        try:
            receipt = require_path_within(
                Path(entry["path"]).parent / _ORIGIN_FILE, workspace.expanduser().resolve(),
            )
            with receipt.open(encoding="utf-8") as handle:
                raw: object = json.loads(handle.read(4097))
        except (OSError, ValueError, WorkspaceBoundaryError):
            continue
        installed[entry["name"]] = (
            isinstance(raw, dict) and cast(dict[str, object], raw).get("provider") == "skillhub"
        )
    return installed


def _install_target(workspace: Path, slug: str) -> Path:
    root = workspace.expanduser().resolve()
    try:
        skills = require_path_within(root / "skills", root)
    except WorkspaceBoundaryError as exc:
        raise SkillHubError("the skills folder must stay inside the workspace", status=403) from exc
    skills.mkdir(parents=True, exist_ok=True)
    target = skills / slug
    if os.path.lexists(target):
        raise SkillHubError("a skill with this name already exists", status=409)
    return target
