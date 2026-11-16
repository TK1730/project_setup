#!/usr/bin/env python3
"""Claude Code のフックから呼ぶ。入力は標準入力の JSON。

  hooks.py post-edit   PostToolUse(Edit|Write)。編集したファイルにフォーマッターとリンターをかける
  hooks.py stop        Stop。verify.py が通るまで「完了」を止める

終了コード 2 は「止めて、標準エラーの内容をエージェントに返す」の意味である。
"""
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from common import HARNESS, LOG_DIR, ROOT, git, load_config, log_event, matches, sh, tail


def post_edit(data):
    file_path = (data.get("tool_input") or {}).get("file_path")
    if not file_path:
        return 0
    try:
        rel = Path(file_path).resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return 0  # リポジトリの外のファイル
    if not Path(file_path).exists():
        return 0
    for rule in load_config().get("on_edit", []):
        if not matches(rel, [rule["glob"]]):
            continue
        cmd = rule["run"].replace("{file}", shlex.quote(rel))
        code, out = sh(cmd)
        if code != 0:
            log_event("on_edit_fail", file=rel, cmd=rule["run"])
            print(f"編集直後のチェックに落ちた。先へ進む前に直す。\n$ {cmd}\n{tail(out, 30)}", file=sys.stderr)
            return 2
    return 0


def fingerprint():
    """作業ツリーの状態を表す値。前回合格したときと同じなら、verify をやり直さない。"""
    h = hashlib.sha256()
    h.update(git("rev-parse", "HEAD", check=False).encode())
    h.update(git("diff", "HEAD", check=False).encode())
    for name in git("ls-files", "--others", "--exclude-standard", check=False).splitlines():
        p = ROOT / name
        if p.is_file():
            st = p.stat()
            h.update(f"{name}:{st.st_size}:{st.st_mtime_ns}".encode())
    return h.hexdigest()


def stop(data):
    config = load_config()
    if not config.get("stop_gate", True) or os.environ.get("HARNESS_NO_STOP_GATE"):
        return 0
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    session = re.sub(r"[^A-Za-z0-9_-]", "", str(data.get("session_id", "nosession")))[:64]
    last_pass = LOG_DIR / "last-pass"
    counter = LOG_DIR / f"stop-{session}.count"

    fp = fingerprint()
    if last_pass.exists() and last_pass.read_text() == fp:
        return 0

    env = {**os.environ, "HARNESS_SOURCE": "stop-hook"}
    p = subprocess.run([sys.executable, str(HARNESS / "verify.py")], cwd=ROOT, env=env, text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace")
    if p.returncode == 0:
        last_pass.write_text(fingerprint())  # チェックがファイルを整形した場合に備えて取り直す
        counter.unlink(missing_ok=True)
        return 0

    blocks = int(counter.read_text()) + 1 if counter.exists() else 1
    limit = config.get("stop_gate_max_blocks", 3)
    if blocks > limit:
        # 同じところで回り続けるのを防ぐ。ここで通しても、ファクトリー側の verify と CI が残っている
        counter.unlink(missing_ok=True)
        log_event("stop_giveup", session=session)
        print(f"verify が {limit} 回続けて落ちたので、止めるのをやめた。未解決の不合格が残っている。", file=sys.stderr)
        return 0
    counter.write_text(str(blocks))
    print(
        f"まだ終われない（{blocks}/{limit}）。python3 .harness/verify.py が不合格である。\n"
        "原因を直してから終える。チェックや計画を書き換えて通してはいけない。\n"
        "直せないと判断したら、試したことと残った不合格を正直に報告する。\n\n" + tail(p.stdout, 80),
        file=sys.stderr,
    )
    return 2


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        data = {}
    if mode == "post-edit":
        sys.exit(post_edit(data))
    if mode == "stop":
        sys.exit(stop(data))
    sys.exit(f"使い方: {sys.argv[0]} post-edit|stop")


if __name__ == "__main__":
    main()
