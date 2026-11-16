#!/usr/bin/env python3
"""承認済みの計画 1 件を、config.json の pipeline のとおりに無人で進める。

  factory.py check <id>      計画が機械で判定できる形になっているかを確かめる
  factory.py approve <id>    人が計画を承認する
  factory.py pipeline        今の流れ（どの段階をどの順に実行するか）を表示する
  factory.py run <id> [--from <段階>] [--no-pr] [--keep]

このファイルが受け持つのは、順番と差し戻しだけである。各段階が何をするかは stages/ にある。

  pipeline.loop   上から順に実行する。どれかが不合格なら、理由と証拠を付けて先頭へ差し戻す（最大 max_attempts 回）
  pipeline.after  loop に合格したあと、1 回だけ実行する

--from は、残っているブランチを使って途中の段階からやり直す。その場合も verify は必ず先に実行する。
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

import plan as plans
from common import (HARNESS, LOG_DIR, ROOT, append_jsonl, git, load_config, log_event, now, parse_plan,
                    plan_for_agent, sh, tail)
from stages import Context, load

DEFAULT_PIPELINE = {"loop": ["build", "verify", "review"], "after": ["pr"]}


def read_pipeline(config):
    """流れを読み、実行できる形かを確かめる。[(段階の名前, 部品の名前, 設定)] を loop と after に分けて返す。"""
    pipeline = config.get("pipeline") or DEFAULT_PIPELINE
    stage_opts = config.get("stages", {})

    def resolve(names):
        out = []
        for name in names:
            opts = {**stage_opts.get(name, {}), "_name": name}
            module = opts.get("module", name)
            if not (HARNESS / "stages" / f"{module}.py").exists():
                sys.exit(f"pipeline の段階 {name} の部品がない: .harness/stages/{module}.py")
            out.append((name, module, opts))
        return out

    loop, after = resolve(pipeline.get("loop", [])), resolve(pipeline.get("after", []))
    if not any(module == "verify" for _, module, _ in loop):
        sys.exit("pipeline.loop に verify がない。検証のない流れは実行しない")
    names = [n for n, _, _ in loop + after]
    if len(names) != len(set(names)):
        sys.exit("pipeline に同じ名前の段階が 2 つある")
    return loop, after


def cmd_pipeline(_):
    loop, after = read_pipeline(load_config())
    for label, stages in (("loop（不合格なら先頭へ差し戻す）", loop), ("after（合格したあとに 1 回）", after)):
        print(label)
        for name, module, opts in stages:
            shown = {k: v for k, v in opts.items() if k not in ("_name", "module") and v not in ("", [], None)}
            print(f"  {name}" + (f"（部品: {module}）" if module != name else "") + (f"  {json.dumps(shown, ensure_ascii=False)}" if shown else ""))


def cmd_run(args):
    config = load_config()
    fc = config.get("factory", {})
    max_attempts = fc.get("max_attempts", 3)
    loop, after = read_pipeline(config)
    all_names = [n for n, _, _ in loop + after]
    if args.start and args.start not in all_names:
        sys.exit(f"--from の段階が pipeline にない: {args.start}（あるのは {', '.join(all_names)}）")

    path = plans.plan_path(args.id)
    rel_plan = path.relative_to(ROOT).as_posix()
    plan = parse_plan(path)
    if plan["status"] != "approved":
        sys.exit(f"計画が承認されていない（status: {plan['status'] or 'なし'}）。python3 .harness/factory.py approve {args.id}")
    if plans.plan_problems(plan):
        sys.exit(f"計画に不備がある。python3 .harness/factory.py check {args.id}")
    if git("status", "--porcelain", "--", rel_plan) or not git("ls-files", "--", rel_plan):
        sys.exit(f"計画がコミットされていない: {rel_plan}")

    branch = f"factory/{args.id}"
    work = HARNESS / "worktrees" / args.id
    state_file = HARNESS / "runs" / f"{args.id}.state.json"
    (HARNESS / "runs").mkdir(exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    if args.start:
        if not git("branch", "--list", branch) or not state_file.exists():
            sys.exit(f"--from で続きから実行するには、前回のブランチ {branch} が要る")
        base = json.loads(state_file.read_text())["base"]
        if not work.exists():
            git("worktree", "add", str(work), branch)
    else:
        if work.exists() or git("branch", "--list", branch):
            sys.exit(f"前回の実行が残っている。続きからなら --from <段階>、やり直すなら消す:\n"
                     f"  git worktree remove --force {work.relative_to(ROOT)}; git branch -D {branch}")
        base = git("rev-parse", "HEAD")
        git("worktree", "add", "-b", branch, str(work), base)
        state_file.write_text(json.dumps({"base": base, "branch": branch}))

    stamp = f"{args.id}-{time.strftime('%Y%m%d-%H%M%S')}"
    run_id, n = stamp, 1
    while (HARNESS / "runs" / run_id).exists():  # 同じ秒に 2 回実行しても記録を上書きしない
        n += 1
        run_id = f"{stamp}-{n}"
    run_dir = HARNESS / "runs" / run_id
    run_dir.mkdir(parents=True)
    env = {**os.environ, "HARNESS_BASE": base, "HARNESS_PLAN": rel_plan,
           "HARNESS_LOG_DIR": str(LOG_DIR.resolve()), "HARNESS_RUN": run_id}
    ctx = Context(id=args.id, run_id=run_id, run_dir=run_dir, work=work, base=base, branch=branch, plan=plan,
                  plan_rel=rel_plan, plan_text=plan_for_agent(path), config=config, env=env,
                  max_attempts=max_attempts, no_pr=args.no_pr)
    plan_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    record = {"ts": now(), "id": args.id, "run": run_id, "result": "error", "attempts": 0,
              "cost_usd": 0.0, "lane": None, "failed": [], "pr": None, "resumed_from": args.start}

    def finish(result, message, keep=False, code=None):
        record["result"] = result
        record["cost_usd"] = round(record["cost_usd"], 4)
        append_jsonl(LOG_DIR / "runs.jsonl", record)
        print(f"\n{message}\n記録: {run_dir.relative_to(ROOT)}　費用: ${record['cost_usd']}")
        if result == "passed" and not keep and not args.keep:
            git("worktree", "remove", "--force", str(work), check=False)
        else:
            print(f"作業フォルダを残した: {work.relative_to(ROOT)}（ブランチ {branch}）")
        sys.stdout.flush()
        subprocess.run([sys.executable, str(HARNESS / "retro.py"), "--pending"], cwd=ROOT)
        sys.exit(code if code is not None else (0 if result == "passed" else 1))

    def run_stage(name, module, opts):
        print(f"== 試行 {ctx.attempt}/{max_attempts}: {name}")
        sys.stdout.flush()
        result = load(module)(ctx, opts)
        record["cost_usd"] += result.cost
        ctx.results[name] = result
        for key in ("lane", "pr"):
            if key in result.data:
                record[key] = result.data[key]
        # 計画は人が承認した契約なので、どの段階のあとでも書き換えられていないかを確かめる
        if hashlib.sha256((work / rel_plan).read_bytes()).hexdigest() != plan_hash:
            log_event("plan_tampered", run=run_id, stage=name)
            finish("error", f"停止: {name} の途中で計画が書き換えられた（git diff で確かめる）")
        if result.fatal:
            finish("error", f"停止: {result.reason}")
        if result.ok and result.note:
            print(result.note)
        return result

    if fc.get("setup") and not args.start:
        print(f"== 準備: {fc['setup']}")
        code, out = sh(fc["setup"], cwd=work, env=env)
        if code != 0:
            (run_dir / "setup.txt").write_text(out, encoding="utf-8")
            finish("error", f"停止: 準備のコマンドが失敗した\n{tail(out, 20)}")

    # --from のときも検証は飛ばさない。途中から始める場合は、verify を先に実行する
    verify_stages = [s for s in loop if s[1] == "verify"]
    start_in_after = args.start in [n for n, _, _ in after]
    if start_in_after:
        first = verify_stages
    elif args.start:
        index = [n for n, _, _ in loop].index(args.start)
        first = [s for s in verify_stages if s not in loop[index:]] + loop[index:]
    else:
        first = loop

    for attempt in range(1, max_attempts + 1):
        ctx.attempt = record["attempts"] = attempt
        print()
        failed = None
        for name, module, opts in (first if attempt == 1 else loop):
            result = run_stage(name, module, opts)
            if not result.ok:
                failed = (name, result)
                break
        if failed is None:
            break
        name, result = failed
        record["failed"].append(result.names or [name])
        print(f"差し戻し: {result.reason}")
        if start_in_after:
            finish("error", f"停止: {args.start} の前の検証に落ちた。--from {loop[0][0]} でやり直す")
        # 不合格を、単位・判定・理由・証拠・範囲を付けて先頭の段階へ差し戻す
        ctx.feedback = (
            f"\n# 差し戻し（試行 {attempt} は {name} で不合格）\n\n"
            f"- 対象: この計画の変更（ブランチ {branch}）\n- 判定: 不合格\n- 理由: {result.reason}\n"
            f"- 範囲: 下の証拠が指す箇所だけを直す。合格しているステップは書き直さない。計画のファイル以外には触れない\n\n"
            f"## 証拠\n\n```text\n{result.evidence}\n```\n"
        )
    else:
        log_event("gave_up", run=run_id, failed=record["failed"])
        finish("gave_up", f"停止: {max_attempts} 回試して合格しなかった。実装ではなく計画を見直す（{rel_plan}）")

    print(f"\n== 合格（試行 {record['attempts']} 回）")
    stages_after = after[[n for n, _, _ in after].index(args.start):] if start_in_after else after
    for name, module, opts in stages_after:
        result = run_stage(name, module, opts)
        if not result.ok:
            finish("passed", f"実装は合格したが、{name} が失敗した: {result.reason}\n{result.evidence}\n"
                             f"直してから続きを実行する: python3 .harness/factory.py run {args.id} --from {name}", keep=True, code=1)
    finish("passed", f"完了。レーン: {record['lane'] or '未判定'}" + (f"　PR: {record['pr']}" if record["pr"] else ""))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, func in (("check", lambda a: plans.check(a.id)), ("approve", lambda a: plans.approve(a.id))):
        p = sub.add_parser(name)
        p.add_argument("id")
        p.set_defaults(func=func)
    sub.add_parser("pipeline").set_defaults(func=cmd_pipeline)
    r = sub.add_parser("run")
    r.add_argument("id")
    r.add_argument("--from", dest="start", metavar="段階", help="残っているブランチを使い、この段階からやり直す")
    r.add_argument("--no-pr", action="store_true", help="PR を作らず、ブランチだけ残す")
    r.add_argument("--keep", action="store_true", help="合格しても作業フォルダを消さない")
    r.set_defaults(func=cmd_run)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
