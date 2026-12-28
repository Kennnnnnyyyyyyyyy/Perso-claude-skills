# Perso-claude-skills

Personal Claude Code skills.

## athena-strategy

Manually activated engineering workflow (`/athena-strategy`): specialist agents, Opus review checkpoints, worktree isolation and quality gates.

Install:

1. Copy `athena-strategy/skills`, `athena-strategy/agents` and `athena-strategy/hooks` into `~/.claude/`.
2. Merge `athena-strategy/settings.snippet.json` into `~/.claude/settings.json`, replacing `<HOME>` with the absolute path of your home directory.
3. Python must be on `PATH` (the guard hook uses it).
