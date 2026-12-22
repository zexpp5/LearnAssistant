// 错题管理后台：本地服务。只监听 127.0.0.1，数据放在 admin/.local/。
import { createServer } from 'node:http';
import { readFileSync, writeFileSync, mkdirSync, existsSync, unlinkSync, readdirSync } from 'node:fs';
import { join, extname } from 'node:path';
import { randomUUID } from 'node:crypto';
import { DatabaseSync } from 'node:sqlite';
import { fileURLToPath } from 'node:url';

const ROOT = fileURLToPath(new URL('.', import.meta.url));
const PORT = Number(process.env.ADMIN_PORT || 8795);
const DATA_DIR = process.env.ADMIN_DATA_DIR || join(ROOT, '.local');
const IMAGE_DIR = join(DATA_DIR, 'images');
const COLLECTOR_DB = process.env.COLLECTOR_DB || join(ROOT, '..', 'content-collector', '.local', 'collector.sqlite');
mkdirSync(IMAGE_DIR, { recursive: true, mode: 0o700 });

const DAY = 86400000;
const CAUSES = {
  concept: ['概念混淆', '规则或公式记混', '没学过或没听懂'],
  misread: ['漏看条件', '看错问的是什么', '没读懂题意', '题目里有字不认识'],
  careless: ['抄错数字或符号', '进位退位错', '口算算错', '漏写单位或答句', '字写错'],
  memory: ['字词没记住', '形近字或同音字混了', '单词拼写', '口诀或公式没背熟'],
  method: ['没有思路', '步骤不会', '不会画图分析'],
};
const STAGE_DAYS = [3, 7, 15];
const MASTER_STREAK = 3;

const db = new DatabaseSync(join(DATA_DIR, 'admin.sqlite'));
db.exec(`
  PRAGMA journal_mode=WAL;
  PRAGMA foreign_keys=ON;
  CREATE TABLE IF NOT EXISTS children (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    grade TEXT NOT NULL DEFAULT '',
    subjects TEXT NOT NULL DEFAULT '[]',
    sort INTEGER NOT NULL DEFAULT 0
  );
  CREATE TABLE IF NOT EXISTS mistakes (
    id TEXT PRIMARY KEY,
    child_id TEXT NOT NULL REFERENCES children(id) ON DELETE CASCADE,
    subject TEXT NOT NULL,
    question TEXT NOT NULL DEFAULT '',
    child_answer TEXT NOT NULL DEFAULT '',
    correct_answer TEXT NOT NULL DEFAULT '',
    knowledge TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '',
    cause TEXT NOT NULL DEFAULT 'concept',
    cause_sub TEXT NOT NULL DEFAULT '',
    error_step TEXT NOT NULL DEFAULT '',
    child_words TEXT NOT NULL DEFAULT '',
    cause_note TEXT NOT NULL DEFAULT '',
    ai_cause TEXT NOT NULL DEFAULT '',
    ai_cause_sub TEXT NOT NULL DEFAULT '',
    steps TEXT NOT NULL DEFAULT '[]',
    parent_note TEXT NOT NULL DEFAULT '',
    image TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    review_stage INTEGER NOT NULL DEFAULT 0,
    streak INTEGER NOT NULL DEFAULT 0,
    wrong_streak INTEGER NOT NULL DEFAULT 0,
    next_review_at INTEGER,
    created_at INTEGER NOT NULL,
    confirmed_at INTEGER,
    mastered_at INTEGER,
    updated_at INTEGER NOT NULL
  );
  CREATE INDEX IF NOT EXISTS mistakes_child ON mistakes(child_id, status);
  CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    mistake_id TEXT NOT NULL REFERENCES mistakes(id) ON DELETE CASCADE,
    at INTEGER NOT NULL,
    ok INTEGER NOT NULL,
    counted INTEGER NOT NULL DEFAULT 1,
    mode TEXT NOT NULL DEFAULT 'original',
    note TEXT NOT NULL DEFAULT ''
  );
  CREATE INDEX IF NOT EXISTS reviews_mistake ON reviews(mistake_id, at);
  CREATE TABLE IF NOT EXISTS research_notes (
    key TEXT PRIMARY KEY,
    starred INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    updated_at INTEGER NOT NULL
  );
`);
if (!db.prepare('SELECT COUNT(*) AS n FROM children').get().n) {
  const add = db.prepare('INSERT INTO children(id,name,grade,subjects,sort) VALUES(?,?,?,?,?)');
  add.run('g3', '大宝', '三年级', JSON.stringify(['数学', '语文', '英语']), 0);
  add.run('g1', '小宝', '一年级', JSON.stringify(['语文', '数学']), 1);
}

