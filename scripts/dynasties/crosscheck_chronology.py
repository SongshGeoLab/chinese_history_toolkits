"""Cross-check 上图 dynasty spans against external chronology references.

Pipeline stage: parse_wanguoding -> **crosscheck_chronology** (this script)
-> (human review) -> src/chhiskit/data/chronology/*.csv

Outputs a diff report plus the packaged 万国鼎 overlay. It never touches
dynasty_clean.csv and never feeds the clean stage: 上图 data stays exactly as
the pipeline produced it, and the reference is layered on at *read* time by
the runtime's source selection.

The human stays in the loop by reviewing the emitted overlay's git diff
before committing it — mirroring how ``KNOWN_ENDS`` in clean_dynasties.py is
hand-maintained.

Because the overlay is committed, a clone *without* the book still builds the
wheel and still ships the 万国鼎 source; only regenerating it needs the book.
That is what makes the copyright constraint satisfiable — see the Copyright
note in parse_wanguoding.py.

Scope: dynasty/period-level spans only. The reference index gives start AND
end for 國號 entries but only 元年 for 年号, so era-level begin years are not
checkable against it.

The script consumes only stdlib so it stays in lockstep with the rest of
scripts/dynasties/.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
CLEAN_CSV = ROOT / "data" / "dynasties" / "dynasty_clean.csv"
REF_CSV = ROOT / "data" / "dynasties" / "reference_raw" / "wanguoding_index.csv"
OUT_MD = ROOT / "data" / "dynasties" / "chronology_crosscheck.md"
#: Packaged overlay derived from the reference. Regenerating it needs the
#: book, but it is committed, so a clone without the book still builds the
#: wheel and still ships the 万国鼎 source — only regeneration is gated.
OUT_OVERLAY = ROOT / "src" / "chhiskit" / "data" / "chronology" / "wanguoding.csv"

SOURCE_HOMEPAGE = "https://data.library.sh.cn/dynasty/"

#: 夏商周断代工程 (1996-2000). Public government-published findings, so unlike
#: the 万国鼎 book these values carry no copyright constraint. Kept here (dev
#: layer) purely for the report's comparison column; the packaged copy lives
#: in src/chhiskit/data/chronology/xsz.csv.
XSZ: dict[str, tuple[int, int]] = {
    "夏": (-2070, -1600),
    "商": (-1600, -1046),
    "周": (-1046, -256),
    "西周": (-1046, -771),
}

#: Names whose 上图 rows are the 上古 block this project cares most about.
ANCIENT_NAMES = ("夏", "商", "周", "西周", "东周", "春秋", "战国")

#: Parent period -> its sub-periods. Used to detect that 上图 mixed two
#: chronologies inside one table (周 starts -1123 but its own first half
#: 西周 starts -1046). Derivable from clean.csv alone, no reference needed.
SUBPERIODS: dict[str, tuple[str, ...]] = {
    "周": ("西周", "东周"),
    "东周": ("春秋", "战国"),
}


class DynastyRow(NamedTuple):
    """One polity of ``dynasty_clean.csv``, aggregated over its era rows.

    Attributes:
        dynasty: The ``dynasty`` column, used to match reference names.
        dynasty_id: The disambiguated polity key this span was aggregated on.
        begin: ``min(beginYear)`` across the polity's rows.
        end: ``max(endYear)`` across the polity's rows.
        uri: URI of the widest row, for auditing back to 上图.
    """

    dynasty: str
    dynasty_id: str
    begin: int | None
    end: int | None
    uri: str


class RefEntry(NamedTuple):
    """A span-bearing entry parsed from the reference index."""

    name: str
    kind: str
    begin: int | None
    end: int | None
    approx: bool


def md_link(uri: str) -> str:
    """As a markdown link for the report (mirrors clean_dynasties.py)."""
    tail = uri.rsplit("/", 1)[-1]
    return f"[{tail}]({uri})"


def span(begin: int | None, end: int | None, approx: bool = False) -> str:
    """Render a span as ``begin~end``; ``—`` when absent, ``約`` when fuzzy."""
    if begin is None and end is None:
        return "—"
    prefix = "約" if approx else ""
    b = "?" if begin is None else str(begin)
    e = "?" if end is None else str(end)
    return f"{prefix}{b}~{e}"


def to_int(value: str) -> int | None:
    """Parse a CSV year cell; empty or non-numeric becomes ``None``."""
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def read_clean() -> list[DynastyRow]:
    """Aggregate ``dynasty_clean.csv`` into one span per polity.

    Grouped by ``dynasty_id``, not ``dynasty``: the id is the disambiguated
    polity key, so 上古夏 and 隋末's 夏(窦建德) stay apart. Grouping by
    ``dynasty`` instead would union them into -1989~623 — the known collision
    pinned by ``test_dynasty_with_name_collision_returns_full_union``.

    Aggregating (rather than taking only the ``reignTitle``-empty summary
    rows) mirrors what ``get_age_from_cultural_period(level="dynasty")``
    actually returns, and it is the only way polities that 上图 records solely
    as era rows — 大理, 北汉, 北凉 — become comparable at all.
    """
    groups: dict[str, list[dict[str, str]]] = {}
    with CLEAN_CSV.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["dynasty"]:
                groups.setdefault(r["dynasty_id"], []).append(r)

    out: list[DynastyRow] = []
    for dynasty_id, rows in groups.items():
        begins = [b for b in (to_int(r["beginYear"]) for r in rows) if b is not None]
        ends = [e for e in (to_int(r["endYear"]) for r in rows) if e is not None]
        if not begins or not ends:
            continue
        begin, end = min(begins), max(ends)
        widest = max(
            rows,
            key=lambda r: (to_int(r["endYear"]) or 0) - (to_int(r["beginYear"]) or 0),
        )
        out.append(
            DynastyRow(rows[0]["dynasty"], dynasty_id, begin, end, widest["uri"])
        )
    return out


def read_reference() -> list[RefEntry]:
    """Load the parsed reference entries, excluding aggregates.

    Raises:
        SystemExit: If the parsed intermediate is missing. Failing loudly is
            deliberate — a silent skip would let this report claim "no
            conflicts" merely because the reference was never parsed.
    """
    if not REF_CSV.is_file():
        raise SystemExit(
            f"[crosscheck] reference not parsed: {REF_CSV}\n"
            f"  Run: uv run python scripts/dynasties/parse_wanguoding.py"
        )
    with REF_CSV.open(encoding="utf-8", newline="") as fh:
        return [
            RefEntry(
                r["name_simp"],
                r["kind"],
                to_int(r["begin"]),
                to_int(r["end"]),
                r["approx"] == "True",
            )
            for r in csv.DictReader(fh)
            if r["is_aggregate"] != "True"
        ]


def overlap(a: DynastyRow, b: RefEntry) -> int:
    """Years shared by two spans; 0 when either is open or they are disjoint.

    Used to pick which sense of a reused name (夏 appears as 上古夏, 赫连夏
    and 西夏) a reference entry refers to.
    """
    if a.begin is None or a.end is None or b.begin is None or b.end is None:
        return 0
    lo, hi = max(a.begin, b.begin), min(a.end, b.end)
    return max(0, hi - lo)


def match_reference(
    rows: list[DynastyRow], refs: list[RefEntry]
) -> tuple[list[tuple[DynastyRow, RefEntry]], list[RefEntry]]:
    """Pair reference entries with dynasty rows by name, then by overlap.

    A name may denote several polities, so the best year-overlap wins. The
    overlap test applies even when the name matches exactly one row: 万国鼎's
    夏 is both 上古夏 (約-2100~-1600) and 赫连's 夏 (407~431), while clean.csv
    has one dynasty-level 夏 row (the ancient one) — matching on name alone
    would pair 407~431 against -1989~-1559 and report a nonsense conflict.

    Entries matching no row are returned separately — that list is the safety
    valve for the deliberately partial :data:`~parse_wanguoding.TRAD_SIMP`
    map: a missing character surfaces as an unmatched row in the report
    instead of failing silently.
    """
    by_name: dict[str, list[DynastyRow]] = {}
    for row in rows:
        by_name.setdefault(row.dynasty, []).append(row)

    pairs: list[tuple[DynastyRow, RefEntry]] = []
    unmatched: list[RefEntry] = []
    for ref in refs:
        candidates = by_name.get(ref.name)
        if not candidates:
            unmatched.append(ref)
            continue
        best = max(candidates, key=lambda row: overlap(row, ref))
        if overlap(best, ref) == 0:
            unmatched.append(ref)
            continue
        pairs.append((best, ref))
    return pairs, unmatched


def find_internal_conflicts(rows: list[DynastyRow]) -> list[tuple[str, int, str, int]]:
    """Find parent periods whose start disagrees with their first sub-period.

    Needs no reference book at all: 上图 says 周 starts -1123 while its own
    first half 西周 starts -1046 (the 断代工程 figure). That a single table
    mixes two chronologies is the strongest evidence the 上古 rows need
    anchoring, and it is derivable from clean.csv alone.

    Returns:
        ``(parent, parent_begin, child, child_begin)`` for each disagreement.
    """
    begins = {r.dynasty_id: r.begin for r in rows if r.begin is not None}
    out = []
    for parent, children in SUBPERIODS.items():
        if parent not in begins:
            continue
        present = [c for c in children if c in begins]
        if not present:
            continue
        first = min(present, key=lambda c: begins[c])
        if begins[parent] != begins[first]:
            out.append((parent, begins[parent], first, begins[first]))
    return out


def _section(
    title: str, intro: str, header: list[str], body: list[list[str]]
) -> list[str]:
    """Render one ``##`` section as a markdown table (empty cells as ``—``)."""
    lines = [f"## {title} ({len(body)} 条)", "", intro, ""]
    if not body:
        lines += ["*(无)*", ""]
        return lines
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|" + "---|" * len(header))
    for cells in body:
        lines.append("| " + " | ".join(c if c else "—" for c in cells) + " |")
    lines += ["", "> 如对判断有异议, 点 URI 链接到上图核对原始记录。", ""]
    return lines


