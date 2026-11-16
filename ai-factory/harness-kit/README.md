# ハーネスキット

チケットから計画を人と作り、実装・検証・レビュー・PR の作成までを無人で進めるための土台。
人が関わるのは、計画の承認と PR のマージの 2 か所だけにする。
どのプロジェクトにも入れられるように、python3 の標準ライブラリだけで動く。

## 入れ方

```bash
python3 ai-factory/harness-kit/install.py ~/workspace/<対象のリポジトリ>
```

入れたあと、対象のリポジトリで次の 3 つを行う。

1. `.harness/config.json` の `checks` に、フォーマッター・リンター・型チェック・テストのコマンドを書く。
1. `python3 .harness/verify.py` が通ることを確かめる。
1. `.github/workflows/verify.yml` の TODO を埋め、GitHub のブランチ保護で `verify` を必須にする。

キットを新しくしたときは、`--update` を付けて入れ直す。
スクリプト・プロンプト・スキルだけが新しくなり、`config.json` や失敗台帳のようにプロジェクトで育てるファイルは変わらない。

## 流れ

```text
チケット
  │  /plan-ticket（人と対話）
  ▼
計画 .harness/plans/<id>.html ──【人】ブラウザで読み、factory.py approve <id>
  │
  │  factory.py run <id>（ここから無人）
  ▼
┌─ 実装（claude -p、専用の worktree とブランチ factory/<id>）
│    編集のたびに on_edit（フォーマッター・リンター）
│    終わろうとすると Stop フックが verify.py を実行
│  ▼
│  verify.py（checks + 失敗台帳の検査 + 合格条件 + 範囲 + ステップ）
│  ▼
│  レビュー（別のコンテキスト、読み取り専用、REVIEW.md が基準）
└─ 不合格なら理由と証拠を付けて実装へ差し戻す（3 回まで）
  ▼
レーン判定（narrow / wide / closed）→ push → PR ──【人】証拠を読んでマージ
```

3 回試して合格しなければ、実装ではなく計画に問題があるとみなして止まる。

同じ流れを図にしたものが `flow.html` にある。ブラウザで開いて見る。

## 部品

| ファイル | 役割 |
| :--- | :--- |
| `.harness/config.json` | チェックのコマンド、守るファイル、レーン、予算。プロジェクトごとに書く |
| `.harness/verify.py` | 唯一のゲート。手元、Stop フック、ファクトリー、CI が同じものを呼ぶ |
| `.harness/hooks.py` | Claude Code のフック。編集直後のチェックと、完了の宣言を止めるゲート |
| `.harness/factory.py` | 無人の実行。受け持つのは順番と差し戻しだけ |
| `.harness/stages/` | 段階ごとの部品。`build`（実装）、`verify`（検証）、`review`（評価）、`pr`（PR の作成） |
| `.harness/agent.py` | `claude -p` の呼び出し。モデル、予算、スキル、使えないツールの指定 |
| `.harness/plan.py` | 計画の確認と承認 |
| `.harness/pr-body.md` | PR の本文のひな形 |
| `.harness/plan-template.html` | 計画のひな形。見た目と、JSON ブロックからの描画を受け持つ |
| `.harness/ratchet.py` | 失敗台帳。失敗を検査にして残し、赤と緑を証明する |
| `.harness/retro.py` | 記録を集計し、指標と改善の候補を出す |
| `.harness/eval.py` | 評価役（レビュー役など）を、答えの分かっているケースで採点する |
| `.harness/evals/cases/` | 評価のケース。差し戻した変更や、問題のなかった変更から作る |
| `.harness/constraints.md` | 検査にできない制約。計画と実装のたびに読まれる |
| `.harness/prompts/` | 実装役とレビュー役の指示 |
| `.claude/skills/plan-ticket/` | チケットから計画を作るスキル |
| `.claude/skills/harness-retro/` | 記録から改善案を作るスキル |
| `REVIEW.md` | レビューの基準 |

## config.json の書き方

```json
{
  "checks": [
    { "name": "format", "run": "pnpm exec oxfmt --check ." },
    { "name": "lint", "run": "pnpm exec oxlint" },
    { "name": "typecheck", "run": "pnpm --filter frontend exec tsc --noEmit" },
    { "name": "test", "run": "pnpm --filter frontend test && (cd backend && go test ./...)" }
  ],
  "on_edit": [
    { "glob": "**/*.{ts,tsx}", "run": "pnpm exec oxfmt --write {file} && pnpm exec oxlint {file}" },
    { "glob": "backend/**/*.go", "run": "gofmt -w {file}" }
  ],
  "frozen": ["**/*.test.ts", "**/*_test.go"],
  "factory": { "setup": "pnpm install --frozen-lockfile" }
}
```

