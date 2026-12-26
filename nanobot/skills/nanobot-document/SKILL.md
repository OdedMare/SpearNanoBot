---
name: nanobot-document
description: "Answer nanobot usage, configuration, and troubleshooting questions from its bundled documentation."
---

# nanobot Documentation

Use the documentation in `references/` beside this skill. It ships with the installed version of nanobot. Load only the material needed for the user's question.

| Topic | Entry point |
|---|---|
| Setup in a closed network | [Installation](references/closed-network-install.md) |
| Setup without an `.exe` | [Installation from Python packages](references/install-without-exe.md) |
| Other setup | [Quick start](references/quick-start.md) |
| WebUI | [WebUI](references/webui.md) |
| Provider setup | [Provider cookbook](references/provider-cookbook.md) |
| Provider/model behavior | [Providers](references/providers.md) |
| Exact fields and defaults | [Configuration](references/configuration.md) |
| Integrations | [Task guides](references/guides/README.md) |
| Errors | [Troubleshooting](references/troubleshooting.md) |
| Other topics | [Documentation index](references/README.md) |

Prefer documented WebUI steps when the setting has a graphical control, unless headless or config-file setup is requested. Configuration examples are partial snippets to merge unless stated otherwise.

This is the closed-network edition. It has only the WebUI and CLI, and reaches only the servers its owner configured. The references also describe features that are **not included**: chat apps, cloud providers, web search and fetch, image generation, voice, CLI apps, the public skill marketplace and online updates. Do not suggest them. Start with [Installation in a closed network](references/closed-network-install.md) for the model server, SkillHub, internal MCP servers and shell commands.

Links leaving `references/` refer to repository files or public sites that may not be reachable.
