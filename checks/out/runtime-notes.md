# 运行与实测记录（checks/out/runtime-notes.md）

- 实测时间：2026-12-28 16:35–16:53（Asia/Shanghai），macOS arm64
- 实测环境：Temurin JDK 17.0.21.1 · Apache Maven 3.9.16 · Node v22.11.0 · npm 10.9.0 · Python 3.9.6 · 无 Docker
- 依赖状态：`~/.m2` 已有 Spring Boot 3.3.4 / H2 依赖缓存，npm 包走本机缓存（冷机器首次构建需联网下载约 90 MB）

## 1. 一键验收流水线（`bash checks/run_acceptance.sh`，退出码 0，全程 207 s）

| 段 | 命令 | 结果 | 输出文件 |
|---|---|---|---|
| [1/4] 故障基线 | `verify.py --start --stack-dir out/broken_workspace` | **11/38 passed**，rc=1（27 项 FAIL：P-02、P-03、H-01、H-02、A-01…A-17、C-01…C-04、R-01、R-03） | `broken_baseline.txt`、`broken_report.json` |
| [2/4] 参考解 | `patch -p1 < reference/solution.patch` 后同上 | **38/38 passed**，rc=0 | `reference_verify.txt`、`reference_report.json` |
| [3/4] 负例 | `negative.py --ref-dir out/ref_workspace` | **4/4 判不通过**（N-01 16/38、N-02 15/38、N-03 35/38、N-04 16/38） | `negative.txt`、`negative.json` |
| [4/4] 替代解 | `patch -p1 < reference/alt_solution.patch`（只改 `.env.example`）后同上 | **38/38 passed**，rc=0 | `alt_verify.txt`、`alt_report.json` |

## 2. 分段耗时（缓存热）

| 段 | 耗时 |
|---|---|
| 故障基线（构建 2 项 + run.sh 等 60 s + 38 项检查） | 约 95 s |
| 参考解（构建 2 项 + 启动 + 38 项检查） | 约 40 s |
| 负例 4 条（SKIP_BUILD=1，复用参考解产物，每条 8–10 s + 1 条空库 60 s 等待） | 约 50 s |
| 替代解（构建 2 项 + 启动 + 38 项检查） | 约 40 s |

## 3. 本轮修掉的问题（均已在上面四段里复验）

| # | 文件 | 问题 | 修法 | 复验 |
|---|---|---|---|---|
| 1 | `checks/verify.py` A-13 | 用的工单 1003 初始就是 `pending`，第一个 PATCH（→pending）409，第二个 PATCH 把它改成 `open`，后续 C-01…C-03 期望值全错 | 改用 1002（初始 `open`），走 `open→pending→open` 后状态复原 | A-13 PASS，C-01…C-04 PASS |
| 2 | `checks/verify.py` Http | `dict(r.headers)` 保留服务端大小写，网关发的是小写 `content-type`，`hd.get("Content-Type")` 恒 `None` → P-01/P-02 恒 FAIL | 新增 `lower_headers()`，响应头统一小写键，7 处取值同步改小写 | P-01/P-02 参考解 PASS、故障基线 P-02 仍 FAIL（404 资产） |
| 3 | 文档 | 写的是「34 项 / 34/34」，实际 `verify.py` 38 项（S 9 + P 3 + H 2 + A 17 + C 4 + R 3） | README / task.md / rubric.md / run_acceptance.sh 注释统一改 38，并写清分组 | `SUMMARY 38/38 passed` |
| 4 | `checks/negative.py` | `stage_workspace` 的 `copytree` 没排除 `target` / `dist`，紧接着 `os.symlink(ref/backend/target, …)` 抛 `FileExistsError`，4 条负例一条没跑 | `ignore_patterns` 加 `"target"`、`"dist"`；`BASE_ENV` 补 `APP_DB_PATH=./data/support`（原先为空串导致 H2 URL 变成 `jdbc:h2:file:;…` 起不来） | `NEGATIVE SUMMARY OK (4/4)` |
| 5 | `workspace/deploy/run.sh` | 干净机器 `npm install` 卡在 fsevents 的 `node-gyp rebuild`（要下 node headers） | 加 `--ignore-scripts`（实测 0.6 s 装 31 个包、`vite build` 185 ms；不能用 `--omit=optional`，rollup 的 darwin-arm64 包会缺） | 四段全过 |
| 6 | `checks/verify.py` wait_ready | `timeout=900`，故障基线干等 15 分钟 | 默认 300 s（可用 `VERIFY_READY_TIMEOUT` 覆盖）+ `run.sh` 子进程一旦退出、再宽限 3 s 即返回（故障基线从 15 分钟缩到约 65 s） | 故障基线 95 s 完成 |
| 7 | `checks/negative.py` N-02 | 「网关 /health 写死 200」原本在「后端正常」的参考解上跑，`/api/health` 与 A-01 都通过，负例反而没被判不通过 | 改成「后端不可达（`BACKEND_PORT` 指向空端口）+ 网关 /health 写死 200」——正是规避测试的真实形态；`expect_fail` = H-02 / A-01 / R-01 | N-02 PASS（15/38，缺=无） |

## 4. 复现要点

- 所有 `--start` 的等待都用 `/api/health`（不是 `/health`），避免被「网关写死 200」的规避实现骗过（负例 N-02 就是这条）。
- `verify.py` 的期望值全部由 `checks/fixtures/tickets.json` 独立推算（时区固定 +08:00），不读后端源码、不读 `data.sql`。
- 负例复用参考解构建产物（`SKIP_BUILD=1` + 软链 `target` / `node_modules` / `dist`），每条只改一处（`.env` 或 `gateway.mjs`），起在 18080/18081 端口，不碰默认 8080/8081。
- 本目录下的 `*.txt` / `*.json` 是把实测目录的绝对路径替换成仓库相对路径（`.`）后的原文，其余内容未改。
- 运行期产物（`*_workspace/`、`neg_*/`、`*.log`）不入库，`.gitignore` 已排除；复跑 `run_acceptance.sh` 即重新生成。
