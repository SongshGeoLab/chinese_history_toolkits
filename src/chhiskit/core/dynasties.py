#!/usr/bin/env python 3.11.0
# -*-coding:utf-8 -*-
# @Author  : Shuang (Twist) Song
# @Contact   : SongshGeo@gmail.com
# GitHub   : https://github.com/SongshGeo
# Website: https://cv.songshgeo.com/
"""Dynasty / reign-era / epoch lookups over ``dynasty_clean.csv``.

Two complementary entry points:

* :func:`get_age_from_cultural_period` — name → ``(begin, end)``.
* :func:`get_cultural_periods_from_year` — year → list of matching rows.

Both consume the cleaned CSV produced by
``scripts/dynasties/clean_dynasties.py`` (which already drops F1 truncated
duplicates, merges F2 split-spans, hand-fills 4 of 5 ``E:missing-year``
rows, and adds a disambiguating ``dynasty_id`` column).

Chronology sources
------------------
Scholars disagree about 上古 (pre-Qin) dating, and the disagreement is real
scholarship rather than data error — so this module does not pick a winner on
the caller's behalf. 上图 is the base table (the only one with full coverage);
a *source* overlays its own spans on top of it, falling back to 上图 wherever
it is silent. See :data:`SOURCES` and :func:`set_default_source`.
"""

import warnings
from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
from typing import Literal, NamedTuple

import pandas as pd

# Bundled inside the installed package so pip-installed users get the data
# without external paths. `__file__` resolves to
# .../chhiskit/core/dynasties.py in both editable installs and wheels;
# `.parent.parent` is the package root (`.../chhiskit/`).
_DEFAULT_TABLE_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "dynasties" / "dynasty_clean.csv"
)
_CHRONOLOGY_DIR = Path(__file__).resolve().parent.parent / "data" / "chronology"
_BP_REFERENCE = 1950


class SourceInfo(NamedTuple):
    """Descriptor for a chronology source.

    Attributes:
        name: Human-readable name.
        year: Publication year of the underlying reference.
        overlay: Overlay CSV filename in ``data/chronology/``; ``None`` for
            the bare 上图 base table.
        coverage: What the source actually pronounces on — sources differ
            wildly here, which is why every one of them falls back to 上图.
    """

    name: str
    year: int
    overlay: str | None
    coverage: str


#: Selectable chronology sources. ``"shl"`` is the base table; every other
#: source overlays it and falls back to it. ``"default"`` is an alias
#: resolved via :data:`_DEFAULT_SOURCE`.
SOURCES: dict[str, SourceInfo] = {
    "shl": SourceInfo(
        "上海图书馆开放数据平台",
        2024,
        None,
        "朝代 + 年号 + 帝王, 全覆盖 (854 行) — 但上古部分混用了两套编年体系",
    ),
    "xsz": SourceInfo(
        "夏商周断代工程",
        2000,
        "xsz.csv",
        "仅夏/商/周/东周; 其余回落上图",
    ),
    "wgd": SourceInfo(
        "万国鼎《中国历史纪年表》(中华书局)",
        1956,
        "wanguoding.csv",
        "仅国号/朝代级起讫 (74 条); 年号级回落上图",
    ),
}

#: The source used when a caller passes neither ``source`` nor calls
#: :func:`set_default_source`. 上图 anchored to 断代工程: it closes the
#: -2070..-1989 gap between 新石器 and 夏 that the bare 上图 table leaves open,
#: and repairs 上图's internal split (its 周 starts -1123 on the old dating
#: while its own 西周 starts -1046 on 断代工程's). Callers wanting the
#: unmodified scrape pass ``source="shl"``.
_BUILTIN_DEFAULT_SOURCE = "xsz"

#: The currently configured default; see :func:`set_default_source`.
_DEFAULT_SOURCE = _BUILTIN_DEFAULT_SOURCE

Source = Literal["default", "shl", "xsz", "wgd"]


class SourceFallbackWarning(UserWarning):
    """Emitted when an explicitly requested source has nothing to say about a
    query and the answer therefore comes from the 上图 base table.

    Sources overlay 上图 rather than replacing it, and they cover wildly
    different ground: 断代工程 pronounces on four polities, 万国鼎 on 74, and
    neither covers 年号 at all. Asking 万国鼎 for 康熙 yields 上图 data — which
    is the intended behaviour, but silently returning another source's numbers
    under the requested source's name would misrepresent provenance.

    Not emitted for the default source, whose fallback is by design rather
    than a surprise.
    """


