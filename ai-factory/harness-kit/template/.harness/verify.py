#!/usr/bin/env python3
"""唯一のゲート。手元・Stop フック・ファクトリー・CI のすべてがこれを呼ぶ。

使い方:
  python3 .harness/verify.py                       # config.json の checks と、失敗台帳の検査
  python3 .harness/verify.py --base <ref> --plan <計画>  # 無人実行のときの範囲の検査も行う

1 つでも不合格なら終了コード 1 で終わる。
"""
import argparse
import os
import sys

from common import (HARNESS, changed_files, existed_at, git, load_config, log_event,
                    matches, parse_plan, read_jsonl, sh, tail)


def check_scope(base, plan, config):
    """無人実行で変えてはいけないファイルと、計画の外のファイルを見つける。"""
    problems = []
    allowed = plan["files"] if plan else None
    for path in changed_files(base):
        named = plan is not None and path in plan["files"]  # 計画が名指ししたファイルは人が承認済み
        if matches(path, config.get("protected", [])):
            problems.append(f"{path}: 無人実行では変えられない（protected）")
        elif matches(path, config.get("frozen", [])) and existed_at(base, path) and not named:
            problems.append(f"{path}: 既存のファイルは変えられない（frozen）。変えるなら計画で名指しする")
        elif allowed is not None and not matches(path, allowed):
            problems.append(f"{path}: 計画の「触るファイル」にない")
    return problems


def check_steps(base, plan):
    """1 つのコミットが複数のステップにまたがっていないかを確かめる。順番は確かめない。"""
    problems = []
    for sha in git("rev-list", "--no-merges", "--reverse", f"{base}..HEAD").splitlines():
        files = [f for f in git("diff-tree", "--no-commit-id", "--name-only", "-r", sha).splitlines() if f]
        if not files or any(all(matches(f, s.get("files") or []) for f in files) for s in plan["steps"]):
            continue
        subject = git("log", "-1", "--format=%s", sha)
        problems.append(f"{sha[:7]} {subject}: 1 つのステップに収まっていない（{', '.join(files)}）")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=os.environ.get("HARNESS_BASE"))
    ap.add_argument("--plan", default=os.environ.get("HARNESS_PLAN"))
    args = ap.parse_args()

    config = load_config()
    plan = parse_plan(args.plan) if args.plan else None
    failures = []  # (名前, 出力)
    passed = []

    def run(name, cmd):
        code, out = sh(cmd)
        if code == 0:
            passed.append(name)
        else:
            failures.append((name, f"$ {cmd}\n{tail(out)}\n(終了コード {code})"))

    checks = [c for c in config.get("checks", []) if c.get("run")]
    if not checks:
        failures.append(("config", ".harness/config.json の checks が空である。失敗できないゲートはゲートではない"))
    for c in checks:
        run(c["name"], c["run"])

    proved = {r["id"] for r in read_jsonl(HARNESS / "ratchet" / "failures.jsonl") if r.get("kind") == "proved"}
    for script in sorted((HARNESS / "ratchet" / "checks").glob("*.sh")):
        if script.stem not in proved:
            print(f"注意: ratchet:{script.stem} は赤と緑の証明がまだない（ratchet.py prove）", file=sys.stderr)
        run(f"ratchet:{script.stem}", f"bash {script}")

    if plan:
        for i, cmd in enumerate(plan["accept"], 1):
            run(f"accept:{i}", cmd)
    if args.base:
        problems = check_scope(args.base, plan, config)
        if problems:
            failures.append(("scope", "\n".join(problems)))
        else:
            passed.append("scope")
        if plan:
            problems = check_steps(args.base, plan)
            if problems:
                failures.append(("steps", "\n".join(problems) + "\nコミットをステップごとに分け直す（1 ステップ = 1 つ以上のコミット）"))
            else:
                passed.append("steps")

    source = os.environ.get("HARNESS_SOURCE", "manual")
    log_event("verify", source=source, ok=not failures, failed=[n for n, _ in failures],
              run=os.environ.get("HARNESS_RUN"))
    print(f"合格: {', '.join(passed) or 'なし'}")
    if failures:
        print(f"不合格: {', '.join(n for n, _ in failures)}")
        for name, out in failures:
            print(f"\n--- {name} ---\n{out}")
        sys.exit(1)


if __name__ == "__main__":
    main()
