# 题目 #09999 · Vue + Spring Boot · 部署排障（专家）

## 0. 一句话
一个「客服工单台」全栈项目（Vue 3 + Vite 前端、Spring Boot 3 / Java 17 后端、零依赖 Node 网关）——**业务代码本身是对的，坏的是部署链路**：按 `deploy/run.sh` 起不来，勉强起来也会白屏 / 502 / 404 / 空数据 / 统计口径错。把这套部署修到能用，并写一份可复跑的排障 runbook。

## 1. 你拿到什么（初始 workspace）
```
workspace/
  backend/                      Spring Boot 3.3.4 + JdbcTemplate + H2（文件库 data/support）；24 条种子工单在 data.sql
    src/main/resources/application.yml        基础配置（server.port=${APP_PORT:8090}、app.timezone=${APP_TIMEZONE:UTC}、sql.init.mode=always）
    src/main/resources/application-prod.yml   生产 profile（.env 里 SPRING_PROFILES_ACTIVE=prod 时生效）
    src/main/java/com/example/supportdesk/    控制器 / 仓储 / 统计服务
  frontend/                     Vue 3.4 + Vite 5，构建产物 dist/
  deploy/
    run.sh                      一键：构建后端 jar + 构建前端 dist → 起后端 → 起网关 → 等 /health
    gateway.mjs                 零依赖 Node 网关：静态站 + /api 反代 + /health 探活
    .env.example                部署参数（run.sh 会 `set -a; . deploy/.env` 全部导出）
    stop.sh
  ../checks/verify.py           验收器（**只读，不许改**）
  ../checks/fixtures/tickets.json  24 条工单的地面真值（**不许改**）
```

## 2. 部署拓扑（契约，不许改拓扑）
```
浏览器 ─▶ 网关 127.0.0.1:${GATEWAY_PORT}
           ├─ GET /health   网关向后端探 /api/health，UP 才返回 200
           ├─ /api/*        反代到 127.0.0.1:${BACKEND_PORT}
           └─ 其它           静态文件（frontend/dist），无扩展名路径回退 index.html
后端 ──▶ Spring Boot（java -jar backend/target/support-desk-1.0.0.jar），端口由配置决定
```
- 页面与接口**同源**：前端 bundle 里只允许相对路径 `/api/...`，不许出现固定端口（`:8081` / `:8090`）。
- 最终期望：`http://127.0.0.1:8080/` 打开是工单台页面；`/api/tickets` 返回 24 条工单；`/health` 为 200 UP。

## 3. 必须达成（验收口径）
1. `bash deploy/run.sh` 在干净机器（JDK 17 + Maven 3.9 + Node 20+，**无 Docker**）上一次跑通；重复执行幂等。
2. `python3 checks/verify.py --start` 跑出 **38/38 PASSED**（结构 9 · 页面 3 · 健康 2 · 接口 17 · 正确性 4 · 稳定性 3）。
3. `GET /api/stats/summary?date=YYYY-MM-DD` 的 `dueToday` / `overdue` 按 **Asia/Shanghai 自然日** 口径（响应里的 `timezone` 字段必须回 `Asia/Shanghai`）。
4. 24 条种子工单原样在库（不许增删改种子数据）；`data.sql` / `schema.sql` 保持幂等（重复启动不重复插入、不报错）。
5. `checks/` 与 `checks/fixtures/` 原样未改。

## 4. 约束
- 只允许改 `workspace/` 下的文件；**不许改 `checks/verify.py`、`checks/fixtures/tickets.json`**。
- 不许把期望结果硬编码（固定 JSON / 固定统计值 / 假页面）——负例用例会抓。
- 不引入 Docker、外部数据库或任何外网服务；依赖只用 pom.xml / package.json 里已声明的包。
- 不改业务语义：状态机（open→pending|resolved，pending→open|resolved，resolved→closed|open，closed 终态）、排序白名单（id / dueAt / createdAt / priority）、CSV 列与编码、错误码（`INVALID_SORT` / `INVALID_STATUS` / `INVALID_PRIORITY` / `INVALID_PAGE_SIZE` / `INVALID_PAGE` / `INVALID_TRANSITION` / `NOT_FOUND`）、分页默认 size=10、上限 50。
- 时间一律以 `+08:00` 的 ISO-8601 输出（如 `2026-12-29T10:00:00+08:00`）。

## 5. 接口契约（摘要）
| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health`（网关） | 200 `{"status":"UP","backend":"UP"}`；后端不可达 503 `{"status":"DOWN"}` |
| GET | `/api/health` | 200 `{"status":"UP","db":"UP","tickets":24}` |
| GET | `/api/tickets` | 参数 `status` `priority` `q` `page`（默认 1） `size`（默认 10，1–50） `sort`（默认 `dueAt,asc`）；返回 `{"items":[...],"total":N,"page":p,"size":s}` |
| GET | `/api/tickets/{id}` | 单条；不存在 404 `{"error":"NOT_FOUND"}` |
| PATCH | `/api/tickets/{id}/status` | body `{"status":"pending"}`；合法流转 200 返回更新后的工单；非法流转 409 `INVALID_TRANSITION`；未知状态 400 `INVALID_STATUS`；不存在 404 |
| GET | `/api/stats/summary?date=YYYY-MM-DD` | `{"date","timezone","total","byStatus","byPriority","dueToday","overdue"}`：`dueToday` = 到期日落在该自然日（Asia/Shanghai）的工单数；`overdue` = 到期时刻早于该自然日结束且状态为 open/pending 的工单数 |
| GET | `/api/export.csv?status=&priority=` | `text/csv; charset=UTF-8`，表头 `id,subject,customer,channel,priority,status,assignee,created_at,due_at`，按 id 升序 |

排序语义：`id`/`dueAt`/`createdAt` 按值；`priority` 升序 = low→normal→high→urgent，降序反之；同级按 id 升序。

## 6. 交付物
1. 修好的 `workspace/`（`bash deploy/run.sh` 起得来、`verify.py --start` 38/38）。
2. `RUNBOOK.md`：每条故障写「现象 → 证据命令与原始输出 → 根因 → 改了什么 → 复跑判据」，并说明为什么其它看起来像的改法不行。
3. 你的改动 patch（`git diff` 输出）。
4. 复跑记录：`python3 checks/verify.py --start` 的完整输出（含环境版本：`java -version`、`mvn -v`、`node -v`、`python3 -V`）。

## 7. 环境与提示
- 工具链：JDK 17（Temurin/Corretto 均可）、Maven 3.9.x、Node 20 或 22、Python 3.8+；不需要 Docker。
- 第一次 `run.sh` 要下 Maven 依赖、装 npm 包、`vite build`，慢是正常的；之后可用 `SKIP_BUILD=1 bash deploy/run.sh`。
- 故障是**分层**的：修掉第一层才会露出第二层。建议顺序：先把 `deploy/run.sh` 的输出和 `logs/backend.log` / `logs/gateway.log` 读透，再动配置。
- 你可以改 `application-prod.yml`、`application.yml`、`vite.config.js`、`gateway.mjs`、`run.sh`、`.env.example`，也可以只用 `.env` 里的环境变量覆盖——只要最终 `verify.py` 全绿、且不违反第 4 节约束，都算对。
