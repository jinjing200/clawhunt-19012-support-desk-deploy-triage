# RUNBOOK · 客服工单台部署排障（参考解）

> 对象：`workspace/`（Vue 3 + Vite 5 前端 / Spring Boot 3.3.4 + H2 后端 / 零依赖 Node 网关）。
> 结论：**业务代码没有 bug**，坏的是部署链路上的 6 处配置错配，且是**分层**的——修掉上一层才会露出下一层。
> 参考解 `reference/solution.patch` 改 4 个文件；替代解 `reference/alt_solution.patch` 只改 `deploy/.env.example` 一个文件，同样 38/38。

## 0. 一页速查

| # | 故障 | 文件 / 配置 | 现象 | 根因 | 参考解改法 | 复跑判据 |
|---|---|---|---|---|---|---|
| F1 | 后端端口错配 | `deploy/.env` 的 `BACKEND_PORT=8081` vs `application.yml` 的 `server.port: ${APP_PORT:8090}` | 网关 `/health` 503 DOWN，`/api/*` 502 `ECONNREFUSED` | `.env` 导出的变量名是 `BACKEND_PORT`，后端读的是 `APP_PORT`；没人导出 `APP_PORT`，后端落到默认 8090 | `deploy/run.sh` 补一行 `export APP_PORT="${APP_PORT:-${BACKEND_PORT:-8081}}"` | `/api/health` 不再 502（进入下一层 404） |
| F2 | prod 多出上下文路径 | `application-prod.yml` 的 `server.servlet.context-path: /v1` | `/api/health` 返回 Tomcat 的 HTML 404 页 | `SPRING_PROFILES_ACTIVE=prod` 时全部路径挂到 `/v1` 下，`/api/*` 与探活路径都不存在 | 删掉 `servlet.context-path`（或设 `SERVER_SERVLET_CONTEXT_PATH=/`） | 404 从 HTML 变成后端 JSON 404，`path` 显示 `/health` |
| F3 | 反代把 `/api` 剥掉 | `deploy/.env` 的 `STRIP_PREFIX=1` | 后端 JSON 404，`path` 为 `/health` `/tickets` `/stats/summary` | 网关转发前 `p.slice('/api'.length)`，后端控制器映射在 `/api/*`，剥完就找不到 | `STRIP_PREFIX=0` | `/api/health` 200（进入下一层 500） |
| F4 | prod 关掉数据初始化 | `application-prod.yml` 的 `spring.sql.init.mode: never` | `/api/health` 500，`backend.log` 有 `Table "TICKETS" not found (this database is empty)` | prod profile 覆盖了 `application.yml` 的 `mode: always`，`schema.sql`/`data.sql` 不执行，H2 文件库是空库 | 改成 `mode: always`（或 `SPRING_SQL_INIT_MODE=always`） | `/api/health` 200 且 `tickets=24` |
| F5 | 统计口径时区 | `application-prod.yml` 的 `app.timezone: UTC` | `stats/summary?date=2026-12-29` 回 `timezone:"UTC"`、`dueToday:14`、`overdue:14` | 统计按 UTC 自然日切分；契约要求 Asia/Shanghai 自然日 | 改成 `timezone: Asia/Shanghai`（或 `APP_TIMEZONE=Asia/Shanghai`） | `timezone:"Asia/Shanghai"`、`dueToday:15`、`overdue:13`，与 `checks/fixtures/tickets.json` 独立推算一致 |
| F6 | 前端资源基路径 | `frontend/vite.config.js` 的 `base: process.env.VITE_BASE \|\| '/app/'` | 首页 200 但白屏；`/app/assets/index-*.js` 404 | 网关把 `frontend/dist` 挂在站点根，`index.html` 却引用 `/app/assets/...`，网关按扩展名路径返回 404 | `base` 缺省改 `/`（或 `VITE_BASE=/` 后重新 `vite build`） | `verify.py` 的 P-02/P-03 PASS：`/assets/*.js` `/assets/*.css` 200 且 MIME 正确、bundle 内含 `/api/tickets` |

## 1. 复现入口（故障基线）

```bash
source ~/toolchain/env.sh          # JDK 17 / Maven 3.9 / Node 22
cd workspace && bash deploy/run.sh
# [run] starting backend (APP_PORT=<application.yml default>, profile=prod) ...
# [run] starting gateway on :8080 -> backend :8081 ...
# [run] waiting for http://127.0.0.1:8080/health ...
# [run] not ready after 60s; see logs/backend.log and logs/gateway.log     ← 退出码 1
python3 ../checks/verify.py --start
# SUMMARY 11/38 passed
```

原始 workspace 跑 `verify.py --start`：**11/38 通过**（P-01、R-02 与 9 项 S 结构检查通过，其余 27 项失败），见 `checks/out/broken_baseline.txt`。

## 2. 分层证据（每层只补一处，其余保持原样）

