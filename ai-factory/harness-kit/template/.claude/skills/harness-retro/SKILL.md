---
name: harness-retro
description: ファクトリーとフックの記録から、繰り返し起きている失敗を見つけ、ハーネスへの改善案を作る。「ハーネスを振り返って」「改善の候補を見て」「/harness-retro」、または factory.py が「改善の候補がある」と表示したときに使う。
---

# harness-retro: 失敗をハーネスの改善案に変える

記録に残った失敗を、二度と素通りしない検査に変えるための改善案を作る。
**改善案を書き出すところまでを行う。ハーネスのファイルは書き換えない。** 採用は人が決める。

## 手順

1. `python3 .harness/retro.py --json` を実行する。`candidates` が空なら、`metrics` を 3 行で報告して終わる。
1. 候補を上から最大 3 件選ぶ。`state` が `recurred`（対策したのに再発）のものを先に扱う。
1. 候補ごとに、下の 4 つを行う。
1. 改善案を `.harness/proposals/<日付>-<key を短くした名前>.md` に書き出す。
1. 人に、候補ごとの 1 行の要約と、改善案のファイル名を報告する。

### CAPTURE: 何が起きたかを証拠でつかむ

`evidence` の `run` から `.harness/runs/<run>/` を開き、`attempt-N-verify.txt`、`attempt-N-review.json`、`attempt-N-build.json` を読む。
「何をしたか / 本来どうすべきだったか」を 1 文にまとめる。記録から言えないことは書かない。

### CLASSIFY: 失敗を分類する

| 分類 | 現象 |
| :--- | :--- |
| `BLIND` | 必要なファイルを読まず、推測で変えた |
| `FLOODED` | コンテキストに情報が多すぎて、指示や制約を見落とした |
| `CLUMSY` | ツールやコマンドの使い方を誤った |
| `AMNESIAC` | 途中で、最初の目的や制約を忘れた |
| `OVERCONFIDENT` | 確かめずに、できたと宣言した |
| `STUCK` | 同じ効かない修正を繰り返した |
| `RECKLESS` | 範囲を超えて変えた、壊した |
| `DRIFTING` | 枝葉に気を取られて、目的からそれた |

### LOCATE: どの層の穴かを決める

プロンプトを書き足す前に、どの層で直すべきかを決める。

| 層 | 症状 | 直す場所 |
| :--- | :--- | :--- |
| ハーネス | 1 回の作業の中の誤り。道具、規約、範囲の逸脱 | `ratchet/checks/`、リンターのルール、`config.json` の `on_edit`・`frozen`・`protected`、`REVIEW.md` |
| ループ | 検証が弱くて誤りが通った。直らないまま回り続けた | `config.json` の `checks`、`prompts/reviewer.md`、差し戻しに付ける証拠 |
| グラフ | 計画の切り方や順番が悪い。上限まで試しても合格しない | `constraints.md`、`plan-ticket` スキル |

`gave-up:` の候補は、まずグラフの層（計画が大きすぎる、合格条件が曖昧、触るファイルが足りない）を疑う。

`uncategorized-findings` の候補は、`REVIEW.md` のどの分類にも当てはまらない指摘がたまっていることを表す。
`evidence` の `reason` を読み、同じ種類の問題をまとめて、`REVIEW.md` に足す基準（`` - `名前`: 説明 `` の形）を改善案にする。別々の問題なら、基準も分ける。

`revert:` の候補は、差し戻したコミットがまだ評価のケースになっていないことを表す。検証もレビューも通ったのに問題があった実例である。
`evidence` の `hint` にあるコマンドでケースを足すことを改善案にする。差し戻しの理由（何が問題だったか）は、記録から分からなければ人に聞く。
あわせて、なぜ `verify.py` とレビュー役の両方を通ったのかを調べ、検査か基準の改善案も出す。

### ENCODE: 改善案を作る

次の順で、上にあるものを優先する。下へ行くほど効きが弱い。

1. **検査スクリプト**（`ratchet/checks/<id>.sh`）。リポジトリのルートで実行され、失敗を見つけたら 0 以外で終わる。`grep` や `git diff` で書ける数行にする。
1. **リンターのルール、`on_edit`、`frozen`、`lanes`** などの設定。
1. **`REVIEW.md` の基準**。機械で判定できないが、レビューで見つけられるもの。`` - `分類の名前`: 説明 `` の形で書く。レビュー役はこの名前を指摘に付けるので、すでにある名前と意味が重ならないようにする。
1. **`constraints.md` の制約**。作業の切り方のように、検査にできないものだけ。

「次は気をつける」「必ず確認する」のような注意書きは改善案にしない。

`recurred` の候補では、対策を足す前に、前の対策（`ratchet_id`）がなぜ効かなかったかを調べて書く。
検査の条件が狭すぎたのか、別の経路で起きたのか、そもそも層が違ったのかを区別する。

## 改善案の形

```markdown
# <key>: <1 文の要約>

- 分類: <CLASSIFY の結果>
- 層: <harness | loop | graph>
- 根拠: <読んだ記録のパスと、そこから分かったこと>
- 再発の場合: <前の対策が効かなかった理由>

## 変更

<変える場所と、そのままコピーできる差分やスクリプト>

## 採用の手順

<検査スクリプトの場合>
python3 .harness/ratchet.py add <id> --class <分類> --layer <層> --covers <key> --summary "<要約>" --check <スクリプトのパス>
python3 .harness/ratchet.py prove <id> --red-ref <失敗が残っているコミット。記録の run のブランチ factory/<計画> など>

## 効いたかの確かめ方

<検査なら prove の赤と緑>
<レビュー役の指示や基準の変更なら、変更後のファイルを .harness/proposals/ に置き、次で採点する。「採用してよい」と出たものだけを採用する>
python3 .harness/eval.py run --prompt .harness/proposals/<変更後の reviewer.md>
python3 .harness/eval.py run --criteria .harness/proposals/<変更後の REVIEW.md>
```

## 書き換えないもの

`.harness/`、`.claude/`、`REVIEW.md`、リンターの設定を、このスキルの中で書き換えない。
書き出すのは `.harness/proposals/`（git の管理外）だけである。