# Defense-in-depth: clean.csv already drops these (see scripts/dynasties/
# clean_dynasties.py F1 step), but the filter is kept so a fall-back to the
# raw dynasty_temporal.csv stays safe.
_KNOWN_BAD_URIS = frozenset(
    f"http://data.library.sh.cn/authority/temporal/{i}"
    for i in (
        "fo3y5vgrykmpbupv",  # 晋太康 280-280 (canonical 280-289)
        "348e75qfbzegxsui",  # 晋永安 305-305 (canonical 304-305)
        "vxfb2rg9phlxs47p",  # 西凉永建 420-420 (canonical 420-421)
        "ekjzfp7wkcv8lfxb",  # 安乐 618-618 (canonical 618-623)
        "jp1o55m8a6jepgiz",  # 隋皇泰 618-618 (canonical 618-619)
        "gu17j6je3677vs2d",  # 南平乾祐 948-948 (canonical 948-950)
        "sh9ichrt69298cka",  # 夏五凤 618-618 (canonical 618-621)
    )
)

# Each value is (dynasty_names, year_min, year_max). None = unbounded.
# Year bounds disambiguate name reuse across history (e.g. 三国吴 vs 五代杨吴,
# 西汉 vs 成汉/汉赵, 上古夏 vs 隋末窦建德的夏).
EPOCH_MAP: dict[str, tuple[list[str], int | None, int | None]] = {
    "汉": (["西汉", "汉", "东汉"], -206, 220),
    "晋": (["西晋", "晋", "东晋"], 265, 420),
    "三国": (["三国", "魏", "蜀", "吴"], 184, 280),
    "宋": (["北宋", "宋", "南宋"], 960, 1279),
    "五代": (["后梁", "后唐", "后晋", "后汉", "后周"], 907, 960),
    "南北朝": (
        [
            "南北朝",
            "南齐",
            "南朝宋",
            "梁",
            "陈",
            "北魏",
            "东魏",
            "西魏",
            "北齐",
            "北周",
        ],
        420,
        589,
    ),
    "上古": (["夏", "商", "周", "西周", "东周", "春秋", "战国"], None, -221),
}

# Prehistoric epochs not represented as rows in the dynasty table.
# Bounds in BCE (negative AD years):
#   旧石器 (Paleolithic):  ... → -10000   (open-ended start)
#   新石器 (Neolithic):    -10000 → -2070 (夏商周断代工程's 夏朝建立 year)
# 新石器's -2070 end has always been the 断代工程 figure, so under the default
# source — where 夏 also begins -2070 — the two meet exactly and every year is
# covered. Under source="shl" the bare 上图 table starts 夏 at -1989, leaving
# -2070..-1989 unmatched; that gap is a property of that source's chronology,
# not a bug in this code.
#
# These brackets are NOT source-aware: no reference in scope dates the
# Neolithic, so overlaying them would be inventing data.
PREHISTORIC_EPOCHS: dict[str, tuple[float, float]] = {
    "旧石器": (float("-inf"), -10000.0),
    "新石器": (-10000.0, -2070.0),
}


class AmbiguousCulturalPeriodError(ValueError):
    """Raised when a reignTitle resolves to multiple distinct dynasties/rulers."""


class CulturalPeriodMatch(NamedTuple):
    """One row whose temporal span contains the queried year.

    Returned in lists by :func:`get_cultural_periods_from_year` since a year
    typically maps to multiple parallel polities (e.g. 三国 三足鼎立, 隋末
    群雄并起, dynasty-level summary row + per-emperor reign row).

    Fields mirror ``dynasty_clean.csv``. For prehistoric epochs (旧石器/
    新石器), ``uri`` is empty since they're not from 上图 — filter on
    ``uri`` truthiness if you only want data-backed matches.
    """

    dynasty_id: str
    dynasty: str
    reignTitle: str
    monarch: str
    monarchName: str
    beginYear: float
    endYear: float
    label: str
    uri: str