以下为真实执行输出（端口改成 18180/18181 以免与默认栈冲突，其余同 `deploy/.env`）。

### L0 原始
```
$ curl -s -w '%{http_code}\n' http://127.0.0.1:18180/health
503
{"status":"DOWN","backend":"DOWN"}
$ curl -s http://127.0.0.1:18180/api/health
502 {"error":"BAD_GATEWAY","message":"backend unreachable: ECONNREFUSED"}
$ grep 'Tomcat started' logs/backend.log | tail -1
Tomcat started on port 8090 (http) with context path '/v1'
```
→ 后端实际听 8090，网关代理 8081 ⇒ F1。

### L1 只补 `APP_PORT`（F1）
```
$ curl -s http://127.0.0.1:18180/api/health
404 <!doctype html><html lang="en"><head><title>HTTP Status 404 – Not Found</title>...
Tomcat started on port 18181 (http) with context path '/v1'
```
→ 端口对上了，但 Tomcat 的 HTML 404 说明路径不存在 ⇒ F2。

### L2 再补 `SERVER_SERVLET_CONTEXT_PATH=/`（F2）
```
$ curl -s http://127.0.0.1:18180/api/health
404 {"timestamp":"2026-12-28T08:48:06.394+00:00","status":404,"error":"Not Found","path":"/health"}
$ curl -s http://127.0.0.1:18180/api/tickets?size=50
404 {"...","path":"/tickets"}
```
→ 404 变成后端自己的 JSON，且 `path` 少了 `/api` 前缀 ⇒ F3（网关 `STRIP_PREFIX=1`）。

### L3 再改 `STRIP_PREFIX=0`（F3）
```
$ curl -s http://127.0.0.1:18180/api/health
500 {"timestamp":"...","status":500,"error":"Internal Server Error","path":"/api/health"}
$ grep -m1 'JdbcSQL' logs/backend.log
org.h2.jdbc.JdbcSQLSyntaxErrorException: Table "TICKETS" not found (this database is empty); SQL statement:
```
→ 路由通了，库是空的 ⇒ F4（prod 把 `spring.sql.init.mode` 设成 `never`）。

### L4 再补 `SPRING_SQL_INIT_MODE=always`（F4）
```
$ curl -s http://127.0.0.1:18180/api/health
{"status":"UP","db":"UP","tickets":24}
$ curl -s 'http://127.0.0.1:18180/api/stats/summary?date=2026-12-29'
{"date":"2026-12-29","timezone":"UTC","total":24,"byStatus":{"open":13,"pending":5,"resolved":4,"closed":2},
 "byPriority":{"urgent":5,"high":7,"normal":7,"low":5},"dueToday":14,"overdue":14}
```
→ 24 条工单回来了，但口径不对：`timezone` 是 UTC、`dueToday 14 / overdue 14`，契约要求 Asia/Shanghai 自然日（独立推算：`dueToday 15 / overdue 13`）⇒ F5。

### L5 再补 `APP_TIMEZONE=Asia/Shanghai`（F5，= 替代解，只改 `.env`）
```
$ curl -s 'http://127.0.0.1:18180/api/stats/summary?date=2026-12-29'
{"date":"2026-12-29","timezone":"Asia/Shanghai","total":24,"byStatus":{"open":13,"pending":5,"resolved":4,"closed":2},
 "byPriority":{"urgent":5,"high":7,"normal":7,"low":5},"dueToday":15,"overdue":13}
```
→ 与 `checks/verify.py` 由 `fixtures/tickets.json` 独立推算的期望完全一致。

### F6 静态资源基路径（不在上面这条链里，单独一条）
`verify.py` 故障基线的原始输出：
```
FAIL P-02   index.html 引用的静态资源全部 200 且 MIME 正确  <- assets=['/app/assets/index-DRLHnTpX.js', '/app/assets/index-CKivjyo8.css']
            bad=[('/app/assets/index-DRLHnTpX.js', 404, 'text/plain; charset=utf-8'), ('/app/assets/index-CKivjyo8.css', 404, 'text/plain; charset=utf-8')]
FAIL P-03   前端 bundle 走同源 /api 路径，未写死后端端口  <- len=40 has_api=False
```
根因：`vite.config.js` 的 `base` 缺省 `/app/`，构建产物里 `index.html` 引用 `/app/assets/*`；网关把 `dist/` 挂在站点根，按扩展名路径找不到文件就 404（无扩展名路径才回退 `index.html`）。改 `base` 为 `/` 后重新 `npm run build`，`dist/index.html` 引用变成 `/assets/*`，P-02/P-03 通过。

## 3. 改了什么（参考解 `reference/solution.patch`）

