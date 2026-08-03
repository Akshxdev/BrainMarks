# AGENTS.md — BrainMarks (shared, tracked)

## Contract
- Active spec: `<wiki>/projects/BrainMarks/idea/final_spec-v4.md`
  (final_spec-v2.md, final_spec-v1.md, initial_spec.md are frozen history — never edit.)
  `<wiki>` = your Obsidian vault path, machine-specific — ask the user if unsure.

## Vault access
- Read the vault freely; never edit it without the user's prior approval.
- Edit scope in the vault is limited to `<wiki>/projects/` only — nothing outside it.

## Git
- main is the stable trunk — never commit to it directly.
- One branch per ticket: `feat/<ticket-slug>` off main.
  Implement → code-review → push → PR → merge to main → delete the branch
  (local and remote).
- Commit messages: short summary, reference the ticket.
- Keep .gitignore current as the project grows: ignore build artifacts,
  virtualenvs, node_modules, caches, and machine-specific/local config —
  never commit generated or local-only files. Check `git status` before committing.

## Integration
- Frontend ↔ backend contract: every endpoint must have a UI consumer (webapp or
  extension) or be documented API-only; every UI action must call a real endpoint.
  The surface-coverage matrix lives in the vault: projects/BrainMarks/technical/api.md
  (§Surface Coverage) — update it when you add either side.

## Agent skills

### Issue tracker

GitHub Issues — issues live on GitHub (uses `gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Canonical 5-role triage label vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`CONTEXT.md` + `docs/adr/` at repo root). See `docs/agents/domain.md`.
