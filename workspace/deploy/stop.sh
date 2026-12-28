#!/usr/bin/env bash
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
for name in gateway backend; do
  if [ -f "logs/${name}.pid" ]; then
    pid="$(cat "logs/${name}.pid")"
    if kill -0 "$pid" 2>/dev/null; then kill "$pid" && echo "[stop] ${name} (${pid}) stopped"; fi
    rm -f "logs/${name}.pid"
  fi
done
