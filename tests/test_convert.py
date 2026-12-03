"""テスト: 潮位観測情報の変換 (気象庁 JSON → 構造化データ)。

Node 版 aegis-lib-tide の tests/convert.test.ts の鏡像。同じ
フィクスチャ・同じ期待値を固定する (言語間契約の一部)。
フィクスチャは 2026-12-03 に気象庁「潮位観測情報」の実 JSON から
取得したもの (観測点マスタ全文、データ時刻、函館 102331 と
高松 177231 の 2026-12-02 の観測値)。
"""

import json
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401
from aegis_lib_tide import (
    build_tide_obs_url,
    parse_tide_area_master,
    parse_tide_obs,
    parse_tide_time,
    tide_date_key,
    tide_standard_state,
)

FIXTURES = Path(__file__).parent / "fixtures" / "tide"


def fixture_json(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class AreaMasterTest(unittest.TestCase):
    def test_実データは166観測点へ平坦化でき函館高松の基準が取れる(self):
        parsed = parse_tide_area_master(fixture_json("tide_area.json"))
        self.assertTrue(parsed.ok)
        self.assertEqual(len(parsed.value), 166)
        hakodate = next(s for s in parsed.value if s.code == "102331")
        self.assertEqual(hakodate.name, "函館")
        self.assertEqual(hakodate.operator_type, "jma")
        self.assertEqual(hakodate.operator_name, "気象庁")
        self.assertEqual(hakodate.city_name, "函館市")
        self.assertEqual(hakodate.warning_area_code, "01701200")
        self.assertEqual(hakodate.standard_level4_cm, 130)
        self.assertEqual(hakodate.standard_level5_cm, 180)
        self.assertEqual(hakodate.lat, 41.78167)
        self.assertEqual(hakodate.lon, 140.72472)
        takamatsu = next(s for s in parsed.value if s.code == "177231")
        self.assertEqual(takamatsu.standard_level4_cm, 170)
        self.assertEqual(takamatsu.standard_level5_cm, 230)
        # 🏢 運営主体は気象庁だけではない (港湾局・海上保安庁を含む)
        types = {s.operator_type for s in parsed.value}
        self.assertIn("phb", types)
        self.assertIn("jcg", types)

    def test_形が崩れた入力は解釈失敗にする(self):
        self.assertFalse(parse_tide_area_master(None).ok)
        self.assertFalse(parse_tide_area_master("<html>error</html>").ok)
        self.assertFalse(parse_tide_area_master({}).ok)  # 市町村が無さすぎる
        self.assertFalse(
            parse_tide_area_master({"0120200": {"name": "函館市", "class30s": []}}).ok
        )


class TideTimeTest(unittest.TestCase):
    def test_実データが解釈でき日付キーが_jst_の暦日になる(self):
        parsed = parse_tide_time(fixture_json("tide_time.json"))
        self.assertTrue(parsed.ok)
        self.assertEqual(tide_date_key(parsed.value.time_iso), "20261203")
        # 🕐 UTC で前日になる時刻でも JST の日付を取る
        self.assertEqual(tide_date_key("2026-12-02T16:30:00.000Z"), "20261203")
        self.assertFalse(parse_tide_time({"time": "not-a-date"}).ok)
        self.assertFalse(parse_tide_time({}).ok)


class TideObsTest(unittest.TestCase):
    def test_函館の実データから最新値天文潮位当日最大が取れる(self):
        parsed = parse_tide_obs(fixture_json("obs_20261202_102331.json"), "102331")
        self.assertTrue(parsed.ok)
        # 📌 2026-12-02 の最終点 (23:59:45 JST = 14:59:45 UTC)
        self.assertEqual(parsed.value.observed_at, "2026-12-02T14:59:45.000Z")
        self.assertEqual(parsed.value.level_cm, -27)
        self.assertEqual(parsed.value.departure_cm, -10)
        self.assertEqual(parsed.value.astro_cm, -17)  # 観測 − 偏差で復元
        self.assertEqual(parsed.value.max_level_cm, 0)
        self.assertEqual(parsed.value.max_departure_cm, 7)

    def test_高松の実データは大きな潮位差でもそのまま取れる(self):
        parsed = parse_tide_obs(fixture_json("obs_20261202_177231.json"), "177231")
        self.assertTrue(parsed.ok)
        self.assertEqual(parsed.value.level_cm, -61)
        self.assertEqual(parsed.value.departure_cm, -5)
        self.assertEqual(parsed.value.max_level_cm, 84)
        self.assertEqual(parsed.value.max_departure_cm, 4)

    def test_末尾の欠測は最後の有効な観測へ寄せる(self):
        parsed = parse_tide_obs(
            {
                "time": "2026-12-02T00:00:00+09:00",
                "station_code": "102331",
                "interval": 15,
                "tide": [10, 20, None],
                "departure": [1, 2, None],
            },
            "102331",
        )
        self.assertTrue(parsed.ok)
        self.assertEqual(parsed.value.level_cm, 20)
        self.assertEqual(parsed.value.observed_at, "2026-12-01T15:00:15.000Z")

    def test_形式異常は解釈失敗にする(self):
        base = {
            "time": "2026-12-02T00:00:00+09:00",
            "station_code": "102331",
            "interval": 15,
            "tide": [10],
            "departure": [1],
        }
        self.assertFalse(parse_tide_obs(None, "102331").ok)
        self.assertFalse(parse_tide_obs({**base, "station_code": "999999"}, "102331").ok)
        self.assertFalse(parse_tide_obs({**base, "interval": 0}, "102331").ok)
        self.assertFalse(parse_tide_obs({**base, "tide": [10, 11]}, "102331").ok)  # 長さ不一致
        self.assertFalse(parse_tide_obs({**base, "tide": ["10"]}, "102331").ok)

    def test_観測休止中の空ファイルは解釈失敗ではなく観測なしになる(self):
        # 📌 2026-12-03 に実測した熊本 188604 の空ファイルそのまま
        parsed = parse_tide_obs(fixture_json("obs_empty_188604.json"), "188604")
        self.assertTrue(parsed.ok)
        self.assertIsNone(parsed.value)

    def test_片方だけ空の長さ不一致は解釈失敗のまま(self):
        base = {
            "time": "2026-12-03T00:00:00+09:00",
            "station_code": "188604",
            "interval": 15,
        }
        tide_empty = parse_tide_obs({**base, "tide": [], "departure": [1]}, "188604")
        self.assertFalse(tide_empty.ok)
        self.assertEqual(
            tide_empty.reason, "観測値の配列長が想定と違います (tide 0 / departure 1)"
        )
        departure_empty = parse_tide_obs({**base, "tide": [10], "departure": []}, "188604")
        self.assertFalse(departure_empty.ok)
        self.assertEqual(
            departure_empty.reason, "観測値の配列長が想定と違います (tide 1 / departure 0)"
        )

    def test_非空なのに全要素_none_は観測なしではなく解釈失敗のまま(self):
        # 📌 出典の観測なしの形は「空配列」であって「全 None」では
        # ない。形式変更を観測なしに化けさせない (判断記録 37・38)
        parsed = parse_tide_obs(
            {
                "time": "2026-12-03T00:00:00+09:00",
                "station_code": "188604",
                "interval": 15,
                "tide": [None, None],
                "departure": [None, None],
            },
            "188604",
        )
        self.assertFalse(parsed.ok)
        self.assertEqual(parsed.reason, "観測値に有効な観測点がありません")


class StandardStateTest(unittest.TestCase):
    def test_level5_level4_基準未満_基準なし(self):
        self.assertEqual(tide_standard_state(180, 130, 180), "above-level5")
        self.assertEqual(tide_standard_state(150, 130, 180), "above-level4")
        self.assertEqual(tide_standard_state(100, 130, 180), "below")
        self.assertEqual(tide_standard_state(100, None, None), "unknown")
        self.assertEqual(tide_standard_state(200, None, 180), "above-level5")


class ObsUrlTest(unittest.TestCase):
    def test_観測値_url_は日付と観測点コードから組み立てる(self):
        self.assertEqual(
            build_tide_obs_url("20261202", "102331"),
            "https://www.jma.go.jp/bosai/tidelevel/data/tide/tide_obs_20261202_102331.json",
        )


if __name__ == "__main__":
    unittest.main()