def _resolve_alias(cp: str, aliases: Mapping[str, Iterable[str]] | None) -> str:
    """Resolve ``cp`` against a user-supplied ``{canonical: {aliases}}`` map.

    * No ``aliases`` (or empty) → return ``cp`` unchanged.
    * ``cp`` is itself a canonical key → return it (no rewrite).
    * ``cp`` matches exactly one canonical's alias set → return the canonical.
    * ``cp`` matches multiple canonicals' alias sets → ``ValueError``.
    * No match → return ``cp`` unchanged so the downstream match step can
      report a clean ``KeyError`` against the data.
    """
    if not aliases:
        return cp
    if cp in aliases:
        return cp
    canonicals = [c for c, alts in aliases.items() if cp in alts]
    if len(canonicals) > 1:
        raise ValueError(f"alias {cp!r} maps to multiple canonical names: {canonicals}")
    if canonicals:
        return canonicals[0]
    return cp


def _str_or_empty(value) -> str:
    """Render NaN / None as ``""`` so :class:`CulturalPeriodMatch` typing
    holds. ``dynasty_clean.csv`` is loaded with ``na_values=[""]``, which
    means empty cells come back as NaN in string columns."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value)


@lru_cache(maxsize=1)
def _load_default_dynasty_table() -> pd.DataFrame:
    """Load ``dynasty_clean.csv`` once and cache it.

    Empty cells become NaN (via ``na_values=[""]``); ``beginYear`` and
    ``endYear`` are coerced to numeric. Rows whose ``uri`` is in
    :data:`_KNOWN_BAD_URIS` are filtered out as defense-in-depth even
    though clean.csv already drops them.
    """
    df = pd.read_csv(
        _DEFAULT_TABLE_PATH, dtype=str, keep_default_na=False, na_values=[""]
    )
    df = df.loc[~df["uri"].isin(_KNOWN_BAD_URIS)].copy()
    df["beginYear"] = pd.to_numeric(df["beginYear"], errors="coerce")
    df["endYear"] = pd.to_numeric(df["endYear"], errors="coerce")
    return df


def resolve_source(source: str | None) -> str:
    """Resolve ``None``/``"default"`` to the configured default source.

    Args:
        source: A key of :data:`SOURCES`, ``"default"``, or ``None``.

    Returns:
        A concrete key of :data:`SOURCES`.

    Raises:
        KeyError: If ``source`` names no known source.
    """
    if source is None or source == "default":
        return _DEFAULT_SOURCE
    if source not in SOURCES:
        raise KeyError(
            f"unknown source: {source!r}; available: {sorted(SOURCES)} (+ 'default')"
        )
    return source


@lru_cache(maxsize=len(SOURCES) + 1)
def _load_table(source: str) -> pd.DataFrame:
    """Return the 上图 base table with ``source``'s overlay applied.

    Adds a ``source_id`` column recording, per row, which source the span
    actually came from. Overlays are matched on ``dynasty_id`` — the
    disambiguated polity key — so 上古夏 and 隋末's 夏(窦建德) never collide.

    Applying overlays here, at the single load point, means every downstream
    behaviour (``period``/``dynasty``/``epoch`` lookup, :data:`EPOCH_MAP`
    aggregation, year search, BP conversion) becomes source-aware for free.

    **Only dynasty-level rows** (empty ``reignTitle``) are overlaid. A source
    saying 「清 1636~1911」 is making a claim about the polity, not about each
    of its 年号: applying it per-row would rewrite 康熙 to 1636~1911 and
    destroy the era data. The 上古 rows this feature exists for have no 年号
    rows at all, so their overlay is exact.

    A consequence worth knowing: ``level="dynasty"`` unions a polity's rows,
    so where 上图 carries an era row starting earlier than the overlay's
    begin (清's 天命 1616 vs 万国鼎's 1636 国号改称), the union still reports
    the earlier year. The overlay is not lost — it is the union semantics
    reporting a real tension between the sources.

    Args:
        source: A concrete key of :data:`SOURCES`.

    Returns:
        A table with the base schema plus ``source_id``. Cached per source.
    """
    df = _load_default_dynasty_table().copy()
    df["source_id"] = "shl"
    overlay_file = SOURCES[source].overlay
    if overlay_file is None:
        return df

    overlay = pd.read_csv(
        _CHRONOLOGY_DIR / overlay_file, dtype=str, keep_default_na=False, na_values=[""]
    )
    spans = {
        r["dynasty_id"]: (
            pd.to_numeric(r["beginYear"], errors="coerce"),
            pd.to_numeric(r["endYear"], errors="coerce"),
        )
        for _, r in overlay.iterrows()
    }
    is_summary = df["reignTitle"].isna() | (df["reignTitle"] == "")
    hit = df["dynasty_id"].isin(spans) & is_summary
    df.loc[hit, "beginYear"] = df.loc[hit, "dynasty_id"].map(lambda k: spans[k][0])
    df.loc[hit, "endYear"] = df.loc[hit, "dynasty_id"].map(lambda k: spans[k][1])
    df.loc[hit, "source_id"] = source
    return df


def set_default_source(source: Source) -> None:
    """Set the source used when a caller passes no ``source``.

    Args:
        source: A key of :data:`SOURCES`, or ``"default"`` to restore the
            built-in default (上图 anchored to 断代工程).

    Raises:
        KeyError: If ``source`` names no known source.
    """
    global _DEFAULT_SOURCE
    _DEFAULT_SOURCE = (
        _BUILTIN_DEFAULT_SOURCE if source == "default" else resolve_source(source)
    )


def get_default_source() -> str:
    """Return the source currently used when no ``source`` is passed."""
    return _DEFAULT_SOURCE


def list_sources() -> dict[str, SourceInfo]:
    """Return the selectable sources and what each one covers."""
    return dict(SOURCES)


def _warn_if_fallback(matched: pd.DataFrame, source: str | None, cp: str) -> None:
    """Warn when an explicitly requested source contributed nothing.

    Silent only when the caller expressed no preference (``source is None``):
    the default source's fallback is by design, and warning on every 年号
    lookup would be noise. An explicit request is a different matter — the
    caller asked for that source's numbers and is getting 上图's.

    Args:
        matched: The rows the query matched, carrying ``source_id``.
        source: The source as the caller passed it (``None`` = unspecified).
        cp: The queried name, for the message.
    """
    if source is None or matched.empty or "source_id" not in matched.columns:
        return
    resolved = resolve_source(source)
    if resolved == "shl" or (matched["source_id"] == resolved).any():
        return
    info = SOURCES[resolved]
    warnings.warn(
        f"source={resolved!r} ({info.name}) has no entry for {cp!r}; "
        f"falling back to 上图 base data. That source covers: {info.coverage}",
        SourceFallbackWarning,
        stacklevel=3,
    )


def _coerce_dynasty_table(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``df`` with ``beginYear`` / ``endYear`` coerced
    to numeric. Used when the caller passes their own ``time_table`` —
    the default loader handles coercion itself, but user-supplied tables
    may carry string year columns that would otherwise break ``min`` /
    ``max`` arithmetic and inequality masks.
    """
    out = df.copy()
    if "beginYear" in out.columns:
        out["beginYear"] = pd.to_numeric(out["beginYear"], errors="coerce")
    if "endYear" in out.columns:
        out["endYear"] = pd.to_numeric(out["endYear"], errors="coerce")
    return out


