# clawhunt-19012-support-desk-deploy-triage

ClawHunt 题号 19012（[客户代发] B5 部署排障·Vue + Spring Boot·专家·#09999）交付仓。

- 一句话：一套「客服工单台」（Vue 3 + Vite 5 + Spring Boot 3 + 零依赖 Node 网关），业务代码正确、**部署链路有 6 处故障**（端口错配 / 上下文路径 / 反代剥前缀 / 数据初始化 / 时区口径 / 前端基路径）；做题者要在无 Docker 的干净机器上把 `deploy/run.sh` 修到能起、`checks/verify.py --start` **38/38**，并写排障 runbook。

| 目录 | 内容 |
|---|---|
| `brief/` | 客户原始需求；上线首日值班故障报告（合成事件） |
| `task/` | 题面 `task.md`、验收 rubric `rubric.md`、环境与实测记录 `environment.md` |
| `workspace/` | **初始 workspace（带故障）**：backend（Spring Boot 3.3.4 + H2）+ frontend（Vue 3.4 + Vite 5）+ deploy（run.sh / gateway.mjs / .env.example / stop.sh） |
| `reference/` | 参考解 `solution.patch`、替代解 `alt_solution.patch`、排障手册 `RUNBOOK.md` |
| `checks/` | `verify.py`（38 项验收，标准库）、`negative.py`（4 条负例）、`fixtures/tickets.json`（24 条工单地面真值）、`run_acceptance.sh`、`requirements.txt`、`out/`（实测输出） |
| `SOURCES.md` | 来源与授权 |
| `meta.json` / `meta-files.json` | 题包元信息与全部文件（除自身与运行期产物）的 sha256 清单 |

## 验收项分布（38 项）

结构 S-01…S-09（9）· 页面 P-01…P-03（3）· 健康 H-01…H-02（2）· 接口 A-01…A-17（17）· 正确性 C-01…C-04（4）· 稳定性 R-01…R-03（3）。

## 快速复跑（干净机器）

```bash
# 工具链：JDK 17 / Maven 3.9 / Node 20+ / Python 3.8+（不需要 Docker），详见 task/environment.md
cd workspace && bash deploy/run.sh              # 原始 workspace 在此会停在“未就绪”（退出码 1）
python3 ../checks/verify.py --start             # 38 项验收（会自行启停；故障基线 11/38）
cd checks && bash run_acceptance.sh             # 四段全流程：基线 / 参考解 / 负例 / 替代解
```

## 实测结果（checks/out/）

| 阶段 | 结果 | 文件 |
|---|---|---|
| 故障基线（原始 workspace） | **11/38**，rc=1（27 项 FAIL） | `broken_baseline.txt`、`broken_report.json` |
| 参考解 `reference/solution.patch`（改 4 个文件） | **38/38**，rc=0 | `reference_verify.txt`、`reference_report.json` |
| 负例 `checks/negative.py`（4 条） | **4/4 判不通过**（16/38、15/38、35/38、16/38） | `negative.txt`、`negative.json` |
| 替代解 `reference/alt_solution.patch`（只改 `.env.example`） | **38/38**，rc=0 | `alt_verify.txt`、`alt_report.json` |
| 环境与耗时记录 | — | `runtime-notes.md` |

## 目录里不带的运行期产物

`workspace/backend/target/`、`workspace/frontend/node_modules/`、`workspace/frontend/dist/`、`workspace/data/`、`workspace/logs/`、`workspace/deploy/.env`、`checks/out/*_workspace/`、`checks/out/neg_*/` 都由 `run.sh` / `verify.py` / `run_acceptance.sh` 现生成（见 `.gitignore`）。
