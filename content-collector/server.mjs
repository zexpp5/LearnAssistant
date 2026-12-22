import { createServer } from 'node:http';
import { readFileSync, mkdirSync } from 'node:fs';
import { join, extname } from 'node:path';
import { randomUUID, randomBytes, createHash } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('.', import.meta.url));
const PORT = Number(process.env.CONTENT_PORT || 8793);
const DATA_DIR = process.env.CONTENT_DATA_DIR || join(ROOT, '.local');
mkdirSync(DATA_DIR, { recursive: true, mode: 0o700 });
const db = new DatabaseSync(join(DATA_DIR, 'collector.sqlite'));
db.exec(`
  PRAGMA journal_mode=WAL;
  CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    secret_hash TEXT NOT NULL UNIQUE,
    seen INTEGER NOT NULL DEFAULT 0,
    platforms TEXT NOT NULL DEFAULT '[]',
    session TEXT NOT NULL DEFAULT ''
  );
  CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    created INTEGER NOT NULL,
    kind TEXT NOT NULL,
    query TEXT NOT NULL DEFAULT '',
    author_id TEXT NOT NULL DEFAULT '',
    platform TEXT NOT NULL,
    limit_n INTEGER NOT NULL,
    within INTEGER NOT NULL DEFAULT 180,
    min_heat INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'ready',
    detail TEXT NOT NULL DEFAULT '',
    items TEXT NOT NULL DEFAULT '[]',
    reviewed TEXT NOT NULL DEFAULT '[]',
    tags TEXT NOT NULL DEFAULT '[]',
    count INTEGER NOT NULL DEFAULT 0,
    node_id TEXT NOT NULL DEFAULT '',
    start_session TEXT NOT NULL DEFAULT '',
    started_at INTEGER NOT NULL DEFAULT 0,
    deadline INTEGER NOT NULL DEFAULT 0,
    lease TEXT NOT NULL DEFAULT ''
  );
  CREATE INDEX IF NOT EXISTS jobs_created ON jobs(created DESC);
`);

const json = value => JSON.stringify(value);
const parse = (value, fallback) => {
  try { return JSON.parse(value); } catch { return fallback; }
};
const now = () => Math.floor(Date.now() / 1000);
const hash = value => createHash('sha256').update(value).digest('hex');
const id = () => randomUUID().replaceAll('-', '');
const token = () => randomBytes(24).toString('base64url');
const body = async req => {
  let raw = '';
  for await (const chunk of req) {
    raw += chunk;
    if (raw.length > 2_000_000) throw new Error('请求过大');
  }
  return raw ? JSON.parse(raw) : {};
};
const send = (res, status, value) => {
  const text = JSON.stringify(value);
  res.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
    'x-content-type-options': 'nosniff',
  });
  res.end(text);
};
const error = (res, status, message) => send(res, status, { error: message });
const text = (value, max = 500) => typeof value === 'string' ? value.trim().slice(0, max) : '';
const integer = (value, fallback, min, max) => {
  const number = Number(value);
  return Number.isInteger(number) && number >= min && number <= max ? number : fallback;
};
const jobRow = row => ({
  ...row,
  items: parse(row.items, []),
  reviewed: parse(row.reviewed, []),
  tags: parse(row.tags, []),
});
const nodeRow = row => ({
  id: row.id,
  name: row.name,
  seen: row.seen,
  online: row.seen >= now() - 15,
  platforms: parse(row.platforms, []),
  session: row.session,
});

function publicJobs(page, pageSize) {
  const total = db.prepare('SELECT COUNT(*) AS count FROM jobs').get().count;
  const rows = db.prepare(
    'SELECT id,created,kind,query,author_id,platform,limit_n,within,min_heat,status,detail,count,items FROM jobs ORDER BY created DESC LIMIT ? OFFSET ?'
  ).all(pageSize, (page - 1) * pageSize);
  return { jobs: rows.map(jobRow), total, page, pageSize, pages: Math.max(1, Math.ceil(total / pageSize)) };
}

