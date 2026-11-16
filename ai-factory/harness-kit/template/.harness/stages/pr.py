"""PR を作る段階。レーンを決め、本文を作り、push して gh pr create を呼ぶ。モデルは使わない。

opts: create（作るか）/ remote / draft / labels / reviewers / title（{title} {id} {ticket} が使える）/ body（本文のひな形）
"""
import shlex
import shutil

from common import HARNESS, git, matches, sh, tail
from stages import Result

LANE_TEXT = {
    "narrow": "狭い（戻せて範囲が狭い）。revert で戻せる",
    "wide": "広い（戻せるが範囲が広い）。呼び出し元への影響を確かめる: {files}",
    "closed": "**閉じたレーン（戻すのが難しい）。人が中身を必ず確かめる**: {files}",
}


def lane_of(files, config):
    """誤りを元に戻す費用でレーンを決める。モデルの自信は使わない。"""
    lanes = config.get("lanes", {})
    for lane in ("closed", "wide"):
        hit = [f for f in files if matches(f, lanes.get(lane, []))]
        if hit:
            return lane, hit
    return "narrow", []


def run(ctx, opts):
    files = git("diff", "--name-only", f"{ctx.base}...HEAD", cwd=ctx.work).splitlines()
    lane, lane_files = lane_of(files, ctx.config)
    verify = next((r for r in ctx.results.values() if "output" in r.data), None)
    findings = [f for r in ctx.results.values() for f in r.data.get("findings", []) if f.get("severity") != "important"]
    values = {
        "plan": ctx.plan_rel,
        "steps": "\n".join(f"{i}. {s['name']}" for i, s in enumerate(ctx.plan["steps"], 1)),
        "testing": tail(verify.data["output"], 15) if verify else "（この実行では verify の出力がない）",
        "attempts": f"{ctx.attempt}/{ctx.max_attempts}",
        "risk": LANE_TEXT[lane].format(files=", ".join(lane_files)),
        "review": "\n".join(f"- ({f.get('severity')}) `{f.get('file')}`: {f.get('reason')}" for f in findings) or "- 指摘なし",
    }
    body = (HARNESS / opts.get("body", "pr-body.md")).read_text(encoding="utf-8")
    for key, value in values.items():
        body = body.replace("{" + key + "}", value)
    body_file = ctx.run_dir / "pr-body.md"
    body_file.write_text(body, encoding="utf-8")
    title = opts.get("title", "{title}")
    for key in ("title", "ticket"):
        title = title.replace("{" + key + "}", ctx.plan[key])
    title = title.replace("{id}", ctx.id)

    data = {"lane": lane, "pr": None}
    where = f"ブランチ: {ctx.branch}　本文: {body_file}"
    if ctx.no_pr or not opts.get("create", True):
        return Result(ok=True, data=data, note=f"PR は作らなかった。{where}")
    if not git("remote", check=False) or not shutil.which("gh"):
        return Result(ok=True, data=data, note=f"リモートか gh がないので PR は作らなかった。{where}")

    cmd = f"git push -u {opts.get('remote', 'origin')} {ctx.branch} && gh pr create --head {ctx.branch} --title \"$PR_TITLE\" --body-file \"$PR_BODY\""
    if opts.get("draft"):
        cmd += " --draft"
    for flag, key in (("--label", "labels"), ("--reviewer", "reviewers")):
        for value in opts.get(key) or []:
            cmd += f" {flag} {shlex.quote(value)}"
    code, out = sh(cmd, cwd=ctx.work, env={**ctx.env, "PR_TITLE": title, "PR_BODY": str(body_file)})
    if code != 0:
        return Result(ok=False, data=data, reason="PR の作成に失敗した", evidence=tail(out, 15), names=["pr"])
    data["pr"] = out.strip().splitlines()[-1]
    return Result(ok=True, data=data, note=f"PR を作った: {data['pr']}")
