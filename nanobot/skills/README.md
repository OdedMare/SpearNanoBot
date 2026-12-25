# nanobot Skills

This directory contains built-in skills that extend nanobot's capabilities.

## Skill Format

Each skill is a directory containing a `SKILL.md` file with:
- YAML frontmatter (name, description, metadata)
- Markdown instructions for the agent

## Attribution

These skills are adapted from [OpenClaw](https://github.com/openclaw/openclaw)'s skill system. The skill format and metadata structure follow OpenClaw's conventions to maintain compatibility.

## Bundled third-party skills

Copied into this repository so they work without internet access. Each directory carries its own `LICENSE.txt`.

| Skill | Source | Commit | License | Changes |
| --- | --- | --- | --- | --- |
| `ask-matt` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `brainstorming` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `claude-handoff` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `code-review` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `codebase-design` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `diagnosing-bugs` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `diagnosing-superpowers` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `dispatching-parallel-agents` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `docx` | [anthropics/skills](https://github.com/anthropics/skills) | `719bc4d77075` | Apache-2.0 | added the offline note |
| `domain-modeling` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `ea` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `executing-plans` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `finishing-a-development-branch` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `frontend-design` | [anthropics/skills](https://github.com/anthropics/skills) | `719bc4d77075` | Apache-2.0 | — |
| `git-guardrails-claude-code` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `grill-me` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `grill-with-docs` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `grilling` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `handoff` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `implement-spec` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `implement` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `improve-codebase-architecture` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `internal-comms` | [anthropics/skills](https://github.com/anthropics/skills) | `719bc4d77075` | Apache-2.0 | — |
| `loop-me` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `mcp-builder` | [anthropics/skills](https://github.com/anthropics/skills) | `719bc4d77075` | Apache-2.0 | added the offline note |
| `migrate-to-shoehorn` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `pdf` | [anthropics/skills](https://github.com/anthropics/skills) | `719bc4d77075` | Apache-2.0 | added the offline note |
| `perfect-docs` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `pptx` | [anthropics/skills](https://github.com/anthropics/skills) | `719bc4d77075` | Apache-2.0 | added the offline note |
| `pr` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `prototype` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `receiving-code-review` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `requesting-code-review` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `research` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `retro` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `scaffold-exercises` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `security-best-practices` | [openai/skills](https://github.com/openai/skills) | `49f948faa925` | Apache-2.0 | — |
| `security-threat-model` | [openai/skills](https://github.com/openai/skills) | `49f948faa925` | Apache-2.0 | — |
| `setup-matt-pocock-skills` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `setup-ts-deep-modules` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `software-factory` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `subagent-driven-development` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `systematic-debugging` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `tdd` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `teach` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `test-driven-development` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `theme-factory` | [anthropics/skills](https://github.com/anthropics/skills) | `719bc4d77075` | Apache-2.0 | — |
| `to-questionnaire` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `to-spec` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `to-tickets` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `triage` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `using-git-worktrees` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `using-superpowers` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `verification-before-completion` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `wait-what` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `wayfinder` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `wizard` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `writing-beats` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `writing-for-agents` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `writing-fragments` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `writing-plans` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `writing-shape` | [mattpocock/skills](https://github.com/mattpocock/skills) | `688f28b1fffc` | MIT | — |
| `writing-skills` | [obra/superpowers](https://github.com/obra/superpowers) | `522986dabe61` | MIT | — |
| `xlsx` | [anthropics/skills](https://github.com/anthropics/skills) | `719bc4d77075` | Apache-2.0 | added the offline note |
