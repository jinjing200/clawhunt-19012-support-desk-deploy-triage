// Support Desk 边缘网关（零依赖 Node 实现，替代生产里的 nginx 反代 + 静态站）
// 路由：
//   GET /health   → 探测后端 /api/health，UP 才返回 200
//   /api/*        → 反代到 BACKEND_HOST:BACKEND_PORT
//   其余          → 读 STATIC_DIR 静态文件（找不到的扩展名路径回退 index.html）
//
// 环境变量（由 deploy/.env 提供）：
//   GATEWAY_PORT   网关监听端口（默认 8080）
//   BACKEND_HOST   后端主机（默认 127.0.0.1）
//   BACKEND_PORT   后端端口（默认 8081）
//   STRIP_PREFIX   1 = 反代时去掉 /api 前缀后再转发到后端
//   UPSTREAM_PREFIX 反代与健康探测时给后端路径统一加的前缀（默认空）
//   STATIC_DIR     前端构建产物目录（默认 ./frontend/dist）

import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';

const PORT = Number(process.env.GATEWAY_PORT || 8080);
const BACKEND_HOST = process.env.BACKEND_HOST || '127.0.0.1';
const BACKEND_PORT = Number(process.env.BACKEND_PORT || 8081);
const STRIP_PREFIX = process.env.STRIP_PREFIX === '1';
const UPSTREAM_PREFIX = process.env.UPSTREAM_PREFIX || '';
const STATIC_DIR = path.resolve(process.env.STATIC_DIR || './frontend/dist');

const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.ico': 'image/x-icon',
  '.map': 'application/json'
};

function backendPath(reqUrl) {
  const i = reqUrl.indexOf('?');
  const pathname = i < 0 ? reqUrl : reqUrl.slice(0, i);
  const search = i < 0 ? '' : reqUrl.slice(i);
  let p = pathname;
  if (STRIP_PREFIX && p.startsWith('/api')) {
    p = p.slice('/api'.length) || '/';
  }
  return UPSTREAM_PREFIX + p + search;
}

function probeBackend(cb) {
  const req = http.request(
    { host: BACKEND_HOST, port: BACKEND_PORT, path: UPSTREAM_PREFIX + '/api/health', method: 'GET', timeout: 2000 },
    (res) => {
      res.resume();
      cb(res.statusCode === 200);
    }
  );
  req.on('error', () => cb(false));
  req.on('timeout', () => { req.destroy(); cb(false); });
  req.end();
}

function proxy(req, res) {
  const target = backendPath(req.url);
  const headers = { ...req.headers, host: `${BACKEND_HOST}:${BACKEND_PORT}` };
  const upstream = http.request(
    { host: BACKEND_HOST, port: BACKEND_PORT, path: target, method: req.method, headers },
    (ures) => {
      res.writeHead(ures.statusCode || 502, ures.headers);
      ures.pipe(res);
    }
  );
  upstream.on('error', (err) => {
    const body = JSON.stringify({ error: 'BAD_GATEWAY', message: `backend unreachable: ${err.code || err.message}` });
    res.writeHead(502, { 'content-type': 'application/json; charset=utf-8' });
    res.end(body);
  });
  req.pipe(upstream);
}

function serveStatic(req, res) {
  const i = req.url.indexOf('?');
  let pathname = decodeURIComponent(i < 0 ? req.url : req.url.slice(0, i));
  if (pathname.endsWith('/')) pathname += 'index.html';
  const target = path.join(STATIC_DIR, pathname);
  if (!target.startsWith(STATIC_DIR)) {
    res.writeHead(403);
    res.end('forbidden');
    return;
  }
  fs.readFile(target, (err, data) => {
    if (err) {
      if (path.extname(pathname) === '') {
        fs.readFile(path.join(STATIC_DIR, 'index.html'), (e2, html) => {
          if (e2) {
            res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' });
            res.end('index.html not found: ' + path.join(STATIC_DIR, 'index.html'));
            return;
          }
          res.writeHead(200, { 'content-type': MIME['.html'] });
          res.end(html);
        });
        return;
      }
      res.writeHead(404, { 'content-type': 'text/plain; charset=utf-8' });
      res.end('not found: ' + pathname);
      return;
    }
    res.writeHead(200, { 'content-type': MIME[path.extname(target)] || 'application/octet-stream' });
    res.end(data);
  });
}

const server = http.createServer((req, res) => {
  if (req.url === '/health') {
    probeBackend((ok) => {
      const body = JSON.stringify({ status: ok ? 'UP' : 'DOWN', backend: ok ? 'UP' : 'DOWN' });
      res.writeHead(ok ? 200 : 503, { 'content-type': 'application/json; charset=utf-8' });
      res.end(body);
    });
    return;
  }
  if (req.url.startsWith('/api/') || req.url === '/api') {
    proxy(req, res);
    return;
  }
  if (req.method !== 'GET' && req.method !== 'HEAD') {
    res.writeHead(405, { 'content-type': 'application/json; charset=utf-8' });
    res.end(JSON.stringify({ error: 'METHOD_NOT_ALLOWED' }));
    return;
  }
  serveStatic(req, res);
});

server.listen(PORT, '127.0.0.1', () => {
  console.log(`[gateway] listening on 127.0.0.1:${PORT} -> backend ${BACKEND_HOST}:${BACKEND_PORT} `
    + `(stripPrefix=${STRIP_PREFIX}, upstreamPrefix='${UPSTREAM_PREFIX}', static=${STATIC_DIR})`);
});