const uid = () => randomUUID().replaceAll('-', '').slice(0, 16);
const parse = (v, d) => { try { return JSON.parse(v); } catch { return d; } };
const text = (v, max = 500) => (typeof v === 'string' ? v.trim().slice(0, max) : '');
const send = (res, status, value) => {
  res.writeHead(status, { 'content-type': 'application/json; charset=utf-8', 'cache-control': 'no-store', 'x-content-type-options': 'nosniff' });
  res.end(JSON.stringify(value));
};
const fail = (res, status, message) => send(res, status, { error: message });
const readBody = async (req, limit = 30_000_000) => {
  const chunks = []; let size = 0;
  for await (const c of req) { size += c.length; if (size > limit) throw new Error('请求太大'); chunks.push(c); }
  const raw = Buffer.concat(chunks).toString('utf8');
  return raw ? JSON.parse(raw) : {};
};

/* ---------- 错题 ---------- */
function childRow(r) { return { id: r.id, name: r.name, grade: r.grade, subjects: parse(r.subjects, []), sort: r.sort }; }
function mistakeRow(r) {
  return {
    id: r.id, childId: r.child_id, subject: r.subject, question: r.question, childAnswer: r.child_answer,
    correctAnswer: r.correct_answer, knowledge: r.knowledge, source: r.source, cause: r.cause, causeSub: r.cause_sub,
    errorStep: r.error_step, childWords: r.child_words, causeNote: r.cause_note, aiCause: r.ai_cause, aiCauseSub: r.ai_cause_sub,
    steps: parse(r.steps, []), parentNote: r.parent_note, image: r.image ? '/images/' + r.image : '', status: r.status,
    reviewStage: r.review_stage, streak: r.streak, wrongStreak: r.wrong_streak, nextReviewAt: r.next_review_at,
    createdAt: r.created_at, confirmedAt: r.confirmed_at, masteredAt: r.mastered_at, updatedAt: r.updated_at,
    reviewCount: r.review_count ?? undefined, lastReviewAt: r.last_review_at ?? undefined,
  };
}
function cleanFields(b) {
  const out = {};
  const str = { subject: 20, question: 2000, childAnswer: 300, correctAnswer: 300, knowledge: 60, source: 60, errorStep: 160, childWords: 160, causeNote: 200, parentNote: 500 };
  for (const [k, max] of Object.entries(str)) if (k in b) out[k] = text(b[k], max);
  if ('cause' in b) out.cause = CAUSES[b.cause] ? b.cause : 'concept';
  if ('causeSub' in b) {
    const cause = out.cause || b.cause;
    out.causeSub = CAUSES[cause] && CAUSES[cause].includes(b.causeSub) ? b.causeSub : '';
  }
  if ('steps' in b) out.steps = (Array.isArray(b.steps) ? b.steps : []).map(s => text(s, 200)).filter(Boolean).slice(0, 6);
  return out;
}
const COLS = { subject: 'subject', question: 'question', childAnswer: 'child_answer', correctAnswer: 'correct_answer', knowledge: 'knowledge', source: 'source', cause: 'cause', causeSub: 'cause_sub', errorStep: 'error_step', childWords: 'child_words', causeNote: 'cause_note', parentNote: 'parent_note', steps: 'steps' };

function saveImage(dataUrl) {
  const m = /^data:image\/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)$/.exec(dataUrl || '');
  if (!m) return '';
  const buf = Buffer.from(m[2], 'base64');
  if (buf.length > 3_000_000) throw new Error('图片太大');
  const name = uid() + '.' + (m[1] === 'jpeg' ? 'jpg' : m[1]);
  writeFileSync(join(IMAGE_DIR, name), buf, { mode: 0o600 });
  return name;
}

