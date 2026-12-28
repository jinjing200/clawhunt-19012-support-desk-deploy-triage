# 环境与复现说明（task/environment.md）

## 1. 运行环境（实测版本）

| 组件 | 版本（实测） | 用途 | 备注 |
|---|---|---|---|
| JDK | Temurin 17.0.21.1 | 跑后端 jar | 任意 JDK 17（Temurin / Corretto 均可） |
| Maven | 3.9.16 | 构建 `backend/`（`mvn -B -DskipTests package`） | 只构建时用，运行时不需要 |
| Node.js | 22.11.0 | 跑 `deploy/gateway.mjs`、`vite build` | 20 或 22 均可；网关零依赖，不需要任何 npm 包 |
| npm | 10.9.0 | 装前端 3 个包（vue / vite / @vitejs/plugin-vue） | `npm install --ignore-scripts`，31 个包，约 0.6 s |
| Python | 3.9.6 | 跑 `checks/verify.py`、`checks/negative.py` | 只用标准库（3.8+ 即可），见 `checks/requirements.txt` |
| 浏览器 | 不需要 | verify 全部用 HTTP 断言，不启浏览器 | — |
| Docker | **不需要** | 题面明确禁止引入 Docker | — |

系统：macOS (darwin-arm64) 实测；Linux x86_64 同样适用（脚本只用 bash / tar / curl / python3）。

## 2. 安装（干净机器，无需 sudo）

```bash
# 任选其一：包管理器 / 官方 tar 包解压到私有目录
#   JDK 17: https://adoptium.net/temurin/releases/17 或 https://corretto.aws/downloads/latest/amazon-corretto-17
#   Maven 3.9: https://archive.apache.org/dist/maven/maven-3/3.9.9/binaries/
#   Node 22:  https://nodejs.org/dist/v22.11.0/
export JAVA_HOME=<jdk-17>
export PATH="$JAVA_HOME/bin:<maven>/bin:<node>/bin:$PATH"
java -version && mvn -v && node -v && python3 -V
```

首次构建要联网下 Maven 依赖（Spring Boot 3.3.4 + H2，约 90 MB）与 3 个 npm 包；之后全部走本地缓存。**不访问任何外网服务，不连外部数据库**（H2 文件库，落在 `workspace/data/`）。

## 3. 启动与验收

```bash
cd workspace
bash deploy/run.sh            # 构建后端 jar + 前端 dist → 起后端 → 起网关 → 等 /health
                              # 原始（带故障）workspace：60 s 后退出码 1
python3 ../checks/verify.py --start          # 自动启停栈，38 项检查
python3 ../checks/verify.py                  # 栈已在跑时直接验（默认 http://127.0.0.1:8080）
python3 ../checks/verify.py --base-url http://127.0.0.1:18080
bash deploy/stop.sh           # 停栈（按 logs/*.pid）
```

一键全流程（四段：故障基线 / 参考解 / 负例 / 替代解）：

```bash
cd checks && bash run_acceptance.sh
```

## 4. 端口与可覆盖参数

| 变量 | 缺省 | 说明 |
|---|---|---|
| `GATEWAY_PORT` | 8080 | 网关端口（对外唯一入口） |
| `BACKEND_PORT` | 8081 | 网关反代目标端口 |
| `APP_PORT` | 见 `application.yml`（8090） | 后端实际监听端口 —— **原始 workspace 里没人导出它，就是故障 F1** |
| `STRIP_PREFIX` | 1 | 1 = 反代时剥掉 `/api` 前缀（故障 F3） |
| `UPSTREAM_PREFIX` | 空 | 给后端路径统一加的前缀 |
| `SPRING_PROFILES_ACTIVE` | prod | 激活 `application-prod.yml`（故障 F2/F4/F5 都在这里） |
| `APP_DB_PATH` | `./data/support` | H2 文件库路径（相对 `workspace/`） |
| `APP_TIMEZONE` | UTC | 统计口径时区（契约要求 Asia/Shanghai） |
| `VITE_BASE` | `/app/` | 前端构建基路径（故障 F6） |
| `SKIP_BUILD=1` | — | 跳过 mvn / npm 构建，只启停（复跑快） |
| `VERIFY_READY_TIMEOUT` | 300 | `verify.py --start` 等 `/api/health` 的上限秒数；`run.sh` 进程一旦退出会提前结束等待 |

`deploy/run.sh` 用 `set -a; . deploy/.env; set +a` 导入 `.env`；`.env` 不存在时从 `.env.example` 复制。

## 5. 实测耗时（本机，依赖已缓存）

| 动作 | 耗时 |
|---|---|
| `mvn -B -DskipTests package`（后端，缓存命中） | 约 25–40 s |
| `npm install --ignore-scripts` + `vite build` | 0.6 s + 0.19 s |
| 后端启动（`Started SupportDeskApplication`） | 约 0.7 s |
| `verify.py --start`（栈就绪） | 约 5 s（38 项检查本身 < 2 s） |
| 故障基线整轮（构建 + run.sh 60 s 等待 + 38 项） | 约 95 s |
| `run_acceptance.sh` 四段全跑 | **207 s**（缓存热，实测）；冷机器首次下依赖约 6–8 min |

## 6. 冷机器注意事项

- `npm install` 必须带 `--ignore-scripts`（`run.sh` 已带）：否则 fsevents 的 `node-gyp rebuild` 会去下 node headers，离线或慢网机器上能卡 7 分钟以上。**不能**用 `--omit=optional`：rollup 的 `@rollup/rollup-darwin-arm64` 是 optional 依赖，裁掉后 `vite build` 崩。
- 第一次 Maven 构建慢是正常的；`verify.py` 的等待上限 300 s，冷机器若网络极慢可 `VERIFY_READY_TIMEOUT=600 python3 checks/verify.py --start`。
- `run.sh` 幂等：重复执行会复用已在跑的后端 / 网关（按 `logs/*.pid` 判活）；`schema.sql` 是 `CREATE TABLE IF NOT EXISTS`、`data.sql` 是 `MERGE ... KEY(id)`，重复启动不会重复插入。
- 数据目录 `workspace/data/`、日志 `workspace/logs/` 都是运行期产物，交付包里不带（`.gitignore` 已排除）。
- `checks/negative.py` 需要先有参考解产物：默认读 `checks/out/ref_workspace`（`run_acceptance.sh` 第 2 段生成），也可 `--ref-dir <参考解 workspace>`。
