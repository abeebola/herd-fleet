# AGENTS.md

Path convention: use repo-relative paths in docs and code comments
(e.g. `docs/telegram.md`, never an absolute local path).

Write home directories as `~` or `$HOME`, never a hardcoded
absolute home-directory path.

Run the suite with `/opt/anaconda3/bin/pytest tests/ -q`
(never bare `pytest`).

The orchestrator doctrine lives in `skills/herdr-fleet/SKILL.md`.