def get_age_from_cultural_period(
    cultural_period: str,
    level: Literal["period", "dynasty", "epoch"] = "period",
    *,
    anno_domini: bool = True,
    time_table: pd.DataFrame | None = None,
    aliases: Mapping[str, Iterable[str]] | None = None,
    source: Source | None = None,
) -> tuple[float, float]:
    """Return ``(begin, end)`` years for a cultural-period name.

    Args:
        cultural_period: 年号 / 朝代 / 历史时期 name (e.g. ``"康熙"``, ``"清"``, ``"汉"``).
        level: Lookup granularity.

            * ``"period"`` (default) — match by ``reignTitle`` (single era;
              falls back to full ``label`` like ``"清康熙"``).
            * ``"dynasty"`` — match by ``dynasty`` column.
            * ``"epoch"`` — match an aggregation in :data:`EPOCH_MAP`, or
              a prehistoric span in :data:`PREHISTORIC_EPOCHS` (旧石器 /
              新石器); falls back to plain dynasty match otherwise.
        anno_domini: If ``True``, return CE/BCE years (BCE negative). If
            ``False``, return ``(older_bp, younger_bp)`` relative to 1950 BP
            (radiocarbon convention).
        time_table: Optional DataFrame matching the schema of
            ``data/dynasty_temporal.csv`` (columns ``dynasty, reignTitle,
            monarch, monarchName, beginYear, endYear, label, uri``). Use to
            inject a pre-filtered slice for disambiguation, or to pass a
            custom timetable.
        aliases: Optional ``{canonical_name: {alias, ...}}`` mapping.
            ``cultural_period`` is rewritten to the canonical name before
            matching, e.g. ``aliases={"新石器": {"Neolithic", "Neo"}}``
            lets ``"Neolithic"`` resolve like ``"新石器"``. An alias that
            maps to multiple canonicals raises ``ValueError``; an
            unknown name passes through unchanged so the downstream
            mismatch surfaces as a normal ``KeyError``.
        source: Chronology source (see :data:`SOURCES`). ``None`` uses the
            configured default. Sources overlay 上图 and fall back to it; an
            explicit source that has nothing to say about ``cultural_period``
            emits :class:`SourceFallbackWarning`. Ignored when ``time_table``
            is given, since the caller then supplies the data outright.

    Returns:
        ``(begin_year, end_year)``. AD mode: ``begin <= end``. BP mode:
        ``begin >= end`` (begin is older, in BP units).

    Raises:
        KeyError: no matching record found.
        AmbiguousCulturalPeriodError: at ``level="period"``, the reignTitle
            matches multiple ``(dynasty, monarchName)`` combinations.
        ValueError: matched records all lack ``beginYear`` / ``endYear``,
            input is empty, level is unknown, or an alias maps to
            multiple canonical names.
    """
    cp = (cultural_period or "").strip()
    if not cp:
        raise ValueError("cultural_period must be a non-empty string")
    cp = _resolve_alias(cp, aliases)

    # Prehistoric epochs are not represented as rows; resolve before any
    # DataFrame work. Restricted to level="epoch" to mirror how "上古" only
    # resolves at epoch level — keeps the namespace clean.
    if level == "epoch" and cp in PREHISTORIC_EPOCHS:
        begin, end = PREHISTORIC_EPOCHS[cp]
        if not anno_domini:
            return _BP_REFERENCE - begin, _BP_REFERENCE - end
        return begin, end

    df = (
        _load_table(resolve_source(source))
        if time_table is None
        else _coerce_dynasty_table(time_table)
    )

    if level == "period":
        matched = df.loc[df["reignTitle"] == cp]
        if matched.empty:
            matched = df.loc[df["label"] == cp]
        keys = matched.drop_duplicates(["dynasty", "monarchName"])
        if len(keys) > 1:
            cands = [
                (r.dynasty, r.monarchName, r.beginYear, r.endYear)
                for r in keys.itertuples()
            ]
            raise AmbiguousCulturalPeriodError(
                f"reignTitle={cp!r} matches {len(cands)} different rulers; "
                f"candidates: {cands}"
            )
    elif level == "dynasty":
        matched = df.loc[df["dynasty"] == cp]
    elif level == "epoch":
        if cp in EPOCH_MAP:
            names, ymin, ymax = EPOCH_MAP[cp]
        else:
            names, ymin, ymax = [cp], None, None  # fallback to dynasty match
        matched = df.loc[df["dynasty"].isin(names)]
        if ymin is not None:
            matched = matched.loc[matched["beginYear"] >= ymin]
        if ymax is not None:
            matched = matched.loc[matched["endYear"] <= ymax]
    else:
        raise ValueError(f"unknown level: {level!r}")

    if matched.empty:
        raise KeyError(f"no entry found for level={level} cultural_period={cp!r}")

    if time_table is None:
        _warn_if_fallback(matched, source, cp)

    begin = matched["beginYear"].min()
    end = matched["endYear"].max()
    if pd.isna(begin) or pd.isna(end):
        raise ValueError(f"matched rows all lack begin/end for {cp!r}")

    begin = float(begin)
    end = float(end)

    if not anno_domini:
        return _BP_REFERENCE - begin, _BP_REFERENCE - end

    return begin, end