def build_report(
    pairs: list[tuple[DynastyRow, RefEntry]],
    unmatched: list[RefEntry],
    internal: list[tuple[str, int, str, int]],
    n_rows: int,
    n_refs: int,
) -> str:
    """Assemble the markdown report.

    Only names, years and our verdict are emitted — never the reference's
    prose or its index arrangement.
    """
    conflicts: list[list[str]] = []
    agrees: list[list[str]] = []
    for row, ref in sorted(pairs, key=lambda p: (p[0].begin is None, p[0].begin or 0)):
        shl = span(row.begin, row.end)
        wgd = span(ref.begin, ref.end, ref.approx)
        # Keyed on dynasty_id, never dynasty: 夏(刘虎) 421~428 is a Sixteen
        # Kingdoms polity that merely shares the name 夏 with 上古夏, and must
        # not be labelled an ancient-chronology dispute.
        xsz = span(*XSZ[row.dynasty_id]) if row.dynasty_id in XSZ else ""
        same = (row.begin, row.end) == (ref.begin, ref.end)
        cells = [row.dynasty_id, shl, wgd, xsz, "", md_link(row.uri)]
        if same:
            agrees.append([row.dynasty_id, shl, ref.kind, md_link(row.uri)])
            continue
        if row.dynasty_id in XSZ:
            cells[4] = "**上古分歧** — 断代工程为默认源, 见 xsz.csv"
        elif row.dynasty_id in ANCIENT_NAMES:
            cells[4] = "上古分歧 — 断代工程未覆盖, 仅记录"
        else:
            cells[4] = "待人工核对"
        conflicts.append(cells)

    lines = [
        "# 上古纪年交叉校验 (auto-generated)",
        "",
        f"> 上图数据源: {SOURCE_HOMEPAGE} — 朝代级 {n_rows} 行",
        "> 参考文献: 万国鼎《中国历史纪年表》(中华书局, 1956) 索引 — 私人藏书, 不入库",
        f">   可解析的国号/朝代级条目 {n_refs} 条 (年表主体为扫描图, 无法解析)",
        "> 断代工程: 夏商周断代工程 1996–2000 阶段成果报告 (2000)",
        "",
        "> 本文件由 `scripts/dynasties/crosscheck_chronology.py` 自动生成。",
        "> 仅记录名称、年份与判定结论, 不复制原书任何描述性文字或索引编排。",
        "> 三源分歧多为**学术体系之争而非数据错误**, 故本项目不做单一裁决,",
        "> 而是提供多源选择 (见 `docs/doc/sources.md`)。",
        "",
    ]
    lines += _section(
        "1. 三源冲突",
        "上图与参考文献在起讫年上不一致的条目。断代工程列仅在其覆盖范围内有值。",
        ["dynasty", "上图", "万国鼎 1956", "断代工程 2000", "判定", "URI"],
        conflicts,
    )
    lines += _section(
        "2. 一致",
        "上图与万国鼎起讫年完全相同 — 这些条目无需任何 overlay。",
        ["dynasty", "起讫", "万国鼎义项", "URI"],
        agrees,
    )
    lines += _section(
        "3. 未匹配",
        "参考文献有、但在上图朝代级行里找不到对应者。\n"
        "本节是繁简手工映射表的**自检出口**: 若某条目仅因漏字而未匹配, 会在此暴露, "
        "而非静默消失。多数为上图不收录的十六国/诸侯国。",
        ["万国鼎名称", "义项", "起讫"],
        [[r.name, r.kind, span(r.begin, r.end, r.approx)] for r in unmatched],
    )
    lines += _section(
        "4. 上图内部不一致",
        "母时期起年与其最早子时期起年不符 — 说明同一张表内混用了两套编年体系。\n"
        "**本节不需要参考文献即可推出**, 是上古行需要锚定的最强证据。",
        ["母时期", "上图起年", "最早子时期", "子时期起年", "差"],
        [[p, str(pb), c, str(cb), f"{abs(pb - cb)} 年"] for p, pb, c, cb in internal],
    )
    return "\n".join(lines)


