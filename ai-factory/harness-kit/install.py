#!/usr/bin/env python3
"""ハーネスキットを、対象のリポジトリに入れる。

  python3 install.py <対象のリポジトリ>            # 入れる
  python3 install.py <対象のリポジトリ> --update   # スクリプト・プロンプト・スキルだけを新しくする

すでにあるファイルは上書きしない。--update でも、config.json、プロンプト、PR の本文のひな形、
constraints.md、REVIEW.md、失敗台帳、計画、CI の設定のように、プロジェクトごとに育てるファイルには触らない。
フックは .claude/settings.json に足す（すでにある設定は残す）。
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parent / "template"
# --update で上書きしてよいのは、キットの側で育てるファイルだけ
UPDATABLE = (".harness/common.py", ".harness/verify.py", ".harness/hooks.py", ".harness/ratchet.py",
             ".harness/retro.py", ".harness/factory.py", ".harness/plan.py", ".harness/agent.py", ".harness/eval.py",
             ".harness/stages/", ".harness/plan-template.html", ".harness/.gitignore",
             ".claude/skills/plan-ticket/", ".claude/skills/harness-retro/")
SETTINGS_SRC = ".claude/settings.harness.json"


def merge_hooks(target):
    ours = json.loads((TEMPLATE / SETTINGS_SRC).read_text(encoding="utf-8"))["hooks"]
    path = target / ".claude" / "settings.json"
    settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    hooks = settings.setdefault("hooks", {})
    added = []
    for event, groups in ours.items():
        existing = json.dumps(hooks.get(event, []))
        for group in groups:
            if group["hooks"][0]["command"] in existing:
                continue
            hooks.setdefault(event, []).append(group)
            added.append(event)
    if added:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return added


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--update", action="store_true")
    args = ap.parse_args()
    target = Path(args.target).resolve()
    if not (target / ".git").exists():
        sys.exit(f"git リポジトリではない: {target}")

    copied, skipped = [], []
    for src in sorted(p for p in TEMPLATE.rglob("*") if p.is_file()):
        rel = src.relative_to(TEMPLATE).as_posix()
        if rel == SETTINGS_SRC or "__pycache__" in rel:
            continue
        dest = target / rel
        if dest.exists() and not (args.update and rel.startswith(UPDATABLE)):
            skipped.append(rel)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        copied.append(rel)

    added = merge_hooks(target)
    print(f"コピーした: {len(copied)} 件")
    for rel in copied:
        print(f"  {rel}")
    if skipped:
        print(f"すでにあるので触らなかった: {len(skipped)} 件")
        for rel in skipped:
            print(f"  {rel}")
    print(f"フック: {', '.join(added) + ' を .claude/settings.json に足した' if added else '設定済み'}")
    if not args.update:
        print("\n次にやること:\n"
              "  1. .harness/config.json の checks に、フォーマッター・リンター・型チェック・テストのコマンドを書く\n"
              "  2. python3 .harness/verify.py が通ることを確かめる\n"
              "  3. .github/workflows/verify.yml の TODO を埋め、GitHub で verify を必須のチェックにする")


if __name__ == "__main__":
    main()
