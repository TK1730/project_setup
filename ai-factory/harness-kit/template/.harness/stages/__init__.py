"""段階（stage）の約束事。すべての段階は run(ctx, opts) -> Result の形をしている。

factory.py は、段階の中身がエージェントかコマンドかを知らない。この形だけを頼りに順番に呼ぶ。
新しい段階を足すときは、このフォルダに <名前>.py を置き、config.json の pipeline に名前を書く。
"""
import importlib
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Result:
    ok: bool                # 合格か
    reason: str = ""        # 不合格の理由（1 行）
    evidence: str = ""      # 不合格の証拠。差し戻しにそのまま添える
    names: list = field(default_factory=list)  # 記録に残す不合格の名前（集計に使う）
    cost: float = 0.0       # かかった費用（USD）
    fatal: bool = False     # 差し戻しても直らない。実行を止めて人に渡す
    note: str = ""          # 合格のときに表示する 1 行
    data: dict = field(default_factory=dict)   # 後の段階に渡すもの


@dataclass
class Context:
    id: str                 # 計画の id
    run_id: str
    run_dir: Path           # この実行の記録を置くフォルダ
    work: Path              # 作業フォルダ（worktree）
    base: str               # 基準のコミット
    branch: str
    plan: dict              # 計画の JSON ブロック
    plan_rel: str           # 計画のパス（リポジトリのルートから）
    plan_text: str          # エージェントに渡す計画の本文
    config: dict
    env: dict
    attempt: int = 1
    max_attempts: int = 3
    feedback: str = ""      # 前の試行からの差し戻し
    no_pr: bool = False
    results: dict = field(default_factory=dict)  # 段階の名前 -> 直近の Result

    def out(self, stage, ext):
        """この段階の記録ファイルのパス。"""
        return self.run_dir / f"attempt-{self.attempt}-{stage}.{ext}"


def load(module):
    return importlib.import_module(f"stages.{module}").run