def get_cultural_periods_from_year(
    year: float,
    *,
    anno_domini: bool = True,
    time_table: pd.DataFrame | None = None,
    source: Source | None = None,
) -> list[CulturalPeriodMatch]:
    """Inverse of :func:`get_age_from_cultural_period`.

    Given a year, return every dynasty / reign-era / prehistoric epoch
    whose ``[beginYear, endYear]`` (inclusive) contains it. Multiple
    matches are normal — at any given year you typically see a dynasty-
    level summary row plus one or more per-emperor reign rows, and during
    三国 / 南北朝 / 五代 / 春秋战国 / 隋末唐初 a handful of parallel
    polities co-exist. Prehistoric epochs (旧石器 / 新石器) participate
    in matching too, with ``uri=""`` to signal they're not from 上图.

    Args:
        year: Query year, AD/BCE convention by default (BCE negative,
            e.g. ``-200`` = 200 BCE). Set ``anno_domini=False`` to
            interpret ``year`` as years BP relative to 1950 instead;
            it is converted to AD before matching.
        anno_domini: How to read ``year``. The OUTPUT ``beginYear`` /
            ``endYear`` on each match is always in AD/BCE form, mirroring
            ``dynasty_clean.csv``.
        time_table: Optional DataFrame with the same schema as
            ``dynasty_clean.csv``. ``_KNOWN_BAD_URIS`` is *not* filtered
            from user-supplied tables (matches the existing convention
            in :func:`get_age_from_cultural_period`).
        source: Chronology source (see :data:`SOURCES`). ``None`` uses the
            configured default. Unlike
            :func:`get_age_from_cultural_period`, no fallback warning is
            emitted here: a year search spans the whole table, so partial
            coverage is inherent rather than surprising — read ``source_id``
            on the matches to see where each span came from.

    Returns:
        List of :class:`CulturalPeriodMatch`, sorted by
        ``(beginYear, endYear)`` ascending — i.e. earliest start first,
        and within ties the row that ends sooner comes first. The list
        is empty when no record covers the year (e.g. far-future years,
        or the gap between 新石器 and 上古夏 in the data).

        Rows with NaN ``endYear`` (the deliberately-unfilled 南诏上元)
        are silently skipped; we don't know whether the year is
        contained, so we don't claim a match.

    Raises:
        ValueError: ``year`` is not a finite number.
    """
    if year is None or (isinstance(year, float) and pd.isna(year)):
        raise ValueError(f"year must be a finite number, got {year!r}")
    year = float(year)
    year_ad = year if anno_domini else _BP_REFERENCE - year

    matches: list[CulturalPeriodMatch] = []

    # Prehistoric: hand-coded brackets, not in the data.
    for name, (p_begin, p_end) in PREHISTORIC_EPOCHS.items():
        if p_begin <= year_ad <= p_end:
            matches.append(
                CulturalPeriodMatch(
                    dynasty_id=name,
                    dynasty=name,
                    reignTitle="",
                    monarch="",
                    monarchName="",
                    beginYear=p_begin,
                    endYear=p_end,
                    label=name,
                    uri="",
                )
            )

    # Data-backed: dynasty_clean.csv + source overlay (or caller's override).
    df = (
        _load_table(resolve_source(source))
        if time_table is None
        else _coerce_dynasty_table(time_table)
    )
    mask = (
        df["beginYear"].notna()
        & df["endYear"].notna()
        & (df["beginYear"] <= year_ad)
        & (df["endYear"] >= year_ad)
    )
    for r in df.loc[mask].itertuples(index=False):
        matches.append(
            CulturalPeriodMatch(
                dynasty_id=_str_or_empty(getattr(r, "dynasty_id", "")),
                dynasty=_str_or_empty(r.dynasty),
                reignTitle=_str_or_empty(r.reignTitle),
                monarch=_str_or_empty(r.monarch),
                monarchName=_str_or_empty(r.monarchName),
                beginYear=float(r.beginYear),
                endYear=float(r.endYear),
                label=_str_or_empty(r.label),
                uri=_str_or_empty(r.uri),
            )
        )

    matches.sort(key=lambda m: (m.beginYear, m.endYear))
    return matches
