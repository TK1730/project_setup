#!/usr/bin/env python3
"""評価する段階（レビュー役など）を、答えの分かっているケースで採点する。

  eval.py add <名前> --kind bug|clean (--commit <sha> | --base <ref> --head <ref>) [--plan <id>] [--file <glob>] [--note <説明>]
  eval.py run [--stage review] [--prompt <ファイル>] [--criteria <ファイル>] [--model <名前>] [--repeat N] [--jobs N] [--baseline]
  eval.py list

ケースは、人が確かめた事実から作る。
  bug    問題があると分かっている差分（差し戻した PR、人がレビューで止めた変更）。評価役が重要な指摘を出せば正解
  clean  問題がないと分かっている差分（マージして問題が出ていない PR）。評価役が重要な指摘を出さなければ正解

使い方の中心は、評価役の指示や基準を変える前後で採点し、点が上がった変更だけを残すことである。
  1. 今の設定で  eval.py run --baseline         （基準を記録する）
  2. 変更案で    eval.py run --prompt 案.md      （基準と比べ、ケースごとの変化と、採用してよいかを表示する）
"""
import os
import sys
from pathlib import Path

EVALS = Path(__file__).resolve().parent / "evals"
# 評価で出た指摘を、本番の記録（retro.py の集計）に混ぜない。common を読み込む前に設定する
os.environ["HARNESS_LOG_DIR"] = str(EVALS / "log")

import argparse  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402

import plan as plans  # noqa: E402
from common import HARNESS, ROOT, git, load_config, matches, now, plan_for_agent  # noqa: E402
from stages import Context, load  # noqa: E402

CASES = EVALS / "cases"
RESULTS = EVALS / "results"
BASELINE = EVALS / "baseline.json"
NO_PLAN = "（計画は記録されていない。差分だけで判断する）"
GIT_LOCK = threading.Lock()  # worktree の作成と削除は同時に行わない


def load_cases(only=None):
    cases = []
    for path in sorted(CASES.glob("*/case.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        if only and case["name"] not in only:
            continue
        case["dir"] = path.parent
        cases.append(case)
    return cases


def cmd_add(args):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.name):
        sys.exit("名前は英小文字・数字・ハイフンで書く（例: revert-123-null-check）")
    case_dir = CASES / args.name
    if case_dir.exists():
        sys.exit(f"{args.name} はすでにある")
    if args.commit:
        base, head = f"{args.commit}^", args.commit
    elif args.base and args.head:
        base, head = args.base, args.head
    else:
        sys.exit("--commit <sha> か、--base <ref> と --head <ref> を指定する")
    base_sha = git("merge-base", base, head)
    head_sha = git("rev-parse", head)
    diff = subprocess.run(["git", "diff", "--binary", base_sha, head_sha], cwd=ROOT, text=True,
                          stdout=subprocess.PIPE, errors="replace").stdout
    if not diff.strip():
        sys.exit("差分が空である")
    case_dir.mkdir(parents=True)
    (case_dir / "diff.patch").write_text(diff, encoding="utf-8")
    (case_dir / "plan.txt").write_text(plan_for_agent(plans.plan_path(args.plan)) if args.plan else NO_PLAN, encoding="utf-8")
    case = {"name": args.name, "kind": args.kind, "base": base_sha, "source": head_sha,
            "expect_files": args.file, "note": args.note, "added": now()}
    (case_dir / "case.json").write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"ケースを追加した: {case_dir.relative_to(ROOT)}（{args.kind}、{diff.count(chr(10))} 行の差分）")


def cmd_list(_):
    cases = load_cases()
    for case in cases:
        print(f"{case['name']}\t{case['kind']}\t{case.get('note') or ''}")
    kinds = [c["kind"] for c in cases]
    print(f"合計 {len(cases)} 件（bug {kinds.count('bug')}、clean {kinds.count('clean')}）")
    if cases and (not kinds.count("bug") or not kinds.count("clean")):
        print("注意: bug と clean の両方が要る。片方だけだと、何でも指摘する（何も指摘しない）評価役が満点になる")


