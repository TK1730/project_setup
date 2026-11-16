"""ハーネスの共通処理。python3 の標準ライブラリだけで動かす。"""
import json
import os
import re
import subprocess
import time
from pathlib import Path

HARNESS = Path(__file__).resolve().parent
ROOT = HARNESS.parent
# worktree の中で動くときも、記録は元のリポジトリに集める（factory.py が環境変数で渡す）
LOG_DIR = Path(os.environ.get("HARNESS_LOG_DIR") or HARNESS / "log")

FAILURE_CLASSES = [
    "BLIND", "FLOODED", "CLUMSY", "AMNESIAC",
    "OVERCONFIDENT", "STUCK", "RECKLESS", "DRIFTING",
]


def load_config():
    return json.loads((HARNESS / "config.json").read_text(encoding="utf-8"))


def sh(cmd, cwd=None, env=None):
    """bash でコマンドを実行し、(終了コード, 標準出力と標準エラーを合わせた文字列) を返す。"""
    p = subprocess.run(
        ["bash", "-c", cmd], cwd=cwd or ROOT, env=env, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace",
    )
    return p.returncode, p.stdout


def git(*args, cwd=None, check=True):
    p = subprocess.run(
        ["git", *args], cwd=cwd or ROOT, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, errors="replace",
    )
    if check and p.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} が失敗した: {p.stderr.strip()}")
    return p.stdout.strip()


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def append_jsonl(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def log_event(kind, **data):
    """自己改善の材料になる出来事を 1 行ずつ記録する。"""
    append_jsonl(LOG_DIR / "events.jsonl", {"ts": now(), "kind": kind, **data})


def _glob_to_re(glob):
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif glob[i] == "?":
            out, i = out + "[^/]", i + 1
        elif glob[i] == "{" and "}" in glob[i:]:
            end = glob.index("}", i)
            out, i = out + "(?:" + "|".join(re.escape(x) for x in glob[i + 1:end].split(",")) + ")", end + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def matches(path, globs):
    """path が globs のどれかに当てはまるか。`*` は `/` をまたがず、`**` はまたぐ。`{a,b}` も使える。"""
    return any(_glob_to_re(g).match(path) for g in globs)


def changed_files(base):
    """base から変わったファイル（コミット済み・未コミット・未追跡のすべて）。"""
    names = set(git("diff", "--name-only", base).splitlines())
    names |= set(git("ls-files", "--others", "--exclude-standard").splitlines())
    return sorted(n for n in names if n)


def existed_at(base, path):
    p = subprocess.run(["git", "cat-file", "-e", f"{base}:{path}"], cwd=ROOT,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return p.returncode == 0


PLAN_BLOCK = re.compile(r'(<script type="application/json" id="plan">)(.*?)(</script>)', re.S)


def parse_plan(path):
    """計画（HTML）の中の JSON ブロックを読む。機械が使うのはこのブロックだけである。"""
    m = PLAN_BLOCK.search(Path(path).read_text(encoding="utf-8"))
    if not m:
        raise SystemExit(f"計画に JSON ブロック（<script type=\"application/json\" id=\"plan\">）がない: {path}")
    try:
        data = json.loads(m.group(2))
    except json.JSONDecodeError as e:
        raise SystemExit(f"計画の JSON ブロックを読めない: {path}: {e}")
    steps = [s for s in data.get("steps") or [] if isinstance(s, dict)]
    accept = [a for a in data.get("accept") or [] if isinstance(a, dict)]
    return {
        "title": str(data.get("title") or ""),
        "status": str(data.get("status") or ""),
        "ticket": str(data.get("ticket") or ""),
        "steps": steps,
        # 触ってよいファイルは、ステップのファイルを合わせたもの
        "files": sorted({f for s in steps for f in s.get("files") or []}),
        "accept": [a["run"] for a in accept if a.get("run")],
    }


def plan_for_agent(path):
    """エージェントに渡す計画の本文。見た目のための CSS と描画用のスクリプトは除く。"""
    text = Path(path).read_text(encoding="utf-8")
    text = re.sub(r"<style\b.*?</style>", "", text, flags=re.S)
    text = re.sub(r"<script>.*?</script>", "", text, flags=re.S)  # JSON ブロックは type 属性があるので残る
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def tail(text, n=40):
    lines = text.rstrip().splitlines()
    return "\n".join(lines[-n:])
