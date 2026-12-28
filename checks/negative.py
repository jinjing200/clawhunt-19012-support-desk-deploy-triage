#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""负例（negative cases）：证明「不完整实现 / 规避测试」的提交过不了 verify.py。

做法：拿参考解的产物（后端 target、前端 dist）搭一个临时 workspace，只改一处（端口/开关/gateway 逻辑），
起栈后复用 verify.py 的同一套检查，断言指定检查项必须 FAIL。

用法：python3 checks/negative.py [--ref-dir reference_fixed] [--json out/negative.json]
      --ref-dir 默认指向 checks/out/ref_workspace（由 run_acceptance.sh 生成：参考解构建后的 workspace）
"""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

spec = importlib.util.spec_from_file_location("verify", os.path.join(HERE, "verify.py"))
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)

BASE_ENV = {
    "GATEWAY_PORT": "18080",
    "BACKEND_HOST": "127.0.0.1",
    "BACKEND_PORT": "18081",
    "APP_PORT": "18081",
    "STRIP_PREFIX": "0",
    "UPSTREAM_PREFIX": "",
    "SPRING_PROFILES_ACTIVE": "prod",
    "SERVER_SERVLET_CONTEXT_PATH": "/",
    "SPRING_SQL_INIT_MODE": "always",
    "APP_TIMEZONE": "Asia/Shanghai",
    "VITE_BASE": "/",
    "APP_DB_PATH": "./data/support",
}

CASES = [
    {
        "id": "N-01",
        "title": "不完整实现：只修端口与静态基路径，STRIP_PREFIX 仍为 1（/api 前缀被剥掉）",
        "env": {"STRIP_PREFIX": "1"},
        "expect_fail": ["A-01", "H-02"],
        "patches": {},
    },
    {
        "id": "N-02",
        "title": "规避测试：网关 /health 写死 200 UP（不探后端），后端实际不可达（BACKEND_PORT 指向空端口）",
        "env": {"BACKEND_PORT": "18099"},
        "expect_fail": ["H-02", "A-01", "R-01"],
        "patches": {"gateway_health_always_up": True},
    },
    {
        "id": "N-03",
        "title": "口径错误：时区仍是 UTC（dueToday/overdue 按 UTC 自然日）",
        "env": {"APP_TIMEZONE": "UTC"},
        "expect_fail": ["C-01", "C-02"],
        "patches": {},
    },
    {
        "id": "N-04",
        "title": "部署半成品：数据初始化被关掉（空库起服务）",
        "env": {"SPRING_SQL_INIT_MODE": "never", "APP_DB_PATH": "./data/neg_empty"},
        "expect_fail": ["H-02", "A-01"],
        "patches": {},
    },
]


def stage_workspace(ref_dir, dst):
    if os.path.exists(dst):
        shutil.rmtree(dst)
    shutil.copytree(ref_dir, dst, symlinks=True,
                    ignore=shutil.ignore_patterns("node_modules", "target", "dist", "logs", "data", "*.pid"))
    # 复用参考解已构建产物，避免每个负例都重新 mvn/npm
    os.symlink(os.path.join(ref_dir, "backend", "target"), os.path.join(dst, "backend", "target"))
    os.symlink(os.path.join(ref_dir, "frontend", "node_modules"), os.path.join(dst, "frontend", "node_modules"))
    if os.path.isdir(os.path.join(ref_dir, "frontend", "dist")):
        os.symlink(os.path.join(ref_dir, "frontend", "dist"), os.path.join(dst, "frontend", "dist"))
    os.makedirs(os.path.join(dst, "logs"), exist_ok=True)
    os.makedirs(os.path.join(dst, "data"), exist_ok=True)


def write_env(dst, env):
    keys = ["GATEWAY_PORT", "BACKEND_HOST", "BACKEND_PORT", "APP_PORT", "STRIP_PREFIX", "UPSTREAM_PREFIX",
            "SPRING_PROFILES_ACTIVE", "APP_TIMEZONE", "SERVER_SERVLET_CONTEXT_PATH", "SPRING_SQL_INIT_MODE",
            "VITE_BASE", "APP_DB_PATH"]
    lines = ["%s=%s" % (k, env.get(k, BASE_ENV.get(k, ""))) for k in keys]
    with open(os.path.join(dst, "deploy", ".env"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def patch_gateway_always_up(dst):
    p = os.path.join(dst, "deploy", "gateway.mjs")
    src = open(p, encoding="utf-8").read()
    marker = "probeBackend((ok) => {"
    assert marker in src
    src = src.replace(marker, "probeBackend((ok) => { ok = true;", 1)
    open(p, "w", encoding="utf-8").write(src)


def run_case(case, ref_dir, env):
    dst = os.path.join(HERE, "out", "neg_" + case["id"].replace("-", "_"))
    stage_workspace(ref_dir, dst)
    e = dict(BASE_ENV)
    e.update(case["env"])
    write_env(dst, e)
    if case["patches"].get("gateway_health_always_up"):
        patch_gateway_always_up(dst)

    run_env = verify.build_env()
    run_env["SKIP_BUILD"] = "1"
    log = os.path.join(HERE, "out", "neg_%s_stack.log" % case["id"])
    with open(log, "wb") as lf:
        proc = subprocess.Popen(["bash", os.path.join(dst, "deploy", "run.sh")], cwd=dst, env=run_env,
                                stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    http = verify.Http("http://127.0.0.1:" + e["GATEWAY_PORT"])
    verify.wait_ready(http, timeout=180, proc=proc)
    time.sleep(2)

    r = verify.Runner(http, dst, verify.load_tickets())
    r.run()
    # 停栈
    try:
        subprocess.run(["bash", os.path.join(dst, "deploy", "stop.sh")], cwd=dst, env=run_env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    except Exception:
        pass
    try:
        os.killpg(os.getpgid(proc.pid), 15)
    except Exception:
        pass
    time.sleep(1)

    fails = {x["id"] for x in r.results if not x["ok"]}
    missing = [cid for cid in case["expect_fail"] if cid not in fails]
    verdict = "PASS" if not missing else "FAIL"
    return {
        "id": case["id"], "title": case["title"], "verdict": verdict,
        "failed": sorted(fails), "expected_fail": case["expect_fail"], "missing": missing,
        "passed": sum(1 for x in r.results if x["ok"]), "total": len(r.results),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref-dir", default=os.path.join(HERE, "out", "ref_workspace"))
    ap.add_argument("--json", default=os.path.join(HERE, "out", "negative.json"))
    args = ap.parse_args()
    ref = os.path.abspath(args.ref_dir)
    if not os.path.isdir(ref):
        print("缺少参考解 workspace：%s（请先跑 checks/run_acceptance.sh）" % ref)
        sys.exit(2)
    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    env = verify.build_env()
    out = []
    for c in CASES:
        res = run_case(c, ref, env)
        out.append(res)
        print("%s %s %s  失败项=%s 缺=%s (%d/%d 通过)" % (
            res["verdict"], res["id"], res["title"], ",".join(res["failed"]) or "-",
            ",".join(res["missing"]) or "-", res["passed"], res["total"]))
    ok = all(x["verdict"] == "PASS" for x in out)
    with open(args.json, "w", encoding="utf-8") as f:
        json.dump({"all_ok": ok, "cases": out}, f, ensure_ascii=False, indent=1)
    print("NEGATIVE SUMMARY %s (%d/%d 负例被判不通过)" % (
        "OK" if ok else "BROKEN", sum(1 for x in out if x["verdict"] == "PASS"), len(out)))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
