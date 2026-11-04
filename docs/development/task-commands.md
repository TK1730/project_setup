---
type: guideline
title: 'Task コマンドの注意点'
description: 'Taskfile.yaml のコマンドのうち、バックエンドの起動・テストと API の型生成で知っておくべき注意点。'
tags: [development, taskfile, go, testing, codegen]
status: stable
verified: { by: claude-code/claude-opus-5-5, at: 2026-10-17T00:00:00Z }
stale_after: 2027-10-17T00:00:00Z
---

# Task コマンドの注意点

`Taskfile.yaml` に定義したコマンドのうち、使い方を間違えやすいものの注意点。コマンドの一覧は [README.md](../../README.md) の「開発用コマンド」にある。

## バックエンドの起動（task back:dev）

`task back:dev` は、`backend/` で `go run ./cmd/server` を実行する。

- `go run` にはファイル（`./cmd/server/main.go`）ではなく、ディレクトリ（`./cmd/server`）を渡す。`cmd/server` には `main.go` と `server.go` があり、`main.go` だけを渡すと `server.go` の型が見つからずビルドに失敗する。
- `cmd/server` にファイルを足しても、ディレクトリを渡していればそのまま動く。

## バックエンドのテスト（task back:test）

`task back:test` は、`backend/` で `go test -v ./...` を実行する。

DB に接続するテストは、`backend/` で `-count=1` を付けて直接実行する。

```bash
cd backend
go test -count=1 ./...
```

- `go test` は成功した結果をキャッシュし、`(cached)` と表示して実行しないことがある。DB の中身はキャッシュの判断に使われないので、DB が変わっても前の結果が出ることがある。`-count=1` を付けると、キャッシュを使わずに毎回実行する。
- `task back:test` は `-count=1` を付けない。
- DB のテストは、開発用の DB（`host.docker.internal:5432` の `pbt_dev`）に接続する。接続できないとテストは失敗するので、先に Docker Compose の PostgreSQL を起動しておく。接続の手順は `internal/testutil` の `OpenDB` にまとめてあるが、`internal/pomodoro/record` のテストはまだ自分で `sql.Open` している。

考え方は [Go の Repository 層のテストの設計指針](/knowledge/backend/go-repository-testing.md) の「どの DB に対して実行するか」による。

## API の型生成（task gen:api）

`task gen:api` は、`task gen:api:front`（`frontend/gen/api.ts`）と `task gen:api:back`（`backend/gen/`）を実行する。生成した `frontend/gen/api.ts` は整形されていないので、生成の後に `pnpm exec oxfmt frontend/gen/api.ts` を実行する。理由は [コミットの決まりごと](/development/commits.md) の「生成コードは整形してから差分を見る」に書く。

## See also

- [コミットの決まりごと](/development/commits.md)
- [OpenAPI 仕様書の追加・変更手順](/backend/openapi.md)
- [マイグレーションの作成・適用手順](/database/migrations.md)
- [Taskfile.yaml](../../Taskfile.yaml)
