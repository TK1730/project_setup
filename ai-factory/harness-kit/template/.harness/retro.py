#!/usr/bin/env python3
"""記録を集計して、指標と改善の候補を出す。モデルを使わない（集計は正解が 1 つに決まる）。

  retro.py            人が読む形で表示する
  retro.py --json     harness-retro スキルが読む形で出力する
  retro.py --pending  まだ対策のない候補があれば終了コード 1（ファクトリーが通知に使う）

候補になるもの:
  check:<名前>     エージェントが完了を宣言したあとに、同じチェックが 2 回以上落ちた
  review:<分類>    同じ分類のレビュー指摘（important）が 2 回以上出た
  uncategorized-findings  基準のどの分類にも当てはまらない指摘（other）が 2 回以上出た
  gave-up:<計画>   ファクトリーが試行の上限で諦めた
  stop-giveup      Stop フックが止めるのを諦めた
  revert:<sha>     差し戻したコミットが、まだ評価のケース（eval.py）になっていない
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict

from common import HARNESS, LOG_DIR, git, read_jsonl

THRESHOLD = 2


def collect():
    events = read_jsonl(LOG_DIR / "events.jsonl")
    runs = read_jsonl(LOG_DIR / "runs.jsonl")
    ledger = [r for r in read_jsonl(HARNESS / "ratchet" / "failures.jsonl") if r.get("kind") == "failure"]

    hits = defaultdict(list)  # key -> [証拠になる出来事]
    uncategorized = []
    for e in events:
        # 手元で回した verify の赤は開発の途中なので数えない。
        # 数えるのは、エージェントが「終わった」と言ったあとに落ちたものだけ
        if e["kind"] == "verify" and not e["ok"] and e.get("source") in ("factory", "stop-hook"):
            for name in e["failed"]:
                name = "accept" if name.startswith("accept:") else name
                hits[f"check:{name}"].append(e)
        elif e["kind"] == "review_finding" and e.get("severity") == "important":
            if e.get("category", "other") == "other":
                uncategorized.append(e)  # 別々の問題が混ざるので、繰り返しとしては数えない
            else:
                hits[f"review:{e['category']}"].append(e)
        elif e["kind"] == "stop_giveup":
            hits["stop-giveup"].append(e)
    for r in runs:
        if r["result"] == "gave_up":
            hits[f"gave-up:{r['id']}"].append(r)

    covered = {}  # key -> 台帳の行
    for entry in ledger:
        for key in entry.get("covers") or []:
            covered[key] = entry

    candidates = []
    for key, evs in hits.items():
        single_ok = key.startswith("gave-up:") or key == "stop-giveup"
        if len(evs) < THRESHOLD and not single_ok:
            continue
        entry = covered.get(key)
        after = [e for e in evs if entry and e["ts"] > entry["ts"]]
        if entry and not after:
            continue  # 対策してから再発していない
        candidates.append({
            "key": key,
            "count": len(evs),
            "state": "recurred" if entry else "new",
            "ratchet_id": entry["id"] if entry else None,
            "last_seen": evs[-1]["ts"],
            "evidence": (after or evs)[-3:],
        })
    # 差し戻したコミットは、評価役が見逃した実例である。評価のケースにして、同じ見逃しを測れるようにする
    cased = {json.loads(p.read_text(encoding="utf-8")).get("source", "") for p in (HARNESS / "evals" / "cases").glob("*/case.json")}
    log = git("log", "--grep=^Revert", "-i", "--format=%H%x1f%s%x1f%b%x1e", check=False)
    for entry in filter(None, (e.strip() for e in log.split("\x1e"))):
        sha, subject, body = (entry.split("\x1f") + ["", ""])[:3]
        m = re.search(r"This reverts commit ([0-9a-f]{7,40})", body)
        if not m or any(c.startswith(m.group(1)) or m.group(1).startswith(c) for c in cased if c):
            continue
        candidates.append({
            "key": f"revert:{m.group(1)[:7]}", "count": 1, "state": "new", "ratchet_id": None,
            "last_seen": git("log", "-1", "--format=%cI", sha, check=False),
            "evidence": [{"revert_commit": sha, "subject": subject,
                          "hint": f"python3 .harness/eval.py add <名前> --kind bug --commit {m.group(1)[:12]} --note <何が問題だったか>"}],
        })
    if len(uncategorized) >= THRESHOLD:
        # 基準にない問題が続いている。中身を読んで、REVIEW.md に名前つきの基準を足す
        candidates.append({"key": "uncategorized-findings", "count": len(uncategorized), "state": "new",
                           "ratchet_id": None, "last_seen": uncategorized[-1]["ts"], "evidence": uncategorized[-5:]})
    candidates.sort(key=lambda c: (c["state"] != "recurred", -c["count"]))

    # 途中からやり直した実行は、1 回目で合格した割合などを歪めるので指標から除く
    done = [r for r in runs if r["result"] in ("passed", "gave_up") and not r.get("resumed_from")]
    passed = [r for r in done if r["result"] == "passed"]
    reverts = git("log", "--oneline", "--grep=^Revert", "-i", check=False).splitlines()
    metrics = {
        "runs": len(done),
        "passed": len(passed),
        "first_try": sum(1 for r in passed if r["attempts"] == 1),
        "gave_up": len(done) - len(passed),
        "avg_attempts": round(sum(r["attempts"] for r in done) / len(done), 2) if done else None,
        "cost_usd": round(sum(r.get("cost_usd") or 0 for r in runs), 2),
        "lanes": dict(Counter(r.get("lane") for r in passed)),
        "revert_commits": len(reverts),  # ガードレール。増えたら自動化を広げない
        "top_failed_checks": Counter(
            n for e in events if e["kind"] == "verify" for n in e["failed"]).most_common(5),
    }
    return {"metrics": metrics, "candidates": candidates}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--pending", action="store_true")
    args = ap.parse_args()
    report = collect()

    if args.pending:
        n = len(report["candidates"])
        if n:
            print(f"改善の候補が {n} 件ある。Claude Code で /harness-retro を実行する")
        sys.exit(1 if n else 0)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    m = report["metrics"]
    print("== 指標")
    print(f"ファクトリーの実行: {m['runs']} 件（合格 {m['passed']}、うち 1 回目で合格 {m['first_try']}、諦め {m['gave_up']}）")
    print(f"試行回数の平均: {m['avg_attempts']}　費用の合計: ${m['cost_usd']}　レーン: {m['lanes']}")
    print(f"Revert コミット: {m['revert_commits']} 件（増えていたら自動化を広げない）")
    print(f"よく落ちるチェック: {m['top_failed_checks']}")
    print("\n== 改善の候補")
    if not report["candidates"]:
        print("なし")
    for c in report["candidates"]:
        label = f"再発（{c['ratchet_id']} が効いていない）" if c["state"] == "recurred" else "新規"
        print(f"- {c['key']}　{c['count']} 回　{label}　最後: {c['last_seen']}")


if __name__ == "__main__":
    main()
