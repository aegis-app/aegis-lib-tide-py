"""潮位観測情報 (気象庁「潮位観測情報」) の取り込み (Python 版)。

Node 版 aegis-lib-tide の source.ts の移植。気象庁の防災サイトが
読む JSON を巡回し、観測点ごとの下書きを作る。変換は convert が
担い、本モジュールは巡回と下書き化を行う。

📌 作法は有効集合型 (停電・通信障害と同じ):
- 観測点をスコープとし、健全に取得できた観測点だけを
  fetched_scopes に入れる
- データ時刻・観測点マスタの取得や解釈に失敗した場合は例外として
  全体を見送る (呼び出し側は前回状態を保持する)
- 観測点単位の失敗はその観測点だけを見送り、他の観測点の更新は
  続ける (障害を「観測なし」と誤読しない)
- 観測休止中で観測値が空の観測点 (判断記録 38) は失敗ではなく
  観測なしとして見送り、empty_scopes に集める。失敗と同じく
  取得済みスコープには入れないため、ストアは前回状態を保持する

📌 Node 版との表現差: Node 版は同時取得 (既定16) の完了順に
drafts を積むため順序は不定だが、本移植は観測点マスタの順序で
決定的に返す (集合としては同一)。同期 API のため、巡回の並行は
スレッドプールで行う。
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from aegis_lib_core import fetch_json as _core_fetch_json
from aegis_lib_core import log_info, log_warn

from .convert import (
    TIDE_AREA_URL,
    TIDE_TIME_URL,
    TideStationMaster,
    build_tide_obs_url,
    parse_tide_area_master,
    parse_tide_obs,
    parse_tide_time,
    tide_date_key,
    tide_standard_state,
)
from .types import TideDraft

FetchJson = Callable[[str], object]


def _fetch_json_default(url: str) -> object:
    """共有基盤 (aegis-lib-core) の fetch_json を使う。

    User-Agent + 15秒タイムアウト。エラーメッセージの名乗りは
    「気象庁」で Node 版と従来どおり。
    """
    return _core_fetch_json(url, label="気象庁")


class TideSourceError(Exception):
    """前提データ (データ時刻・観測点マスタ) の取得・解釈の失敗。

    Node 版が例外で全体を見送る作法に合わせ、呼び出し側は前回
    状態を保持すること。
    """


@dataclass
class TideFailure:
    """スコープ (観測点) 単位の失敗。"""

    scope: str
    message: str

    def to_dict(self) -> dict:
        return {"scope": self.scope, "message": self.message}


@dataclass
class TideSnapshots:
    drafts: list[TideDraft] = field(default_factory=list)
    fetched_scopes: list[str] = field(default_factory=list)
    failures: list[TideFailure] = field(default_factory=list)
    # 🌊 観測値が空だった観測点 (観測休止中など、その日の観測値が
    # 公表されていない観測点。判断記録 38)。失敗ではないため
    # failures には入れないが、取得済みスコープにも入れない
    empty_scopes: list[str] = field(default_factory=list)


class TideSource:
    """全観測点を巡回してスナップショットを作る。"""

    def __init__(
        self,
        fetch_json: FetchJson | None = None,
        concurrency: int = 16,
    ):
        self._fetch_json: FetchJson = fetch_json if fetch_json is not None else _fetch_json_default
        self._concurrency = concurrency

    def fetch_snapshots(self) -> TideSnapshots:
        # 🕐 データ時刻と観測点マスタは全体の前提のため、失敗したら
        # 全体を見送る (例外として呼び出し側へ返す)
        time = parse_tide_time(self._fetch_json(TIDE_TIME_URL))
        if not time.ok or time.value is None:
            raise TideSourceError(f"潮位のデータ時刻を解釈できませんでした: {time.reason}")
        master = parse_tide_area_master(self._fetch_json(TIDE_AREA_URL))
        if not master.ok or master.value is None:
            raise TideSourceError(f"潮位の観測点マスタを解釈できませんでした: {master.reason}")
        date_key = tide_date_key(time.value.time_iso)
        stations = master.value

        def work(
            st: TideStationMaster,
        ) -> tuple[TideDraft | None, TideFailure | None, str | None]:
            url = build_tide_obs_url(date_key, st.code)
            try:
                obs = parse_tide_obs(self._fetch_json(url), st.code)
                if not obs.ok:
                    log_warn(
                        f"潮位観測情報: 観測点 {st.code} ({st.name}) の観測値を解釈できませんでした "
                        f"(この観測点は見送ります): {obs.reason}",
                        "tide",
                    )
                    return None, TideFailure(scope=st.code, message=obs.reason or ""), None
                if obs.value is None:
                    # 🌊 観測休止中などで観測値が公表されていない
                    # 観測点 (判断記録 38)。失敗ではないため failures
                    # には入れず、取得済みスコープにも入れない
                    # (前回状態を保持)
                    return None, None, st.code
                o = obs.value
                draft = TideDraft(
                    kind="tide",
                    key=f"tide:{st.code}",
                    station_code=st.code,
                    station_name=st.name,
                    operator_type=st.operator_type,
                    operator_name=st.operator_name,
                    address=st.addr,
                    lat=st.lat,
                    lon=st.lon,
                    city_code=st.city_code,
                    city_name=st.city_name,
                    warning_area_code=st.warning_area_code,
                    standard_level4_cm=st.standard_level4_cm,
                    standard_level5_cm=st.standard_level5_cm,
                    standard_state=tide_standard_state(
                        o.level_cm, st.standard_level4_cm, st.standard_level5_cm
                    ),
                    observed_at=o.observed_at,
                    level_cm=o.level_cm,
                    astro_cm=o.astro_cm,
                    departure_cm=o.departure_cm,
                    max_level_cm=o.max_level_cm,
                    max_departure_cm=o.max_departure_cm,
                    time=o.observed_at,
                    source_url=url,
                )
                return draft, None, None
            except Exception as err:  # noqa: BLE001 (Node 版も Error 以外を文字列化して記録する)
                message = str(err)
                log_warn(
                    f"潮位観測情報: 観測点 {st.code} ({st.name}) の取得に失敗しました "
                    f"(この観測点は見送ります): {message}",
                    "tide",
                )
                return None, TideFailure(scope=st.code, message=message), None

        snapshots = TideSnapshots()
        workers = max(1, min(self._concurrency, len(stations)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            # 📌 map は入力順に結果を返すため、drafts はマスタ順で決定的
            for draft, failure, empty_code in pool.map(work, stations):
                if draft is not None:
                    snapshots.drafts.append(draft)
                    snapshots.fetched_scopes.append(draft.station_code)
                if failure is not None:
                    snapshots.failures.append(failure)
                if empty_code is not None:
                    snapshots.empty_scopes.append(empty_code)
        if snapshots.empty_scopes:
            # 📌 観測なしは定常的に起こるため、観測点ごとの WARN は
            # 出さず巡回ごとに1行の INFO に集約する
            log_info(
                f"潮位観測情報: {len(snapshots.empty_scopes)} 件の観測点は観測値が公表されていません "
                f"(観測休止中など、前回状態を保持します): {', '.join(sorted(snapshots.empty_scopes))}",
                "tide",
            )
        return snapshots


_default_source: TideSource | None = None


def fetch_tide_snapshots() -> TideSnapshots:
    """既定インスタンスでの取得 (Node 版 fetchTideSnapshots 相当)。"""
    global _default_source
    if _default_source is None:
        _default_source = TideSource()
    return _default_source.fetch_snapshots()
