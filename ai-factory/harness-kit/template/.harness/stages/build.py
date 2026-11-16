"""実装する段階。エージェントが、計画のステップを順に実装してコミットする。"""
from agent import run_agent
from common import HARNESS
from stages import Result


def run(ctx, opts):
    prompt = (HARNESS / opts.get("prompt", "prompts/builder.md")).read_text(encoding="utf-8")
    constraints = (HARNESS / "constraints.md").read_text(encoding="utf-8")
    prompt = (f"{prompt}\n\n# 計画（{ctx.plan_rel}）\n\n{ctx.plan_text}\n\n"
              f"# これまでに学んだ制約\n\n{constraints}\n{ctx.feedback}")
    _, cost = run_agent(prompt, ctx, ctx.out("build", "json"), opts)
    # 実装役の「できた」は信用しない。合否は後の段階が決めるので、ここは常に先へ進める
    return Result(ok=True, cost=cost)
