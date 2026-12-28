#!/usr/bin/env bash
# 一键启动：构建后端 jar + 构建前端 dist，然后拉起后端与网关。
# 用法：bash deploy/run.sh          （首次会构建，耗时数分钟）
#       SKIP_BUILD=1 bash deploy/run.sh  （已构建过，直接启动）
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -f deploy/.env ]; then
  cp deploy/.env.example deploy/.env
fi
set -a
. deploy/.env
set +a

export STATIC_DIR="$ROOT/frontend/dist"
mkdir -p logs data

if [ "${SKIP_BUILD:-0}" != "1" ]; then
  echo "[run] build backend ..."
  ( cd backend && mvn -q -B -DskipTests package )
  echo "[run] build frontend ..."
  # --ignore-scripts：跳过 fsevents 等 optional 依赖的 node-gyp 编译（会去下 node headers，离线/干净机器上会卡死）
  ( cd frontend && npm install --no-audit --no-fund --loglevel=error --ignore-scripts && npm run build )
fi

if [ -f logs/backend.pid ] && kill -0 "$(cat logs/backend.pid)" 2>/dev/null; then
  echo "[run] backend already running (pid $(cat logs/backend.pid))"
else
  echo "[run] starting backend (APP_PORT=${APP_PORT:-<application.yml default>}, profile=${SPRING_PROFILES_ACTIVE:-default}) ..."
  nohup java -jar backend/target/support-desk-1.0.0.jar > logs/backend.log 2>&1 &
  echo $! > logs/backend.pid
fi

if [ -f logs/gateway.pid ] && kill -0 "$(cat logs/gateway.pid)" 2>/dev/null; then
  echo "[run] gateway already running (pid $(cat logs/gateway.pid))"
else
  echo "[run] starting gateway on :${GATEWAY_PORT:-8080} -> backend :${BACKEND_PORT:-8081} ..."
  nohup node deploy/gateway.mjs > logs/gateway.log 2>&1 &
  echo $! > logs/gateway.pid
fi

echo "[run] waiting for http://127.0.0.1:${GATEWAY_PORT:-8080}/health ..."
for i in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:${GATEWAY_PORT:-8080}/health" >/dev/null 2>&1; then
    echo "[run] ready (${i}s)"
    exit 0
  fi
  sleep 1
done

echo "[run] not ready after 60s; see logs/backend.log and logs/gateway.log" >&2
exit 1
