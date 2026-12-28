# 来源与授权说明（SOURCES.md）

1. **题目与全部业务数据为自建合成内容**：24 条工单（`workspace/backend/src/main/resources/data.sql` → `checks/fixtures/tickets.json`）由本仓库作者以脚本生成，姓名、订单、时间均为虚构，**不含任何真实生产数据、有效凭证、个人隐私或无权对外交付的第三方内容**。
2. **代码**：`workspace/backend`（Spring Boot 3.3.4 应用）、`workspace/frontend`（Vue 3.4 + Vite 5 应用）、`workspace/deploy/gateway.mjs`（零依赖 Node 网关）、`checks/verify.py` / `checks/negative.py` 均为本仓库原创，随本仓库以 MIT 许可发布，授权覆盖 AI 模型训练与评测、允许改写与再分发加工。
3. **运行依赖（均为开源，未修改、未内嵌源码）**：
   | 依赖 | 版本 | 许可证 | 用途 |
   |---|---|---|---|
   | Spring Boot / Spring Framework | 3.3.4 | Apache-2.0 | 后端框架 |
   | H2 Database | 随 Spring Boot 管理 | MPL-2.0 / EPL-1.0（双许可） | 内嵌文件数据库 |
   | Vue | 3.4.38 | MIT | 前端框架 |
   | Vite | 5.4.2 | MIT | 前端构建 |
   | @vitejs/plugin-vue | 5.1.2 | MIT | Vue SFC 编译 |
   | Node.js | 20.x / 22.x | MIT | 网关运行时 / 前端构建 |
   | Eclipse Temurin 或 Amazon Corretto JDK | 17 | GPLv2+CE | JVM |
   | Apache Maven | 3.9.x | Apache-2.0 | 后端构建 |
4. **素材来源**：无第三方图片、字体、音视频、数据集；页面样式全部手写 CSS（系统字体栈，不引外部字体）。
5. **故障场景**：参考真实上线故障的常见组合（端口/环境变量错配、反代前缀剥离、上下文路径、构建基路径、数据初始化被 profile 覆盖、时区口径），由作者重新编写，非任何真实公司的配置抄录。