| 項目 | 意味 |
| :--- | :--- |
| `checks` | `verify.py` が順に実行するコマンド。終了コード 0 で合格。空のままだと不合格になる |
| `on_edit` | ファイルを編集した直後に実行するコマンド。`{file}` が編集したファイルに置き換わる |
| `protected` | 無人の実行では変えられないファイル（ハーネス自身、CI など） |
| `frozen` | すでにあるファイルは変えられず、新しく作ることはできるファイル。既存のテストを書き換えて通すのを防ぐ。計画が名指ししたファイルは変えられる |
| `lanes.closed` | 戻すのが難しい変更（マイグレーションなど）。PR に「人が必ず確かめる」と書かれる |
| `lanes.wide` | 戻せるが影響の広い変更（共有ユーティリティなど） |
| `factory.setup` | worktree を作った直後に実行するコマンド（依存の導入など） |
| `factory.max_attempts` | 差し戻しを含めた試行の上限 |
| `pipeline`、`stages` | 流れと、段階ごとの設定。下の「流れを変える」を参照 |

`glob` では、`*` は `/` をまたがず、`**` はまたぐ。`{ts,tsx}` のような波かっこも使える。

## ふだんの使い方

```bash
# 1. Claude Code で計画を作る（Issue の番号か文章を渡す）
/plan-ticket 123

# 2. ブラウザで開いた計画を読む。直したい点は、ページでコメントを書いて
#    「依頼文としてコピー」し、Claude Code に貼る

# 3. 承認し、コミットする（コマンドはページの下にも出ている）
python3 .harness/factory.py approve 123
git add .harness/plans/123.html && git commit -m "docs: 123 の計画"

# 4. 無人で実行する。合格すると PR ができる
python3 .harness/factory.py run 123
```

`--no-pr` を付けると PR を作らず、ブランチだけを残す。
実行の記録は `.harness/runs/<実行の id>/` に残る。

## 流れを変える

流れは `config.json` の `pipeline` に、段階の名前を並べて決める。

```json
"pipeline": { "loop": ["build", "verify", "review"], "after": ["pr"] },
"stages": {
  "build":  { "prompt": "prompts/builder.md", "model": "", "budget_usd": 5, "skills": [] },
  "review": { "prompt": "prompts/reviewer.md", "criteria": "REVIEW.md", "model": "", "budget_usd": 2 },
  "pr":     { "create": true, "remote": "origin", "title": "{title}", "body": "pr-body.md",
              "draft": false, "labels": [], "reviewers": [] }
}
```

| 項目 | 意味 |
| :--- | :--- |
| `pipeline.loop` | 上から順に実行する。どれかが不合格なら、理由と証拠を付けて先頭へ差し戻す |
| `pipeline.after` | `loop` に合格したあと、1 回だけ実行する |
| `stages.<名前>.module` | 使う部品（`stages/<部品>.py`）。省くと、段階の名前と同じ部品を使う |
| `model`、`budget_usd` | エージェントを使う段階の、モデルと 1 回あたりの費用の上限 |
| `skills` | その段階のエージェントに使わせるスキルの名前 |
| `pr.title` | PR の題名。`{title}`、`{ticket}`、`{id}` が使える（例: `feat(#{ticket}): {title}`） |

今の流れは `python3 .harness/factory.py pipeline` で確かめられる。

**観点の違う評価を足す**には、`review` の部品を別の指示で使い回す。

```json
"pipeline": { "loop": ["build", "verify", "review", "security"], "after": ["pr"] },
"stages": { "security": { "module": "review", "prompt": "prompts/security.md", "criteria": "SECURITY.md" } }
```

**新しい種類の段階を足す**には、`stages/<名前>.py` に `run(ctx, opts)` を書き、`pipeline` に名前を足す。
`factory.py` は直さない。約束事は `stages/__init__.py` にあり、受け取るのは作業フォルダ・計画・前の段階の結果、返すのは合否・理由・証拠・費用である。

**途中からやり直す**には `--from` を使う。残っているブランチを使い、その段階から実行する。

```bash
python3 .harness/factory.py run 123 --from pr       # PR の作成だけやり直す
python3 .harness/factory.py run 123 --from review   # レビューからやり直す
```

`verify` は `pipeline.loop` から外せず、`--from` で途中から始めるときも必ず先に実行される。

## 計画の形

計画は HTML 1 枚で、読み手ごとに部分が分かれている。

| 部分 | 形 | 読み手 |
| :--- | :--- | :--- |
| 目的、変更の内容（流れの図、インターフェースのコード、モックアップ）、リスク | HTML と SVG | 人、実装役、レビュー役 |
| 題名、状態、ステップ、合格条件 | HTML の中の JSON ブロック | `factory.py`、`verify.py` |
| 直してほしい点 | セクションごとのコメント欄と「依頼文としてコピー」 | 人から Claude Code へ |

