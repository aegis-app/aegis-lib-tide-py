"""潮位観測情報のイベント型 (Node 版 aegis-lib-tide の types の Python 版)。

📌 封筒 (A2sEventBase) を含むフィールド名・規則は Node 版と同一に
保ち、`to_dict()` は Node 版のオブジェクトと同じ camelCase の
フィールド名で辞書を返す (言語間契約。tests/test_contract.py で
Node 版の出力と一致することを固定している)。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

# 🌊 潮位の基準との位置づけ。区域に基準潮位が無い場合は
# "unknown"、基準未満は "below"、level4 (警報級) 以上は
# "above-level4"、level5 (特別警報級) 以上は "above-level5"
TideStandardState = Literal["above-level5", "above-level4", "below", "unknown"]


@dataclass
class TideDraft:
    """潮位イベントの下書き (封筒の id / source / sources /
    received_at / updated_at を除いたもの。Node 版 TideDraft 相当)。
    """

    kind: Literal["tide"]
    # 🌍 同一視キー ("tide:<観測点コード>")
    key: str
    # 🔢 観測点コード (例: 函館 "102331")
    station_code: str
    # 🗾 観測点名
    station_name: str
    # 🏢 運営主体の種別コード (jma / phb / jcg など出典の表記)
    operator_type: str
    # 🏢 運営主体名 (気象庁 / 国土交通省港湾局 / 海上保安庁 など)
    operator_name: str
    # 📍 住所 (出典の表記のまま)
    address: str
    # 📍 緯度・経度
    lat: float
    lon: float
    # 🏙️ 所在市町村コード (class20) と名称
    city_code: str
    city_name: str
    # ⚠️ 高潮警報区域コード (class30)
    warning_area_code: str
    # ⚠️ 区域の基準潮位 (cm)。level4 = 警報級、level5 = 特別
    # 警報級。区域に基準が無い場合は None
    standard_level4_cm: float | None
    standard_level5_cm: float | None
    # ⚠️ 最新潮位と基準の位置づけ
    standard_state: TideStandardState
    # 🕐 最新の観測時刻 (ISO 8601)
    observed_at: str
    # 🔢 最新の観測潮位 (cm、観測点の基準面。多くは TP)
    level_cm: float
    # 🔢 最新の天文潮位 (cm。観測潮位 − 偏差で復元した値)
    astro_cm: float
    # 🔢 最新の潮位偏差 (cm)
    departure_cm: float
    # 🔢 その日 (JST) の最大の観測潮位 (cm)
    max_level_cm: float
    # 🔢 その日 (JST) の最大の潮位偏差 (cm)
    max_departure_cm: float
    # 🕐 代表時刻 (= observed_at)
    time: str
    # 🌐 出典 (観測値 JSON) の URL
    source_url: str

    def to_dict(self) -> dict:
        """Node 版のオブジェクトと同一形状 (camelCase) の辞書。"""
        return {
            "kind": self.kind,
            "key": self.key,
            "stationCode": self.station_code,
            "stationName": self.station_name,
            "operatorType": self.operator_type,
            "operatorName": self.operator_name,
            "address": self.address,
            "lat": self.lat,
            "lon": self.lon,
            "cityCode": self.city_code,
            "cityName": self.city_name,
            "warningAreaCode": self.warning_area_code,
            "standardLevel4Cm": self.standard_level4_cm,
            "standardLevel5Cm": self.standard_level5_cm,
            "standardState": self.standard_state,
            "observedAt": self.observed_at,
            "levelCm": self.level_cm,
            "astroCm": self.astro_cm,
            "departureCm": self.departure_cm,
            "maxLevelCm": self.max_level_cm,
            "maxDepartureCm": self.max_departure_cm,
            "time": self.time,
            "sourceUrl": self.source_url,
        }


@dataclass
class TideEvent(TideDraft):
    """潮位観測情報イベント (封筒つき。Node 版 TideEvent 相当)。

    封筒フィールド (id / source / sources / received_at /
    updated_at) はハブのストアが割り当てるため、下書き
    (TideDraft) には含まれない。
    """

    id: str = ""
    source: str = ""
    sources: tuple[str, ...] = ()
    received_at: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict:
        base = super().to_dict()
        return {
            "kind": base["kind"],
            "id": self.id,
            "key": base["key"],
            "source": self.source,
            "sources": list(self.sources),
            **{k: v for k, v in base.items() if k not in ("kind", "key")},
            "receivedAt": self.received_at,
            "updatedAt": self.updated_at,
        }
