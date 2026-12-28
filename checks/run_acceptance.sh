#!/usr/bin/env bash
# 一次性验收流水线：
#   1) 原始 workspace（带故障）跑一遍 verify → 记录失败基线（期望非 0 失败）
#   2) 打 reference/solution.patch → verify --start → 期望 38/38
#   3) 跑 negative.py → 期望 4/4 负例被判不通过
#   4) 打 reference/alt_solution.patch（只改 .env.example 的替代解）→ verify --start → 期望 38/38
# 产出都在 checks/out/ 下。
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT="$HERE/out"
mkdir -p "$OUT"
PY="${PYTHON:-python3}"

stage() {  # stage <dest> <patch-or-empty>
  local dest="$1" patch="${2:-}"
  rm -rf "$dest"
  mkdir -p "$dest"
  ( cd "$ROOT/workspace" && tar cf - --exclude node_modules --exclude target --exclude logs --exclude data --exclude .env . ) | ( cd "$dest" && tar xf - )
  if [ -n "$patch" ]; then
    ( cd "$dest" && patch -p1 --no-backup-if-mismatch < "$ROOT/$patch" )
  fi
}

echo "== [1/4] 故障基线（原始 workspace） =="
stage "$OUT/broken_workspace"
"$PY" "$HERE/verify.py" --start --stack-dir "$OUT/broken_workspace" --json "$OUT/broken_report.json" > "$OUT/broken_baseline.txt" 2>&1
echo "rc=$? (期望 != 0)" >> "$OUT/broken_baseline.txt"
tail -3 "$OUT/broken_baseline.txt"

echo "== [2/4] 参考解（solution.patch） =="
stage "$OUT/ref_workspace" reference/solution.patch
"$PY" "$HERE/verify.py" --start --stack-dir "$OUT/ref_workspace" --json "$OUT/reference_report.json" > "$OUT/reference_verify.txt" 2>&1
echo "rc=$? (期望 0)" >> "$OUT/reference_verify.txt"
tail -3 "$OUT/reference_verify.txt"

echo "== [3/4] 负例（negative.py） =="
"$PY" "$HERE/negative.py" --ref-dir "$OUT/ref_workspace" --json "$OUT/negative.json" > "$OUT/negative.txt" 2>&1
echo "rc=$? (期望 0)" >> "$OUT/negative.txt"
tail -3 "$OUT/negative.txt"

echo "== [4/4] 替代解（alt_solution.patch，仅 .env.example） =="
stage "$OUT/alt_workspace" reference/alt_solution.patch
"$PY" "$HERE/verify.py" --start --stack-dir "$OUT/alt_workspace" --json "$OUT/alt_report.json" > "$OUT/alt_verify.txt" 2>&1
echo "rc=$? (期望 0)" >> "$OUT/alt_verify.txt"
tail -3 "$OUT/alt_verify.txt"