def run_case(case, module, opts, config, out_dir, rep):
    """1 つのケースを、本番と同じ部品で評価させ、正解かどうかを返す。"""
    work = Path(tempfile.mkdtemp(prefix="harness-eval-"))
    run_dir = out_dir / case["name"]
    run_dir.mkdir(parents=True, exist_ok=True)
    try:
        with GIT_LOCK:
            has_base = subprocess.run(["git", "cat-file", "-e", case["base"]], cwd=ROOT, stderr=subprocess.DEVNULL).returncode == 0
            base = case["base"] if has_base else git("rev-parse", "HEAD")
            git("worktree", "add", "--detach", str(work), base)
            patch = subprocess.run(["git", "apply", "--index", str(case["dir"] / "diff.patch")], cwd=work,
                                   text=True, stderr=subprocess.PIPE)
            if patch.returncode != 0:
                return {"outcome": "error", "ok": False, "detail": f"差分を当てられない: {patch.stderr.strip()[:200]}"}
            git("-c", "user.name=harness-eval", "-c", "user.email=harness-eval@example.invalid",
                "commit", "-q", "--no-verify", "-m", "eval case", cwd=work)
        ctx = Context(id=case["name"], run_id=f"eval-{out_dir.name}", run_dir=run_dir, work=work, base=base, branch="",
                      plan={}, plan_rel="", plan_text=(case["dir"] / "plan.txt").read_text(encoding="utf-8"),
                      config=config, env={**os.environ}, attempt=rep)
        result = load(module)(ctx, opts)
    finally:
        with GIT_LOCK:
            git("worktree", "remove", "--force", str(work), check=False)

    if result.fatal:
        return {"outcome": "error", "ok": False, "cost": result.cost, "detail": result.reason}
    findings = result.data.get("findings", [])
    important = [f for f in findings if f.get("severity") == "important"]
    out = {"cost": result.cost, "important": len(important), "nits": len(findings) - len(important),
           "detail": "; ".join(f"[{f.get('category')}] {f.get('file')}: {f.get('reason')}" for f in important)[:400]}
    if case["kind"] == "bug":
        expect = case.get("expect_files") or []
        hit = [f for f in important if not expect or matches(str(f.get("file")), expect)]
        out.update(outcome="caught" if hit else "missed", ok=bool(hit))
    else:
        out.update(outcome="clean" if not important else "false_positive", ok=not important)
    return out


def summarize(cases, per_case):
    bugs = [c["name"] for c in cases if c["kind"] == "bug"]
    cleans = [c["name"] for c in cases if c["kind"] == "clean"]
    rate = {name: sum(r["ok"] for r in runs) / len(runs) for name, runs in per_case.items()}
    return {
        "score": round(sum(rate.values()) / len(rate), 3) if rate else 0,
        "bugs_caught": round(sum(rate[n] for n in bugs), 2), "bugs": len(bugs),
        "clean_ok": round(sum(rate[n] for n in cleans), 2), "cleans": len(cleans),
        "nits_on_clean": sum(r.get("nits", 0) for n in cleans for r in per_case[n]),
        "errors": sum(r["outcome"] == "error" for runs in per_case.values() for r in runs),
        "cost_usd": round(sum(r.get("cost") or 0 for runs in per_case.values() for r in runs), 2),
        "rate": rate,
    }