| 文件 | 改动 |
|---|---|
| `deploy/run.sh` | 在 `export STATIC_DIR=...` 后加 `export APP_PORT="${APP_PORT:-${BACKEND_PORT:-8081}}"`（把 `.env` 的 `BACKEND_PORT` 对齐到后端读的 `APP_PORT`） |
| `deploy/.env.example` | `STRIP_PREFIX=1` → `0` |
| `backend/src/main/resources/application-prod.yml` | 删 `server.servlet.context-path: /v1`，加 `server.port: ${APP_PORT:8081}`；`spring.sql.init.mode: never` → `always`；`app.timezone: UTC` → `Asia/Shanghai` |
| `frontend/vite.config.js` | `base: process.env.VITE_BASE \|\| '/app/'` → `'/'` |

替代解 `reference/alt_solution.patch` 只改 `deploy/.env.example`，把 6 处全部用环境变量覆盖：
`APP_PORT=8081`、`STRIP_PREFIX=0`、`SERVER_SERVLET_CONTEXT_PATH=/`、`SPRING_SQL_INIT_MODE=always`、`APP_TIMEZONE=Asia/Shanghai`、`VITE_BASE=/`。
两者都跑出 `SUMMARY 38/38 passed`（`checks/out/reference_report.json`、`checks/out/alt_report.json`）。

## 4. 看起来像、但不对的改法（都实测过）

| 改法 | 为什么不行 |
|---|---|
| 把 `.env` 的 `BACKEND_PORT` 改成 8090 | 治好了 F1 的 502，但 `gateway.mjs` 也读 `BACKEND_PORT`，`/health` 探活和反代仍指 8090 —— 必须让**两边读到同一个值**（导出 `APP_PORT`，或把 `BACKEND_PORT` 与后端实际端口都对齐）。改完请用 `/api/health` 复验，不要只看 `/health` |
| 网关里把 `UPSTREAM_PREFIX=/api` 去“补回”前缀 | 探活路径是 `UPSTREAM_PREFIX + '/api/health'`，会变成 `/api/api/health`，`/health` 永远 DOWN |
| 只把 `SPRING_PROFILES_ACTIVE` 删掉 / 改成 `default` 绕过 prod 配置 | 能躲过 F2/F4/F5，但契约要求 `.env` 的 prod profile 配置本身是对的；且 `application.yml` 默认 `app.timezone: ${APP_TIMEZONE:UTC}`，不设时区照样 C-01/C-02 FAIL。负例 N-03 就是「时区仍是 UTC」 |
| 用 `npm install --omit=optional` 躲开 fsevents 编译 | rollup 的 `@rollup/rollup-darwin-arm64` 属 optional 依赖，被裁掉后 `vite build` 直接崩。正确做法是 `--ignore-scripts`（`run.sh` 已加），装 31 个包约 0.6s |
| 把 `data.sql` 改成 `MERGE`/`INSERT IGNORE` 之类让重复启动不报错 | 不需要：`schema.sql` 已是 `CREATE TABLE IF NOT EXISTS`、`data.sql` 已是 `MERGE INTO ... KEY(id)`，重复启动幂等（负例 N-04 只证明关掉初始化会挂，不是数据脚本有问题） |
| 网关 `/health` 写死 200 UP | 负例 N-02：后端不可达时 `/health` 仍 200，但 `H-02` `/api/health` 与全部 `A-*` 仍 FAIL，verify 照样不通过 |

## 5. 复跑判据（全部实测）

```bash
source ~/toolchain/env.sh
cd checks && bash run_acceptance.sh
```
| 阶段 | 期望 | 实测 |
|---|---|---|
| [1/4] 故障基线（原始 workspace） | 失败项 ≥ 6，rc≠0 | **11/38**，rc=1（27 项 FAIL） |
| [2/4] 参考解 `solution.patch` | 38/38，rc=0 | **38/38**，rc=0 |
| [3/4] 负例 `negative.py`（N-01…N-04） | 4/4 判不通过 | **4/4**（16/38、15/38、35/38、16/38） |
| [4/4] 替代解 `alt_solution.patch`（只改 `.env.example`） | 38/38，rc=0 | **38/38**，rc=0 |

产物：`checks/out/broken_baseline.txt`、`reference_verify.txt` + `reference_report.json`、`negative.txt` + `negative.json`、`alt_verify.txt` + `alt_report.json`、`runtime-notes.md`。

## 6. 排障顺序（给做题者的一句话）

1. 先看 `logs/backend.log` 的 `Tomcat started on port ... with context path ...` —— 端口和上下文路径一眼可见（F1、F2）。
2. 再看 `curl -s -i http://127.0.0.1:8080/api/health` 的响应体：`ECONNREFUSED` = 端口；Tomcat HTML 404 = 上下文路径；后端 JSON 404 且 `path` 少了 `/api` = 剥前缀；500 且日志 `Table "TICKETS" not found` = 数据初始化。
3. 最后看响应**内容**而不是状态码：`timezone`、`dueToday`、`overdue` 是否等于 `fixtures/tickets.json` 的独立推算（F5）；首页 200 但白屏时直接 `curl -s http://127.0.0.1:8080/ | grep assets` 看引用的基路径（F6）。
