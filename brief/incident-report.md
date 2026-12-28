# 值班故障报告 · support-desk v1.0.0 上线首日（合成事件，供出题使用）

- 时间：2026-12-28 08:05（Asia/Shanghai）
- 现象（值班同事原话）：
  1. 浏览器打开站点根路径，页面是空白；DevTools Console 里 3 条 404，都是 `/app/assets/...` 的 js/css。
  2. `curl -i http://127.0.0.1:8080/health` 返回 `503 {"status":"DOWN","backend":"DOWN"}`。
  3. `curl -i http://127.0.0.1:8080/api/tickets` 返回 `502 {"error":"BAD_GATEWAY",...}`。
  4. 按文档把 `STRIP_PREFIX` 临时改掉后，`/api/tickets` 变成 404；把网关日志贴出来才看到后端其实在另一个端口上。
  5. 排查中途有一次后端起来了、接口也 200 了，但列表是空的、统计全是 0。
  6. 数据好不容易看到了，客服反馈「今日到期」数字比值班表少算了 2 条（跨零点的那两条），时区对不上。

- 环境：macOS（arm64）或 Linux，JDK 17、Maven 3.9、Node 20+；无 Docker。
- 相关文件：`workspace/deploy/.env.example`、`workspace/deploy/run.sh`、`workspace/deploy/gateway.mjs`、`workspace/backend/src/main/resources/application*.yml`、`workspace/frontend/vite.config.js`
- 备注：以上现象与 `checks/verify.py` 的失败项一一对应；修好后以 `python3 checks/verify.py --start` 全绿为准。
