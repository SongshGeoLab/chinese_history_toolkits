"""chhiskit — Chinese History Toolkits.

Bidirectional Chinese-history time mapping built on
`Shanghai Library open data <https://data.library.sh.cn/dynasty/>`_.

Typical usage::

    import chhiskit

    chhiskit.get_age_from_cultural_period("康熙")
    # → (1662.0, 1722.0)

    [m.dynasty_id for m in chhiskit.get_cultural_periods_from_year(250)]
    # → ['三国', '吴', '蜀', '魏']

Scholars disagree about 上古 dating, so the chronology source is selectable::

    chhiskit.get_age_from_cultural_period("夏", level="epoch", source="xsz")
    # → (-2070.0, ...)   夏商周断代工程 (2000)

    chhiskit.set_default_source("xsz")   # or per call

See :func:`list_sources` for what each source covers.
"""

from chhiskit.core.dynasties import (
    EPOCH_MAP,
    PREHISTORIC_EPOCHS,
    SOURCES,
    AmbiguousCulturalPeriodError,
    CulturalPeriodMatch,
    SourceFallbackWarning,
    SourceInfo,
    get_age_from_cultural_period,
    get_cultural_periods_from_year,
    get_default_source,
    list_sources,
    set_default_source,
)

__version__ = "0.1.0"

__all__ = [
    "get_age_from_cultural_period",
    "get_cultural_periods_from_year",
    "CulturalPeriodMatch",
    "AmbiguousCulturalPeriodError",
    "EPOCH_MAP",
    "PREHISTORIC_EPOCHS",
    # Chronology sources
    "set_default_source",
    "get_default_source",
    "list_sources",
    "SOURCES",
    "SourceInfo",
    "SourceFallbackWarning",
    "__version__",
]
