"""Extract dynasty/period spans from the 万国鼎《中国历史纪年表》epub index.

Pipeline stage: **parse_wanguoding** (this script) -> crosscheck_chronology
-> (human review) -> src/chhiskit/data/chronology/wanguoding.csv

Why only the index
------------------
The book's year-table body is 190 scanned JPEGs — not machine-readable. The
only parseable text is the index (``OEBPS/text00020.html``), which states:

    「凡屬國號均註明起訖；帝王姓名、廟號、年號各條，僅註元年」

i.e. only 國號 (polity name) entries carry BOTH a start and an end year; 年号
and 帝王 entries carry a start year only. That is precisely why this parser —
and the cross-check built on it — is scoped to dynasty/period-level spans.

Copyright
---------
The book (万国鼎 编, 中华书局, 1956) is copyrighted and is NOT part of this
repository. This script reads a local copy (see :data:`ENV_VAR`) and writes a
parsed intermediate to a gitignored path. Only *facts* (name + begin + end +
provenance) are ever promoted into the packaged data, never the book's prose
or its index arrangement.

The script consumes only stdlib so it stays in lockstep with the rest of
scripts/dynasties/.
"""

from __future__ import annotations

import csv
import html
import os
import re
import sys
import zipfile
from pathlib import Path
from typing import Iterator, Literal, NamedTuple

ROOT = Path(__file__).resolve().parents[2]
OUT_DIR = ROOT / "data" / "dynasties" / "reference_raw"
OUT_CSV = OUT_DIR / "wanguoding_index.csv"

#: Env var pointing at a local copy of the epub. Unlike the other scripts in
#: this directory, the input lives *outside* the repo and differs per machine,
#: so a hardcoded path would be wrong; this default documents one known layout.
ENV_VAR = "CHHISKIT_WANGUODING_EPUB"
DEFAULT_EPUB = Path(
    "/Users/songshgeo/Calibre Library/万国鼎 编/中国历史纪年表 (446)/"
    "中国历史纪年表 - 万国鼎 编.epub"
)
INDEX_HREF = "OEBPS/text00020.html"

SOURCE_ID = "wgd"
SOURCE_NOTE = "万国鼎《中国历史纪年表》(中华书局, 1956) 索引"

#: U+3000 IDEOGRAPHIC SPACE — the index's field separator. It also appears
#: *inside* year fields (e.g. 「前　1027—前771」), which is why spans are
#: extracted by a whole-line regex rather than by splitting on it.
SEP = "　"

#: Span regex, applied to the WHOLE line. Tolerates U+3000/ASCII space between
#: 前 and its digits, an optional 約 (approximate), and a 後 suffix. Deliberately
#: does not depend on the separator: some lines omit it entirely
#: (「吴　五代時十國之一892—937」).
_Y = r"(約)?\s*(前)?\s*(\d{1,4})\s*(後)?"
SPAN_RE = re.compile(_Y + r"\s*[—–\-]\s*" + _Y)

#: Lines that carry a range dash but no fully numeric span, e.g.
#: 「中山　兩周諸侯　前？—前295」, 「邢　周代國名　西周—前635」. Their start is a
#: word or ？ rather than a year. They are counted and reported rather than
#: silently dropped — inventing a year for them would be fabricating data.
#: All 39 observed are 兩周諸侯 / 周代國名, which the 上图 table does not carry
#: at all, so none of them affects the dynasty-level cross-check.
RANGE_DASH_RE = re.compile(r"[—–]")

#: Entry kinds that denote an aggregate of several polities rather than one
#: polity. They carry spans but must never be compared against a dynasty row.
AGGREGATE_MARKERS = ("總稱", "总称")