function publicRecords(page, pageSize, platform, query) {
  const rows = db.prepare(
    'SELECT id,created,platform,query,author_id,status,items FROM jobs ORDER BY created DESC'
  ).all();
  const records = [];
  for (const row of rows) {
    if (platform && row.platform !== platform) continue;
    for (const [index, item] of parse(row.items, []).entries()) {
      if (query && ![row.query, row.author_id, item.title, item.body, item.author].some(value => String(value || '').includes(query))) continue;
      records.push({ job_id: row.id, item_index: index, captured_at: row.created, job_status: row.status, ...item });
    }
  }
  const start = (page - 1) * pageSize;
  return { records: records.slice(start, start + pageSize), total: records.length, page, pageSize, pages: Math.max(1, Math.ceil(records.length / pageSize)) };
}

function auth(req) {
  const value = req.headers.authorization || '';
  const supplied = value.startsWith('Bearer ') ? value.slice(7) : '';
  if (!supplied) return null;
  return db.prepare('SELECT id,name FROM nodes WHERE secret_hash=?').get(hash(supplied)) || null;
}

function normalizePlatforms(value) {
  const allowed = new Set(['xhs', 'douyin', 'kuaishou']);
  return [...new Set((Array.isArray(value) ? value : []).filter(one => allowed.has(one)))];
}

function phoneJob(row) {
  return {
    id: row.id,
    lease: row.lease,
    platform: row.platform,
    kind: row.kind,
    limit_n: row.limit_n,
    author_id: row.author_id,
    query: row.query,
    word: row.query,
    min_heat: row.min_heat,
    expand: false,
    within: row.within,
    quality: false,
    company: '',
    reviewed: parse(row.reviewed, []),
    known_works: [],
  };
}

function updateNodeFromPhone(node, data) {
  const platforms = normalizePlatforms(data.platforms);
  const session = text(data.session, 100);
  if (session && session !== node.session) {
    db.prepare(
      "UPDATE jobs SET status=CASE WHEN status='queued' THEN 'ready' ELSE 'stopping' END, start_session='', started_at=0, detail='手机重新连接，等待任务恢复' WHERE node_id=? AND status IN ('queued','running','stopping')"
    ).run(node.id);
  }
  db.prepare('UPDATE nodes SET seen=?,platforms=?,session=? WHERE id=?').run(now(), json(platforms), session, node.id);
  return { platforms, session };
}

function handlePhone(req, res, pathname, data) {
  const node = auth(req);
  if (!node) return error(res, 401, '节点凭据无效');
  const stored = db.prepare('SELECT * FROM nodes WHERE id=?').get(node.id);
  if (pathname === '/api/phone/claim') {
    const { platforms, session } = updateNodeFromPhone(stored, data);
    const stop = db.prepare(
      "SELECT id,lease,platform FROM jobs WHERE node_id=? AND status='stopping' AND lease<>'' ORDER BY created LIMIT 1"
    ).get(node.id);
    if (stop) return send(res, 200, { job: null, stop });
    if (!session || !platforms.length) return send(res, 200, { job: null });
    const active = db.prepare("SELECT 1 FROM jobs WHERE status IN ('queued','running','stopping') LIMIT 1").get();
    if (active) {
      const row = db.prepare(
        "UPDATE jobs SET status='running',lease=?,deadline=? WHERE id=(SELECT id FROM jobs WHERE node_id=? AND start_session=? AND status='queued' AND platform IN (" +
        platforms.map(() => '?').join(',') +
        ") LIMIT 1) RETURNING *"
      ).get(id(), now() + 120, node.id, session, ...platforms);
      if (row) return send(res, 200, { job: phoneJob(row) });
    }
    return send(res, 200, { job: null });
  }

  const jobId = text(data.id, 100);
  const lease = text(data.lease, 100);
  const row = db.prepare('SELECT * FROM jobs WHERE id=? AND node_id=? AND lease=?').get(jobId, node.id, lease);
  if (!row) return error(res, 409, '任务已被重新分配');

  if (pathname === '/api/phone/heartbeat') {
    db.prepare('UPDATE jobs SET deadline=? WHERE id=? AND lease=? AND status=?').run(now() + 120, jobId, lease, 'running');
    db.prepare('UPDATE nodes SET seen=? WHERE id=?').run(now(), node.id);
    return send(res, 200, {});
  }
  if (pathname === '/api/phone/stopped') {
    db.prepare("UPDATE jobs SET status='stopped',detail=? WHERE id=? AND lease=?").run(
      data.device_stopped === true ? '已停止采集' : '采集已停止，手机等待处理',
      jobId,
      lease,
    );
    return send(res, 200, { accepted: true, device_stop_pending: data.device_stopped !== true });
  }
  if (pathname !== '/api/phone/finish') return error(res, 404, '路径不存在');
  const items = Array.isArray(data.items) ? data.items.slice(0, row.limit_n) : [];
  const status = ['done', 'blocked', 'select_author'].includes(data.status) ? data.status : 'blocked';
  db.prepare(
    'UPDATE jobs SET status=?,detail=?,items=?,reviewed=?,tags=?,count=?,deadline=0 WHERE id=? AND lease=?'
  ).run(status, text(data.detail), json(items), json(Array.isArray(data.reviewed) ? data.reviewed : []), json(Array.isArray(data.tags) ? data.tags : []), items.length, jobId, lease);
  return send(res, 200, { accepted: true });
}

