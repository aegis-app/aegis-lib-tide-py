"""契約テスト: Node 版 aegis-lib-tide との出力一致 (言語間契約)。

tests/fixtures/expected/ は Node 版 (dist ビルド) の変換器を実
フィクスチャへ通して得た出力そのもの。Python 版の出力
(to_dict() の辞書) がこれと完全一致することを固定する。
期待値の再生成は Node 版リポジトリで変換器をビルドし、
parse_tide_area_master / parse_tide_obs / parse_tide_time の
戻り値を JSON 化する (手順は README 参照)。

📌 表現差の扱い:
- フィールド名は Node 版と同じ camelCase (to_dict が変換する)
- 数値は IEEE 754 倍精度で両言語とも同一に往復する。整数は
  Python では int、期待値 JSON では数値として読み、== で一致する
- 観測点マスタの並び順は JavaScript の Object.keys 規則
  (整数様キーが数値昇順で前に出る) で決まる。Python 版も同じ
  規則を再現しているため、リストのまま順序込みで比較する
  (ファイル順とは異なることに注意)
"""

import json
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401
from aegis_lib_tide import (
    parse_tide_area_master,
    parse_tide_obs,
    parse_tide_time,
    tide_date_key,
)

FIXTURES = Path(__file__).parent / "fixtures"
TIDE = FIXTURES / "tide"
EXPECTED = FIXTURES / "expected"


def load(base: Path, name: str):
    return json.loads((base / name).read_text(encoding="utf-8"))


class NodeContractTest(unittest.TestCase):
    def test_観測点マスタ全166件が_node版と完全一致する(self):
        parsed = parse_tide_area_master(load(TIDE, "tide_area.json"))
        self.assertTrue(parsed.ok)
        actual = [s.to_dict() for s in parsed.value]
        self.assertEqual(actual, load(EXPECTED, "master.json"))

    def test_函館の観測値が_node版と完全一致する(self):
        parsed = parse_tide_obs(load(TIDE, "obs_20261202_102331.json"), "102331")
        self.assertTrue(parsed.ok)
        self.assertEqual(parsed.value.to_dict(), load(EXPECTED, "obs_102331.json"))

    def test_高松の観測値が_node版と完全一致する(self):
        parsed = parse_tide_obs(load(TIDE, "obs_20261202_177231.json"), "177231")
        self.assertTrue(parsed.ok)
        self.assertEqual(parsed.value.to_dict(), load(EXPECTED, "obs_177231.json"))

    def test_観測休止中の空ファイルは_node版と同じく観測なしになる(self):
        # 📌 Node 版の戻り値そのもの (value: null) を期待値として
        # 固定する。包が健全で観測値だけが空 = 観測なし (判断記録 38)
        parsed = parse_tide_obs(load(TIDE, "obs_empty_188604.json"), "188604")
        self.assertTrue(parsed.ok)
        actual = None if parsed.value is None else parsed.value.to_dict()
        self.assertEqual(actual, load(EXPECTED, "obs_empty_188604.json"))

    def test_データ時刻と日付キーが_node版と一致する(self):
        parsed = parse_tide_time(load(TIDE, "tide_time.json"))
        self.assertTrue(parsed.ok)
        self.assertEqual(parsed.value.to_dict(), load(EXPECTED, "time.json"))
        self.assertEqual(tide_date_key(parsed.value.time_iso), "20261203")


if __name__ == "__main__":
    unittest.main()