#: Traditional -> Simplified, restricted to characters observed in the
#: span-bearing entries. Deliberately partial: unmapped characters pass
#: through, and any name that fails to match a real row is surfaced in the
#: cross-check report's 未匹配 section rather than failing silently.
TRAD_SIMP = {
    "漢": "汉",
    "遼": "辽",
    "齊": "齐",
    "詔": "诏",
    "趙": "赵",
    "涼": "凉",
    "興": "兴",
    "陳": "陈",
    "隨": "随",
    "後": "后",
    "東": "东",
    "無": "无",
    "義": "义",
    "寧": "宁",
    "龍": "龙",
    "鄭": "郑",
    "衛": "卫",
    "楚": "楚",
    "戰": "战",
    "國": "国",
    "時": "时",
    "劉": "刘",
    "張": "张",
    "馮": "冯",
    "呂": "吕",
    "蕭": "萧",
    "楊": "杨",
    "鮮": "鲜",
    "盧": "卢",
    "閔": "闵",
    "殤": "殇",
    "獻": "献",
    "靈": "灵",
    "懷": "怀",
    "愍": "愍",
    "順": "顺",
    "產": "产",
    "當": "当",
    "軍": "军",
    "陽": "阳",
    "陰": "阴",
    "馬": "马",
    "門": "门",
    "農": "农",
    "隴": "陇",
    "蘭": "兰",
    "薊": "蓟",
    "鄴": "邺",
    "譙": "谯",
    "潁": "颍",
    "壽": "寿",
    "廣": "广",
    "雲": "云",
    "貴": "贵",
    "臨": "临",
    "鎮": "镇",
    "護": "护",
    "縣": "县",
    "為": "为",
    "稱": "称",
    "號": "号",
    "並": "并",
    "術": "术",
    "萬": "万",
    "書": "书",
    "區": "区",
}

LineKind = Literal["head", "cont", "header", "skip"]


class Entry(NamedTuple):
    """One index entry carrying a start-end span.

    Attributes:
        name_trad: Entry name as printed (traditional).
        name_simp: Entry name after :data:`TRAD_SIMP` normalization.
        kind: The entry's type field, e.g. 「朝代名」「東晉時十六國之一」.
        begin: Start year, negative for BCE, ``None`` if not a number.
        end: End year, negative for BCE, ``None`` if not a number.
        approx: True when the book prints 約 (approximately).
        uncertain: True when the book prints ？ or 後 (open/unknown bound).
        is_aggregate: True for 總稱 entries (十六國, 五代 ...) — not a polity.
        source_line: The line as parsed, for human audit without the book.
    """

    name_trad: str
    name_simp: str
    kind: str
    begin: int | None
    end: int | None
    approx: bool
    uncertain: bool
    is_aggregate: bool
    source_line: str


#: Parenthesised aliases printed after a name, e.g. 「北梁（即後梁）」,
#: 「南齊（齊）」, 「五代（亦稱後五代）」. Stripped so the name can be matched
#: against the dynasty table; the full line survives in ``source_line``.
ALIAS_RE = re.compile(r"[（(][^）)]*[）)]")


def _strip_alias(name: str) -> str:
    """Drop a parenthesised alias from a polity name."""
    return ALIAS_RE.sub("", name).strip()


def simplify(name: str) -> str:
    """Map traditional characters to simplified via :data:`TRAD_SIMP`.

    Unmapped characters pass through unchanged — most are already identical
    in both scripts. A miss surfaces as an unmatched entry in the report.
    """
    return "".join(TRAD_SIMP.get(c, c) for c in name)


def locate_epub() -> Path:
    """Return the epub path from :data:`ENV_VAR`, else :data:`DEFAULT_EPUB`.

    Raises:
        SystemExit: If neither location holds a readable file. Failing loudly
            is deliberate: a silent skip would let the cross-check report
            claim "no conflicts" simply because the book was never read.
    """
    raw = os.environ.get(ENV_VAR)
    path = Path(raw).expanduser() if raw else DEFAULT_EPUB
    if not path.is_file():
        raise SystemExit(
            f"[parse_wanguoding] epub not found: {path}\n"
            f"  Set {ENV_VAR}=/path/to/中国历史纪年表.epub\n"
            f"  The book is copyrighted and is not part of this repository."
        )
    return path