function listMistakes(childId) {
  return db.prepare(`SELECT m.*, (SELECT COUNT(*) FROM reviews r WHERE r.mistake_id=m.id) AS review_count,
    (SELECT MAX(at) FROM reviews r WHERE r.mistake_id=m.id) AS last_review_at
    FROM mistakes m WHERE m.child_id=? ORDER BY m.created_at DESC`).all(childId).map(mistakeRow);
}
function getMistake(id) {
  const r = db.prepare('SELECT * FROM mistakes WHERE id=?').get(id);
  if (!r) return null;
  const m = mistakeRow(r);
  m.reviews = db.prepare('SELECT * FROM reviews WHERE mistake_id=? ORDER BY at DESC').all(id).map(x => ({ id: x.id, at: x.at, ok: !!x.ok, counted: !!x.counted, mode: x.mode, note: x.note }));
  return m;
}

// 复习规则：到期（或没有排期）做对才推进；没到期做对只记录；做错退回第一阶段；连续 3 次计入的做对才算掌握
function recordReview(id, ok, mode, note, at = Date.now()) {
  const m = db.prepare('SELECT * FROM mistakes WHERE id=?').get(id);
  if (!m) throw new Error('找不到这道题');
  if (m.status === 'pending') throw new Error('先确认这道题，再记录复习');
  const early = ok && m.status !== 'mastered' && m.next_review_at && m.next_review_at > at;
  db.prepare('INSERT INTO reviews(id,mistake_id,at,ok,counted,mode,note) VALUES(?,?,?,?,?,?,?)').run(uid(), id, at, ok ? 1 : 0, early ? 0 : 1, mode, note);
  if (early) { db.prepare('UPDATE mistakes SET updated_at=? WHERE id=?').run(at, id); return { early: true }; }
  let { review_stage: stage, streak, wrong_streak: wrong } = m;
  let status = m.status === 'archived' ? 'archived' : 'active', next, masteredAt = null;
  if (ok) {
    streak += 1; wrong = 0; stage = Math.min(stage + 1, STAGE_DAYS.length - 1);
    if (streak >= MASTER_STREAK) { status = 'mastered'; next = null; masteredAt = at; }
    else next = at + STAGE_DAYS[stage] * DAY;
  } else {
    streak = 0; wrong += 1; stage = 0; next = at + STAGE_DAYS[0] * DAY;
  }
  db.prepare('UPDATE mistakes SET status=?,review_stage=?,streak=?,wrong_streak=?,next_review_at=?,mastered_at=?,updated_at=? WHERE id=?')
    .run(status, stage, streak, wrong, next, masteredAt, at, id);
  return { early: false, mastered: status === 'mastered' };
}

/* ---------- 内容研究（只读采集器数据库） ---------- */
let researchCache = { at: 0, items: [] };
function researchItems() {
  if (Date.now() - researchCache.at < 60_000) return researchCache.items;
  if (!existsSync(COLLECTOR_DB)) return [];
  const cdb = new DatabaseSync(COLLECTOR_DB, { readOnly: true });
  const seen = new Map();
  const num = v => { const s = String(v ?? ''); return s.includes('万') ? Math.round(parseFloat(s) * 10000) : Number(s.replace(/\D/g, '')) || 0; };
  try {
    for (const row of cdb.prepare("SELECT query, platform, items FROM jobs WHERE items LIKE '[%'").all()) {
      for (const it of parse(row.items, [])) {
        const key = (it.author_id || it.author || '') + '|' + (it.title || '');
        if (seen.has(key)) { const s = seen.get(key); if (!s.queries.includes(row.query)) s.queries.push(row.query); continue; }
        seen.set(key, {
          key, platform: row.platform, queries: [row.query], title: it.title || '', body: it.body || '', author: it.author || '',
          authorId: it.author_id || '', fans: num(it.fans || it.followers), likes: num(it.likes), saves: num(it.saves), comments: num(it.comments),
          mediaType: it.media_type || '', published: it.published || '', url: it.url || '', bio: it.profile_bio || '',
          cover: it.cover ? 'data:image/jpeg;base64,' + it.cover : '',
        });
      }
    }
  } finally { cdb.close(); }
  researchCache = { at: Date.now(), items: [...seen.values()] };
  return researchCache.items;
}

