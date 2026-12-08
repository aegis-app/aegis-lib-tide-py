# aegis-lib-tide (Python 版)

潮位観測情報 (気象庁「潮位観測情報」) の取り込みライブラリの Python 版。
Node 版 `aegis-lib-tide` の移植で、外部の開発者が自分のプログラムへ
解析処理を組み込めるよう、両言語で同じ挙動を提供する (二言語方針は
`https://github.com/aegis-app/aegis-lib-core/blob/main/SPLIT-PLAN.md` 参照)。

- 変換 (`convert`): データ時刻・観測点マスタ・観測値 JSON の構造化解釈。
  解釈健全性 (parse-health) を満たさない応答は `ok=False` で返す
- 巡回 (`source`): `TideSource.fetch_snapshots()` が観測点ごとの下書き
  (TideDraft) と、健全に取得できた観測点の集合 (fetched_scopes) を返す。
  観測点単位の失敗はその観測点だけを見送る。観測休止中などで観測値が
  空の観測点は失敗ではなく「観測なし」として見送り、empty_scopes に
  集める (変換は ok のまま value=None を返す。判断記録 38)
- 型 (`types`): `TideEvent` / `TideDraft` / `TideStandardState`
  (dataclass。属性は snake_case、`to_dict()` が Node 版と同一の
  camelCase 辞書を返す)

依存: `aegis-lib-core` (Python 版。ログ・JSON 取得)、Python 標準
ライブラリのみ (Python 3.11+)

## 使い方 (Python)

```python
from aegis_lib_tide import TideSource

snapshots = TideSource().fetch_snapshots()
for draft in snapshots.drafts:
    print(draft.station_name, draft.level_cm, draft.standard_state)
```

変換だけを使う場合 (取得は自前で行う組み込み):

```python
import json
from aegis_lib_tide import parse_tide_area_master, parse_tide_obs

master = parse_tide_area_master(json.load(open("tide_area.json")))
if master.ok:
    obs = parse_tide_obs(json.load(open("tide_obs_20261202_102331.json")), "102331")
    print(obs.value.level_cm)  # 最新の観測潮位 (cm)
```

## 使い方 (Node 版・参考)

```ts
import { TideSource } from "aegis-lib-tide";

const snapshots = await new TideSource().fetchSnapshots();
for (const draft of snapshots.drafts) {
  console.log(draft.stationName, draft.levelCm, draft.standardState);
}
```

## Node 版との契約 (言語間契約テスト)

- フィクスチャ (気象庁の実 JSON) は Node 版と同一のものを同梱する
- `tests/fixtures/expected/` は Node 版の変換器 (dist ビルド) の
  出力そのもので、Python 版の出力が完全一致することを
  `tests/test_contract.py` で固定している。再生成手順: Node 版
  リポジトリで `npm run build` し、`dist/src/convert.js` の
  `parseTideAreaMaster` / `parseTideObs` / `parseTideTime` を実
  フィクスチャへ通して戻り値を JSON 化し、本フォルダへ置く
- 表現差として意図的に残しているもの: 時刻解釈は ISO 8601 のみ
  (JavaScript の Date.parse が受ける旧来表記は受け付けない)、
  `tide_date_key` は解釈不能な入力に ValueError を送出する、
  drafts の並びはマスタ順で決定的 (Node 版は取得完了順で不定)。
  観測点マスタの並び順は JavaScript の Object.keys 規則まで
  再現して一致させている

## テスト

```sh
python -m unittest discover -s tests   # 23件 (変換12 + 巡回6 + 契約5)
```

ローカル開発では未インストールでも回せるよう、テストが兄弟
リポジトリ `aegis-lib-core-py` の src を自動で参照する。配布時は
`pip install ../aegis-lib-core-py` のように依存を導入すること。
