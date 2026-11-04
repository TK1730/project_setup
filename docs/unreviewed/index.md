# 未確認の文書

AI が書き、まだ人が内容を確かめていない文書の置き場所である。ここにある文書は正しい情報として扱わない。

確かめ終わった文書は、パスから `unreviewed/` を外した場所へ移し、移動先の `index.md` に項目を足す。文書内のリンクは移動先の場所を前提に書いてあるので、ここに置いている間は切れているものがある。

プロジェクト非依存の文書（references、knowledge）は、人の確認を待たずに本来の場所に置く。ここには、人が確かめる必要があるプロジェクト固有の文書だけを置く。

## プロジェクト固有

### development

- [ハーネス改善の仕組み](development/harness-improvement/) - AI と開発するときのやり方を、記録をもとに目的ごとに良くしていく仕組みの使い方。
- [migrate-to-e2e スキルの導入判断](development/migrate-to-e2e-adoption.md) - E2E テストの移行スキル migrate-to-e2e がこのプロジェクトで使えるかと、AGENTS.md の規定に照らした安全性の評価。

## 戻すときに足す目次の項目

`development/index.md` には、`harness-improvement/` の項目と、`commits.md` と `task-commands.md` の間に導入判断の項目を足す。