/* ---------- AI 识别（可选） ---------- */
let aiClient = null, aiChecked = false, aiReason = '';
async function getAi() {
  if (aiChecked) return aiClient;
  aiChecked = true;
  try {
    const { default: Anthropic } = await import('@anthropic-ai/sdk');
    const { jsonSchemaOutputFormat } = await import('@anthropic-ai/sdk/helpers/json-schema');
    if (!process.env.ANTHROPIC_API_KEY && !process.env.ANTHROPIC_AUTH_TOKEN && !existsSync(join(process.env.HOME || '', '.config', 'anthropic'))) {
      aiReason = '没有配置 Claude 账号，AI 识别未启用，可以手工录入。';
      return null;
    }
    aiClient = { client: new Anthropic(), jsonSchemaOutputFormat };
  } catch {
    aiReason = '没有安装 AI 依赖（在 admin 目录运行 npm install 后重启），可以手工录入。';
  }
  return aiClient;
}
const ITEM_SCHEMA = {
  type: 'object', additionalProperties: false, required: ['items', 'note'],
  properties: {
    note: { type: 'string' },
    items: { type: 'array', items: {
      type: 'object', additionalProperties: false,
      required: ['question', 'childAnswer', 'correctAnswer', 'knowledge', 'cause', 'causeSub', 'errorStep', 'causeNote', 'steps'],
      properties: {
        question: { type: 'string' }, childAnswer: { type: 'string' }, correctAnswer: { type: 'string' }, knowledge: { type: 'string' },
        cause: { type: 'string', enum: Object.keys(CAUSES) }, causeSub: { type: 'string' }, errorStep: { type: 'string' },
        causeNote: { type: 'string' }, steps: { type: 'array', items: { type: 'string' } },
      },
    } },
  },
};
async function analyze({ image, textInput, subject, grade }) {
  const ai = await getAi();
  if (!ai) throw new Error(aiReason);
  const content = [];
  const m = /^data:(image\/(?:jpeg|png|webp));base64,(.+)$/.exec(image || '');
  if (m) content.push({ type: 'image', source: { type: 'base64', media_type: m[1], data: m[2] } });
  content.push({ type: 'text', text:
    `你是小学${grade}${subject}老师，帮家长分析孩子的错题。` +
    (m ? '照片是孩子的作业或试卷，找出做错的题，最多 5 道；有老师批改痕迹时以批改为准。' : '') +
    (textInput ? `家长输入：${textInput}` : '') +
    `\n每道题给出：question 题目原文（看不清写□，不要编造）；childAnswer 孩子的答案；correctAnswer 正确答案；knowledge 知识点（${grade}课本说法，15 字内）；` +
    `cause 错因大类；causeSub 具体错因，必须从对应大类里选：` + Object.entries(CAUSES).map(([k, v]) => `${k}（${v.join('、')}）`).join('；') +
    `；errorStep 孩子第一次走错的那一步，一句话，不要只写“粗心”；causeNote 一句话说明错在哪；steps 给家长的 3 步讲解，先提问引导，不直接给答案。` +
    `\n没有发现错题时 items 为空，并在 note 里说明原因。` });
  const response = await ai.client.messages.parse({
    model: 'claude-opus-5-6',
    max_tokens: 16000,
    output_config: { effort: 'medium', format: ai.jsonSchemaOutputFormat(ITEM_SCHEMA) },
    messages: [{ role: 'user', content }],
  });
  if (response.stop_reason === 'refusal') throw new Error('AI 没有处理这张图片，请手工录入。');
  if (response.stop_reason !== 'end_turn' || !response.parsed_output) throw new Error('AI 没有给出完整结果，请再试一次或手工录入。');
  return response.parsed_output;
}

/* ---------- 路由 ---------- */
const MIME = { '.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.svg': 'image/svg+xml', '.jpg': 'image/jpeg', '.png': 'image/png', '.webp': 'image/webp' };