def classify(css_class: str) -> LineKind:
    """Classify an index paragraph by its CSS class.

    The index encodes structure in the class name, but not as simply as
    ``-1-``/``-2-``: a ``noindent-`` prefix must be stripped first, and
    ``signContent-*`` paragraphs are not index entries at all.

    Args:
        css_class: The raw ``class`` attribute value.

    Returns:
        ``"head"`` (entry with a name), ``"cont"`` (continuation inheriting
        the previous name), ``"header"`` (stroke-count divider, e.g. 十畫),
        or ``"skip"``.
    """
    cls = css_class.strip()
    if cls.startswith("noindent-"):
        cls = cls[len("noindent-") :]
    if not cls.startswith("bodyContent"):
        return "skip"
    parts = cls.split("-")
    if len(parts) < 2:
        return "skip"
    level = parts[1]
    if level == "1":
        # bodyContent-1-c is the stroke-count divider (<b>十畫</b>).
        return "header" if len(parts) > 2 and parts[2] == "c" else "head"
    if level == "2":
        return "cont"
    return "skip"


def _year(
    approx: str, bce: str, digits: str, after: str
) -> tuple[int | None, bool, bool]:
    """Convert one regex year group into a signed year.

    Returns:
        ``(year, approx, uncertain)``. BCE years are negated to match the
        repo's convention in ``dynasty_clean.csv`` (no year zero adjustment —
        the CSV already stores e.g. -1046 for 前1046).
    """
    value = int(digits)
    return (-value if bce else value, bool(approx), bool(after))


def parse_span(text: str) -> tuple[int | None, int | None, bool, bool] | None:
    """Extract ``(begin, end, approx, uncertain)`` from a whole line.

    Applied to the entire line rather than to a separator-split field,
    because U+3000 occurs *inside* year fields (「前　1027—前771」): splitting
    would yield ``1027—前771`` and silently drop the 前, turning 西周 into
    AD 1027.

    Returns:
        ``None`` when the line carries no start-end span (e.g. 年号 entries,
        which print only a 元年).
    """
    m = SPAN_RE.search(text)
    if not m:
        return None
    begin, approx_b, unc_b = _year(*m.group(1, 2, 3, 4))
    end, approx_e, unc_e = _year(*m.group(5, 6, 7, 8))
    return begin, end, approx_b or approx_e, unc_b or unc_e


def iter_index_paragraphs(zf: zipfile.ZipFile) -> Iterator[tuple[LineKind, str, bool]]:
    """Yield ``(kind, text, has_image)`` for each paragraph of the index.

    ``has_image`` flags entries whose rare characters are rendered as
    ``<img>`` and are therefore unrecoverable as text.
    """
    raw = zf.read(INDEX_HREF).decode("utf-8", errors="replace")
    for css_class, body in re.findall(r'<p class="([^"]*)">(.*?)</p>', raw, re.S):
        kind = classify(css_class)
        if kind == "skip":
            continue
        has_image = "<img" in body
        text = html.unescape(re.sub(r"<[^>]+>", "", body)).strip()
        if text:
            yield kind, text, has_image