def emit_overlay(pairs: list[tuple[DynastyRow, RefEntry]]) -> int:
    """Write the packaged 万国鼎 overlay: its claim per matched polity.

    Emits every matched entry, including ones that agree with 上图 — the
    table states what the reference *says* about each polity, not merely
    where it differs. Rows are keyed by ``dynasty_id`` so the runtime can
    apply them without re-doing the name/overlap matching.

    Only facts cross into the package: name, years, and a provenance note.

    Returns:
        The number of rows written.
    """
    OUT_OVERLAY.parent.mkdir(parents=True, exist_ok=True)
    with OUT_OVERLAY.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["dynasty_id", "beginYear", "endYear", "approx", "note"])
        for row, ref in sorted(pairs, key=lambda p: (p[0].begin or 0, p[0].dynasty_id)):
            writer.writerow(
                [
                    row.dynasty_id,
                    "" if ref.begin is None else ref.begin,
                    "" if ref.end is None else ref.end,
                    ref.approx,
                    f"万国鼎《中国历史纪年表》(中华书局, 1956) 索引: {ref.kind}",
                ]
            )
    return len(pairs)


def main() -> None:
    """Generate the cross-check report and the packaged 万国鼎 overlay."""
    rows = read_clean()
    refs = read_reference()
    pairs, unmatched = match_reference(rows, refs)
    internal = find_internal_conflicts(rows)
    OUT_MD.write_text(
        build_report(pairs, unmatched, internal, len(rows), len(refs)), encoding="utf-8"
    )
    n_overlay = emit_overlay(pairs)
    n_conflict = sum(
        1 for row, ref in pairs if (row.begin, row.end) != (ref.begin, ref.end)
    )
    print(
        f"[crosscheck] {len(rows)} dynasty rows x {len(refs)} reference entries "
        f"-> {n_conflict} conflicts, {len(pairs) - n_conflict} agree, "
        f"{len(unmatched)} unmatched, {len(internal)} internal\n"
        f"  report  -> {OUT_MD}\n"
        f"  overlay -> {OUT_OVERLAY} ({n_overlay} rows) — review the diff before committing",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