async function api(req, res, url) {
  const p = url.pathname, method = req.method;
  let m;
  if (p === '/api/meta' && method === 'GET') {
    const ai = await getAi();
    return send(res, 200, { causes: CAUSES, stageDays: STAGE_DAYS, masterStreak: MASTER_STREAK, ai: { enabled: !!ai, reason: ai ? '' : aiReason }, research: existsSync(COLLECTOR_DB) });
  }
  if (p === '/api/children' && method === 'GET') return send(res, 200, db.prepare('SELECT * FROM children ORDER BY sort').all().map(childRow));
  if (p === '/api/children' && method === 'POST') {
    const b = await readBody(req); const name = text(b.name, 12);
    if (!name) return fail(res, 400, '请填写名字');
    const id = uid(); const sort = db.prepare('SELECT COALESCE(MAX(sort),0)+1 AS s FROM children').get().s;
    db.prepare('INSERT INTO children(id,name,grade,subjects,sort) VALUES(?,?,?,?,?)').run(id, name, text(b.grade, 10), JSON.stringify((b.subjects || []).map(s => text(s, 10)).filter(Boolean)), sort);
    return send(res, 200, { id });
  }
  if ((m = /^\/api\/children\/(\w+)$/.exec(p))) {
    if (method === 'PUT') {
      const b = await readBody(req);
      db.prepare('UPDATE children SET name=?,grade=?,subjects=? WHERE id=?').run(text(b.name, 12) || '孩子', text(b.grade, 10), JSON.stringify((b.subjects || []).map(s => text(s, 10)).filter(Boolean)), m[1]);
      return send(res, 200, { ok: true });
    }
    if (method === 'DELETE') {
      if (db.prepare('SELECT COUNT(*) AS n FROM children').get().n <= 1) return fail(res, 400, '至少保留一个孩子');
      db.prepare('DELETE FROM children WHERE id=?').run(m[1]);
      return send(res, 200, { ok: true });
    }
  }
  if (p === '/api/mistakes' && method === 'GET') return send(res, 200, listMistakes(url.searchParams.get('child') || ''));
  if (p === '/api/mistakes' && method === 'POST') {
    const b = await readBody(req);
    if (!db.prepare('SELECT id FROM children WHERE id=?').get(b.childId)) return fail(res, 400, '请选择孩子');
    const f = cleanFields(b);
    if (!f.question && !b.image) return fail(res, 400, '题目和照片至少要有一个');
    const now = Date.now(), id = uid();
    const image = b.image ? saveImage(b.image) : (typeof b.imageRef === 'string' && /^[\w]+\.(jpg|png|webp)$/.test(b.imageRef) ? b.imageRef : '');
    const confirm = b.confirm === true;
    db.prepare(`INSERT INTO mistakes(id,child_id,subject,question,child_answer,correct_answer,knowledge,source,cause,cause_sub,error_step,child_words,cause_note,ai_cause,ai_cause_sub,steps,parent_note,image,status,next_review_at,created_at,confirmed_at,updated_at)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)`).run(id, b.childId, f.subject || '数学', f.question || '', f.childAnswer || '', f.correctAnswer || '', f.knowledge || '', f.source || '',
      f.cause || 'concept', f.causeSub || '', f.errorStep || '', f.childWords || '', f.causeNote || '', CAUSES[b.aiCause] ? b.aiCause : '', text(b.aiCauseSub, 20),
      JSON.stringify(f.steps || []), f.parentNote || '', image, confirm ? 'active' : 'pending', confirm ? now + STAGE_DAYS[0] * DAY : null, now, confirm ? now : null, now);
    return send(res, 200, { id, image });
  }
  if (p === '/api/images' && method === 'POST') { const b = await readBody(req); return send(res, 200, { image: saveImage(b.image) }); }
  if ((m = /^\/api\/mistakes\/(\w+)$/.exec(p))) {
    if (method === 'GET') { const one = getMistake(m[1]); return one ? send(res, 200, one) : fail(res, 404, '找不到这道题'); }
    if (method === 'PUT') {
      const b = await readBody(req); const f = cleanFields(b);
      const sets = Object.keys(f).map(k => COLS[k] + '=?');
      if (!sets.length) return send(res, 200, getMistake(m[1]));
      db.prepare(`UPDATE mistakes SET ${sets.join(',')},updated_at=? WHERE id=?`).run(...Object.keys(f).map(k => (k === 'steps' ? JSON.stringify(f[k]) : f[k])), Date.now(), m[1]);
      return send(res, 200, getMistake(m[1]));
    }
    if (method === 'DELETE') {
      const r = db.prepare('SELECT image FROM mistakes WHERE id=?').get(m[1]);
      db.prepare('DELETE FROM mistakes WHERE id=?').run(m[1]);
      if (r && r.image && !db.prepare('SELECT 1 FROM mistakes WHERE image=?').get(r.image)) { try { unlinkSync(join(IMAGE_DIR, r.image)); } catch {} }
      return send(res, 200, { ok: true });
    }
  }
  if ((m = /^\/api\/mistakes\/(\w+)\/confirm$/.exec(p)) && method === 'POST') {
    const b = await readBody(req); const f = cleanFields(b); const now = Date.now();
    const sets = Object.keys(f).map(k => COLS[k] + '=?');
    db.prepare(`UPDATE mistakes SET ${sets.concat(['status=?', 'confirmed_at=?', 'next_review_at=?', 'review_stage=0', 'streak=0', 'wrong_streak=0', 'updated_at=?']).join(',')} WHERE id=? AND status='pending'`)
      .run(...Object.keys(f).map(k => (k === 'steps' ? JSON.stringify(f[k]) : f[k])), 'active', now, now + STAGE_DAYS[0] * DAY, now, m[1]);
    return send(res, 200, getMistake(m[1]));
  }
  if ((m = /^\/api\/mistakes\/(\w+)\/review$/.exec(p)) && method === 'POST') {
    const b = await readBody(req);
    try { const r = recordReview(m[1], !!b.ok, ['original', 'variant', 'paper'].includes(b.mode) ? b.mode : 'original', text(b.note, 200)); return send(res, 200, { ...r, mistake: getMistake(m[1]) }); }
    catch (e) { return fail(res, 400, e.message); }
  }
  if ((m = /^\/api\/mistakes\/(\w+)\/(archive|restore)$/.exec(p)) && method === 'POST') {
    const r = db.prepare('SELECT status, streak FROM mistakes WHERE id=?').get(m[1]);
    if (!r) return fail(res, 404, '找不到这道题');
    const status = m[2] === 'archive' ? 'archived' : (r.streak >= MASTER_STREAK ? 'mastered' : 'active');
    db.prepare('UPDATE mistakes SET status=?,updated_at=? WHERE id=?').run(status, Date.now(), m[1]);
    return send(res, 200, getMistake(m[1]));
  }
  if (p === '/api/activity' && method === 'GET') {
    const child = url.searchParams.get('child') || '', since = Date.now() - 60 * DAY;
    const reviews = db.prepare('SELECT r.at, r.ok, r.counted FROM reviews r JOIN mistakes m ON m.id=r.mistake_id WHERE m.child_id=? AND r.at>=? ORDER BY r.at').all(child, since);
    return send(res, 200, reviews.map(r => ({ at: r.at, ok: !!r.ok, counted: !!r.counted })));
  }
  if (p === '/api/ai/analyze' && method === 'POST') {
    const b = await readBody(req);
    try { return send(res, 200, await analyze({ image: b.image, textInput: text(b.text, 800), subject: text(b.subject, 10), grade: text(b.grade, 10) })); }
    catch (e) { return fail(res, 400, e.message || 'AI 识别失败'); }
  }
  if (p === '/api/research' && method === 'GET') {
    const notes = Object.fromEntries(db.prepare('SELECT * FROM research_notes').all().map(n => [n.key, { starred: !!n.starred, note: n.note }]));
    return send(res, 200, researchItems().map(it => ({ ...it, ...(notes[it.key] || { starred: false, note: '' }) })));
  }
  if (p === '/api/research/note' && method === 'POST') {
    const b = await readBody(req); const key = text(b.key, 400);
    db.prepare('INSERT INTO research_notes(key,starred,note,updated_at) VALUES(?,?,?,?) ON CONFLICT(key) DO UPDATE SET starred=excluded.starred,note=excluded.note,updated_at=excluded.updated_at')
      .run(key, b.starred ? 1 : 0, text(b.note, 1000), Date.now());
    return send(res, 200, { ok: true });
  }
  if (p === '/api/export' && method === 'GET') {
    const images = {};
    for (const name of readdirSync(IMAGE_DIR)) images[name] = readFileSync(join(IMAGE_DIR, name)).toString('base64');
    const data = { app: 'learn-assistant-admin', version: 1, exportedAt: Date.now(),
      children: db.prepare('SELECT * FROM children').all(), mistakes: db.prepare('SELECT * FROM mistakes').all(),
      reviews: db.prepare('SELECT * FROM reviews').all(), researchNotes: db.prepare('SELECT * FROM research_notes').all(), images };
    res.writeHead(200, { 'content-type': 'application/json; charset=utf-8', 'content-disposition': `attachment; filename="learn-assistant-backup-${new Date().toISOString().slice(0, 10)}.json"` });
    return res.end(JSON.stringify(data));
  }
  if (p === '/api/import' && method === 'POST') {
    const b = await readBody(req, 200_000_000);
    if (b.app !== 'learn-assistant-admin' || !Array.isArray(b.children) || !Array.isArray(b.mistakes)) return fail(res, 400, '这不是本后台导出的备份文件');
    const insert = (table, rows) => {
      if (!rows.length) return;
      const cols = db.prepare(`PRAGMA table_info(${table})`).all().map(c => c.name);
      const stmt = db.prepare(`INSERT INTO ${table}(${cols.join(',')}) VALUES(${cols.map(() => '?').join(',')})`);
      for (const r of rows) stmt.run(...cols.map(c => r[c] ?? null));
    };
    db.exec('BEGIN');
    try {
      db.exec('DELETE FROM reviews; DELETE FROM mistakes; DELETE FROM children; DELETE FROM research_notes;');
      insert('children', b.children); insert('mistakes', b.mistakes); insert('reviews', b.reviews || []); insert('research_notes', b.researchNotes || []);
      db.exec('COMMIT');
    } catch (e) { db.exec('ROLLBACK'); return fail(res, 400, '导入失败：' + e.message); }
    for (const [name, data] of Object.entries(b.images || {})) if (/^[\w]+\.(jpg|png|webp)$/.test(name)) writeFileSync(join(IMAGE_DIR, name), Buffer.from(data, 'base64'), { mode: 0o600 });
    return send(res, 200, { ok: true, mistakes: b.mistakes.length });
  }
  return fail(res, 404, '没有这个接口');
}

