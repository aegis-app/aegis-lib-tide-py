"""テスト: 潮位観測情報の取り込み (巡回と下書き化)。

Node 版 aegis-lib-tide の tests/source.test.ts の鏡像。観測点
単位の失敗はその観測点だけを見送り、マスタ・データ時刻の失敗は
全体を見送る (例外) ことを固定する。
"""

import json
import re
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401
from aegis_lib_tide import (
    TIDE_AREA_URL,
    TIDE_TIME_URL,
    TideSource,
    TideSourceError,
    build_tide_obs_url,
)

FIXTURES = Path(__file__).parent / "fixtures" / "tide"


def fixture_json(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def fake_fetch_json(fail_codes: frozenset = frozenset(), empty_codes: frozenset = frozenset()):
    """URL で振り分ける偽の取得関数。obs は函館・高松だけ実
    フィクスチャを返し、他の観測点は小さな合成観測を返す。
    empty_codes の観測点は観測休止中の実フィクスチャ (熊本
    188604 の空ファイル) を返す。"""

    def fetch(url: str):
        if url == TIDE_TIME_URL:
            return fixture_json("tide_time.json")
        if url == TIDE_AREA_URL:
            return fixture_json("tide_area.json")
        m = re.search(r"tide_obs_(\d{8})_(\d+)\.json$", url)
        assert m, f"想定外の URL: {url}"
        code = m.group(2)
        if code in fail_codes:
            raise Exception("404 を模した失敗")
        if code in empty_codes:
            # 📌 空ファイルは観測点コードを含むため、対象コードに差し替える
            return {**fixture_json("obs_empty_188604.json"), "station_code": code}
        if code == "102331":
            return fixture_json("obs_20261202_102331.json")
        if code == "177231":
            return fixture_json("obs_20261202_177231.json")
        return {
            "time": "2026-12-03T00:00:00+09:00",
            "station_code": code,
            "interval": 15,
            "tide": [30, 31],
            "departure": [3, 4],
        }

    return fetch


class FetchSnapshotsTest(unittest.TestCase):
    def test_全観測点の下書きが作られ函館は実フィクスチャの値になる(self):
        source = TideSource(fetch_json=fake_fetch_json())
        snapshots = source.fetch_snapshots()
        self.assertEqual(len(snapshots.failures), 0)
        self.assertEqual(len(snapshots.empty_scopes), 0)
        self.assertEqual(len(snapshots.drafts), 166)
        self.assertEqual(len(snapshots.fetched_scopes), 166)
        hakodate = next(d for d in snapshots.drafts if d.station_code == "102331")
        self.assertEqual(hakodate.key, "tide:102331")
        self.assertEqual(hakodate.station_name, "函館")
        self.assertEqual(hakodate.level_cm, -27)
        self.assertEqual(hakodate.departure_cm, -10)
        self.assertEqual(hakodate.astro_cm, -17)
        self.assertEqual(hakodate.standard_level4_cm, 130)
        self.assertEqual(hakodate.standard_state, "below")
        self.assertEqual(hakodate.time, hakodate.observed_at)
        self.assertEqual(hakodate.source_url, build_tide_obs_url("20261203", "102331"))

    def test_観測点の取得失敗はその観測点だけを見送る(self):
        source = TideSource(fetch_json=fake_fetch_json(frozenset({"102331"})))
        snapshots = source.fetch_snapshots()
        self.assertEqual(len(snapshots.drafts), 165)
        self.assertNotIn("102331", snapshots.fetched_scopes)
        self.assertEqual(len(snapshots.failures), 1)
        self.assertEqual(snapshots.failures[0].scope, "102331")

    def test_観測休止中の観測点は失敗ではなく観測なしとして見送る(self):
        # 📌 熊本 188604 の空ファイル (観測休止中) を混ぜる。通常の
        # 観測点だけ下書きになり、失敗にも取得済みスコープにも
        # 入らず empty_scopes にだけ集まる (判断記録 38)
        source = TideSource(
            fetch_json=fake_fetch_json(frozenset(), frozenset({"188604"}))
        )
        snapshots = source.fetch_snapshots()
        self.assertEqual(len(snapshots.failures), 0)
        self.assertEqual(snapshots.empty_scopes, ["188604"])
        self.assertEqual(len(snapshots.drafts), 165)
        self.assertEqual(len(snapshots.fetched_scopes), 165)
        self.assertNotIn("188604", snapshots.fetched_scopes)
        self.assertFalse(any(d.station_code == "188604" for d in snapshots.drafts))

    def test_全観測点が観測なしなら取得済みスコープは空になる(self):
        # 📌 ハブ側は fetched_scopes が空の巡回を失敗として扱うため
        # (判断記録 38 の閾値)、ここではその前提だけを固定する
        base = fake_fetch_json()

        def fetch(url: str):
            if url in (TIDE_TIME_URL, TIDE_AREA_URL):
                return base(url)
            m = re.search(r"tide_obs_(\d{8})_(\d+)\.json$", url)
            assert m, f"想定外の URL: {url}"
            return {**fixture_json("obs_empty_188604.json"), "station_code": m.group(2)}

        source = TideSource(fetch_json=fetch)
        snapshots = source.fetch_snapshots()
        self.assertEqual(len(snapshots.drafts), 0)
        self.assertEqual(len(snapshots.fetched_scopes), 0)
        self.assertEqual(len(snapshots.failures), 0)
        self.assertEqual(len(snapshots.empty_scopes), 166)

    def test_マスタが解釈できない場合は全体を見送る(self):
        base = fake_fetch_json()

        def fetch(url: str):
            if url == TIDE_AREA_URL:
                return {"broken": True}
            return base(url)

        source = TideSource(fetch_json=fetch)
        with self.assertRaisesRegex(TideSourceError, "観測点マスタ"):
            source.fetch_snapshots()

    def test_データ時刻が解釈できない場合は全体を見送る(self):
        base = fake_fetch_json()

        def fetch(url: str):
            if url == TIDE_TIME_URL:
                return {"time": "garbage"}
            return base(url)

        source = TideSource(fetch_json=fetch)
        with self.assertRaisesRegex(TideSourceError, "データ時刻"):
            source.fetch_snapshots()


if __name__ == "__main__":
    unittest.main()
