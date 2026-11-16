"""評価する段階。別のコンテキストの読み取り専用エージェントが、差分を読んで合否を返す。

prompt と criteria を変えれば、同じ部品でセキュリティレビューなど別の観点の評価も作れる。
"""
import copy
import json
import re

from agent import run_agent
from common import HARNESS, ROOT, git, log_event
from stages import Result

SCHEMA = {
    "type": "object",
    "required": ["verdict", "findings"],
    "properties": {
        "verdict": {"enum": ["pass", "fail"]},
        "findings": {"type": "array", "items": {
            "type": "object",
            "required": ["severity", "category", "file", "reason"],
            "properties": {
                "severity": {"enum": ["important", "nit", "pre-existing"]},
                "category": {"type": "string"},
                "file": {"type": "string"},
                "line": {"type": "integer"},
                "reason": {"type": "string"},
            },
        }},
    },
}


def categories_of(text):
    """基準の文書から、分類の名前（「- `名前`: 説明」の形の行）を取り出す。"""
    return re.findall(r"(?m)^\s*-\s*`([a-z0-9][a-z0-9-]*)`\s*[:：]", text)


def parse(result):
    """評価の結果を取り出す。読み取れなければ None（合格にはしない）。"""
    if not result:
        return None
    review = result.get("structured_output")
    if not isinstance(review, dict):
        text = str(result.get("result", ""))
        try:
            review = json.loads(text[text.find("{"):text.rfind("}") + 1])
        except (json.JSONDecodeError, ValueError):
            return None
    if not isinstance(review, dict) or not isinstance(review.get("findings"), list):
        return None
    return review


def run(ctx, opts):
    name = opts.get("_name", "review")
    prompt = (HARNESS / opts.get("prompt", "prompts/reviewer.md")).read_text(encoding="utf-8")
    criteria = ROOT / opts.get("criteria", "REVIEW.md")
    diff = git("diff", f"{ctx.base}...HEAD", cwd=ctx.work)
    if len(diff) > 60000:
        diff = diff[:60000] + "\n（長いので省略した。残りはファイルを読んで確かめる）"
    allowed, schema = [], SCHEMA
    if criteria.exists():
        text = criteria.read_text(encoding="utf-8")
        prompt += f"\n\n# 基準（{criteria.name}）\n\n{text}"
        allowed = categories_of(text)
    if allowed:
        # 分類の名前を、基準にあるものと other だけに絞る。名前がぶれると、繰り返しを数えられない
        schema = copy.deepcopy(SCHEMA)
        schema["properties"]["findings"]["items"]["properties"]["category"] = {"enum": allowed + ["other"]}
    prompt += f"\n\n# 計画\n\n{ctx.plan_text}\n\n# 差分\n\n```diff\n{diff}\n```\n"

    result, cost = run_agent(prompt, ctx, ctx.out(name, "json"), opts, read_only=True, schema=schema)
    review = parse(result)
    if review is None:
        # 原因を追えるように、エージェントが返した状態と出力の先頭を添える
        why = f"subtype={result.get('subtype')} / {str(result.get('result'))[:200]}" if result else "claude の出力が JSON ではない"
        return Result(ok=False, fatal=True, cost=cost,
                      reason=f"{name} の結果を読み取れなかった。読み取れない評価は合格にしない（{why}）")
    for f in review["findings"]:
        if allowed and f.get("category") not in allowed:
            f["category"] = "other"  # スキーマをすり抜けた名前も、ここで揃える
        log_event("review_finding", run=ctx.run_id, stage=name, severity=f.get("severity"),
                  category=f.get("category", "other"), file=f.get("file"), line=f.get("line"), reason=f.get("reason"))
    important = [f for f in review["findings"] if f.get("severity") == "important"]
    data = {"findings": review["findings"]}
    if important:
        evidence = "\n".join(f"{f.get('file')}:{f.get('line', '?')} [{f.get('category')}] {f.get('reason')}" for f in important)
        return Result(ok=False, cost=cost, data=data, reason=f"{name} で重要な指摘が出た", evidence=evidence,
                      names=[f"{name}:{f.get('category', 'other')}" for f in important])
    return Result(ok=True, cost=cost, data=data)
