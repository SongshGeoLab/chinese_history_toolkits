---
name: quality-check
description: Run the project's full quality gate — pytest, pre-commit (black/ruff/isort/flake8/mypy), interrogate docstring coverage, and optionally the tox matrix — then summarize failures with fixes. Use before committing, before opening a PR, or when the user asks to check code quality.
---

# quality-check

Run the repository's quality gate and report results clearly. uv is required.

## Steps

1. **Tests**
   ```bash
   make test          # == uv run pytest
   ```
2. **Pre-commit hooks** (black, ruff, isort, flake8, mypy, interrogate,
   nbstripout, file fixers):
   ```bash
   uv run pre-commit run --all-files
   ```
3. **Docstring coverage** (if you want it standalone):
   ```bash
   uv run interrogate -v
   ```
4. **Optional — multi-version matrix** (only if asked; it is slow):
   ```bash
   make tox           # Python 3.10–3.13
   ```

## Known reds in this repo

These are pre-existing and **not caused by your change** — report them as such
rather than "fixing" them by weakening a gate:

- `interrogate` counts the empty `tests/conftest.py` and `tests/helper.py`, which
  can drag docstring coverage toward the `--fail-under=80` line. The core module
  `src/chhiskit/core/dynasties.py` is at 100%.
- `nbstripout` may normalize `playground.ipynb` on first run.

## Reporting

- Summarize each stage as pass/fail.
- For failures, quote the relevant output and propose the concrete fix; offer to
  apply it.
- Do not mark the work "done" while any stage is red. Never raise a threshold or
  add an ignore to turn a gate green — fix the code or report the failure.
