"""aegis-lib-tide (Python 版): 潮位観測情報 (気象庁) の取り込みライブラリ。

Node 版 aegis-lib-tide の Python 移植。公開 API は Node 版の
index.ts (types / convert / source の全公開) と揃え、同一
フィクスチャに対する出力の一致を契約テストで固定している。
"""

from .convert import (
    TIDE_AREA_URL,
    TIDE_PAGE_URL,
    TIDE_TIME_URL,
    TideObs,
    TideParse,
    TideStationMaster,
    TideTime,
    build_tide_obs_url,
    parse_tide_area_master,
    parse_tide_obs,
    parse_tide_time,
    tide_date_key,
    tide_standard_state,
)
from .source import (
    TideFailure,
    TideSnapshots,
    TideSource,
    TideSourceError,
    fetch_tide_snapshots,
)
from .types import TideDraft, TideEvent, TideStandardState

__all__ = [
    "TIDE_AREA_URL",
    "TIDE_PAGE_URL",
    "TIDE_TIME_URL",
    "TideDraft",
    "TideEvent",
    "TideFailure",
    "TideObs",
    "TideParse",
    "TideSnapshots",
    "TideSource",
    "TideSourceError",
    "TideStandardState",
    "TideStationMaster",
    "TideTime",
    "build_tide_obs_url",
    "fetch_tide_snapshots",
    "parse_tide_area_master",
    "parse_tide_obs",
    "parse_tide_time",
    "tide_date_key",
    "tide_standard_state",
]

__version__ = "0.1.2"
