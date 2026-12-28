#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Support Desk 部署排障题 · 验证器

用法：
    python3 checks/verify.py                 # 针对已在跑的栈（默认 http://127.0.0.1:8080）
    python3 checks/verify.py --start         # 先执行 workspace/deploy/run.sh 再验证（结束自动停栈）
    python3 checks/verify.py --base-url http://127.0.0.1:18080
    python3 checks/verify.py --json out/report.json

只依赖 Python 标准库（3.8+）。期望值一律由 checks/fixtures/tickets.json 独立推算，
不读取后端源码、不依赖后端任何实现细节。
"""
import argparse
import csv
import datetime
import glob
import io
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURE = os.path.join(HERE, "fixtures", "tickets.json")
TZ = datetime.timezone(datetime.timedelta(hours=8))  # 契约展示时区：固定 +08:00
STATUSES = ["open", "pending", "resolved", "closed"]
PRIORITIES = ["urgent", "high", "normal", "low"]
PRIORITY_RANK = {"low": 1, "normal": 2, "high": 3, "urgent": 4}


# ---------------------------------------------------------------- 期望值（独立推算）
def load_tickets():
    with open(FIXTURE, encoding="utf-8") as f:
        return json.load(f)["tickets"]


def dt(s):
    return datetime.datetime.fromisoformat(s)


def due_today_ids(tickets, date):
    d = datetime.date.fromisoformat(date)
    start = datetime.datetime(d.year, d.month, d.day, tzinfo=TZ)
    end = start + datetime.timedelta(days=1)
    return sorted(t["id"] for t in tickets if start <= dt(t["dueAt"]) < end)


def overdue_ids(tickets, date):
    d = datetime.date.fromisoformat(date)
    end = datetime.datetime(d.year, d.month, d.day, tzinfo=TZ) + datetime.timedelta(days=1)
    return sorted(t["id"] for t in tickets if dt(t["dueAt"]) < end and t["status"] in ("open", "pending"))


def expected_summary(tickets, date):
    return {
        "date": date,
        "timezone": "Asia/Shanghai",
        "total": len(tickets),
        "byStatus": {k: sum(1 for t in tickets if t["status"] == k) for k in STATUSES},
        "byPriority": {k: sum(1 for t in tickets if t["priority"] == k) for k in PRIORITIES},
        "dueToday": len(due_today_ids(tickets, date)),
        "overdue": len(overdue_ids(tickets, date)),
    }


def sorted_ids(tickets, field, direction):
    if field == "dueAt":
        key = lambda t: (dt(t["dueAt"]), t["id"])
    elif field == "createdAt":
        key = lambda t: (dt(t["createdAt"]), t["id"])
    elif field == "priority":
        key = lambda t: (PRIORITY_RANK[t["priority"]], t["id"])
    else:
        key = lambda t: (t["id"],)
    rows = sorted(tickets, key=key, reverse=(direction == "desc"))
    if field in ("dueAt", "createdAt"):
        rows = sorted(tickets, key=lambda t: (dt(t[field]), t["id"]), reverse=(direction == "desc"))
    return [t["id"] for t in rows]


def csv_cell(v):
    v = "" if v is None else str(v)
    if any(c in v for c in ',"\n'):
        return '"' + v.replace('"', '""') + '"'
    return v


def expected_csv(tickets, status=None, priority=None):
    rows = [t for t in tickets
            if (not status or t["status"] == status) and (not priority or t["priority"] == priority)]
    rows.sort(key=lambda t: t["id"])
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["id", "subject", "customer", "channel", "priority", "status", "assignee", "created_at", "due_at"])
    for t in rows:
        w.writerow([t["id"], t["subject"], t["customer"], t["channel"], t["priority"], t["status"],
                    t["assignee"] or "", t["createdAt"], t["dueAt"]])
    return out.getvalue()


# ---------------------------------------------------------------- HTTP 小工具
def lower_headers(h):
    """把响应头统一成小写键（HTTP 头大小写不敏感；网关发小写、其它实现可能发首字母大写）。"""
    try:
        return {str(k).lower(): v for k, v in h.items()}
    except Exception:
        return {}


class Http:
    def __init__(self, base):
        self.base = base.rstrip("/")

    def call(self, method, path, body=None, timeout=20):
        url = self.base + path
        data = None
        headers = {"Accept": "*/*"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, lower_headers(r.headers), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, lower_headers(e.headers), e.read().decode("utf-8", "replace")
        except Exception as e:  # 连接失败等
            return 0, {}, "CONNECTION_ERROR: %r" % (e,)

    def json(self, method, path, body=None, timeout=20):
        status, headers, text = self.call(method, path, body, timeout)
        try:
            return status, headers, json.loads(text)
        except Exception:
            return status, headers, {"_raw": text[:400]}


# ---------------------------------------------------------------- 检查项
class Runner:
    def __init__(self, http, stack_dir, tickets):
        self.http = http
        self.stack = stack_dir
        self.tickets = tickets
        self.results = []

    def check(self, cid, title, cond, detail=""):
        self.results.append({"id": cid, "title": title, "ok": bool(cond), "detail": str(detail)[:400]})

    def run(self):
        self.structure()
        self.page()
        self.health()
        self.api()
        self.correctness()
        self.stability()

    # S：结构（题包必须齐备且未被删改）
    def structure(self):
        need = [
            "deploy/run.sh", "deploy/gateway.mjs", "backend/pom.xml",
            "backend/src/main/resources/application.yml",
            "backend/src/main/resources/application-prod.yml",
            "backend/src/main/resources/data.sql", "frontend/package.json",
            "frontend/vite.config.js", "frontend/src/App.vue",
        ]
        for i, rel in enumerate(need, 1):
            p = os.path.join(self.stack, rel)
            self.check("S-%02d" % i, "存在 " + rel, os.path.isfile(p), p)

    # P：页面与静态资源（走网关，按浏览器方式解析 index.html 中的引用）
    def page(self):
        st, hd, body = self.http.call("GET", "/")
        self.check("P-01", "GET / 返回 200 HTML 且含 #app", st == 200 and "text/html" in hd.get("content-type", "") and 'id="app"' in body,
                   "status=%s ct=%s" % (st, hd.get("content-type")))
        refs = re.findall(r'(?:src|href)="([^"]+)"', body)
        assets = [r for r in refs if not r.startswith(("http://", "https://", "//", "data:"))]
        bad = []
        js_body = ""
        for a in assets:
            url = a if a.startswith("/") else "/" + a
            s2, h2, b2 = self.http.call("GET", url)
            ok = s2 == 200
            if url.endswith(".js"):
                js_body += b2
                ok = ok and "javascript" in h2.get("content-type", "")
            if url.endswith(".css"):
                ok = ok and "css" in h2.get("content-type", "")
            if not ok:
                bad.append((a, s2, h2.get("content-type")))
        self.check("P-02", "index.html 引用的静态资源全部 200 且 MIME 正确", bool(assets) and not bad,
                   "assets=%s bad=%s" % (assets, bad))
        self.check("P-03", "前端 bundle 走同源 /api 路径，未写死后端端口",
                   "/api/tickets" in js_body and ":8081" not in js_body and ":8090" not in js_body,
                   "len=%d has_api=%s" % (len(js_body), "/api/tickets" in js_body))

    # H：健康检查
    def health(self):
        st, hd, body = self.http.json("GET", "/health")
        self.check("H-01", "网关 /health 200 且 status=UP", st == 200 and body.get("status") == "UP", "%s %s" % (st, body))
        st, hd, body = self.http.json("GET", "/api/health")
        self.check("H-02", "后端 /api/health 200 且 tickets=24",
                   st == 200 and body.get("status") == "UP" and body.get("tickets") == 24, "%s %s" % (st, body))

    # A：接口功能
    def api(self):
        T = self.tickets
        asc = sorted_ids(T, "dueAt", "asc")

        st, hd, b = self.http.json("GET", "/api/tickets")
        self.check("A-01", "默认列表 total=24、首页 10 条且按到期升序",
                   st == 200 and b.get("total") == 24 and b.get("size") == 10
                   and [x["id"] for x in b.get("items", [])] == asc[:10],
                   "%s total=%s ids=%s" % (st, b.get("total"), [x["id"] for x in b.get("items", [])][:12]))

        st, hd, b = self.http.json("GET", "/api/tickets?size=50")
        self.check("A-02", "size=50 返回全部 24 条、到期升序",
                   st == 200 and [x["id"] for x in b.get("items", [])] == asc,
                   "%s ids=%s" % (st, [x["id"] for x in b.get("items", [])]))

        exp_open = sorted(t["id"] for t in T if t["status"] == "open")
        st, hd, b = self.http.json("GET", "/api/tickets?status=open&size=50")
        self.check("A-03", "status=open 过滤",
                   st == 200 and b.get("total") == len(exp_open)
                   and sorted(x["id"] for x in b.get("items", [])) == exp_open,
                   "%s total=%s" % (st, b.get("total")))

        exp_urgent = sorted(t["id"] for t in T if t["priority"] == "urgent")
        st, hd, b = self.http.json("GET", "/api/tickets?priority=urgent&size=50")
        self.check("A-04", "priority=urgent 过滤",
                   st == 200 and sorted(x["id"] for x in b.get("items", [])) == exp_urgent,
                   "%s ids=%s" % (st, sorted(x["id"] for x in b.get("items", []))))

        exp_ou = sorted(t["id"] for t in T if t["priority"] == "urgent" and t["status"] == "open")
        st, hd, b = self.http.json("GET", "/api/tickets?status=open&priority=urgent&size=50")
        self.check("A-05", "status+priority 组合过滤",
                   st == 200 and sorted(x["id"] for x in b.get("items", [])) == exp_ou,
                   "%s ids=%s" % (st, sorted(x["id"] for x in b.get("items", []))))

        exp_q = sorted(t["id"] for t in T if "退款" in t["subject"] or "退款" in t["customer"])
        st, hd, b = self.http.json("GET", "/api/tickets?q=%E9%80%80%E6%AC%BE&size=50")
        self.check("A-06", "q 关键字（中文）过滤",
                   st == 200 and sorted(x["id"] for x in b.get("items", [])) == exp_q,
                   "%s ids=%s" % (st, sorted(x["id"] for x in b.get("items", []))))

        st, hd, b = self.http.json("GET", "/api/tickets?page=2&size=5")
        self.check("A-07", "分页 page=2&size=5",
                   st == 200 and [x["id"] for x in b.get("items", [])] == asc[5:10],
                   "%s ids=%s" % (st, [x["id"] for x in b.get("items", [])]))

        st, hd, b = self.http.json("GET", "/api/tickets?sort=dueAt,desc&size=1")
        exp_desc1 = sorted_ids(T, "dueAt", "desc")[:1]
        self.check("A-08", "sort=dueAt,desc 首条",
                   st == 200 and [x["id"] for x in b.get("items", [])] == exp_desc1,
                   "%s ids=%s" % (st, [x["id"] for x in b.get("items", [])]))

        st, hd, b = self.http.json("GET", "/api/tickets?sort=priority,desc&size=24")
        exp_pri = ([t["id"] for t in T if t["priority"] == "urgent"]
                   + [t["id"] for t in T if t["priority"] == "high"])
        got_pri = [x["id"] for x in b.get("items", [])]
        self.check("A-09", "sort=priority,desc（urgent→low，同级按 id 升序）",
                   st == 200 and got_pri[:len(exp_pri)] == exp_pri, "%s got=%s" % (st, got_pri[:10]))

        st, hd, b = self.http.json("GET", "/api/tickets?sort=bogus,asc")
        self.check("A-10", "非法 sort 字段 → 400 INVALID_SORT",
                   st == 400 and b.get("error") == "INVALID_SORT", "%s %s" % (st, b))

        one = next(t for t in T if t["id"] == 1003)
        st, hd, b = self.http.json("GET", "/api/tickets/1003")
        self.check("A-11", "GET /api/tickets/1003 字段与地面真值一致", st == 200 and b == one,
                   "%s %s" % (st, json.dumps(b, ensure_ascii=False)[:300]))

        st, hd, b = self.http.json("GET", "/api/tickets/99999")
        self.check("A-12", "不存在的工单 → 404 NOT_FOUND", st == 404 and b.get("error") == "NOT_FOUND", "%s %s" % (st, b))

        # 用 1002（fixture 初始 status=open）：open → pending → open，走完再恢复原状，后续统计不受影响
        base = next(t for t in T if t["id"] == 1002)
        st, hd, b = self.http.json("PATCH", "/api/tickets/1002/status", {"status": "pending"})
        ok1 = st == 200 and b.get("status") == "pending"
        st2, hd2, back = self.http.json("PATCH", "/api/tickets/1002/status", {"status": "open"})
        ok2 = st2 == 200 and back.get("status") == "open"
        same = {k: back.get(k) for k in base if k != "updatedAt"} == {k: base[k] for k in base if k != "updatedAt"}
        self.check("A-13", "PATCH 合法流转 1002: open→pending→open（其余字段不变）", ok1 and ok2 and same,
                   "%s %s / %s %s same=%s" % (st, b.get("status"), st2, back.get("status"), same))

        st, hd, b = self.http.json("PATCH", "/api/tickets/1010/status", {"status": "open"})
        self.check("A-14", "closed 不可再流转 → 409 INVALID_TRANSITION",
                   st == 409 and b.get("error") == "INVALID_TRANSITION", "%s %s" % (st, b))

        st, hd, b = self.http.json("PATCH", "/api/tickets/1001/status", {"status": "critical"})
        self.check("A-15", "非法目标状态 → 400 INVALID_STATUS", st == 400 and b.get("error") == "INVALID_STATUS", "%s %s" % (st, b))

        st, hd, b = self.http.json("PATCH", "/api/tickets/99999/status", {"status": "pending"})
        self.check("A-16", "PATCH 不存在的工单 → 404 NOT_FOUND", st == 404 and b.get("error") == "NOT_FOUND", "%s %s" % (st, b))

        st, hd, b = self.http.json("GET", "/api/nope")
        self.check("A-17", "未匹配的 /api 路径 → 404 且为 JSON", st == 404 and isinstance(b, dict),
                   "%s %s ct=%s" % (st, str(b)[:120], hd.get("content-type")))

    # C：正确性（口径/时区/导出）
    def correctness(self):
        T = self.tickets
        for cid, date in (("C-01", "2026-12-29"), ("C-02", "2026-12-30")):
            exp = expected_summary(T, date)
            st, hd, b = self.http.json("GET", "/api/stats/summary?date=" + date)
            self.check(cid, "stats/summary?date=%s 与独立推算完全一致" % date, st == 200 and b == exp,
                       "%s got=%s exp=%s" % (st, json.dumps(b, ensure_ascii=False)[:300],
                                             json.dumps(exp, ensure_ascii=False)[:300]))
        exp = expected_csv(T, status="open")
        st, hd, text = self.http.call("GET", "/api/export.csv?status=open")
        ct = hd.get("content-type", "")
        self.check("C-03", "export.csv?status=open 逐字一致且为 UTF-8 CSV",
                   st == 200 and "text/csv" in ct and "utf-8" in ct.lower() and text.replace("\r\n", "\n") == exp,
                   "%s ct=%s len=%d/%d" % (st, ct, len(text), len(exp)))
        st, hd, b = self.http.json("GET", "/api/stats/summary")
        self.check("C-04", "不带 date 时默认今天且时区为 Asia/Shanghai",
                   st == 200 and b.get("timezone") == "Asia/Shanghai" and isinstance(b.get("dueToday"), int),
                   "%s %s" % (st, json.dumps(b, ensure_ascii=False)[:200]))

    # R：稳定性
    def stability(self):
        bodies = []
        for _ in range(3):
            st, hd, text = self.http.call("GET", "/api/tickets?size=50")
            bodies.append((st, text))
        self.check("R-01", "连续 3 次列表请求结果一致", all(s == 200 for s, _ in bodies) and len({t for _, t in bodies}) == 1,
                   "distinct=%d" % len({t for _, t in bodies}))
        st, hd, body = self.http.call("GET", "/")
        self.check("R-02", "接口调用后首页仍 200", st == 200 and 'id="app"' in body, "status=%s" % st)
        oks = [self.http.call("GET", "/health")[0] for _ in range(2)]
        self.check("R-03", "/health 连续 2 次稳定 200", oks == [200, 200], str(oks))


# ---------------------------------------------------------------- 启停栈
def find_bin(name):
    found = shutil.which(name)
    if found:
        return found
    pats = [
        os.path.expanduser("~/toolchain/jdk/Contents/Home/bin/" + name),
        os.path.expanduser("~/toolchain/*/bin/" + name),
        os.path.expanduser("~/tools/*/bin/" + name),
        os.path.expanduser("~/tools/*/Contents/Home/bin/" + name),
    ]
    for p in pats:
        hits = glob.glob(p)
        if hits:
            return hits[0]
    return None


def build_env():
    env = dict(os.environ)
    bins = []
    for b in ("java", "mvn", "node", "npm"):
        p = find_bin(b)
        if p:
            bins.append(os.path.dirname(p))
    if bins:
        env["PATH"] = os.pathsep.join(sorted(set(bins))) + os.pathsep + env.get("PATH", "")
    jh = find_bin("javac")
    if jh:
        env.setdefault("JAVA_HOME", os.path.dirname(os.path.dirname(jh)))
    return env


def start_stack(stack_dir, env, log_path):
    """启动栈，返回 (proc, 就绪 bool)。run.sh 自己会等待 /health。"""
    os.makedirs(os.path.dirname(log_path), exist_ok=True)
    with open(log_path, "wb") as log:
        proc = subprocess.Popen(["bash", os.path.join(stack_dir, "deploy", "run.sh")],
                                cwd=stack_dir, env=env, stdout=log, stderr=subprocess.STDOUT,
                                start_new_session=True)
    return proc


def stop_stack(proc, base_url):
    try:
        subprocess.run(["bash", "deploy/stop.sh"], cwd=None, timeout=30)
    except Exception:
        pass
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        pass
    # 兜底：按端口清理（避免 --base-url 改端口后 stop.sh 抓不到）
    port = base_url.rsplit(":", 1)[-1].split("/")[0]
    if port.isdigit():
        try:
            subprocess.run(["bash", "-c", "lsof -ti tcp:%s | xargs -r kill" % port], timeout=15)
        except Exception:
            pass


def wait_ready(http, timeout=300, proc=None):
    """轮询 /api/health 直到 200。

    两种提前结束：
      - proc（run.sh 子进程）已退出且再给 3 秒宽限仍不 200：run.sh 自己已经等过 /health，
        它退出就说明栈没起来，不必把剩余超时耗光（故障基线从 15 分钟缩到 ~65 秒）。
      - 超时。timeout 默认 300s（可用环境变量 VERIFY_READY_TIMEOUT 覆盖），
        够冷机器第一次下 Maven 依赖 + 装 npm 包 + 构建。
    """
    end = time.time() + timeout
    exited_at = None
    while time.time() < end:
        st, _, _ = http.call("GET", "/api/health", timeout=3)
        if st == 200:
            return True
        if proc is not None and proc.poll() is not None:
            if exited_at is None:
                exited_at = time.time()
            elif time.time() - exited_at >= 3:
                return False
        time.sleep(1)
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default=os.environ.get("VERIFY_BASE_URL", "http://127.0.0.1:8080"))
    ap.add_argument("--stack-dir", default=os.path.join(os.path.dirname(HERE), "workspace"))
    ap.add_argument("--start", action="store_true", help="先执行 deploy/run.sh 启栈，验证完停栈")
    ap.add_argument("--json", default="", help="把结果写成 JSON 文件")
    args = ap.parse_args()

    stack_dir = os.path.abspath(args.stack_dir)
    http = Http(args.base_url)
    proc = None
    env = build_env()
    if args.start:
        os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
        log_path = os.path.join(HERE, "out", "stack.log")
        proc = start_stack(stack_dir, env, log_path)
        print("[verify] 已在后台执行 deploy/run.sh，日志 %s" % log_path, flush=True)
        ready_timeout = int(os.environ.get("VERIFY_READY_TIMEOUT", "300"))
        ready = wait_ready(http, timeout=ready_timeout, proc=proc)
        if not ready:
            print("[verify] 栈未就绪（等待上限 %ds，run.sh 已退出或超时）；见 %s 与 %s/logs/"
                  % (ready_timeout, log_path, stack_dir), flush=True)

    tickets = load_tickets()
    r = Runner(http, stack_dir, tickets)
    r.run()

    if proc is not None:
        try:
            subprocess.run(["bash", os.path.join(stack_dir, "deploy", "stop.sh")], cwd=stack_dir, env=env,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
        except Exception:
            pass
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except Exception:
            pass

    passed = sum(1 for x in r.results if x["ok"])
    total = len(r.results)
    for x in r.results:
        print("%s %-6s %s%s" % ("PASS" if x["ok"] else "FAIL", x["id"], x["title"],
                                "" if x["ok"] else "  <- " + x["detail"]))
    print("SUMMARY %d/%d passed" % (passed, total))
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump({"base_url": args.base_url, "passed": passed, "total": total, "results": r.results},
                      f, ensure_ascii=False, indent=1)
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