def cmd_run(args):
    config = load_config()
    opts = {**config.get("stages", {}).get(args.stage, {}), "_name": args.stage}
    module = opts.get("module", args.stage)
    changed = []
    for key in ("prompt", "criteria"):
        if getattr(args, key):
            opts[key] = str(Path(getattr(args, key)).resolve())  # 絶対パスなら、部品はそのファイルを読む
            changed.append(f"{key}={getattr(args, key)}")
    if args.model:
        opts["model"] = args.model
        changed.append(f"model={args.model}")
    cases = load_cases(args.cases.split(",") if args.cases else None)
    if not cases:
        sys.exit("ケースがない。eval.py add で足す")

    stamp = time.strftime("%Y%m%d-%H%M%S") + ("-baseline" if args.baseline else "")
    label, n = stamp, 1
    while (RESULTS / label).exists():  # 同じ秒に 2 回実行しても記録を上書きしない
        n += 1
        label = f"{stamp}-{n}"
    out_dir = RESULTS / label
    out_dir.mkdir(parents=True)
    (EVALS / "log").mkdir(exist_ok=True)
    print(f"評価する段階: {args.stage}（部品: {module}）　変更: {', '.join(changed) or 'なし（今の設定）'}")
    print(f"ケース {len(cases)} 件 × {args.repeat} 回。1 回あたりの費用の上限は ${opts.get('budget_usd', 2)}")

    jobs = [(case, rep) for case in cases for rep in range(1, args.repeat + 1)]
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        outs = list(pool.map(lambda j: run_case(j[0], module, opts, config, out_dir, j[1]), jobs))
    per_case = {}
    for (case, _), out in zip(jobs, outs):
        per_case.setdefault(case["name"], []).append(out)

    summary = summarize(cases, per_case)
    report = {"label": label, "ts": now(), "stage": args.stage, "changed": changed, "summary": summary, "cases": per_case}
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    marks = {"caught": "○ 見つけた", "missed": "× 見逃した", "clean": "○ 指摘なし", "false_positive": "× 誤検知", "error": "！ エラー"}
    print()
    for case in cases:
        for r in per_case[case["name"]]:
            print(f"  {case['kind']:5} {case['name']:32} {marks[r['outcome']]}" + (f"  {r['detail']}" if r.get("detail") else ""))
    s = summary
    print(f"\n点: {s['score']}　bug を見つけた: {s['bugs_caught']}/{s['bugs']}　clean で誤検知なし: {s['clean_ok']}/{s['cleans']}"
          f"　clean での細かい指摘: {s['nits_on_clean']} 件　エラー: {s['errors']}　費用: ${s['cost_usd']}")
    print(f"記録: {out_dir.relative_to(ROOT)}/report.json")

    if args.baseline:
        BASELINE.write_text(json.dumps({"label": label, "ts": report["ts"], "summary": summary}, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
        print(f"基準として記録した: {BASELINE.relative_to(ROOT)}")
        return
    if not BASELINE.exists():
        print("基準がまだない。今の設定で eval.py run --baseline を実行すると、次から比べられる")
        return

    base = json.loads(BASELINE.read_text(encoding="utf-8"))["summary"]
    worse = [n for n, r in summary["rate"].items() if n in base["rate"] and r < base["rate"][n]]
    better = [n for n, r in summary["rate"].items() if n in base["rate"] and r > base["rate"][n]]
    print(f"\n基準との比較（基準の点: {base['score']}）")
    print(f"  良くなったケース: {', '.join(better) or 'なし'}")
    print(f"  悪くなったケース: {', '.join(worse) or 'なし'}")
    # 平均が上がっても、通っていたケースが落ちたら採用しない
    if summary["errors"]:
        print("判定: 判断できない（エラーのケースがある）")
        sys.exit(2)
    if worse or summary["score"] < base["score"]:
        print("判定: 採用しない（悪くなったケースがある）")
        sys.exit(1)
    if not better:
        print("判定: 変わらない（採用する理由がない）")
        return
    print("判定: 採用してよい（悪くなったケースがなく、良くなったケースがある）。採用したら eval.py run --baseline で基準を更新する")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("name")
    a.add_argument("--kind", required=True, choices=["bug", "clean"])
    a.add_argument("--commit", help="1 つのコミット（マージコミットなど）を差分にする")
    a.add_argument("--base")
    a.add_argument("--head")
    a.add_argument("--plan", help="計画の id。あれば評価役に渡す")
    a.add_argument("--file", action="append", default=[], help="bug のとき、指摘がこのファイル（glob）を指していれば正解とする")
    a.add_argument("--note", default="", help="何が問題だったか（評価役には渡さない）")
    a.set_defaults(func=cmd_add)
    r = sub.add_parser("run")
    r.add_argument("--stage", default="review")
    r.add_argument("--prompt")
    r.add_argument("--criteria")
    r.add_argument("--model")
    r.add_argument("--cases", help="カンマ区切りで、実行するケースを絞る")
    r.add_argument("--repeat", type=int, default=1, help="同じケースを繰り返す回数。評価役の出力は毎回少し変わる")
    r.add_argument("--jobs", type=int, default=3)
    r.add_argument("--baseline", action="store_true", help="この結果を基準として記録する")
    r.set_defaults(func=cmd_run)
    sub.add_parser("list").set_defaults(func=cmd_list)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