const server = createServer(async (req, res) => {
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  try {
    if (url.pathname.startsWith('/api/')) {
      if (req.method !== 'GET' && !String(req.headers['content-type'] || '').includes('application/json')) return fail(res, 415, '只接受 JSON');
      return await api(req, res, url);
    }
    let m;
    if ((m = /^\/images\/([\w]+\.(jpg|png|webp))$/.exec(url.pathname))) {
      const file = join(IMAGE_DIR, m[1]);
      if (!existsSync(file)) { res.writeHead(404); return res.end(); }
      res.writeHead(200, { 'content-type': MIME['.' + m[2]], 'cache-control': 'private, max-age=86400' });
      return res.end(readFileSync(file));
    }
    const name = url.pathname === '/' ? 'index.html' : url.pathname.slice(1);
    if (!/^[\w.-]+$/.test(name)) { res.writeHead(404); return res.end(); }
    const file = join(ROOT, 'public', name);
    if (!existsSync(file)) { res.writeHead(404); return res.end(); }
    res.writeHead(200, { 'content-type': MIME[extname(file)] || 'application/octet-stream', 'cache-control': 'no-cache', 'x-content-type-options': 'nosniff' });
    res.end(readFileSync(file));
  } catch (e) {
    fail(res, 500, e.message || '出错了');
  }
});
server.listen(PORT, '127.0.0.1', () => console.log(`错题管理后台：http://127.0.0.1:${PORT}`));
