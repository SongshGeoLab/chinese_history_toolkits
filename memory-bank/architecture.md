<!--
Purpose:
- Record the project's high-level architecture (modules, boundaries, and key flows) as a quick reference.

Audience:
- Contributors and reviewers who need context before making changes.

Usage:
- Update this file when architectural decisions or major module interactions change.
-->

# Architecture

## Three-stage pipeline

```
data.library.sh.cn  (上海图书馆开放数据平台)
        │
        ▼  scripts/dynasties/scrape_dynasty.py
        │
   data/dynasties/dynasties.json          (raw RDF/JSON, 879 URIs)
   data/dynasties/dynasty_temporal.csv    (flattened, 879 rows)
        │
        ▼  scripts/dynasties/validate_dynasties.py
        │
   data/dynasties/dynasty_issues.csv      (189 flagged rows, 6 categories)
        │
        ▼  scripts/dynasties/clean_dynasties.py
        │   - drops 7 F1 truncated dups
        │   - merges 36→18 F2 split-spans
        │   - hand-fills 4 of 5 E missing-end rows
        │   - adds dynasty_id (disambiguates 夏 vs 夏(窦建德) ...)
        │   - emits one warnings.warn(RawDataModifiedWarning) per change
        │
   data/dynasties/dynasty_clean.csv       (854 rows; downstream-authoritative)
   data/dynasties/dynasty_drops.md        (per-row audit with 上图 URI links)
        │
        ▼  src/chhiskit/core/dynasties.py  (runtime)
        │
   get_age_from_cultural_period(cp, level, anno_domini, time_table, aliases, source)
   get_cultural_periods_from_year(year, anno_domini, time_table, source)
```

## Chronology cross-check (dev-only, needs the book)

```
万国鼎《中国历史纪年表》epub   (私人藏书, 不入库; CHHISKIT_WANGUODING_EPUB)
        │
        ▼  scripts/dynasties/parse_wanguoding.py
        │
   data/dynasties/reference_raw/wanguoding_index.csv   (gitignored)
        │
        ▼  scripts/dynasties/crosscheck_chronology.py   (+ dynasty_clean.csv)
        │
   data/dynasties/chronology_crosscheck.md             (committed; 派生结论)
   src/chhiskit/data/chronology/wanguoding.csv         (committed; 打包)
```

The overlay is **committed**, so a clone without the book still builds the wheel
and still ships the 万国鼎 source — only *regenerating* it needs the book. That
is what keeps the copyright constraint satisfiable: only facts (name + years +
provenance) cross into the package, never the book's prose or index arrangement.

## Source overlays (runtime)

上图 is the base table; `src/chhiskit/data/chronology/{xsz,wanguoding}.csv`
overlay it, keyed on `dynasty_id`, applied in `_load_table(source)` — the single
load point, which is why every downstream behaviour became source-aware without
touching the query logic. Overlays land only on dynasty-level rows (empty
`reignTitle`), so a polity-level claim never rewrites its 年号.

## Module boundaries

| Module | Owns | Does NOT own |
|---|---|---|
| `scripts/dynasties/` | Build-time: HTTP, validation, cleaning, audit-doc generation, chronology cross-check | Runtime queries |
| `src/chhiskit/core/dynasties.py` | Runtime API. Reads `dynasty_clean.csv` + source overlays | Cleaning rules, validation logic, reference parsing |
| `src/chhiskit/data/chronology/` | Packaged overlays: what each external source claims | 上图 base data |
| `data/dynasties/` | Versioned artifacts (raw + clean + audit) | Logic |
| `tests/test_dynasties.py` | API behavior contracts pinned to `dynasty_clean.csv` | Pipeline-stage tests |

Cleaning rules live in `clean_dynasties.py`; the API never re-validates or re-cleans at runtime — it trusts the CSV. To change a rule, change the script and re-run it.

## Key invariants

- `dynasty_clean.csv` is the **only** source the runtime API reads (default loader).
- Every row carries a stable `uri` traceable back to `data.library.sh.cn`.
- `dynasty_id` is the disambiguated key (e.g. `夏(窦建德)` for the 隋末 polity vs bare `夏` for 上古夏); raw `dynasty` is preserved alongside.
- Prehistoric epochs (`旧石器`, `新石器`) are NOT rows in the CSV — they live in `PREHISTORIC_EPOCHS` and short-circuit before any DataFrame work.
- `EPOCH_MAP` aggregates dynasty-level rows into meta-epochs (`汉`, `三国`, `南北朝`, `上古`, …) with optional year bounds for disambiguation.
- All cleaning side-effects are observable: every modified row → one `RawDataModifiedWarning` to stderr **and** one row in `dynasty_drops.md`.

## Packaging boundary

`data/dynasties/` (repo root) is **dev-only** — raw, issues, drops, and the clean
CSV as pipeline output. The runtime package carries its own copy at
`src/chhiskit/data/dynasties/dynasty_clean.csv`, which is what ships in the wheel
and what `dynasties.py` resolves via `Path(__file__).parent.parent`. A
pip-installed user never touches the repo-level `data/`.

## AI collaboration layer

- `CLAUDE.md` — authoritative coding standards + skill index.
- `.claude/skills/` — upgrade-project, update-memory-bank, quality-check, commit.
  `.claude/recommended-skills.md` lists the external pack.
- `memory-bank/` — shared persistent context (this directory), read by both Claude
  Code and Cursor (`.cursor/rules/cursorrules.mdc` points here).