見本が `example/7.html` にある。ブラウザで開くと、承認するときの画面が分かる。

ページの「実装のステップ」と「合格条件」は、JSON ブロックから描画される。
人が見るものと機械が実行するものが食い違わないようにするためである。

```json
{
  "title": "秒数を「〇時間〇分」で表示する",
  "status": "draft",
  "ticket": "123",
  "steps": [
    { "name": "formatDuration を追加する",
      "files": ["frontend/src/lib/time/formatDuration.ts", "frontend/src/lib/time/formatDuration.test.ts"],
      "done": "formatDuration のテストが通る" }
  ],
  "accept": [
    { "run": "pnpm --filter frontend test -- formatDuration", "why": "新しいテストが通る" }
  ]
}
```

| 項目 | 機械がすること |
| :--- | :--- |
| `status` | `approved` でなければ実行しない。実行中に計画が書き換えられたら止まる |
| `steps[].files` | どのステップにもないファイルを変えたら不合格。1 つのコミットが複数のステップにまたがっても不合格 |
| `steps` の順番 | 実装役に指示するが、検査はしない |
| `accept[].run` | 実行し、1 つでも終了コードが 0 以外なら不合格 |

ステップに書くのは「何を・どのファイルで・どうなれば終わりか」までで、関数の中の書き方は書かない。
変更の行数やファイル数の上限は設けていない。タスクによって適切な大きさが変わるためである。

## 自己改善の仕組み

戻り道が 2 本ある。

| 戻り道 | 働き |
| :--- | :--- |
| 修正のエッジ（短い） | 不合格を、理由と証拠を付けて実装へ差し戻す。いま走っている実行を直す |
| 学習のエッジ（長い） | 繰り返した失敗を検査や制約に変える。以後のすべての実行を直す |

学習のエッジは次のように回る。

1. **記録**: `verify.py`、フック、ファクトリーが、不合格・レビューの指摘・諦めを `.harness/log/` に残す。
1. **検出**: `retro.py` が記録を集計し、改善の候補を出す。ファクトリーは実行の終わりに候補の有無を表示する。
   候補になるのは、完了を宣言したあとに 2 回以上落ちたチェック、2 回以上出た同じ分類のレビュー指摘、上限まで試して諦めた実行である。
1. **提案**: Claude Code で `/harness-retro` を実行する。失敗を分類し、どの層の穴かを決め、改善案を `.harness/proposals/` に書き出す。ハーネスは書き換えない。
1. **採用**: 人が改善案を読み、採用するものを決める。
1. **証明**: 検査にしたものは、失敗の状態で赤、今の状態で緑になることを実演して台帳に残す。

   ```bash
   python3 .harness/ratchet.py add no-skipped-tests --class OVERCONFIDENT --covers check:test \
     --summary "テストを skip にして通した" --check path/to/check.sh
   python3 .harness/ratchet.py prove no-skipped-tests --red-ref factory/123
   ```

1. **再発の検知**: `--covers` で候補と対策を結び付けておくと、対策のあとに同じ失敗が起きたとき、`retro.py` が「再発」として先頭に出す。対策を足す前に、前の対策が効かなかった理由を調べる。

### 指摘の分類

`REVIEW.md` の基準は、`` - `missing-test`: 説明 `` のように、先頭に分類の名前を付けて書く。
レビュー役は、指摘の分類をこの中からしか選べない（どれにも当てはまらないときは `other`）。
同じ問題にいつも同じ名前が付くので、繰り返しを正しく数えられる。
`other` が 2 回以上たまると、`retro.py` が「基準にない問題が続いている」として候補に出す。

## レビュー役を採点する

レビュー役の指示（`prompts/reviewer.md`）や基準（`REVIEW.md`）を変えたとき、良くなったかどうかは読んでも分からない。
答えの分かっているケースで採点し、点が上がった変更だけを残す。

ケースは 2 種類あり、どちらも人が確かめた事実から作る。

| 種類 | もとにするもの | 正解 |
| :--- | :--- | :--- |
| `bug` | 差し戻した変更、人がレビューで止めた変更 | レビュー役が重要な指摘を出す |
| `clean` | マージして問題が出ていない変更 | レビュー役が重要な指摘を出さない |

`clean` も要る。`bug` だけだと、何にでも指摘を出すレビュー役が満点になる。

```bash
# ケースを足す（差し戻したコミットを bug に、問題のなかったコミットを clean に）
python3 .harness/eval.py add revert-123-null-check --kind bug --commit <sha> --note "null のときに落ちる"
python3 .harness/eval.py add pr-130-format --kind clean --commit <sha>

# 今の設定を採点して、基準として記録する
python3 .harness/eval.py run --baseline

# 変更案を採点する。基準と比べ、ケースごとの変化と、採用してよいかを表示する
python3 .harness/eval.py run --prompt .harness/proposals/reviewer-v2.md
python3 .harness/eval.py run --criteria .harness/proposals/REVIEW-v2.md
```

