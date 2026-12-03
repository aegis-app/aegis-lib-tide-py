"""潮位観測情報 (気象庁「潮位観測情報」) の変換 (Python 版)。

Node 版 aegis-lib-tide の convert.ts の移植。公開関数・検証規則・
失敗理由の文面は Node 版と一致させ、同一フィクスチャに対する
出力の一致を tests/test_contract.py で固定している (言語間契約)。

📌 出典の形:
- データ時刻: data/tide/tide_time.json = {"time": ISO}
- 観測点マスタ: const/tide_area.json = 市町村 (class20) →
  高潮警報区域 (class30、基準潮位 level4/level5 を持つ) →
  観測点 (コード・名称・運営主体・住所・緯度経度)
- 観測値: data/tide/tide_obs_<YYYYMMDD>_<観測点コード>.json =
  {time (日の開始), station_code, interval (秒), tide[], departure[]}
  tide は観測潮位 (cm)、departure は天文潮位との偏差 (cm)。
  天文潮位は tide - departure で復元する
📌 解釈健全性 (parse-health) が要: 構造が基準から外れた場合は
ok=False を返し、呼び出し側はその範囲の更新を見送る。検証は値の
大小ではなく構造 (型・件数・配列の対応) で行う

⚠️ JavaScript との表現差 (契約テストで固定している範囲外):
- 時刻解釈は ISO 8601 のみ (datetime.fromisoformat)。
  JavaScript の Date.parse が受ける "2026/12/02 03:06:00" のような
  旧来表記は受け付けない (潮位の出典は ISO 表記のみのため実害なし)
- tide_date_key は解釈できない入力に ValueError を送出する
  (Node 版は "NaN" を含む文字列を返す)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Generic, TypeVar

from .types import TideStandardState

T = TypeVar("T")


@dataclass
class TideParse(Generic[T]):
    """パース結果 (Node 版の判別共用体 {ok, value} | {ok, reason} 相当)。"""

    ok: bool
    value: T | None = None
    reason: str | None = None


def _fail(reason: str) -> TideParse:
    return TideParse(ok=False, reason=reason)


# 🌐 出典 URL
TIDE_TIME_URL = "https://www.jma.go.jp/bosai/tidelevel/data/tide/tide_time.json"
TIDE_AREA_URL = "https://www.jma.go.jp/bosai/tidelevel/const/tide_area.json"
TIDE_PAGE_URL = "https://www.jma.go.jp/bosai/tidelevel/"


def build_tide_obs_url(date_key: str, station_code: str) -> str:
    """観測値ファイルの URL (日付は JST の YYYYMMDD)。"""
    return (
        f"https://www.jma.go.jp/bosai/tidelevel/data/tide/"
        f"tide_obs_{date_key}_{station_code}.json"
    )


# 🕐 時刻ヘルパ (JavaScript の Date.parse / toISOString 相当)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _parse_time_ms(s: object) -> int | None:
    """ISO 8601 文字列をエポックミリ秒にする。解釈できなければ None。

    オフセット無しの表記は UTC として扱う (Node の実行環境が UTC の
    場合の Date.parse と同じ)。ミリ秒未満は切り捨てる。
    """
    if not isinstance(s, str):
        return None
    text = s.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    delta = dt - _EPOCH
    return delta.days * 86_400_000 + delta.seconds * 1000 + delta.microseconds // 1000


def _iso_from_ms(ms: int) -> str:
    """エポックミリ秒を JavaScript の toISOString() と同じ表記にする。"""
    dt = _EPOCH + timedelta(milliseconds=ms)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _js_str(v: object) -> str:
    """失敗理由の文面用に JavaScript の String() 表記へ寄せる。"""
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _is_finite_number(v: object) -> bool:
    """有限数かどうか (None や欠落・bool は False)。"""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _standard_level(v: object) -> float | None:
    """基準潮位を読む (数値でなければ None)。"""
    return v if _is_finite_number(v) else None  # type: ignore[return-value]


def _js_object_keys(d: dict) -> list[str]:
    """JavaScript の Object.keys と同じ順序でキーを返す。

    📌 Node 版は Object.keys(マスタ) の順に市町村を走査するため、
    出力 (観測点の並び順) は JS のキー順序規則で決まる: 整数様キー
    (正規形の10進文字列で 2^32-1 未満) は数値昇順で前に出て、
    残りは挿入順になる。市町村コードは先行ゼロ無しのものが
    整数様キーになるため (680件中517件)、ファイル順とは大きく
    違う。言語間で出力順まで一致させるため、本移植でも同じ規則を
    再現する (契約テストで固定)。
    """

    def is_array_index(k: str) -> bool:
        return (
            k.isascii()
            and k.isdigit()
            and not (len(k) > 1 and k[0] == "0")
            and int(k) < 2**32 - 1
        )

    indexed = sorted((k for k in d if is_array_index(k)), key=int)
    rest = [k for k in d if not is_array_index(k)]
    return indexed + rest


@dataclass
class TideStationMaster:
    """観測点マスタ (tide_area.json を平坦化した1観測点分)。"""

    code: str
    name: str
    operator_type: str
    operator_name: str
    addr: str
    lat: float
    lon: float
    city_code: str
    city_name: str
    warning_area_code: str
    standard_level4_cm: float | None
    standard_level5_cm: float | None

    def to_dict(self) -> dict:
        """Node 版のオブジェクトと同一形状 (camelCase) の辞書。"""
        return {
            "code": self.code,
            "name": self.name,
            "operatorType": self.operator_type,
            "operatorName": self.operator_name,
            "addr": self.addr,
            "lat": self.lat,
            "lon": self.lon,
            "cityCode": self.city_code,
            "cityName": self.city_name,
            "warningAreaCode": self.warning_area_code,
            "standardLevel4Cm": self.standard_level4_cm,
            "standardLevel5Cm": self.standard_level5_cm,
        }


def parse_tide_area_master(json_value: object) -> TideParse[list[TideStationMaster]]:
    """観測点マスタを平坦化する。

    構造の健全性として、市町村・観測点の件数が実勢 (市町村 680・
    観測点 166) から大きく外れていないことと、全観測点がコード・
    名称・座標を持つことを要求する (形式変更を「観測点ゼロ」と
    誤読しない)。
    """
    if not isinstance(json_value, dict):
        return _fail("観測点マスタがオブジェクトではありません")
    root = json_value
    city_codes = _js_object_keys(root)
    if len(city_codes) < 100:
        return _fail(f"観測点マスタの市町村数が想定より少なすぎます ({len(city_codes)} 件)")
    stations: list[TideStationMaster] = []
    seen: set[str] = set()
    for city_code in city_codes:
        city = root[city_code]
        if not isinstance(city, dict):
            return _fail(f"観測点マスタの市町村 {city_code} がオブジェクトではありません")
        city_name = city.get("name")
        class30s = city.get("class30s")
        if not isinstance(city_name, str) or city_name == "" or not isinstance(class30s, list):
            return _fail(f"観測点マスタの市町村 {city_code} の形が想定と違います")
        for area in class30s:
            if not isinstance(area, dict):
                return _fail(f"観測点マスタの警報区域 (市町村 {city_code}) がオブジェクトではありません")
            area_code = area.get("code")
            # 📌 観測点を持たない警報区域は stations 自体が無い
            # (719区域のうち観測点があるのは158区域)。欠落は空として
            # 読むが、配列でない値が入っていたら形式変更として失敗する
            area_stations = area.get("stations")
            if area_stations is None:
                area_stations = []
            if (
                not isinstance(area_code, str)
                or area_code == ""
                or not isinstance(area_stations, list)
            ):
                return _fail(f"観測点マスタの警報区域 (市町村 {city_code}) の形が想定と違います")
            standard = area.get("standard")
            if not isinstance(standard, dict):
                standard = {}
            level4 = _standard_level(standard.get("level4"))
            level5 = _standard_level(standard.get("level5"))
            for st in area_stations:
                if not isinstance(st, dict):
                    return _fail(f"観測点マスタの観測点 (区域 {area_code}) がオブジェクトではありません")
                code = st.get("code")
                name = st.get("name")
                if not isinstance(code, str) or code == "" or not isinstance(name, str) or name == "":
                    return _fail(f"観測点マスタの観測点 (区域 {area_code}) にコードまたは名称がありません")
                if not _is_finite_number(st.get("lat")) or not _is_finite_number(st.get("lon")):
                    return _fail(f"観測点マスタの観測点 {code} に座標がありません")
                if code in seen:
                    continue  # 同一観測点の重複掲載は先勝ち
                seen.add(code)
                stations.append(
                    TideStationMaster(
                        code=code,
                        name=name,
                        operator_type=st.get("type") if isinstance(st.get("type"), str) else "",
                        operator_name=st.get("typeName") if isinstance(st.get("typeName"), str) else "",
                        addr=st.get("addr") if isinstance(st.get("addr"), str) else "",
                        lat=st["lat"],
                        lon=st["lon"],
                        city_code=city_code,
                        city_name=city_name,
                        warning_area_code=area_code,
                        standard_level4_cm=level4,
                        standard_level5_cm=level5,
                    )
                )
    if len(stations) < 100:
        return _fail(f"観測点マスタの観測点数が想定より少なすぎます ({len(stations)} 件)")
    return TideParse(ok=True, value=stations)


@dataclass
class TideTime:
    """データ時刻 (tide_time.json) の解釈結果。"""

    time_iso: str

    def to_dict(self) -> dict:
        return {"timeIso": self.time_iso}


def parse_tide_time(json_value: object) -> TideParse[TideTime]:
    """データ時刻 (tide_time.json) を読む。"""
    if not isinstance(json_value, dict):
        return _fail("データ時刻がオブジェクトではありません")
    ms = _parse_time_ms(json_value.get("time"))
    if ms is None:
        return _fail("データ時刻の time が解釈できません")
    return TideParse(ok=True, value=TideTime(time_iso=_iso_from_ms(ms)))


def tide_date_key(time_iso: str) -> str:
    """ISO 時刻から JST の日付キー (YYYYMMDD) を作る。

    観測値ファイル名の日付は JST の暦日であるため、UTC へ寄せた
    ISO から +9 時間して日付を取る。解釈できない入力には
    ValueError を送出する (Node 版は "NaN" を含む文字列を返す)。
    """
    ms = _parse_time_ms(time_iso)
    if ms is None:
        raise ValueError(f"時刻を解釈できません: {time_iso!r}")
    jst = _EPOCH + timedelta(milliseconds=ms + 9 * 60 * 60 * 1000)
    return f"{jst.year}{jst.month:02d}{jst.day:02d}"


@dataclass
class TideObs:
    """観測値 (観測点×日) の解釈結果。"""

    station_code: str
    observed_at: str
    level_cm: float
    astro_cm: float
    departure_cm: float
    max_level_cm: float
    max_departure_cm: float

    def to_dict(self) -> dict:
        """Node 版のオブジェクトと同一形状 (camelCase) の辞書。"""
        return {
            "stationCode": self.station_code,
            "observedAt": self.observed_at,
            "levelCm": self.level_cm,
            "astroCm": self.astro_cm,
            "departureCm": self.departure_cm,
            "maxLevelCm": self.max_level_cm,
            "maxDepartureCm": self.max_departure_cm,
        }


def parse_tide_obs(json_value: object, expected_code: str) -> TideParse[TideObs | None]:
    """観測値ファイルを読む。

    検証: 観測点コードの一致、間隔が正の数、tide / departure が
    同じ長さの配列で要素は数値か None、有効な観測 (両方が数値の
    点) が1つ以上あること。

    📌 例外として、観測休止中の観測点は出典が包 (time /
    station_code / interval) は健全なまま tide / departure を
    両方とも空配列で返す (2026-12-03 に熊本 188604・浦河
    102282・八代 188602 ほか9点で実測)。これは「その日は観測
    値が公表されていない」正当な状態であり、解釈失敗では
    なく value=None (観測なし) として返す (判断記録 38)。
    包の検証を通った後の空だけを観測なしと認めるため、形式
    変更が空に化けることはない。非空なのに全要素 None の
    ファイルは出典の観測なしの形ではないため、従来どおり
    解釈失敗にする (判断記録 37)
    """
    if not isinstance(json_value, dict):
        return _fail("観測値がオブジェクトではありません")
    rec = json_value
    if rec.get("station_code") != expected_code:
        return _fail(f"観測値の観測点コードが一致しません ({_js_str(rec.get('station_code'))})")
    day_start_ms = _parse_time_ms(rec.get("time"))
    if day_start_ms is None:
        return _fail("観測値の time が解釈できません")
    interval = rec.get("interval")
    if not _is_finite_number(interval) or interval <= 0 or interval > 3600:  # type: ignore[operator]
        return _fail(f"観測値の interval が想定と違います ({_js_str(interval)})")
    tide = rec.get("tide")
    departure = rec.get("departure")
    if not isinstance(tide, list) or not isinstance(departure, list):
        return _fail("観測値の tide / departure が配列ではありません")
    if len(tide) != len(departure) or len(tide) > 200000:
        return _fail(f"観測値の配列長が想定と違います (tide {len(tide)} / departure {len(departure)})")
    if len(tide) == 0:
        # 🌊 観測休止中の観測点: 包は健全で観測値だけが空 =
        # その日の観測値が公表されていない (観測なし)
        return TideParse(ok=True, value=None)
    latest_idx = -1
    max_level = -math.inf
    max_departure = -math.inf
    for i in range(len(tide)):
        t = tide[i]
        d = departure[i]
        if (t is not None and not _is_finite_number(t)) or (d is not None and not _is_finite_number(d)):
            return _fail(f"観測値の要素に数値でないものがあります (index {i})")
        if t is not None and t > max_level:
            max_level = t
        if d is not None and d > max_departure:
            max_departure = d
        if t is not None and d is not None:
            latest_idx = i
    if latest_idx < 0:
        return _fail("観測値に有効な観測点がありません")
    level_cm = tide[latest_idx]
    departure_cm = departure[latest_idx]
    observed_ms = int(day_start_ms + latest_idx * interval * 1000)  # type: ignore[operator]
    return TideParse(
        ok=True,
        value=TideObs(
            station_code=expected_code,
            observed_at=_iso_from_ms(observed_ms),
            level_cm=level_cm,
            astro_cm=level_cm - departure_cm,
            departure_cm=departure_cm,
            max_level_cm=max_level,
            max_departure_cm=max_departure,
        ),
    )


def tide_standard_state(
    level_cm: float,
    standard_level4_cm: float | None,
    standard_level5_cm: float | None,
) -> TideStandardState:
    """現在潮位と区域基準の位置づけ。

    基準が無い区域は "unknown"、基準未満は "below"、level4 以上は
    "above-level4"、level5 以上は "above-level5" (特別警報級)。
    """
    if standard_level4_cm is None and standard_level5_cm is None:
        return "unknown"
    if standard_level5_cm is not None and level_cm >= standard_level5_cm:
        return "above-level5"
    if standard_level4_cm is not None and level_cm >= standard_level4_cm:
        return "above-level4"
    return "below"
