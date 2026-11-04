---
type: guideline
title: 'コミットの決まりごと'
description: 'このプロジェクトのコミットメッセージの形式、コミット時に動く lefthook のフック、コミットの分け方。'
tags: [development, git, commit, lefthook]
status: stable
verified: { by: claude-code/claude-opus-5-5, at: 2026-10-17T00:00:00Z }
stale_after: 2027-10-17T00:00:00Z
---

# コミットの決まりごと

このプロジェクトでコミットするときの決まりごと。コミットメッセージは `prefix(#issue): タイトル` の形式で書き、形式は lefthook の `commit-msg` フックが検査する。コミットは、どの時点でもビルドとテストが通る小さな単位に分ける。

## コミットメッセージの形式

1 行目（件名）を次の形式で書く。形式に合わないと、`commit-msg` フックがコミットを止める。

```text
prefix(#issue番号 または チケット番号): タイトル
```

- `(` の中は `#` と数字（例: `#18`）か、英数字・`_`・`-` だけのチケット番号（例: `PBT-45`）にする。
- `):` の後ろには半角スペースを 1 つ置き、タイトルを続ける。
- カッコは半角で書く。考え方は [半角・全角記号の使い分けルール](/knowledge/documentation/bracket-and-character-rules.md) による。
- `Merge` または `Revert` で始まるメッセージ（git が作るマージコミットや取り消しコミット）は検査しない。

```text
feat(#123): ユーザー登録画面の作成
fix(PBT-45): ログインボタンが反応しない問題を修正
```

### 使えるプレフィックス

使えるのは次の 7 つだけである。意味は `lefthook.yml` のエラーメッセージに書かれたものと同じにする。

| プレフィックス | 意味                                   |
| :------------- | :------------------------------------- |
| `feat`         | 新機能・新規ファイル追加               |
| `fix`          | バグ修正                               |
| `refactor`     | リファクタリング・コード改善・自動生成 |
| `delete`       | 機能・ファイルの削除                   |
| `revert`       | 修正の取り消し                         |
| `docs`         | ドキュメントの修正                     |
| `chore`        | 上記に当てはまらない雑多な修正         |

- `test` プレフィックスは無い。テストは、テスト対象のコードと同じコミットに入れ、そのコードのプレフィックスを使う。
- 新しいファイルを足すコミットは `feat` にする。テスト用のヘルパーのように、機能そのものではないファイルでも `feat` である（例: `feat(#18): テスト用の DB 接続を testutil.OpenDB にまとめる`）。
- `task gen:api` で生成したコードの更新は `refactor`（自動生成）に当たる。ただし、`openapi.yaml` に API を足して生成し直したコミットは、新機能として `feat` にしている。

### 件名と本文

- 件名には、何をどこへ変えたかを書く（例: `refactor(#18): ポモドーロ設定の保存を update パッケージに分ける`）。
- 主な変更のほかに付随する変更があれば、本文に書く。`git commit -m "件名" -m "本文"` のように `-m` を 2 回使うと、2 つ目が本文になる。

```bash
git commit -m "feat(#18): ポモドーロの設定値を返す Usecase を作成" \
  -m "テストの失敗メッセージの書き方を揃えるため repository_test.go も修正"
```

## コミット時に動くフック

`lefthook.yml` の `pre-commit` には次の 4 つのコマンドがあり、並列に動く。どれかが失敗すると、コミットは止まる。

| コマンド | 対象                                                       | すること                                                     |
| :------- | :--------------------------------------------------------- | :----------------------------------------------------------- |
| `go-fmt` | ステージした `backend/**/*.go`                             | `gofmt -w` で整形し、整形結果をステージし直す                |
| `go-vet` | `backend/**/*.go` をステージしたとき                       | `backend/` で `go vet ./...` を実行する                      |
| `lint`   | ステージした `*.{js,jsx,ts,tsx}`                           | `pnpm exec oxlint` で静的解析する                            |
| `fmt`    | ステージした `*.{js,jsx,ts,tsx,json,css,html,md,yaml,yml}` | `pnpm exec oxfmt --write` で整形し、整形結果をステージし直す |

- `go-fmt` と `fmt` は整形した結果をステージし直す（`stage_fixed: true`）。コミットされる内容が、ステージしたときの内容と変わることがある。
- `go-vet` はモジュール全体を調べるので、ステージしていないファイルの誤りでもコミットが止まる。

## コミットの分け方

### 層ごとに下から積む

1 つの機能を Repository、Usecase、Handler の 3 層で作るときは、層ごとに 1 コミットにする。下の層（Repository）から順にコミットし、どのコミットの時点でもビルドとテストが通るようにする。上の層から先にコミットすると、まだ無い下の層を呼ぶことになり、その時点のコミットがビルドできない。

```text
feat(#18): ポモドーロ設定を保存する Repository の Upsert を追加
feat(#18): ポモドーロ設定を保存する Usecase を追加
feat(#18): ポモドーロ設定の保存 API の Handler を実装
```

各コミットには、その層のコードとテストを一緒に入れる。

### ファイルの移動は git mv で 1 コミットにする

ファイルを移動するときは `git mv` を使い、元の場所からの削除と新しい場所への追加を同じコミットに入れる。こうすると、git が移動（rename）として記録し、`git log --follow` で移動前の履歴も辿れる。削除と追加を別のコミットに分けると、git は別のファイルとして扱う。

```bash
git mv backend/internal/pomodoro/settings/repository.go \
  backend/internal/pomodoro/settings/store/postgres/repository.go
```

git は削除と追加の中身がどれだけ似ているかで移動を判定する。移動と同時に中身を大きく書き換えると、移動として記録されないことがある。

### 表記だけの変更は分ける

全角カッコを半角に直すなど、振る舞いの変わらない表記の修正は、機能の変更とは別のコミットにする（例: `openapi.yaml` の説明文の全角カッコを半角に直した `chore(#18): 説明の文章を修正`）。機能の変更と混ぜると、レビューで本当の変更が見つけにくくなる。

### 生成コードは整形してから差分を見る

`task gen:api` で生成した `frontend/gen/api.ts` は、プロジェクトの整形ルール（`.oxfmtrc.json`）に沿っていない。そのままではファイル全体が差分に出るので、生成の後に整形してから差分を確かめる。

```bash
task gen:api
pnpm exec oxfmt frontend/gen/api.ts
git diff frontend/gen/api.ts
```

コミット時の `fmt` フックも整形するが、ステージする前の `git diff` では整形前の差分が見える。先に整形しておくと、`openapi.yaml` の変更に対応する部分だけが差分に残る。

### ファイルは名前を指定してステージする

`git add .` や `git add -A` を使わず、コミットに入れるファイルを名前で指定する。作業ツリーには、別の作業の変更や個人用のファイルが残っていることが多く、まとめてステージすると無関係な変更がコミットに混ざる。

```bash
git add backend/internal/testutil/db.go
git status
```

ステージした後は `git status` か `git diff --staged` で、入れたいファイルだけが入っているかを確かめる。

## 決定理由（Rationale）

- どのコミットでもビルドとテストが通るようにするのは、`git bisect` や `git revert` を、どのコミットに対しても安全に使えるようにするためである。
- 移動を rename として残すのは、ファイルの履歴（`git log --follow`、`git blame`）を移動の前まで辿れるようにするためである。

## See also

- [Task コマンドの注意点](/development/task-commands.md)
- [OpenAPI 仕様書の追加・変更手順](/backend/openapi.md)
- [半角・全角記号の使い分けルール](/knowledge/documentation/bracket-and-character-rules.md)
- [lefthook.yml](../../lefthook.yml)