def parse_entry(index_name: str, text: str, span_text: str) -> Entry:
    """Build an :class:`Entry` from its index name and (already matched) line.

    The name/kind block is everything *before* the span match, read from the
    RIGHT: ``kind`` is the last field, and the polity name is the one before
    it. Never read from the left — the index name is not the polity name.

    The index is ordered by stroke count, so an entry's name is only its
    lookup key; several polities hang off it as senses::

        夏　西夏　宋時國名　1032—1226      -> polity 西夏 (head, has an alias field)
        東晉時十六國之一　407—431      -> polity 夏   (continuation, inherits 夏)
        朝代名　約前2100—前1600        -> polity 夏   (continuation, the ancient one)

    So the rule is uniform across head and continuation lines: with ≥2 fields
    the polity name is ``fields[-2]``; with 1 field it is the inherited index
    name. That yields 西夏 for the head above and 夏 for both continuations —
    which is correct, since 407–431 really is 赫连's 夏.

    Args:
        index_name: The stroke-index entry name this line hangs under.
        text: The full paragraph text.
        span_text: The matched span substring, used to find the prefix.
    """
    prefix = text[: text.index(span_text)] if span_text in text else text
    fields = [f.strip() for f in prefix.split(SEP) if f.strip()]
    kind = fields[-1] if fields else ""
    name = fields[-2] if len(fields) >= 2 else index_name
    name = _strip_alias(name)
    span = parse_span(text)
    assert span is not None  # caller only builds entries for matched lines
    begin, end, approx, uncertain = span
    return Entry(
        name_trad=name,
        name_simp=simplify(name),
        kind=kind,
        begin=begin,
        end=end,
        approx=approx,
        uncertain=uncertain,
        is_aggregate=any(m in kind for m in AGGREGATE_MARKERS),
        source_line=text.replace(SEP, " "),
    )


def parse(epub: Path) -> tuple[list[Entry], dict[str, int]]:
    """Parse the index into deduplicated span-bearing entries.

    A polity is listed once per stroke-index position, so the same span shows
    up more than once — 西夏 appears under both 西 and 夏, and 西周 appears
    both as 「前1027—前771」 and 「前　1027—前771」. Entries are therefore
    deduplicated on ``(name_simp, kind, begin, end)``. (That the two 西周
    spellings collapse into one row is itself evidence the whole-line span
    regex handles the U+3000-in-year case correctly.)

    Returns:
        ``(entries, stats)`` where ``stats`` counts what was NOT emitted:
        ``images`` (rare-character lines, lossy — reported so a future scope
        expansion to 年号 entries notices), ``duplicates`` (cross-listed),
        and ``partial_spans`` (see :data:`RANGE_DASH_RE`). Nothing is dropped
        silently.
    """
    entries: list[Entry] = []
    seen: set[tuple[str, str, int | None, int | None]] = set()
    stats = {"images": 0, "duplicates": 0, "partial_spans": 0}
    current: str | None = None
    with zipfile.ZipFile(epub) as zf:
        for kind, text, has_image in iter_index_paragraphs(zf):
            if kind == "header":
                continue
            if kind == "head":
                fields = [f for f in text.split(SEP) if f.strip()]
                current = fields[0].strip() if fields else None
            if current is None:
                continue
            m = SPAN_RE.search(text)
            if m is None:
                if RANGE_DASH_RE.search(text):
                    stats["partial_spans"] += 1
                continue
            if has_image:
                stats["images"] += 1
                continue
            entry = parse_entry(current, text, m.group(0))
            key = (entry.name_simp, entry.kind, entry.begin, entry.end)
            if key in seen:
                stats["duplicates"] += 1
                continue
            seen.add(key)
            entries.append(entry)
    return entries, stats


def main() -> None:
    """Parse the epub index and write the gitignored intermediate CSV."""
    epub = locate_epub()
    entries, stats = parse(epub)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_CSV.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(Entry._fields))
        writer.writeheader()
        for e in entries:
            writer.writerow(e._asdict())
    aggregates = sum(1 for e in entries if e.is_aggregate)
    print(
        f"[parse_wanguoding] {len(entries)} unique span entries "
        f"({aggregates} aggregates) -> {OUT_CSV}\n"
        f"  not emitted: {stats['duplicates']} cross-listed dups, "
        f"{stats['partial_spans']} partial spans (兩周諸侯 前？—/西周—), "
        f"{stats['images']} image-bearing",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
