---
type: guideline
title: 'Node.js のバージョンのそろえ方'
description: 'Node.js 本体のバージョンを決めている場所と、@types/node のメジャーバージョンを本体にそろえる決まり、本体を上げるときの手順と確かめ方。'
tags: [development, nodejs, typescript, dependencies]
status: stable
verified:
  - { by: claude-code/claude-opus-5-5, at: 2026-10-22T00:00:00Z }
  - { by: human:TK1730, at: 2026-10-22T00:00:00Z }
stale_after: 2027-10-22T00:00:00Z
---

# Node.js のバージョンのそろえ方

Node.js 本体と、TypeScript が使う Node.js の型の情報（`@types/node`）は、メジャーバージョンをそろえる。
そろっていないと、本体にある関数を TypeScript が「ない」と判断したり、ほかのパッケージが求めるバージョンと合わずに警告が出たりする。

## バージョンを決めている場所

| 何か                 | 決めている場所                                                                          | 2026-10-22 時点 |
| :------------------- | :-------------------------------------------------------------------------------------- | :-------------- |
| Node.js 本体         | `.devcontainer/devcontainer.json` の `ghcr.io/devcontainers/features/node` の `version` | `24.20.0`       |
| 使ってよい本体の範囲 | ルートの `package.json` の `engines.node`                                               | `>=24`          |
| Node.js の型の情報   | `frontend/package.json` の `devDependencies` の `@types/node`                           | `^24.19.2`      |

- `@types/node` は、Node.js の関数や型の情報だけを持つパッケージで、動くコードは入っていない。
  動作は変わらず、TypeScript の型の検査の結果だけが変わる。
- 動作に要らないので、`dependencies` ではなく `devDependencies` に入れる。

## 本体を上げるときの手順

1. `.devcontainer/devcontainer.json` の `version` を上げ、devcontainer を作り直す。
1. メジャーバージョンが変わるなら、ルートの `package.json` の `engines.node` を直す。
1. `@types/node` を同じメジャーバージョンに上げる。

   ```bash
   pnpm --filter frontend add -D @types/node@^<メジャーバージョン>
   ```

   pnpm は、`package.json` に入れた版の番号を `^24.19.2` のように書き込む。

1. リポジトリの直下で、次のコマンドを流して確かめる。

   ```bash
   node -v                                         # 本体のバージョン
   pnpm --filter frontend exec tsc --noEmit        # 型の検査。エラーが出ないこと
   pnpm --filter frontend exec vitest run --project unit # 単体テスト。すべて通ること
   pnpm peers check                                # @types/node についての警告が出ないこと
   ```

## 決定理由

- 2026-10-22 に、本体が 24 なのに `@types/node` が 20 のままになっていた。
  Vitest 5 が `@types/node` 22 以上を求めていて、`pnpm peers check` で警告が出たことで気づいた。
  本体を上げるときに型を上げる手順が書かれていなかったためなので、手順として残す。

## See also

- [Task コマンドの注意点](/development/task-commands.md)
- [フロントエンドのアーキテクチャ](/frontend/architecture.md)