判定は次の決まりで出る。

- 悪くなったケースが 1 つでもあれば「採用しない」。平均が同じか上でも採用しない。
- 悪くなったケースがなく、良くなったケースがあれば「採用してよい」。
- エラーのケースがあれば「判断できない」。

ケースは、1 つのケースで 1 つの問題だけを確かめる形にする。
実装の誤りとテストの不備が同じ差分に入っていると、片方を見逃すようになった変更でも「見つけた」になり、悪化に気づけない。

差し戻し（Revert）のコミットがあり、まだケースになっていないものは、`retro.py` が改善の候補として出す。
レビュー役の出力は毎回少し変わるので、判断が割れるケースは `--repeat 3` のように繰り返して見る。
採点は本物のエージェントを呼ぶので費用がかかる。

指標は `python3 .harness/retro.py` で見る。
1 回目で合格した割合と試行回数の平均が良くなっているか、Revert コミットが増えていないかを見る。
Revert が増えているあいだは、`frozen` や `lanes` を緩めない。

## 設計の決定理由

- **ゲートを 1 本にした。** 手元で通って CI で落ちる、フックと CI で基準が違う、という食い違いをなくすためである。
- **チェックが空なら不合格にした。** 失敗できないゲートは、未検証の出力を速く作るだけになるためである。
- **計画を HTML にした。** 承認は人が関わる 2 か所のうちの 1 つであり、流れの図やモックアップがあるほうが速く正しく判断できるためである。機械が読む部分は JSON ブロックに分け、正本を 1 つに保っている。
- **ステップの順番は検査しない。** 実装してみて順番を入れ替えたほうがよい場合や、差し戻しの修正コミットが後から入る場合があるためである。検査するのは、コミットがステップをまたがないことだけである。
- **段階を部品に分け、約束事を 1 つに揃えた。** 入れ替えられるのは、ファイルを分けたからではなく、すべての段階が同じ形（`run(ctx, opts)` が合否・理由・証拠を返す）をしているからである。順番と差し戻しは `factory.py` の 1 か所にまとめ、流れ全体を追えるようにしている。
- **範囲の検査は git の差分で行う。** フックで編集を止めても、Bash 経由の変更は止められないためである。
- **実装役とレビュー役でコンテキストを分けた。** 書いた側に自己採点させると、思い込みを引きずるためである。レビュー役は読み取り専用で、読み取れない結果は合格にしない。
- **レーンはファイルのパスで決める。** モデルの自信は、モデルが自分で動かせる唯一の入力なので使わない。
- **改善案の採用は人が決める。** 作る側と評価する側を分けるためである。ハーネスを自分で書き換えるエージェントは、チェックを弱める方向にも書き換えられる。
- **平均ではなくケースごとに比べる。** あるケースが良くなっても、通っていた別のケースが落ちたら採用しない。平均だけを見ると、退行を見落とすためである。
- **評価の記録は本番の記録と分ける。** 評価で出た指摘が `retro.py` の集計に混ざると、繰り返す失敗の検出が狂うためである。
- **検査には赤の証明を求める。** 失敗を見つけられない検査は、安心だけを増やすためである。

## まだないもの

- リスクの低いレーンの自動マージ。まず指標をためてから決める。
- 人の時間（PR が人を待っている時間、コメントの数）の計測。GitHub の API から取れる。
- 実装役の採点。今、採点できるのは評価する側の段階だけである。
- 毎日の定期実行と、複数のエージェントによる指摘への投票。Claude Code チームの記事にはあるが、入れていない。
- 計画どうしの依存（複数の計画を並列に走らせるグラフ）。今は 1 件ずつ実行する。

## もとにした資料

`second-brain/references/ai/` の次の要約をもとにしている。

- `hanakoxbt-loops-and-graphs.md`: ループとグラフ、2 本の戻り道、影響範囲のレーン
- `beamnxw-agent-harness-loop-graph-engineering.md`: 失敗を直す層の切り分け
- `0xarcos-claude-code-failure-ratchet.md`: フックと失敗台帳、8 つの分類
- `claude-blog-claude-code-team-code-review.md`: `REVIEW.md`、リスクに応じた承認、往復回数の上限
- `claude-engineering-effective-harnesses-for-long-running-agents.md`: 記憶のないセッションへの引き継ぎ
- `swizec-auto-approve-and-merge-60p-of-prs.md`: 人の関与を実装の前と後へ移す

計画を HTML にする考え方は、Thariq Shihipar の記事 [Using Claude Code: The Unreasonable Effectiveness of HTML](https://claude.com/blog/using-claude-code-the-unreasonable-effectiveness-of-html) をもとにしている。
