"""claude -p の呼び出し。段階ごとの指定（モデル、予算、スキル、使えないツール）をここで引数に変える。

環境変数 CLAUDE_BIN で実行ファイルを差し替えられる（テスト用）。
"""
import json
import os
import subprocess


def run_agent(prompt, ctx, out_file, opts, read_only=False, schema=None):
    """エージェントを 1 回呼ぶ。(結果の JSON か None, 費用) を返す。

    opts: model / budget_usd / skills（使わせるスキルの名前）/ disallowed_tools
    read_only: ファイルの書き換えとコマンドの実行をさせない（評価する側の段階に使う）
    """
    if opts.get("skills"):
        prompt += "\n\n# 使うスキル\n\n作業を始める前に、Skill ツールで次のスキルを読み込んで従う: " + ", ".join(opts["skills"]) + "\n"
    cmd = [os.environ.get("CLAUDE_BIN", "claude"), "-p", prompt, "--permission-prompts", "none",
           "--max-budget-usd", str(opts.get("budget_usd", 2)), "--output-format", "json"]
    if opts.get("model"):
        cmd += ["--model", opts["model"]]
    disallowed = list(opts.get("disallowed_tools") or [])
    if read_only:
        cmd += ["--permission-mode", "plan", "--no-session-persistence"]
        disallowed += ["Edit", "Write", "NotebookEdit", "Bash"]
    else:
        cmd += ["--permission-mode", "auto"]
    if disallowed:
        cmd += ["--disallowed-tools", " ".join(dict.fromkeys(disallowed))]
    if schema:
        cmd += ["--json-schema", json.dumps(schema)]
    env = {**ctx.env, "HARNESS_NO_STOP_GATE": "1"} if read_only else ctx.env  # 読むだけの役は直せないので、完了のゲートで止めない
    p = subprocess.run(cmd, cwd=ctx.work, env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, errors="replace")
    out_file.write_text(p.stdout or p.stderr, encoding="utf-8")
    try:
        result = json.loads(p.stdout)
    except json.JSONDecodeError:
        return None, 0.0
    return result, result.get("total_cost_usd") or 0.0
