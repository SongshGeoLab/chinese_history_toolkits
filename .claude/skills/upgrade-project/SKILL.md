---
name: upgrade-project
description: Idempotently re-sync this project with newer versions of SongshGeo/Python-Project-Template — pull in missing .claude scaffolding, memory-bank conventions, and tooling changes without touching already-configured metadata or the domain code. Safe to run repeatedly.
---

# upgrade-project

Bring this repository up to date with a newer release of
[SongshGeo/Python-Project-Template](https://github.com/SongshGeo/Python-Project-Template).
This skill is **idempotent**: every step checks current state first and skips
what already exists, so it is safe to run more than once.

> This repo completed the v1.6.0 migration (Claude Code workflow, `memory-bank/`,
> uv + hatchling). Use this skill for *future* template releases.

## 1. Detect current state

Clone the template somewhere temporary and diff it against this repo. Report what
you find before changing anything:

- What is the template's latest release, and what changed since v1.6.0?
  (`CHANGELOG.md` in the template is the fastest read.)
- Does `memory-bank/` exist and hold real content? (It does — do not overwrite.)
- Do `CLAUDE.md` and `.claude/skills/` exist? Which skills are missing?
- Has the template's tooling drifted from ours (pre-commit revs, workflows,
  makefile)?

## 2. Add missing scaffolding

For each item, create it only if absent; otherwise show a diff and let the user
decide. **Adapt template content to this repo — never paste it verbatim**: the
distribution name is `chinese_history_toolkits` but the import package is
`chhiskit`, and tests rely on `pythonpath = ["src"]` rather than an editable
install.

## 3. Respect the deliberate deviations

`memory-bank/progress.md` lists where this repo **intentionally** differs from
the template. Re-read that section before "fixing" anything that looks like
drift. As of the v1.6.0 alignment:

- Docs use a single `mkdocs.yml` + `mkdocs-static-i18n`, **not** the template's
  `mkdocs.en.yml` / `mkdocs.zh.yml` pair.
- The `setup-project` skill is deliberately **not** installed — this project is
  long since configured.
- This repo has a pytest CI matrix (`tests.yml`) that the template lacks.

## 4. Do NOT touch configured metadata or domain code

- `pyproject.toml` name/description, `README*.md`, `CHANGELOG.md` are configured
  and owned by this project (CHANGELOG by release-please). Leave them alone.
- Never touch `src/chhiskit/**`, `scripts/dynasties/**`, or
  `tests/test_dynasties.py` as part of a template sync.

## 5. Optional: install external skills

```bash
npx skills@latest add SongshGeo/skills
```

Point the user at `.claude/recommended-skills.md` for the recommended set.

## 6. Report

Print a concise report: **done**, **skipped (already present)**, and **needs
manual review**. End by reminding the user to read `CLAUDE.md` and the memory
bank.
