# AGENTS.md — BrainMarks (shared, tracked)

## Contract
- Active spec: `<wiki>/projects/BrainMarks/idea/final_spec-v2.md`
  (final_spec-v1.md and initial_spec.md are frozen history — never edit.)
  `<wiki>` = your Obsidian vault path, machine-specific — ask the user if unsure.

## Git
- main is the stable trunk — never commit to it directly.
- One branch per ticket: `feat/<ticket-slug>` off main.
  Implement → code-review → push → PR → merge to main.
- Commit messages: short summary, reference the ticket.
