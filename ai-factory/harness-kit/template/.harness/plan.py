"""計画の確認と承認。計画は .harness/plans/<id>.html で、機械が読むのは中の JSON ブロックだけである。"""
import re
import sys

from common import HARNESS, PLAN_BLOCK, ROOT, load_config, matches, parse_plan


def plan_path(plan_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", plan_id):
        sys.exit("計画の id は英数字・ハイフン・アンダースコアで書く")
    path = HARNESS / "plans" / f"{plan_id}.html"
    if not path.exists():
        sys.exit(f"計画がない: {path.relative_to(ROOT)}（Claude Code で /plan-ticket を実行して作る）")
    return path


def plan_problems(plan):
    problems = []
    if not plan["title"]:
        problems.append("title がない")
    if not plan["steps"]:
        problems.append("steps が空である。ステップは 1 つ以上要る")
    for i, step in enumerate(plan["steps"], 1):
        for key, label in (("name", "何をするか"), ("files", "触るファイル"), ("done", "終わったと言える状態")):
            if not step.get(key):
                problems.append(f"ステップ {i}: {key}（{label}）がない")
    if not plan["accept"]:
        problems.append("accept に、実行できるコマンド（run）が 1 つもない")
    return problems


def check(plan_id):
    path = plan_path(plan_id)
    plan = parse_plan(path)
    problems = plan_problems(plan)
    for p in problems:
        print(f"- {p}")
    if problems:
        sys.exit(1)
    config = load_config()
    print(f"計画は機械で判定できる形になっている（{len(plan['steps'])} ステップ、{len(plan['files'])} ファイル、合格条件 {len(plan['accept'])} 件）")
    # 承認する人が見落とさないように、特別な扱いになるファイルを知らせる
    for label, globs in (("閉じたレーン（戻すのが難しい）", config.get("lanes", {}).get("closed", [])),
                         ("frozen（既存のファイルを名指しで変える）", config.get("frozen", [])),
                         ("protected（無人では変えられないので不合格になる）", config.get("protected", []))):
        hit = [f for f in plan["files"] if matches(f, globs)]
        if hit:
            print(f"注意: {label}: {', '.join(hit)}")
    return path


def approve(plan_id):
    path = check(plan_id)
    text = path.read_text(encoding="utf-8")
    block = PLAN_BLOCK.search(text)
    body, n = re.subn(r'("status"\s*:\s*)"[^"]*"', r'\1"approved"', block.group(2), count=1)
    if n == 0:
        sys.exit("計画の JSON ブロックに status がない")
    path.write_text(text[:block.start(2)] + body + text[block.end(2):], encoding="utf-8")
    rel = path.relative_to(ROOT)
    print(f"承認した。コミットしてから実行する:\n  git add {rel} && git commit\n  python3 .harness/factory.py run {plan_id}")