async function api(req, res, pathname, url) {
  if (pathname.startsWith('/api/phone/')) {
    let data;
    try { data = await body(req); } catch { return error(res, 400, '请求体不是有效 JSON'); }
    return handlePhone(req, res, pathname, data);
  }
  if (pathname === '/api/state' && req.method === 'GET') {
    const nodes = db.prepare('SELECT * FROM nodes ORDER BY seen DESC').all().map(nodeRow);
    return send(res, 200, { nodes, ...publicJobs(1, 20), now: now() });
  }
  if (pathname === '/api/jobs' && req.method === 'GET') {
    const page = integer(url.searchParams.get('page'), 1, 1, 100000);
    const pageSize = integer(url.searchParams.get('pageSize'), 20, 1, 100);
    return send(res, 200, publicJobs(page, pageSize));
  }
  if (pathname === '/api/records' && req.method === 'GET') {
    const page = integer(url.searchParams.get('page'), 1, 1, 100000);
    const pageSize = integer(url.searchParams.get('pageSize'), 20, 1, 100);
    return send(res, 200, publicRecords(page, pageSize, text(url.searchParams.get('platform'), 20), text(url.searchParams.get('q'), 100)));
  }
  if (pathname === '/api/nodes' && req.method === 'POST') {
    const data = await body(req);
    const name = text(data.name, 80) || '采集手机';
    const nodeId = id();
    const nodeToken = token();
    db.prepare('INSERT INTO nodes(id,name,secret_hash) VALUES(?,?,?)').run(nodeId, name, hash(nodeToken));
    return send(res, 201, { id: nodeId, name, token: nodeToken });
  }
  if (pathname === '/api/tasks' && req.method === 'POST') {
    const data = await body(req);
    const platforms = normalizePlatforms(data.platforms);
    if (!platforms.length) return error(res, 400, '至少选择一个平台');
    const kind = data.kind === 'author' ? 'author' : 'topic';
    const query = text(data.query, 200);
    const authorId = text(data.author_id, 120);
    if (kind === 'topic' && !query) return error(res, 400, '关键词不能为空');
    if (kind === 'author' && (!query || !authorId)) return error(res, 400, '博主昵称和账号 ID 都要填写');
    const limit = integer(data.limit, 30, 1, 30);
    const within = integer(data.within, 180, 0, 180);
    const created = now();
    const createdJobs = [];
    for (const platform of platforms) {
      const jobId = id();
      db.prepare(
        'INSERT INTO jobs(id,created,kind,query,author_id,platform,limit_n,within) VALUES(?,?,?,?,?,?,?,?)'
      ).run(jobId, created, kind, query, authorId, platform, limit, within);
      createdJobs.push(jobId);
    }
    return send(res, 201, { created: createdJobs.length, ids: createdJobs });
  }
  const start = pathname.match(/^\/api\/jobs\/([^/]+)\/start$/);
  if (start && req.method === 'POST') {
    const row = db.prepare('SELECT * FROM jobs WHERE id=?').get(start[1]);
    if (!row) return error(res, 404, '任务不存在');
    if (!['ready', 'stopped', 'blocked'].includes(row.status)) return error(res, 409, '这个任务当前不能开始');
    const active = db.prepare("SELECT 1 FROM jobs WHERE status IN ('queued','running','stopping') LIMIT 1").get();
    if (active) return error(res, 409, '已有任务在执行');
    const node = db.prepare('SELECT * FROM nodes WHERE seen>=? ORDER BY seen DESC').get(now() - 15);
    if (!node || !parse(node.platforms, []).includes(row.platform)) return error(res, 409, '没有在线且安装目标 App 的手机');
    db.prepare("UPDATE jobs SET status='queued',node_id=?,start_session=?,started_at=?,deadline=?,detail='' WHERE id=?").run(node.id, node.session, now(), now() + 15, row.id);
    return send(res, 200, { started: true });
  }
  const stop = pathname.match(/^\/api\/jobs\/([^/]+)\/stop$/);
  if (stop && req.method === 'POST') {
    const row = db.prepare('SELECT status FROM jobs WHERE id=?').get(stop[1]);
    if (!row) return error(res, 404, '任务不存在');
    if (!['queued', 'running'].includes(row.status)) return error(res, 409, '这个任务当前没有在执行');
    db.prepare("UPDATE jobs SET status='stopping',detail='等待手机停止采集' WHERE id=?").run(stop[1]);
    return send(res, 200, { stopping: true });
  }
  const retry = pathname.match(/^\/api\/jobs\/([^/]+)\/retry$/);
  if (retry && req.method === 'POST') {
    const row = db.prepare('SELECT status FROM jobs WHERE id=?').get(retry[1]);
    if (!row) return error(res, 404, '任务不存在');
    if (!['blocked', 'stopped'].includes(row.status)) return error(res, 409, '只有受阻或已停止任务可以重试');
    db.prepare("UPDATE jobs SET status='ready',detail='',lease='',node_id='',start_session='',started_at=0,deadline=0 WHERE id=?").run(retry[1]);
    return send(res, 200, {});
  }
  const deleteJob = pathname.match(/^\/api\/jobs\/([^/]+)$/);
  if (deleteJob && req.method === 'DELETE') {
    const row = db.prepare('SELECT status FROM jobs WHERE id=?').get(deleteJob[1]);
    if (!row) return error(res, 404, '任务不存在');
    if (['queued', 'running', 'stopping'].includes(row.status)) return error(res, 409, '正在执行的任务不能删除，请先停止');
    db.prepare('DELETE FROM jobs WHERE id=?').run(deleteJob[1]);
    return send(res, 200, { deleted: true });
  }
  const deleteRecord = pathname.match(/^\/api\/records\/([^/]+)\/(\d+)$/);
  if (deleteRecord && req.method === 'DELETE') {
    const row = db.prepare('SELECT * FROM jobs WHERE id=?').get(deleteRecord[1]);
    if (!row) return error(res, 404, '任务不存在');
    if (['queued', 'running', 'stopping'].includes(row.status)) return error(res, 409, '正在执行的任务不能删除数据');
    const items = parse(row.items, []);
    const index = Number(deleteRecord[2]);
    if (!Number.isInteger(index) || !items[index]) return error(res, 404, '数据不存在');
    items.splice(index, 1);
    db.prepare('UPDATE jobs SET items=?,count=? WHERE id=?').run(json(items), items.length, row.id);
    return send(res, 200, { deleted: true });
  }
  return error(res, 404, '路径不存在');
}

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
    if (url.pathname.startsWith('/api/')) {
      return await api(req, res, url.pathname, url);
    }
    const file = url.pathname === '/' ? 'index.html' : url.pathname.slice(1);
    const allowed = new Set(['index.html', 'app.js', 'style.css']);
    if (!allowed.has(file)) return error(res, 404, '页面不存在');
    const type = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8' }[extname(file)];
    res.writeHead(200, { 'content-type': type, 'cache-control': 'no-store' });
    res.end(readFileSync(join(ROOT, 'public', file)));
  } catch (err) {
    console.error(err);
    error(res, 500, err.message || '服务器错误');
  }
});
server.listen(PORT, '127.0.0.1', () => console.log(`http://127.0.0.1:${PORT}`));
