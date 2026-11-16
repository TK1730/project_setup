#!/usr/bin/env python3
"""失敗台帳（Failure Ratchet）。一度起きた失敗を、機械が検出できる検査にして残す。

  ratchet.py add <id> --class <分類> --summary <何が起きたか> --check <検査スクリプト> [--covers <retro の key>]
  ratchet.py prove <id> --red-ref <失敗が残っている git ref>
  ratchet.py prove <id> --red-patch <失敗を再現するパッチ>
  ratchet.py list

検査は .harness/ratchet/checks/<id>.sh に置かれ、verify.py が毎回実行する。
検査スクリプトは、リポジトリのルートで実行され、失敗を見つけたら 0 以外で終わる。
prove は、検査が失敗の状態で赤、今の状態で緑になることを実演して台帳に記録する。
"""
import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from common import FAILURE_CLASSES, HARNESS, ROOT, append_jsonl, git, now, read_jsonl, sh, tail

LEDGER = HARNESS / "ratchet" / "failures.jsonl"
CHECKS = HARNESS / "ratchet" / "checks"


def entries():
    """台帳の行を id ごとにまとめる。"""
    out = {}
    for r in read_jsonl(LEDGER):
        if r.get("kind") == "failure":
            out[r["id"]] = {**r, "proved": None}
        elif r.get("kind") == "proved" and r["id"] in out:
            out[r["id"]]["proved"] = r
    return out


def cmd_add(args):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", args.id):
        sys.exit("id は英小文字・数字・ハイフンで書く（例: no-skipped-tests）")
    if args.id in entries():
        sys.exit(f"{args.id} はすでに台帳にある")
    src = Path(args.check)
    if not src.is_file():
        sys.exit(f"検査スクリプトがない: {src}")
    CHECKS.mkdir(parents=True, exist_ok=True)
    dest = CHECKS / f"{args.id}.sh"
    if src.resolve() != dest.resolve():
        shutil.copyfile(src, dest)
    append_jsonl(LEDGER, {
        "kind": "failure", "id": args.id, "ts": now(), "class": args.failure_class,
        "summary": args.summary, "layer": args.layer, "covers": args.covers,
        "check": f".harness/ratchet/checks/{args.id}.sh",
    })
    print(f"台帳に追加した: {args.id}\n次に証明する: python3 .harness/ratchet.py prove {args.id} --red-ref <ref>")


def cmd_prove(args):
    if args.id not in entries():
        sys.exit(f"{args.id} は台帳にない")
    script = CHECKS / f"{args.id}.sh"

    code, out = sh(f"bash {script}")
    if code != 0:
        sys.exit(f"緑にならない: 今の状態で検査が落ちる。\n{tail(out)}")
    print("緑: 今の状態で検査が通る")

    work = Path(tempfile.mkdtemp(prefix="ratchet-"))
    try:
        git("worktree", "add", "--detach", str(work), args.red_ref or "HEAD")
        if args.red_patch:
            p = subprocess.run(["git", "apply", str(Path(args.red_patch).resolve())], cwd=work,
                               text=True, stderr=subprocess.PIPE)
            if p.returncode != 0:
                sys.exit(f"パッチを当てられない: {p.stderr}")
        red_script = work / "ratchet-check.sh"
        shutil.copyfile(script, red_script)
        code, out = sh(f"bash {red_script}", cwd=work)
    finally:
        git("worktree", "remove", "--force", str(work), check=False)
    if code == 0:
        sys.exit("赤にならない: 失敗の状態でも検査が通ってしまう。この検査は失敗を見つけられない")
    print(f"赤: 失敗の状態で検査が落ちる\n{tail(out, 10)}")

    append_jsonl(LEDGER, {"kind": "proved", "id": args.id, "ts": now(),
                          "red": args.red_ref or f"patch:{Path(args.red_patch).name}"})
    print(f"証明を台帳に記録した: {args.id}")


def cmd_list(_):
    es = entries()
    if not es:
        print("台帳は空である")
    for e in es.values():
        mark = "証明済み" if e["proved"] else "未証明"
        print(f"{e['id']}\t{e['class']}\t{mark}\t{e['summary']}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("id")
    a.add_argument("--class", dest="failure_class", required=True, choices=FAILURE_CLASSES)
    a.add_argument("--summary", required=True)
    a.add_argument("--check", required=True)
    a.add_argument("--layer", choices=["harness", "loop", "graph"], default="harness")
    a.add_argument("--covers", action="append", default=[], help="retro.py の候補の key。対策が効いたかを後で追える")
    a.set_defaults(func=cmd_add)
    p = sub.add_parser("prove")
    p.add_argument("id")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--red-ref")
    g.add_argument("--red-patch")
    p.set_defaults(func=cmd_prove)
    sub.add_parser("list").set_defaults(func=cmd_list)
    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
