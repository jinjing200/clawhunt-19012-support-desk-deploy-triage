# 验收 rubric（每条可判「是/否」；括号内是 verify.py / negative.py 的检查 ID 或证据文件）

| # | 判定项 | 是 / 否 的判据 | 证据 |
|---|---|---|---|
| R1 | 题包四件套齐全 | `task/task.md`（题面）、`brief/`（原始需求+故障报告）、`workspace/`（初始可启动项目）、`reference/`（参考解 patch + RUNBOOK）、`checks/verify.py` 全部存在 | S-01…S-09 |
| R2 | 初始态确实是「坏的」 | 原始 workspace 直接 `verify.py --start` 跑，失败项 ≥ 6（白屏 404、502、404、空数据、时区） | checks/out/broken_baseline.txt |
| R3 | 参考解一次修好 | 参考解 workspace `verify.py --start` 输出 `SUMMARY 38/38 passed` | checks/out/reference_report.json |
| R4 | 另一种正确实现也能过 | 只改 `.env.example` 的替代解同样 38/38 | checks/out/alt_report.json |
| R5 | 不完整实现过不了 | 只修一半（STRIP_PREFIX 未改）→ A-01/H-02 必 FAIL | negative.py N-01 |
| R6 | 规避测试过不了 | 网关 /health 写死 200 → H-02/A-01 仍 FAIL | negative.py N-02 |
| R7 | 口径错过不了 | 时区仍 UTC → C-01/C-02 必 FAIL | negative.py N-03 |
| R8 | 空库半成品过不了 | 关掉数据初始化 → H-02/A-01 必 FAIL | negative.py N-04 |
| R9 | 环境可独立复现 | 只依赖 JDK17 + Maven3.9 + Node20+ + Python3.8+，无 Docker、无外网服务；`SKIP_BUILD=1` 可二次启动 | checks/out/runtime-notes.md |
| R10 | 来源与授权 | SOURCES.md 列明自建素材与依赖许可证，声明不含真实生产数据/凭证/个人隐私，授权覆盖 AI 训练与评测 | SOURCES.md |
| R11 | 数据不被篡改 | 24 条工单与 fixtures 一致；端口/静态基路径/时区/前缀/数据初始化五类故障的根因在 RUNBOOK 中都有 | A-01…A-11、C-01…C-04、reference/RUNBOOK.md |
| R12 | 可交互 | 页面同源调用 `/api/*`，`NEXT_ACTIONS` 状态按钮走 PATCH；CSV 导出走 /api/export.csv | P-01…P-03 |

通过线：R1–R12 全为「是」。
