"""検証する段階。ゲート（.harness/verify.py）を、実装役とは別に実行する。pipeline から外せない。"""
import re
import sys

from common import git, sh, tail
from stages import Result


def run(ctx, opts):
    code, out = sh(f"{sys.executable} .harness/verify.py", cwd=ctx.work, env={**ctx.env, "HARNESS_SOURCE": "factory"})
    ctx.out("verify", "txt").write_text(out, encoding="utf-8")
    if code != 0:
        failed = re.search(r"^不合格: (.+)$", out, re.M)
        return Result(ok=False, reason="verify が不合格", evidence=tail(out, 80),
                      names=failed.group(1).split(", ") if failed else ["verify"])
    if git("status", "--porcelain", cwd=ctx.work):
        return Result(ok=False, reason="コミットされていない変更が残っている",
                      evidence=git("status", "--short", cwd=ctx.work), names=["uncommitted"])
    if git("rev-parse", "HEAD", cwd=ctx.work) == ctx.base:
        return Result(ok=False, reason="変更が 1 つもコミットされていない",
                      evidence="git log に新しいコミットがない", names=["no-change"])
    return Result(ok=True, data={"output": out})
