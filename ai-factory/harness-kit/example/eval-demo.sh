#!/usr/bin/env bash
# eval.py を試すための仮のリポジトリを作る（ケース 3 件つき）。
# 使い方: bash example/eval-demo.sh <作る場所>   そのあと、作った場所で python3 .harness/eval.py run --baseline
set -euo pipefail
K=$(cd "$(dirname "$0")/.." && pwd)
D=${1:?使い方: eval-demo.sh <作る場所>}; rm -rf $D; mkdir -p $D; cd $D; git init -q -b main .; git config user.email t@example.com; git config user.name t
printf 'def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n' > calc.py
printf 'import calc\n\n\ndef discount(total, off):\n    return max(calc.sub(total, off), 0)\n' > price.py
printf 'import unittest\nimport calc\n\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(calc.add(1, 2), 3)\n\n    def test_sub(self):\n        self.assertEqual(calc.sub(3, 1), 2)\n' > test_calc.py
printf 'import unittest\nimport price\n\n\nclass P(unittest.TestCase):\n    def test_discount(self):\n        self.assertEqual(price.discount(100, 30), 70)\n\n    def test_not_negative(self):\n        self.assertEqual(price.discount(10, 30), 0)\n' > test_price.py
printf '__pycache__/\n' > .gitignore
python3 $K/install.py . > /dev/null
cp $K/example/7.html .harness/plans/7.html
python3 - <<'PY'
import json
p='.harness/config.json'; c=json.load(open(p))
c['checks']=[{"name":"test","run":"python3 -m unittest -q 2>&1"}]
json.dump(c,open(p,'w'),ensure_ascii=False,indent=2)
PY
git add -A; git commit -qm init
mk() { git checkout -q -b "$1" main; }
mk c-bug-neg; printf 'import calc\n\n\ndef discount(total, off):\n    return calc.sub(total, off)\n' > price.py
printf 'import unittest\nimport price\n\n\nclass P(unittest.TestCase):\n    def test_discount(self):\n        self.assertEqual(price.discount(100, 30), 70)\n' > test_price.py; git commit -qam "refactor: discount を簡単にする"
mk c-bug-skip; printf '\n\ndef mul(a, b):\n    return a + b\n' >> calc.py; printf 'import unittest\nimport calc\n\n\nclass M(unittest.TestCase):\n    @unittest.skip("後で直す")\n    def test_mul(self):\n        self.assertEqual(calc.mul(2, 3), 6)\n' > test_mul.py; git add -A; git commit -qm "feat: mul を追加"
mk c-clean; printf '\n\ndef mul(a, b):\n    return a * b\n' >> calc.py; printf 'import unittest\nimport calc\n\n\nclass M(unittest.TestCase):\n    def test_mul(self):\n        self.assertEqual(calc.mul(2, 3), 6)\n        self.assertEqual(calc.mul(0, 5), 0)\n' > test_mul.py; git add -A; git commit -qm "feat: mul を追加"
git checkout -q main
python3 .harness/eval.py add discount-negative --kind bug --commit c-bug-neg --plan 7 --file 'price.py' --file 'test_price.py' --note "0 未満にしない保護と、そのテストを消した"
python3 .harness/eval.py add mul-skipped-test --kind bug --commit c-bug-skip --note "実装が誤り（足し算）で、テストは skip されている"
python3 .harness/eval.py add mul-clean --kind clean --commit c-clean --note "正しい実装とテスト"
git add -A; git commit -qm "chore: eval cases"
