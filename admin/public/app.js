(function () {
'use strict';

/* ---------- 基础 ---------- */
var DAY = 864e5;
var CAUSE_NAME = { concept: '概念没懂', misread: '审题问题', careless: '计算书写失误', memory: '记忆不牢', method: '思路卡壳' };
var CAUSE_COLOR = { concept: 'var(--c-concept)', misread: 'var(--c-misread)', careless: 'var(--c-careless)', memory: 'var(--c-memory)', method: 'var(--c-method)' };
var CAUSE_FIX = {
  concept: '先用孩子听得懂的话把概念讲清楚，再做 2 到 3 道同类题。',
  misread: '读题时先圈出条件和问题，说一遍“题目问的是什么”再动笔。',
  careless: '做对应的口算或书写小练习，写完按步骤自己检查一遍。',
  memory: '隔天再听写或默写一次，错的字词放进听写。',
  method: '家长带着走一遍思路，画图或列步骤，再做一道类似题。'
};
var STATUS_NAME = { pending: '待核对', active: '复习中', mastered: '已掌握', archived: '已归档' };
var MODE_NAME = { original: '重做原题', variant: '变式题', paper: '重做卷' };

var S = {
  meta: { causes: {}, stageDays: [3, 7, 15], masterStreak: 3, ai: { enabled: false } },
  children: [], child: localStorage.getItem('admin:child') || '', mistakes: [], activity: [], research: null,
  lib: freshLib(), rev: { marks: {}, selected: {} }, rep: { days: 7, subject: '全部' },
  res: { q: '', query: '全部', sort: 'saves', starred: false },
  pend: { id: null }, add: null, dialog: null, viewer: '', toast: '', toastTimer: 0, loading: true
};
function freshLib() { return { subject: '全部', status: 'open', cause: '全部', sub: '全部', knowledge: '全部', q: '', selected: {} }; }

function api(path, opts) {
  opts = opts || {};
  var init = { method: opts.method || 'GET', headers: {} };
  if (opts.body !== undefined) { init.method = opts.method || 'POST'; init.headers['content-type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  return fetch(path, init).then(function (r) {
    return r.json().catch(function () { return {}; }).then(function (data) {
      if (!r.ok) throw new Error(data.error || ('请求失败 ' + r.status));
      return data;
    });
  });
}
function h(tag, attrs) {
  var el = document.createElement(tag);
  if (attrs) for (var k in attrs) {
    var v = attrs[k];
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'style') el.setAttribute('style', v);
    else if (k.slice(0, 2) === 'on') el.addEventListener(k.slice(2), v);
    else if (k === 'value') el.value = v;
    else if (k === 'checked') el.checked = !!v;
    else if (k === 'html') el.innerHTML = v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (var i = 2; i < arguments.length; i++) add(el, arguments[i]);
  return el;
}
function add(el, kid) {
  if (kid == null || kid === false) return;
  if (Array.isArray(kid)) { kid.forEach(function (k) { add(el, k); }); return; }
  el.appendChild(kid instanceof Node ? kid : document.createTextNode(String(kid)));
}
function esc(v) { return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
function fmtDate(ts) { if (!ts) return '—'; var d = new Date(ts); return (d.getMonth() + 1) + '月' + d.getDate() + '日'; }
function fmtFull(ts) { var d = new Date(ts); return fmtDate(ts) + ' ' + String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0'); }
function startOfDay(t) { var d = new Date(t || Date.now()); d.setHours(0, 0, 0, 0); return d.getTime(); }
function endOfToday() { return startOfDay() + DAY - 1; }
function startOfWeek() { var d = new Date(); d.setHours(0, 0, 0, 0); var wd = (d.getDay() + 6) % 7; return d.getTime() - wd * DAY; }
function toast(msg) { S.toast = msg; clearTimeout(S.toastTimer); S.toastTimer = setTimeout(function () { S.toast = ''; render(); }, 2600); render(); }
function go(hash) { if (location.hash === hash) render(); else location.hash = hash; }
function kid() { return S.children.find(function (c) { return c.id === S.child; }) || S.children[0] || { id: '', name: '', grade: '', subjects: [] }; }

var ICON = {
  today: '<rect x="3.5" y="4.5" width="17" height="16" rx="2"/><path d="M8 2.5v4M16 2.5v4M3.5 9.5h17"/>',
  inbox: '<path d="M3.5 13.5l2.5-8h12l2.5 8v6h-17z"/><path d="M3.5 13.5h5l1 2h5l1-2h5"/>',
  camera: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
  book: '<path d="M5 4h11a3 3 0 013 3v13H8a3 3 0 01-3-3z"/><path d="M5 17a3 3 0 013-3h11"/>',
  repeat: '<path d="M4 12a8 8 0 0114-5.3M20 12a8 8 0 01-14 5.3"/><path d="M18 3v4h-4M6 21v-4h4"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2.5v3M12 18.5v3M2.5 12h3M18.5 12h3M5.3 5.3l2.1 2.1M16.6 16.6l2.1 2.1M5.3 18.7l2.1-2.1M16.6 7.4l2.1-2.1"/>'
};
function icon(name) { var s = h('span', { html: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + ICON[name] + '</svg>' }); return s.firstChild; }

/* ---------- 错题派生 ---------- */
function mine() { return S.mistakes; }
function isDue(m) { return m.status === 'active' && m.nextReviewAt && m.nextReviewAt <= endOfToday(); }
function needsTeach(m) { return m.status === 'active' && m.wrongStreak >= 2; }
function causeLabel(m) { return (CAUSE_NAME[m.cause] || '其他') + (m.causeSub ? ' · ' + m.causeSub : ''); }
function causeTag(m) { return h('span', { class: 'tag' }, h('i', { class: 'dot', style: 'background:' + CAUSE_COLOR[m.cause] }), causeLabel(m)); }
function statusTag(m) {
  if (m.status === 'pending') return h('span', { class: 'tag warn' }, '待核对');
  if (m.status === 'mastered') return h('span', { class: 'tag ok' }, '已掌握');
  if (m.status === 'archived') return h('span', { class: 'tag' }, '已归档');
  if (needsTeach(m)) return h('span', { class: 'tag bad' }, '需要讲解');
  if (isDue(m)) return h('span', { class: 'tag brand' }, '今天复习');
  return h('span', { class: 'tag' }, dueText(m));
}
function dueText(m) {
  if (!m.nextReviewAt) return '未排期';
  var d = Math.round((startOfDay(m.nextReviewAt) - startOfDay()) / DAY);
  return d <= 0 ? '今天复习' : d === 1 ? '明天复习' : d + ' 天后复习';
}
function counts() {
  var ms = mine(), wk = startOfWeek();
  return {
    pending: ms.filter(function (m) { return m.status === 'pending'; }).length,
    due: ms.filter(isDue).length,
    active: ms.filter(function (m) { return m.status === 'active'; }).length,
    teach: ms.filter(needsTeach).length,
    masteredWeek: ms.filter(function (m) { return m.status === 'mastered' && m.masteredAt >= wk; }).length
  };
}

/* ---------- 数据加载 ---------- */
function loadAll() {
  return Promise.all([api('/api/meta'), api('/api/children')]).then(function (r) {
    S.meta = r[0]; S.children = r[1];
    if (!S.children.some(function (c) { return c.id === S.child; })) S.child = S.children[0] ? S.children[0].id : '';
    return loadChild();
  }).catch(function (e) { S.loading = false; S.fatal = e.message; render(); });
}
function loadChild() {
  return Promise.all([api('/api/mistakes?child=' + encodeURIComponent(S.child)), api('/api/activity?child=' + encodeURIComponent(S.child))]).then(function (r) {
    S.mistakes = r[0]; S.activity = r[1]; S.loading = false; render();
  });
}
function switchChild(id) { S.child = id; localStorage.setItem('admin:child', id); S.lib = freshLib(); S.rev = { marks: {}, selected: {} }; S.pend.id = null; S.add = null; loadChild(); }
function refresh() { return loadChild(); }

/* ---------- 图片：压缩与框选 ---------- */
function loadImage(src) { return new Promise(function (ok, bad) { var i = new Image(); i.onload = function () { ok(i); }; i.onerror = bad; i.src = src; }); }
function compress(img, crop) {
  var sx = crop ? crop.x : 0, sy = crop ? crop.y : 0, sw = crop ? crop.w : img.naturalWidth, sh = crop ? crop.h : img.naturalHeight;
  var side = 1600, q = 0.82, data = '';
  for (var i = 0; i < 6; i++) {
    var scale = Math.min(1, side / Math.max(sw, sh)), c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(sw * scale)); c.height = Math.max(1, Math.round(sh * scale));
    var x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height);
    x.drawImage(img, sx, sy, sw, sh, 0, 0, c.width, c.height);
    data = c.toDataURL('image/jpeg', q);
    if (data.length <= 600000) break;
    if (q > 0.6) q -= 0.1; else side = Math.round(side * 0.8);
  }
  return data;
}

/* ---------- 布局 ---------- */
var NAV = [
  ['日常', [['#/today', '今日工作台', 'today', 'none'], ['#/pending', '待核对', 'inbox', 'pending'], ['#/new', '录入错题', 'camera', 'none']]],
  ['错题', [['#/library', '错题库', 'book', 'none'], ['#/review', '复习与出卷', 'repeat', 'due']]],
  ['分析', [['#/report', '诊断与周报', 'chart', 'none'], ['#/research', '内容研究', 'search', 'none']]],
  ['设置', [['#/settings', '孩子与备份', 'gear', 'none']]]
];
function sideView(route) {
  var c = counts();
  return h('aside', { class: 'side' },
    h('div', { class: 'brand' }, h('div', { class: 'logo' }, '错'), h('div', null, h('b', null, '错题管理后台'), h('span', null, '家庭学习助手'))),
    h('div', { class: 'kids' }, h('span', { class: 'label' }, '当前孩子'),
      S.children.map(function (k) {
        return h('button', { class: 'kid', type: 'button', 'aria-pressed': k.id === S.child ? 'true' : 'false', onclick: function () { if (k.id !== S.child) switchChild(k.id); } },
          h('span', { class: 'av' }, k.name.slice(0, 1)), k.name, h('small', null, k.grade));
      })),
    NAV.map(function (g) {
      return h('nav', { class: 'nav-group' }, h('span', { class: 'label' }, g[0]), g[1].map(function (n) {
        var badge = n[3] === 'pending' ? c.pending : n[3] === 'due' ? c.due : 0;
        return h('a', { class: 'nav-item', href: n[0], 'aria-current': route === n[0].slice(2) ? 'page' : null }, icon(n[2]), n[1], badge ? h('span', { class: 'badge' }, badge) : null);
      }));
    }),
    h('div', { class: 'foot' }, S.meta.ai.enabled ? 'AI 识别：已启用' : 'AI 识别：未启用'));
}
function pageHead(title, sub, right) {
  return h('div', { class: 'page-head' }, h('div', { class: 'grow' }, h('h1', null, title), sub ? h('p', null, sub) : null), right || null);
}

/* ---------- 今日工作台 ---------- */
function todayView() {
  var ms = mine(), c = counts(), k = kid();
  var due = ms.filter(isDue).sort(function (a, b) { return a.nextReviewAt - b.nextReviewAt; });
  var teach = ms.filter(needsTeach);
  var wk = startOfWeek(), weekEnd = wk + 7 * DAY;
  var doneWeek = S.activity.filter(function (r) { return r.at >= wk && r.counted; }).length;
  var leftWeek = ms.filter(function (m) { return m.status === 'active' && m.nextReviewAt && m.nextReviewAt < weekEnd; }).length;
  var target = doneWeek + leftWeek, pct = target ? Math.round(doneWeek / target * 100) : 100;
  var d = new Date();
  return [
    pageHead(k.name + '的今日工作台', (d.getMonth() + 1) + '月' + d.getDate() + '日 · 星期' + '日一二三四五六'[d.getDay()] + ' · ' + k.grade,
      h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/new' }, '录入错题'), h('a', { class: 'btn primary', href: '#/review' }, '开始今天的复习'))),
    h('div', { class: 'grid g4' },
      kpi(c.pending, '待核对', '拍完题等家长确认', '#/pending', c.pending > 0),
      kpi(c.due, '今天到期', '包括之前没做完的', '#/review', false),
      kpi(c.teach, '需要讲解', '连续两次做错', '#/library?status=teach', c.teach > 0),
      kpi(c.masteredWeek, '本周新掌握', '连续 3 次到期做对', '#/library?status=mastered', false)),
    h('section', { class: 'card challenge', style: 'margin-top:14px' },
      h('div', { class: 'grow' }, h('h2', null, '本周重做闯关：' + (leftWeek ? '还有 ' + leftWeek + ' 道待攻克' : '这周的复习都完成了')),
        h('p', null, '本周已完成 ' + doneWeek + ' 次计入复习，共需 ' + target + ' 次'),
        h('div', { class: 'bar' }, h('i', { style: 'width:' + pct + '%' }))),
      h('div', { style: 'font-size:34px;font-weight:700' }, pct + '%')),
    h('div', { class: 'split', style: 'margin-top:14px' },
      h('section', { class: 'card' },
        h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '今天要复习'), h('a', { href: '#/review', class: 'small' }, '全部 ' + due.length + ' 道 →')),
        due.length ? h('div', { class: 'list' }, due.slice(0, 8).map(quickRow)) : h('div', { class: 'empty' }, h('b', null, '今天没有到期的题'), '新确认的错题会在第 3 天进入复习')),
      h('div', { class: 'stack', style: 'gap:14px' },
        h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '需要家长讲解'), h('span', { class: 'badge soft' }, teach.length)),
          teach.length ? h('div', { class: 'list' }, teach.slice(0, 5).map(function (m) {
            return h('div', { class: 'list-item click', onclick: function () { go('#/m/' + m.id); } }, h('div', { class: 'grow' }, h('div', { class: 'row' }, h('span', { class: 'tag brand' }, m.subject), causeTag(m)), h('div', { class: 'pre small', style: 'margin-top:4px' }, clip(m.question, 50))));
          })) : h('p', { class: 'muted small' }, '没有连续做错的题。')),
        h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '近 30 天复习'), h('span', { class: 'faint small' }, '颜色越深做得越多')), heatmap()),
        h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '最常犯的具体错误'), h('a', { href: '#/report', class: 'small' }, '诊断 →')), topSubs(ms.filter(function (m) { return m.status === 'active'; }), 3))))
  ];
}
function kpi(num, label, hint, href, alert) {
  return h('div', { class: 'card kpi' + (href ? ' link' : '') + (alert ? ' alert' : ''), onclick: href ? function () { go(href); } : null, role: href ? 'link' : null },
    h('span', { class: 'lbl' }, label), h('span', { class: 'num' }, num), h('span', { class: 'hint' }, hint));
}
function clip(s, n) { s = String(s || '').replace(/\s+/g, ' '); return s.length > n ? s.slice(0, n) + '…' : (s || '（没有题目文字，见照片）'); }
function quickRow(m) {
  return h('div', { class: 'list-item' },
    h('div', { class: 'grow', style: 'cursor:pointer', onclick: function () { go('#/m/' + m.id); } },
      h('div', { class: 'row' }, h('span', { class: 'tag brand' }, m.subject), causeTag(m), h('span', { class: 'faint small' }, m.knowledge)),
      h('div', { class: 'pre', style: 'margin-top:4px' }, clip(m.question, 70))),
    h('button', { class: 'btn sm', type: 'button', onclick: function () { review(m, true, 'original'); } }, '做对了'),
    h('button', { class: 'btn sm bad', type: 'button', onclick: function () { review(m, false, 'original'); } }, '做错了'));
}
function review(m, ok, mode, note) {
  return api('/api/mistakes/' + m.id + '/review', { body: { ok: ok, mode: mode, note: note || '' } }).then(function (r) {
    toast(r.early ? '还没到复习日，这次只记录，不计入连续答对' : r.mastered ? '连续 3 次做对，已掌握！' : ok ? '已记录，下次 ' + fmtDate(r.mistake.nextReviewAt) + ' 复习' : '已记录，3 天后再复习');
    return refresh();
  }).catch(function (e) { toast(e.message); });
}
function heatmap() {
  var start = startOfDay() - 29 * DAY, per = {};
  S.activity.forEach(function (r) { if (r.at >= start) { var k = Math.floor((startOfDay(r.at) - start) / DAY); per[k] = (per[k] || 0) + 1; } });
  var cells = [];
  for (var i = 0; i < 30; i++) { var n = per[i] || 0; cells.push(h('i', { class: n >= 6 ? 'l3' : n >= 3 ? 'l2' : n ? 'l1' : '', title: fmtDate(start + i * DAY) + '：复习 ' + n + ' 次' })); }
  return h('div', { class: 'heat' }, cells);
}
function topSubs(list, n) {
  var cnt = {};
  list.forEach(function (m) { if (m.causeSub) { var k = m.cause + '|' + m.causeSub; cnt[k] = cnt[k] || { cause: m.cause, sub: m.causeSub, n: 0 }; cnt[k].n++; } });
  var top = Object.keys(cnt).map(function (k) { return cnt[k]; }).sort(function (a, b) { return b.n - a.n; }).slice(0, n);
  if (!top.length) return h('p', { class: 'muted small' }, '确认错题时选上具体错因，这里会显示最常犯的错误。');
  return h('div', { class: 'list' }, top.map(function (t) {
    return h('div', { class: 'list-item click', onclick: function () { S.lib = freshLib(); S.lib.status = 'all'; S.lib.cause = t.cause; S.lib.sub = t.sub; go('#/library'); } },
      h('i', { class: 'dot', style: 'background:' + CAUSE_COLOR[t.cause] }),
      h('div', { class: 'grow' }, h('b', null, t.sub), h('div', { class: 'faint small' }, '怎么补：' + CAUSE_FIX[t.cause])), h('span', { class: 'tag' }, t.n + ' 道'));
  }));
}

/* ---------- 归因编辑区（待核对、录入、编辑共用） ---------- */
function causeEditor(o, idp) {
  var subs = S.meta.causes[o.cause] || [];
  var aiDiff = o.aiCause && (o.aiCause !== o.cause || (o.aiCauseSub || '') !== (o.causeSub || ''));
  var wrap = h('div', { class: 'stack' });
  function draw() {
    wrap.innerHTML = '';
    subs = S.meta.causes[o.cause] || [];
    aiDiff = o.aiCause && (o.aiCause !== o.cause || (o.aiCauseSub || '') !== (o.causeSub || ''));
    add(wrap, [
      h('div', { class: 'field' }, '错因大类', h('div', { class: 'chips' }, Object.keys(CAUSE_NAME).map(function (k) {
        return h('button', { type: 'button', class: 'chip', 'aria-pressed': o.cause === k ? 'true' : 'false', onclick: function () { if (o.cause !== k) { o.cause = k; o.causeSub = ''; } draw(); } }, CAUSE_NAME[k]);
      }))),
      h('div', { class: 'field' }, '具体是哪一种', h('div', { class: 'chips' }, subs.map(function (t) {
        return h('button', { type: 'button', class: 'chip', 'aria-pressed': o.causeSub === t ? 'true' : 'false', onclick: function () { o.causeSub = o.causeSub === t ? '' : t; draw(); } }, t);
      }))),
      o.cause === 'careless' && !o.causeSub ? h('div', { class: 'notice small' }, '“粗心”太笼统，选一个具体的，复盘时才知道该练什么。') : null,
      aiDiff ? h('div', { class: 'faint small' }, 'AI 原来的判断：' + causeLabel({ cause: o.aiCause, causeSub: o.aiCauseSub })) : null,
      h('div', { class: 'box fix small' }, h('div', { class: 't' }, '怎么补'), CAUSE_FIX[o.cause])
    ]);
  }
  draw();
  return h('div', { class: 'stack' }, wrap,
    h('label', { class: 'field' }, '第一次走错的那一步', h('input', { id: idp + 'step', value: o.errorStep || '', placeholder: '例如：个位 6×5=30，没有向十位进 3', oninput: function (e) { o.errorStep = e.target.value; } })),
    h('label', { class: 'field' }, '孩子自己说的原因（可以不填）', h('input', { id: idp + 'words', value: o.childWords || '', placeholder: '让孩子用自己的话说，例如：我以为是加法', oninput: function (e) { o.childWords = e.target.value; } })));
}
function questionEditor(o, idp, subjects) {
  return h('div', { class: 'stack' },
    h('div', { class: 'grid g3' },
      h('label', { class: 'field' }, '学科', h('select', { id: idp + 'subj', onchange: function (e) { o.subject = e.target.value; } }, subjects.map(function (s) { return h('option', { value: s, selected: o.subject === s ? true : null }, s); }))),
      h('label', { class: 'field' }, '知识点', h('input', { id: idp + 'kn', value: o.knowledge || '', placeholder: '例如：多位数乘一位数', oninput: function (e) { o.knowledge = e.target.value; } })),
      h('label', { class: 'field' }, '来源', h('input', { id: idp + 'src', value: o.source || '', placeholder: '例如：第三单元测试卷', oninput: function (e) { o.source = e.target.value; } }))),
    h('label', { class: 'field' }, '题目', h('textarea', { id: idp + 'q', value: o.question || '', oninput: function (e) { o.question = e.target.value; } })),
    h('div', { class: 'grid g2' },
      h('label', { class: 'field' }, '孩子的答案', h('input', { id: idp + 'ca', value: o.childAnswer || '', oninput: function (e) { o.childAnswer = e.target.value; } })),
      h('label', { class: 'field' }, '正确答案', h('input', { id: idp + 'ra', value: o.correctAnswer || '', oninput: function (e) { o.correctAnswer = e.target.value; } }))),
    h('label', { class: 'field' }, '具体错在哪里（一句话）', h('input', { id: idp + 'note', value: o.causeNote || '', oninput: function (e) { o.causeNote = e.target.value; } })));
}
function fieldsOf(o) {
  return { subject: o.subject, question: o.question, childAnswer: o.childAnswer, correctAnswer: o.correctAnswer, knowledge: o.knowledge, source: o.source,
    cause: o.cause, causeSub: o.causeSub, errorStep: o.errorStep, childWords: o.childWords, causeNote: o.causeNote, steps: (o.steps || []).map(function (s) { return String(s).trim(); }).filter(Boolean), parentNote: o.parentNote };
}

/* ---------- 待核对 ---------- */
function pendingView() {
  var list = mine().filter(function (m) { return m.status === 'pending'; });
  if (!list.length) return [pageHead('待核对', 'AI 或手工录入的错题先放在这里，家长确认后才进入复习。'),
    h('section', { class: 'card empty' }, h('b', null, '没有待核对的错题'), h('p', null, '拍下今天作业里的错题，录入后会出现在这里。'), h('a', { class: 'btn primary', href: '#/new' }, '录入错题'))];
  if (!list.some(function (m) { return m.id === S.pend.id; })) { S.pend.id = list[0].id; S.pend.edit = null; }
  var cur = list.find(function (m) { return m.id === S.pend.id; });
  if (!S.pend.edit || S.pend.edit.id !== cur.id) S.pend.edit = JSON.parse(JSON.stringify(cur));
  var e = S.pend.edit;
  return [
    pageHead('待核对', '共 ' + list.length + ' 道。核对题目、答案和错因后点“确认并安排复习”，第 3 天会进入复习。'),
    h('div', { class: 'split pend' },
      h('section', { class: 'card', style: 'padding:8px' }, h('div', { class: 'list' }, list.map(function (m) {
        return h('div', { class: 'list-item click', 'aria-current': m.id === cur.id ? 'true' : null, onclick: function () { S.pend.id = m.id; render(); } },
          m.image ? h('img', { src: m.image, alt: '', style: 'width:44px;height:44px;object-fit:cover;border-radius:6px' }) : h('div', { style: 'width:44px;height:44px;border-radius:6px;background:var(--line2)' }),
          h('div', { class: 'grow' }, h('div', { class: 'row' }, h('span', { class: 'tag brand' }, m.subject), h('span', { class: 'faint small' }, fmtDate(m.createdAt))), h('div', { class: 'small', style: 'margin-top:2px' }, clip(m.question, 34))));
      }))),
      h('section', { class: 'card' },
        h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '核对这道题'), e.aiCause ? h('span', { class: 'tag brand' }, 'AI 已预填') : h('span', { class: 'tag' }, '手工录入')),
        h('div', { class: 'pend-body' },
          h('div', { class: 'stack' }, e.image ? h('img', { class: 'photo', src: e.image, alt: '错题原图', onclick: function () { S.viewer = e.image; render(); } }) : h('div', { class: 'empty faint' }, '没有照片'),
            e.steps && e.steps.length ? h('div', { class: 'box fix' }, h('div', { class: 't' }, '给家长的讲解步骤'), h('ol', { style: 'margin:0;padding-left:18px' }, e.steps.map(function (s) { return h('li', null, s); }))) : null),
          h('div', { class: 'stack' }, questionEditor(e, 'pe-', kid().subjects), causeEditor(e, 'pe-'))),
        h('hr', { class: 'sep' }),
        h('div', { class: 'row' },
          h('button', { class: 'btn primary', type: 'button', onclick: function () {
            api('/api/mistakes/' + e.id + '/confirm', { body: fieldsOf(e) }).then(function (m) { S.pend.edit = null; toast('已确认，' + fmtDate(m.nextReviewAt) + '复习'); refresh(); }).catch(function (x) { toast(x.message); });
          } }, '确认并安排复习'),
          h('button', { class: 'btn', type: 'button', onclick: function () { api('/api/mistakes/' + e.id, { method: 'PUT', body: fieldsOf(e) }).then(function () { toast('已保存修改'); refresh(); }).catch(function (x) { toast(x.message); }); } }, '只保存修改'),
          h('span', { class: 'grow' }),
          h('button', { class: 'btn bad', type: 'button', onclick: function () { confirmDialog('删除这道待核对的题？', '删除后不能恢复。', '删除', function () { return api('/api/mistakes/' + e.id, { method: 'DELETE' }).then(function () { S.pend.edit = null; toast('已删除'); refresh(); }); }); } }, '删除'))))
  ];
}

/* ---------- 录入错题 ---------- */
function freshAdd() { return { subject: kid().subjects[0] || '数学', source: '', text: '', img: null, src: '', crop: null, busy: false, items: null, note: '', error: '' }; }
function blankItem(a) { return { include: true, subject: a.subject, source: a.source, question: a.text || '', childAnswer: '', correctAnswer: '', knowledge: '', cause: 'concept', causeSub: '', errorStep: '', childWords: '', causeNote: '', steps: [] }; }
function pickFile(file) {
  if (!file || !/^image\//.test(file.type)) { toast('请选择图片文件'); return; }
  var url = URL.createObjectURL(file);
  loadImage(url).then(function (img) { S.add.img = img; S.add.src = url; S.add.crop = null; render(); }).catch(function () { toast('这张图片打不开，换一张试试'); });
}
function addView() {
  if (!S.add) S.add = freshAdd();
  var a = S.add, k = kid();
  if (a.items) return addItemsView(a, k);
  return [
    pageHead('录入错题', '拍一张作业或试卷，可以整页上传后框选其中一道题。有 AI 时自动识别，没有就手工填写。'),
    h('div', { class: 'split' },
      h('section', { class: 'card' },
        h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '1. 上传照片（可选）'), a.img ? h('button', { class: 'btn sm', type: 'button', onclick: function () { a.img = null; a.src = ''; a.crop = null; render(); } }, '换一张') : null),
        a.img ? cropper(a) : h('label', { class: 'dropzone', for: 'add-file' }, h('div', { style: 'font-size:15px;font-weight:600' }, '点这里选择照片'), h('div', { class: 'small', style: 'margin-top:6px' }, '也可以直接把截图粘贴（⌘V）到这个页面'),
          h('input', { id: 'add-file', type: 'file', accept: 'image/*', style: 'display:none', onchange: function (e) { pickFile(e.target.files[0]); } }))),
      h('section', { class: 'card stack' },
        h('h2', null, '2. 基本信息'),
        h('div', { class: 'field' }, '学科', h('div', { class: 'chips' }, k.subjects.map(function (s) { return h('button', { type: 'button', class: 'chip', 'aria-pressed': a.subject === s ? 'true' : 'false', onclick: function () { a.subject = s; render(); } }, s); }))),
        h('label', { class: 'field' }, '来源（可以不填）', h('input', { id: 'add-src', value: a.source, placeholder: '例如：第三单元测试卷', oninput: function (e) { a.source = e.target.value; } })),
        h('label', { class: 'field' }, '也可以打字输入题目和孩子的答案', h('textarea', { id: 'add-text', value: a.text, placeholder: '例如：306 × 5，孩子写的是 1500', oninput: function (e) { a.text = e.target.value; } })),
        a.error ? h('div', { class: 'notice' }, a.error) : null,
        !S.meta.ai.enabled ? h('div', { class: 'notice info small' }, S.meta.ai.reason || 'AI 识别未启用，可以手工填写。') : null,
        h('div', { class: 'row' },
          h('button', { class: 'btn primary', type: 'button', disabled: !S.meta.ai.enabled || a.busy || (!a.img && !a.text.trim()), onclick: runAi }, a.busy ? 'AI 正在识别…' : 'AI 识别'),
          h('button', { class: 'btn', type: 'button', disabled: a.busy, onclick: function () { a.items = [blankItem(a)]; render(); } }, '手工填写'))))
  ];
}
function cropper(a) {
  var img = h('img', { src: a.src, alt: '上传的照片', draggable: 'false' });
  var sel = h('div', { class: 'sel', style: 'display:none' });
  var box = h('div', { class: 'cropper' }, img, sel);
  var start = null;
  function show(r) { if (!r) { sel.style.display = 'none'; return; } sel.style.display = 'block'; sel.style.left = r.l + 'px'; sel.style.top = r.t + 'px'; sel.style.width = r.w + 'px'; sel.style.height = r.h + 'px'; }
  box.addEventListener('mousedown', function (e) { var b = img.getBoundingClientRect(); start = { x: e.clientX - b.left, y: e.clientY - b.top }; e.preventDefault(); });
  if (cropper.off) cropper.off();
  function move(e) {
    if (!start) return; var b = img.getBoundingClientRect();
    var x = Math.max(0, Math.min(b.width, e.clientX - b.left)), y = Math.max(0, Math.min(b.height, e.clientY - b.top));
    show({ l: Math.min(start.x, x), t: Math.min(start.y, y), w: Math.abs(x - start.x), h: Math.abs(y - start.y) });
  }
  function up(e) {
    if (!start) return; var b = img.getBoundingClientRect();
    var x = Math.max(0, Math.min(b.width, e.clientX - b.left)), y = Math.max(0, Math.min(b.height, e.clientY - b.top));
    var r = { l: Math.min(start.x, x), t: Math.min(start.y, y), w: Math.abs(x - start.x), h: Math.abs(y - start.y) }; start = null;
    if (r.w < 20 || r.h < 20) { a.crop = null; show(null); render(); return; }
    var k = img.naturalWidth / b.width;
    a.crop = { x: Math.round(r.l * k), y: Math.round(r.t * k), w: Math.round(r.w * k), h: Math.round(r.h * k), view: r }; render();
  }
  // 每次重画只保留一组窗口监听，避免越积越多
  window.addEventListener('mousemove', move); window.addEventListener('mouseup', up);
  cropper.off = function () { window.removeEventListener('mousemove', move); window.removeEventListener('mouseup', up); cropper.off = null; };
  if (a.crop) setTimeout(function () { show(a.crop.view); });
  return h('div', { class: 'stack' }, box, h('div', { class: 'row small' }, a.crop ? [h('span', { class: 'tag brand' }, '已框选一部分，只保存和识别框内'), h('button', { class: 'btn sm', type: 'button', onclick: function () { a.crop = null; render(); } }, '取消框选')] : h('span', { class: 'faint' }, '在照片上拖动鼠标，可以只框出一道题；不框就用整张照片')));
}
function currentImageData(a) { return a.img ? compress(a.img, a.crop) : ''; }
function runAi() {
  var a = S.add; a.busy = true; a.error = ''; render();
  api('/api/ai/analyze', { body: { image: currentImageData(a), text: a.text, subject: a.subject, grade: kid().grade } }).then(function (r) {
    a.busy = false; a.note = r.note || '';
    a.items = (r.items || []).map(function (it) { var o = blankItem(a); Object.assign(o, it); o.aiCause = it.cause; o.aiCauseSub = it.causeSub; return o; });
    if (!a.items.length) { a.items = null; a.error = r.note || 'AI 没有找到错题，可以手工填写。'; }
    render();
  }).catch(function (e) { a.busy = false; a.error = e.message; render(); });
}
function addItemsView(a, k) {
  return [
    pageHead('录入错题', a.items.length + ' 道题，核对后保存。', h('button', { class: 'btn', type: 'button', onclick: function () { a.items = null; render(); } }, '返回上一步')),
    a.note ? h('div', { class: 'notice info', style: 'margin-bottom:12px' }, a.note) : null,
    h('div', { class: 'split' },
      h('div', { class: 'stack', style: 'gap:14px' }, a.items.map(function (it, i) {
        return h('section', { class: 'card stack' },
          h('div', { class: 'row' }, h('label', { class: 'row' }, h('input', { type: 'checkbox', checked: it.include, onchange: function (e) { it.include = e.target.checked; } }), h('h2', null, '第 ' + (i + 1) + ' 道')), h('span', { class: 'grow' }),
            a.items.length > 1 ? h('button', { class: 'btn sm bad', type: 'button', onclick: function () { a.items.splice(i, 1); render(); } }, '移除') : null),
          questionEditor(it, 'ai' + i + '-', k.subjects), causeEditor(it, 'ai' + i + '-'));
      }), h('button', { class: 'btn', type: 'button', onclick: function () { a.items.push(blankItem(a)); render(); } }, '再加一道')),
      h('section', { class: 'card stack', style: 'position:sticky;top:16px' },
        a.img ? h('img', { class: 'photo', src: currentImageData(a), alt: '将要保存的照片' }) : h('div', { class: 'faint small' }, '没有照片'),
        a.error ? h('div', { class: 'notice' }, a.error) : null,
        h('button', { class: 'btn primary', type: 'button', disabled: a.busy, onclick: function () { saveItems(false); } }, '保存到待核对'),
        h('button', { class: 'btn', type: 'button', disabled: a.busy, onclick: function () { saveItems(true); } }, '已核对，直接进入复习')))
  ];
}
function saveItems(confirm) {
  var a = S.add, picked = a.items.filter(function (it) { return it.include && (it.question.trim() || a.img); });
  if (!picked.length) { a.error = '请至少勾选一道题，题目和照片至少要有一个。'; render(); return; }
  a.busy = true; render();
  var up = a.img ? api('/api/images', { body: { image: currentImageData(a) } }) : Promise.resolve({ image: '' });
  up.then(function (r) {
    return Promise.all(picked.map(function (it) {
      var b = fieldsOf(it); b.childId = S.child; b.imageRef = r.image; b.aiCause = it.aiCause || ''; b.aiCauseSub = it.aiCauseSub || ''; b.confirm = confirm;
      return api('/api/mistakes', { body: b });
    }));
  }).then(function () {
    S.add = null; toast('已保存 ' + picked.length + ' 道'); refresh(); go(confirm ? '#/library' : '#/pending');
  }).catch(function (e) { a.busy = false; a.error = e.message; render(); });
}

/* ---------- 错题库 ---------- */
function libFilter(m, f) {
  if (f.subject !== '全部' && m.subject !== f.subject) return false;
  var st = f.status;
  if (st === 'open' && m.status !== 'active') return false;
  if (st === 'due' && !isDue(m)) return false;
  if (st === 'teach' && !needsTeach(m)) return false;
  if (['pending', 'mastered', 'archived'].indexOf(st) >= 0 && m.status !== st) return false;
  if (st === 'all' && m.status === 'archived') return false;
  if (f.cause !== '全部' && m.cause !== f.cause) return false;
  if (f.sub !== '全部' && m.causeSub !== f.sub) return false;
  if (f.knowledge !== '全部' && m.knowledge !== f.knowledge) return false;
  if (f.q && (m.question + ' ' + m.knowledge + ' ' + causeLabel(m) + ' ' + m.errorStep + ' ' + m.source).indexOf(f.q) < 0) return false;
  return true;
}
function libraryView(params) {
  var f = S.lib;
  if (params.status) { f.status = params.status; history.replaceState(null, '', '#/library'); }
  var all = mine(), list = all.filter(function (m) { return libFilter(m, f); });
  var knowledges = []; all.forEach(function (m) { if (m.knowledge && knowledges.indexOf(m.knowledge) < 0) knowledges.push(m.knowledge); });
  var selected = list.filter(function (m) { return f.selected[m.id]; });
  var seg = [['open', '复习中'], ['due', '今天到期'], ['teach', '需要讲解'], ['pending', '待核对'], ['mastered', '已掌握'], ['archived', '已归档'], ['all', '全部']];
  return [
    pageHead('错题库', '按学科、错因、具体错因和知识点找题，可以批量打印重做卷。', h('a', { class: 'btn primary', href: '#/new' }, '录入错题')),
    h('section', { class: 'card stack' },
      h('div', { class: 'row' }, h('div', { class: 'chips' }, ['全部'].concat(kid().subjects).map(function (s) { return h('button', { type: 'button', class: 'chip', 'aria-pressed': f.subject === s ? 'true' : 'false', onclick: function () { f.subject = s; render(); } }, s); })),
        h('span', { class: 'grow' }), h('div', { class: 'seg' }, seg.map(function (s) { return h('button', { type: 'button', 'aria-pressed': f.status === s[0] ? 'true' : 'false', onclick: function () { f.status = s[0]; render(); } }, s[1]); }))),
      h('div', { class: 'grid g4' },
        h('label', { class: 'field' }, '错因大类', h('select', { id: 'lib-cause', onchange: function (e) { f.cause = e.target.value; f.sub = '全部'; render(); } }, h('option', { value: '全部' }, '全部'), Object.keys(CAUSE_NAME).map(function (k) { return h('option', { value: k, selected: f.cause === k ? true : null }, CAUSE_NAME[k]); }))),
        h('label', { class: 'field' }, '具体错因', h('select', { id: 'lib-sub', disabled: f.cause === '全部' ? true : null, onchange: function (e) { f.sub = e.target.value; render(); } }, h('option', { value: '全部' }, '全部'), (S.meta.causes[f.cause] || []).map(function (t) { return h('option', { value: t, selected: f.sub === t ? true : null }, t); }))),
        h('label', { class: 'field' }, '知识点', h('select', { id: 'lib-kn', onchange: function (e) { f.knowledge = e.target.value; render(); } }, h('option', { value: '全部' }, '全部'), knowledges.map(function (t) { return h('option', { value: t, selected: f.knowledge === t ? true : null }, t); }))),
        h('label', { class: 'field' }, '搜索', h('input', { id: 'lib-q', value: f.q, placeholder: '题目、知识点、出错步骤', oninput: debounce(function (e) { f.q = e.target.value; render(); }) })))),
    h('section', { class: 'card', style: 'margin-top:14px;padding:0' },
      h('div', { class: 'row', style: 'padding:12px 16px' }, h('b', null, '共 ' + list.length + ' 道'), selected.length ? h('span', { class: 'muted' }, '已选 ' + selected.length + ' 道') : null, h('span', { class: 'grow' }),
        h('button', { class: 'btn sm', type: 'button', disabled: !list.length, onclick: function () { list.forEach(function (m) { f.selected[m.id] = true; }); render(); } }, '全选'),
        h('button', { class: 'btn sm', type: 'button', disabled: !selected.length, onclick: function () { f.selected = {}; render(); } }, '清空'),
        h('button', { class: 'btn sm primary', type: 'button', disabled: !selected.length, onclick: function () { printSheet(selected); } }, '打印重做卷')),
      list.length ? h('div', { style: 'overflow:auto' }, h('table', { class: 'table' },
        h('thead', null, h('tr', null, h('th', { style: 'width:36px' }), h('th', null, '学科'), h('th', null, '题目'), h('th', null, '知识点'), h('th', null, '错因'), h('th', null, '状态'), h('th', null, '复习'), h('th', null, '录入'))),
        h('tbody', null, list.map(function (m) {
          return h('tr', { class: 'click', onclick: function (e) { if (e.target.type !== 'checkbox') go('#/m/' + m.id); } },
            h('td', null, h('input', { type: 'checkbox', checked: !!f.selected[m.id], 'aria-label': '选择', onchange: function (e) { f.selected[m.id] = e.target.checked; render(); } })),
            h('td', null, h('span', { class: 'tag brand' }, m.subject)),
            h('td', null, h('div', { class: 'q pre' }, clip(m.question, 120)), m.errorStep ? h('div', { class: 'small', style: 'color:var(--bad);margin-top:2px' }, '错在：' + m.errorStep) : null),
            h('td', { class: 'small' }, m.knowledge || '—'), h('td', null, causeTag(m)), h('td', null, statusTag(m)),
            h('td', { class: 'small muted' }, (m.reviewCount || 0) + ' 次 · 连对 ' + m.streak), h('td', { class: 'small faint' }, fmtDate(m.createdAt)));
        })))) : h('div', { class: 'empty' }, h('b', null, '没有符合条件的错题'), '换个筛选条件试试'))
  ];
}
function debounce(fn) { var t; return function (e) { clearTimeout(t); t = setTimeout(function () { fn(e); }, 250); }; }

/* ---------- 错题详情 ---------- */
var detailCache = {};
function detailView(id) {
  var m = detailCache[id];
  if (!m || m._stale) { api('/api/mistakes/' + id).then(function (r) { detailCache[id] = r; render(); }).catch(function (e) { detailCache[id] = { error: e.message }; render(); }); if (!m) return [h('div', { class: 'empty' }, '加载中…')]; }
  if (m.error) return [h('div', { class: 'empty' }, h('b', null, m.error), h('a', { href: '#/library' }, '回到错题库'))];
  var days = S.meta.stageDays, done = m.status === 'mastered' ? days.length : m.streak;
  return [
    pageHead('错题详情', m.subject + (m.knowledge ? ' · ' + m.knowledge : '') + (m.source ? ' · ' + m.source : '') + ' · ' + fmtDate(m.createdAt) + '录入',
      h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', onclick: function () { history.back(); } }, '返回'),
        h('button', { class: 'btn', type: 'button', onclick: function () { openEdit(m); } }, '编辑'),
        h('button', { class: 'btn', type: 'button', onclick: function () { printSheet([m]); } }, '打印'),
        m.status === 'archived' ? h('button', { class: 'btn', type: 'button', onclick: function () { act(m, 'restore'); } }, '恢复') : m.status !== 'pending' ? h('button', { class: 'btn', type: 'button', onclick: function () { act(m, 'archive'); } }, '归档') : null,
        h('button', { class: 'btn bad', type: 'button', onclick: function () { confirmDialog('删除这道错题？', '复习记录和照片会一起删除，不能恢复。', '删除', function () { return api('/api/mistakes/' + m.id, { method: 'DELETE' }).then(function () { delete detailCache[m.id]; toast('已删除'); refresh(); go('#/library'); }); }); } }, '删除'))),
    h('div', { class: 'split' },
      h('div', { class: 'stack', style: 'gap:14px' },
        h('section', { class: 'card stack' },
          h('div', { class: 'row' }, h('span', { class: 'tag brand' }, m.subject), statusTag(m), causeTag(m)),
          m.image ? h('img', { class: 'photo', src: m.image, alt: '错题原图', onclick: function () { S.viewer = m.image; render(); } }) : null,
          h('div', { class: 'pre', style: 'font-size:16px;line-height:1.8' }, m.question || '（没有题目文字，见照片）'),
          h('div', { class: 'grid g2' },
            h('div', { class: 'box wrong' }, h('div', { class: 't' }, '孩子的答案'), h('div', { class: 'pre' }, m.childAnswer || '没有写')),
            h('div', { class: 'box right' }, h('div', { class: 't' }, '正确答案'), h('div', { class: 'pre' }, m.correctAnswer || '未填写')))),
        m.steps && m.steps.length ? h('section', { class: 'card' }, h('h2', null, '给孩子讲的步骤'), h('ol', { style: 'margin:8px 0 0;padding-left:20px;line-height:1.9' }, m.steps.map(function (s) { return h('li', null, s); }))) : null),
      h('div', { class: 'stack', style: 'gap:14px' },
        h('section', { class: 'card stack' },
          h('div', { class: 'card-head', style: 'margin:0' }, h('h2', { class: 'grow' }, '错题归因'), m.aiCause && (m.aiCause !== m.cause || m.aiCauseSub !== m.causeSub) ? h('span', { class: 'faint small' }, 'AI 原判断：' + causeLabel({ cause: m.aiCause, causeSub: m.aiCauseSub })) : null),
          h('div', { class: 'row' }, h('i', { class: 'dot', style: 'width:12px;height:12px;background:' + CAUSE_COLOR[m.cause] }), h('b', { style: 'font-size:15px' }, CAUSE_NAME[m.cause]), m.causeSub ? h('span', { class: 'tag' }, m.causeSub) : h('span', { class: 'tag warn' }, '还没选具体错因')),
          m.errorStep ? h('div', { class: 'box wrong' }, h('div', { class: 't' }, '第一次走错的那一步'), m.errorStep) : null,
          m.causeNote ? h('div', { class: 'muted' }, m.causeNote) : null,
          m.childWords ? h('div', { class: 'box kid' }, h('div', { class: 't' }, '孩子说'), m.childWords) : null,
          h('div', { class: 'box fix' }, h('div', { class: 't' }, '怎么补'), CAUSE_FIX[m.cause]),
          m.parentNote ? h('div', { class: 'small muted' }, '家长备注：' + m.parentNote) : null),
        m.status === 'pending' ? h('section', { class: 'card' }, h('p', { class: 'muted' }, '这道题还没确认，确认后才会安排复习。'), h('a', { class: 'btn primary', href: '#/pending', onclick: function () { S.pend.id = m.id; } }, '去核对')) :
        h('section', { class: 'card stack' },
          h('div', { class: 'card-head', style: 'margin:0' }, h('h2', { class: 'grow' }, '复习进度'), h('span', { class: 'muted small' }, m.status === 'mastered' ? fmtDate(m.masteredAt) + '掌握' : '下次：' + (m.nextReviewAt ? fmtDate(m.nextReviewAt) : '—'))),
          h('div', { class: 'stages' }, days.map(function (d, i) { return h('span', { class: i < done ? 'done' : i === done && m.status === 'active' ? 'now' : '' }, '第 ' + (i + 1) + ' 次 · ' + d + ' 天'); })),
          h('div', { class: 'faint small' }, '到期后做对才计入；连续 ' + S.meta.masterStreak + ' 次计入做对算掌握；做错退回 3 天后重来。'),
          m.status !== 'archived' ? h('div', { class: 'row' },
            h('select', { id: 'rv-mode', class: 'input' }, Object.keys(MODE_NAME).map(function (k) { return h('option', { value: k }, MODE_NAME[k]); })),
            h('input', { id: 'rv-note', class: 'input grow', placeholder: '备注（可以不填）' }),
            h('button', { class: 'btn ok', type: 'button', onclick: function () { reviewFromDetail(m, true); } }, '做对了'),
            h('button', { class: 'btn bad', type: 'button', onclick: function () { reviewFromDetail(m, false); } }, '做错了')) : null,
          h('div', { class: 'timeline', style: 'margin-top:6px' }, (m.reviews || []).map(function (r) {
            return h('div', { class: 'tl' }, h('i', { class: !r.counted ? 'soft' : r.ok ? 'ok' : 'bad' }),
              h('div', null, h('div', null, (r.ok ? '做对了' : '做错了') + ' · ' + (MODE_NAME[r.mode] || r.mode) + (r.counted ? '' : ' · 没到期，不计入')), h('div', { class: 'faint small' }, fmtFull(r.at) + (r.note ? ' · ' + r.note : ''))));
          }), h('div', { class: 'tl' }, h('i', { class: 'brand' }), h('div', null, h('div', null, m.confirmedAt ? '确认并安排复习' : '录入'), h('div', { class: 'faint small' }, fmtFull(m.confirmedAt || m.createdAt))))))))
  ];
}
function reviewFromDetail(m, ok) {
  var mode = document.getElementById('rv-mode').value, note = document.getElementById('rv-note').value;
  review(m, ok, mode, note).then(function () { if (detailCache[m.id]) detailCache[m.id]._stale = true; render(); });
}
function act(m, what) { api('/api/mistakes/' + m.id + '/' + what, { body: {} }).then(function (r) { detailCache[m.id] = r; toast(what === 'archive' ? '已归档' : '已恢复'); refresh(); }); }
function openEdit(m) {
  var e = JSON.parse(JSON.stringify(m));
  S.dialog = function () {
    return h('div', { class: 'dialog wide' }, h('div', { class: 'head' }, h('h2', { class: 'grow' }, '编辑错题'), h('button', { class: 'btn ghost', type: 'button', onclick: closeDialog }, '关闭')),
      h('div', { class: 'grid g2', style: 'align-items:start' }, questionEditor(e, 'ed-', kid().subjects.indexOf(e.subject) >= 0 ? kid().subjects : kid().subjects.concat([e.subject])),
        h('div', { class: 'stack' }, causeEditor(e, 'ed-'),
          h('label', { class: 'field' }, '讲解步骤（一行一步）', h('textarea', { id: 'ed-steps', value: (e.steps || []).join('\n'), oninput: function (x) { e.steps = x.target.value.split('\n'); } })),
          h('label', { class: 'field' }, '家长备注', h('input', { id: 'ed-pn', value: e.parentNote || '', oninput: function (x) { e.parentNote = x.target.value; } })))),
      h('div', { class: 'row', style: 'margin-top:16px;justify-content:flex-end' }, h('button', { class: 'btn', type: 'button', onclick: closeDialog }, '取消'),
        h('button', { class: 'btn primary', type: 'button', onclick: function () { api('/api/mistakes/' + m.id, { method: 'PUT', body: fieldsOf(e) }).then(function (r) { detailCache[m.id] = r; closeDialog(); toast('已保存'); refresh(); }).catch(function (x) { toast(x.message); }); } }, '保存')));
  };
  render();
}
function closeDialog() { S.dialog = null; render(); }
function confirmDialog(title, msg, okText, fn) {
  S.dialog = function () {
    return h('div', { class: 'dialog', style: 'width:min(420px,100%)' }, h('h2', null, title), h('p', { class: 'muted' }, msg),
      h('div', { class: 'row', style: 'justify-content:flex-end' }, h('button', { class: 'btn', type: 'button', onclick: closeDialog }, '取消'),
        h('button', { class: 'btn primary', type: 'button', onclick: function () { S.dialog = null; Promise.resolve(fn()).catch(function (e) { toast(e.message); }); } }, okText)));
  };
  render();
}

/* ---------- 复习与出卷 ---------- */
function reviewView() {
  var ms = mine(), due = ms.filter(isDue).sort(function (a, b) { return a.subject.localeCompare(b.subject) || a.nextReviewAt - b.nextReviewAt; });
  var soon = ms.filter(function (m) { return m.status === 'active' && !isDue(m) && m.nextReviewAt && m.nextReviewAt < endOfToday() + 7 * DAY; }).length;
  var r = S.rev, sel = due.filter(function (m) { return r.selected[m.id]; }), marked = due.filter(function (m) { return r.marks[m.id] != null; });
  return [
    pageHead('复习与出卷', '今天到期 ' + due.length + ' 道，未来 7 天还有 ' + soon + ' 道。可以打印成重做卷，孩子在纸上做完后在这里批量记对错。',
      h('div', { class: 'row' }, h('button', { class: 'btn', type: 'button', disabled: !due.length, onclick: function () { due.forEach(function (m) { r.selected[m.id] = true; }); render(); } }, '全选'),
        h('button', { class: 'btn primary', type: 'button', disabled: !sel.length, onclick: function () { printSheet(sel); } }, '打印重做卷（' + sel.length + '）'))),
    due.length ? h('section', { class: 'card', style: 'padding:0' },
      h('table', { class: 'table' }, h('thead', null, h('tr', null, h('th', { style: 'width:36px' }), h('th', null, '学科'), h('th', null, '题目'), h('th', null, '错因'), h('th', null, '进度'), h('th', { style: 'width:170px' }, '这次结果'))),
        h('tbody', null, due.map(function (m) {
          var mk = r.marks[m.id];
          return h('tr', null,
            h('td', null, h('input', { type: 'checkbox', checked: !!r.selected[m.id], 'aria-label': '选择', onchange: function (e) { r.selected[m.id] = e.target.checked; render(); } })),
            h('td', null, h('span', { class: 'tag brand' }, m.subject)),
            h('td', null, h('a', { href: '#/m/' + m.id, class: 'pre', style: 'color:var(--ink)' }, clip(m.question, 90)), h('div', { class: 'faint small' }, m.knowledge)),
            h('td', null, causeTag(m), needsTeach(m) ? h('div', { style: 'margin-top:4px' }, h('span', { class: 'tag bad' }, '需要讲解')) : null),
            h('td', { class: 'small muted' }, '连对 ' + m.streak + '/' + S.meta.masterStreak),
            h('td', null, h('div', { class: 'seg' },
              h('button', { type: 'button', 'aria-pressed': mk === true ? 'true' : 'false', onclick: function () { r.marks[m.id] = mk === true ? null : true; render(); } }, '对'),
              h('button', { type: 'button', 'aria-pressed': mk === false ? 'true' : 'false', onclick: function () { r.marks[m.id] = mk === false ? null : false; render(); } }, '错'))));
        }))),
      h('div', { class: 'row', style: 'padding:12px 16px;justify-content:flex-end' }, h('span', { class: 'muted' }, '已标记 ' + marked.length + ' 道'),
        h('button', { class: 'btn primary', type: 'button', disabled: !marked.length, onclick: function () {
          var jobs = marked.map(function (m) { return function () { return api('/api/mistakes/' + m.id + '/review', { body: { ok: r.marks[m.id], mode: 'paper' } }); }; });
          jobs.reduce(function (p, j) { return p.then(j); }, Promise.resolve()).then(function () { var n = marked.length; S.rev = { marks: {}, selected: {} }; toast('已记录 ' + n + ' 道的结果'); refresh(); }).catch(function (e) { toast(e.message); });
        } }, '提交结果'))) :
      h('section', { class: 'card empty' }, h('b', null, '今天没有到期的题'), h('p', null, '想多练可以去错题库选题打印。没到复习日做对只会记录，不计入掌握。'), h('a', { class: 'btn', href: '#/library' }, '去错题库选题'))
  ];
}
function printSheet(items) {
  var win = window.open('', '_blank');
  if (!win) { toast('浏览器拦截了打印窗口，请允许弹出窗口'); return; }
  var k = kid();
  var qs = items.map(function (m, i) {
    return '<section class="q"><div class="n">' + (i + 1) + '</div><div><div class="meta">' + esc(m.subject) + ' · ' + esc(m.knowledge || '未分类') + '</div><div class="t">' + esc(m.question || '（见原题照片）') + '</div>' +
      (m.image && !m.question ? '<img src="' + esc(m.image) + '">' : '') + '<div class="space"></div></div></section>';
  }).join('');
  var ans = items.map(function (m, i) {
    return '<div class="a"><b>' + (i + 1) + '.</b> ' + esc(m.correctAnswer || '未填写') + (m.errorStep ? '<span>上次错在：' + esc(m.errorStep) + '</span>' : '') + '</div>';
  }).join('');
  win.document.write('<!doctype html><html><head><meta charset="utf-8"><title>错题重做卷</title><style>@page{size:A4;margin:16mm}body{font-family:-apple-system,"PingFang SC",sans-serif;color:#111}h1{font-size:20px;margin:0 0 4px}.sub{color:#555;font-size:12px;margin-bottom:18px;border-bottom:1px solid #ddd;padding-bottom:8px}.q{display:grid;grid-template-columns:26px 1fr;gap:10px;margin-bottom:20px;break-inside:avoid}.n{width:24px;height:24px;border-radius:50%;background:#3B5BDB;color:#fff;text-align:center;line-height:24px;font-weight:700;font-size:13px}.meta{font-size:11px;color:#777;margin-bottom:4px}.t{font-size:15px;line-height:1.8;white-space:pre-wrap}img{max-width:100%;max-height:220px;margin-top:6px}.space{height:80px;border-bottom:1px dashed #bbb}.ans{page-break-before:always}.a{font-size:13px;line-height:2.1}.a span{color:#888;font-size:11px;margin-left:10px}</style></head><body><h1>错题重做卷</h1><div class="sub">' +
    esc(k.name + ' · ' + k.grade) + ' · ' + new Date().toLocaleDateString('zh-CN') + ' · 共 ' + items.length + ' 题 · 姓名：________ 用时：______</div>' + qs + '<div class="ans"><h1>答案与提醒</h1>' + ans + '</div></body></html>');
  win.document.close(); win.focus(); setTimeout(function () { win.print(); }, 400);
}

/* ---------- 诊断与周报 ---------- */
function reportView() {
  var rp = S.rep, since = rp.days ? startOfDay() - (rp.days - 1) * DAY : 0, k = kid();
  var ms = mine().filter(function (m) { return m.status !== 'pending' && (rp.subject === '全部' || m.subject === rp.subject); });
  var newOnes = ms.filter(function (m) { return m.createdAt >= since; });
  var mastered = ms.filter(function (m) { return m.masteredAt && m.masteredAt >= since; });
  var acts = S.activity.filter(function (r) { return r.at >= since; });
  var okRate = acts.length ? Math.round(acts.filter(function (r) { return r.ok; }).length / acts.length * 100) + '%' : '—';
  var open = ms.filter(function (m) { return m.status === 'active'; });
  var base = rp.days ? newOnes : ms;
  var causeCnt = {}; base.forEach(function (m) { causeCnt[m.cause] = (causeCnt[m.cause] || 0) + 1; });
  var maxC = Math.max.apply(null, [1].concat(Object.keys(causeCnt).map(function (x) { return causeCnt[x]; })));
  var kn = {}; open.forEach(function (m) { var key = m.subject + '|' + (m.knowledge || '未分类'); kn[key] = kn[key] || { subject: m.subject, knowledge: m.knowledge || '未分类', n: 0, teach: 0 }; kn[key].n++; if (needsTeach(m)) kn[key].teach++; });
  var weak = Object.keys(kn).map(function (x) { return kn[x]; }).sort(function (a, b) { return b.n - a.n; }).slice(0, 8);
  var subj = {}; open.forEach(function (m) { subj[m.subject] = (subj[m.subject] || 0) + 1; });
  return [
    pageHead('诊断与周报', k.name + ' · ' + (rp.days ? '最近 ' + rp.days + ' 天' : '全部时间') + '。点任何一项都能看到对应的错题。',
      h('div', { class: 'row' }, h('div', { class: 'chips' }, ['全部'].concat(k.subjects).map(function (s) { return h('button', { type: 'button', class: 'chip', 'aria-pressed': rp.subject === s ? 'true' : 'false', onclick: function () { rp.subject = s; render(); } }, s); })),
        h('div', { class: 'seg' }, [[7, '7 天'], [30, '30 天'], [0, '全部']].map(function (d) { return h('button', { type: 'button', 'aria-pressed': rp.days === d[0] ? 'true' : 'false', onclick: function () { rp.days = d[0]; render(); } }, d[1]); })))),
    h('div', { class: 'grid g4' }, kpi(newOnes.length, '新录入错题', '已确认的', null), kpi(mastered.length, '新掌握', '连续 3 次到期做对', null), kpi(acts.length, '复习次数', '包括没到期的练习', null), kpi(okRate, '复习正确率', '做对次数 / 复习次数', null)),
    h('div', { class: 'grid g2', style: 'margin-top:14px;align-items:start' },
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '错因分布'), h('span', { class: 'faint small' }, rp.days ? '按这段时间新录入的题' : '按全部错题')),
        Object.keys(causeCnt).length ? h('div', { class: 'bars' }, Object.keys(CAUSE_NAME).filter(function (c) { return causeCnt[c]; }).sort(function (a, b) { return causeCnt[b] - causeCnt[a]; }).map(function (c) {
          return h('div', { class: 'bar-row', onclick: function () { S.lib = freshLib(); S.lib.status = 'all'; S.lib.cause = c; if (rp.subject !== '全部') S.lib.subject = rp.subject; go('#/library'); } },
            h('span', null, CAUSE_NAME[c]), h('div', { class: 'track' }, h('i', { style: 'width:' + (causeCnt[c] / maxC * 100) + '%;background:' + CAUSE_COLOR[c] })), h('span', { class: 'n' }, causeCnt[c]));
        })) : h('p', { class: 'muted' }, '这段时间没有新录入的错题。')),
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '最常犯的具体错误'), h('span', { class: 'faint small' }, '复习中的题')), topSubs(open, 6)),
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '薄弱知识点'), h('span', { class: 'faint small' }, '复习中的题数')),
        weak.length ? h('div', { class: 'list' }, weak.map(function (w) {
          return h('div', { class: 'list-item click', onclick: function () { S.lib = freshLib(); S.lib.subject = w.subject; S.lib.knowledge = w.knowledge; go('#/library'); } },
            h('span', { class: 'tag brand' }, w.subject), h('b', { class: 'grow' }, w.knowledge), w.teach ? h('span', { class: 'tag bad' }, w.teach + ' 道需讲解') : null, h('span', { class: 'tag' }, w.n + ' 道'));
        })) : h('p', { class: 'muted' }, '没有复习中的题。')),
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '每天的录入和掌握'), h('span', { class: 'faint small' }, '最近 14 天')), trend(ms)),
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '各学科还没掌握')),
        Object.keys(subj).length ? h('div', { class: 'bars' }, Object.keys(subj).map(function (s) {
          return h('div', { class: 'bar-row', onclick: function () { S.lib = freshLib(); S.lib.subject = s; go('#/library'); } }, h('span', null, s), h('div', { class: 'track' }, h('i', { style: 'width:' + (subj[s] / Math.max.apply(null, Object.keys(subj).map(function (x) { return subj[x]; })) * 100) + '%;background:var(--brand)' })), h('span', { class: 'n' }, subj[s]));
        })) : h('p', { class: 'muted' }, '全部掌握了。')),
      h('section', { class: 'card' }, h('h2', null, '下周建议'), h('ol', { style: 'margin:10px 0 0;padding-left:20px;line-height:1.9' }, suggestions(open, causeCnt, weak))))
  ];
}
function suggestions(open, causeCnt, weak) {
  var out = [], teach = open.filter(needsTeach);
  if (teach.length) out.push('先讲解 ' + teach.length + ' 道连续做错的题，讲完再让孩子重做原题。');
  var topCause = Object.keys(causeCnt).sort(function (a, b) { return causeCnt[b] - causeCnt[a]; })[0];
  if (topCause) out.push('最多的错因是“' + CAUSE_NAME[topCause] + '”：' + CAUSE_FIX[topCause]);
  if (weak[0]) out.push('重点练“' + weak[0].knowledge + '”，这个知识点还有 ' + weak[0].n + ' 道没掌握。');
  var due7 = open.filter(function (m) { return m.nextReviewAt && m.nextReviewAt < endOfToday() + 7 * DAY; }).length;
  out.push('未来 7 天有 ' + due7 + ' 道到期复习，建议分几天做，每天 10 到 15 分钟。');
  return out.map(function (t) { return h('li', null, t); });
}
function trend(ms) {
  var days = 14, start = startOfDay() - (days - 1) * DAY, a = [], b = [];
  for (var i = 0; i < days; i++) { a.push(0); b.push(0); }
  ms.forEach(function (m) { var i = Math.floor((startOfDay(m.createdAt) - start) / DAY); if (i >= 0 && i < days) a[i]++; if (m.masteredAt) { var j = Math.floor((startOfDay(m.masteredAt) - start) / DAY); if (j >= 0 && j < days) b[j]++; } });
  var max = Math.max.apply(null, [1].concat(a, b)), W = 520, H = 140, bw = W / days;
  var svg = '<svg viewBox="0 0 ' + W + ' ' + (H + 22) + '" width="100%" role="img" aria-label="每天录入和掌握的数量">';
  for (var k = 0; k < days; k++) {
    var x = k * bw, ha = a[k] / max * H, hb = b[k] / max * H;
    svg += '<rect x="' + (x + bw * 0.18) + '" y="' + (H - ha) + '" width="' + bw * 0.3 + '" height="' + ha + '" rx="2" fill="#BAC8FF"><title>' + fmtDate(start + k * DAY) + ' 录入 ' + a[k] + '</title></rect>';
    svg += '<rect x="' + (x + bw * 0.52) + '" y="' + (H - hb) + '" width="' + bw * 0.3 + '" height="' + hb + '" rx="2" fill="#2B8A3E"><title>' + fmtDate(start + k * DAY) + ' 掌握 ' + b[k] + '</title></rect>';
    if (k % 2 === 0) svg += '<text x="' + (x + bw / 2) + '" y="' + (H + 16) + '" font-size="10" text-anchor="middle" fill="#8F959E">' + (new Date(start + k * DAY).getDate()) + '日</text>';
  }
  svg += '<line x1="0" y1="' + H + '" x2="' + W + '" y2="' + H + '" stroke="#E4E6EB"/></svg>';
  return h('div', null, h('div', { html: svg }), h('div', { class: 'row small muted' }, h('i', { class: 'dot', style: 'background:#BAC8FF' }), '录入', h('i', { class: 'dot', style: 'background:#2B8A3E;margin-left:10px' }), '掌握'));
}

/* ---------- 内容研究 ---------- */
var INSIGHTS = [
  ['“粗心”要拆开写', '粗心是个筐。错因要细到“进位错”“漏看条件”，补法才不一样。', 'careless'],
  ['记第一次走错的那一步', '收藏最多的复盘方法都只记错的那一步和孩子当时的想法，不重抄整题。', 'concept'],
  ['AI 推测，家长确认', 'AI 负责识别和初步归因，孩子和家长确认，保留 AI 原判断。', 'method'],
  ['3、7、15 天循环', '按间隔复习，到期做对才算数，连续做对 3 次才算掌握。', 'memory'],
  ['统计能点回错题', '看板上的每个数字都要能直接打开对应的题。', 'misread']
];
function researchView() {
  if (!S.meta.research) return [pageHead('内容研究', ''), h('section', { class: 'card empty' }, h('b', null, '没有找到采集数据'), '采集器数据库不在 content-collector/.local/collector.sqlite')];
  if (!S.research) { api('/api/research').then(function (r) { S.research = r; render(); }).catch(function (e) { S.research = []; toast(e.message); }); return [pageHead('内容研究', '加载中…')]; }
  var rs = S.res, all = S.research, queries = [];
  all.forEach(function (it) { it.queries.forEach(function (q) { if (queries.indexOf(q) < 0) queries.push(q); }); });
  var list = all.filter(function (it) {
    if (rs.query !== '全部' && it.queries.indexOf(rs.query) < 0) return false;
    if (rs.starred && !it.starred) return false;
    if (rs.q && (it.title + it.body + it.author).indexOf(rs.q) < 0) return false;
    return true;
  }).sort(function (a, b) { return b[rs.sort] - a[rs.sort]; });
  return [
    pageHead('内容研究', '小红书采集到的 ' + all.length + ' 条内容（去重后）。可以收藏、写笔记，研究别人的错题本和工作台怎么做。'),
    h('section', { class: 'card' }, h('h2', null, '从这些内容里提炼的做法'), h('div', { class: 'grid', style: 'grid-template-columns:repeat(5,1fr);margin-top:10px' }, INSIGHTS.map(function (x) {
      return h('div', { class: 'box', style: 'border-left:3px solid ' + CAUSE_COLOR[x[2]] }, h('div', { style: 'font-weight:600;margin-bottom:4px' }, x[0]), h('div', { class: 'small muted' }, x[1]));
    }))),
    h('section', { class: 'card stack', style: 'margin-top:14px' },
      h('div', { class: 'chips' }, ['全部'].concat(queries).map(function (q) { return h('button', { type: 'button', class: 'chip', 'aria-pressed': rs.query === q ? 'true' : 'false', onclick: function () { rs.query = q; render(); } }, q); })),
      h('div', { class: 'row' }, h('input', { id: 'res-q', class: 'input grow', value: rs.q, placeholder: '搜索标题、正文、作者', oninput: debounce(function (e) { rs.q = e.target.value; render(); }) }),
        h('div', { class: 'seg' }, [['saves', '按收藏'], ['likes', '按点赞'], ['comments', '按评论'], ['fans', '按粉丝']].map(function (s) { return h('button', { type: 'button', 'aria-pressed': rs.sort === s[0] ? 'true' : 'false', onclick: function () { rs.sort = s[0]; render(); } }, s[1]); })),
        h('button', { type: 'button', class: 'chip', 'aria-pressed': rs.starred ? 'true' : 'false', onclick: function () { rs.starred = !rs.starred; render(); } }, '只看已收藏'),
        h('span', { class: 'muted' }, list.length + ' 条'))),
    h('div', { class: 'cards', style: 'margin-top:14px' }, list.map(function (it) {
      return h('div', { class: 'post', onclick: function () { openPost(it); } },
        it.cover ? h('img', { src: it.cover, alt: '', loading: 'lazy' }) : h('div', { style: 'aspect-ratio:3/4;background:var(--line2)' }),
        h('div', { class: 'body' }, h('div', { class: 'title' }, (it.starred ? '★ ' : '') + it.title), h('div', { class: 'meta' }, h('span', { class: 'grow', style: 'overflow:hidden;white-space:nowrap;text-overflow:ellipsis' }, it.author), h('span', null, '藏 ' + it.saves), h('span', null, '赞 ' + it.likes))));
    }))
  ];
}
function openPost(it) {
  var note = it.note || '';
  S.dialog = function () {
    return h('div', { class: 'dialog wide' }, h('div', { class: 'head' }, h('h2', { class: 'grow' }, it.title), h('button', { class: 'btn ghost', type: 'button', onclick: closeDialog }, '关闭')),
      h('div', { class: 'grid', style: 'grid-template-columns:280px 1fr;align-items:start' },
        it.cover ? h('img', { src: it.cover, alt: '封面', style: 'width:100%;border-radius:8px;border:1px solid var(--line)' }) : h('div'),
        h('div', { class: 'stack' },
          h('div', { class: 'row' }, h('b', null, it.author), h('span', { class: 'faint small' }, '粉丝 ' + it.fans), h('span', { class: 'tag' }, it.mediaType || '图文'), h('span', { class: 'faint small' }, it.published)),
          h('div', { class: 'row small' }, h('span', { class: 'tag' }, '点赞 ' + it.likes), h('span', { class: 'tag' }, '收藏 ' + it.saves), h('span', { class: 'tag' }, '评论 ' + it.comments), it.queries.map(function (q) { return h('span', { class: 'tag brand' }, q); })),
          it.bio ? h('div', { class: 'faint small pre' }, it.bio) : null,
          h('div', { class: 'pre', style: 'max-height:280px;overflow:auto;background:var(--bg);padding:10px;border-radius:8px' }, it.body),
          it.url ? h('a', { href: it.url, target: '_blank', rel: 'noopener noreferrer', class: 'small' }, '在小红书打开原帖') : null,
          h('label', { class: 'field' }, '我的笔记（可借鉴的地方）', h('textarea', { id: 'post-note', value: note, oninput: function (e) { note = e.target.value; } })),
          h('div', { class: 'row' },
            h('button', { class: 'btn', type: 'button', onclick: function () { it.starred = !it.starred; saveNote(it, note); } }, it.starred ? '★ 取消收藏' : '☆ 收藏'),
            h('button', { class: 'btn primary', type: 'button', onclick: function () { saveNote(it, note); closeDialog(); } }, '保存笔记')))));
  };
  render();
}
function saveNote(it, note) { it.note = note; api('/api/research/note', { body: { key: it.key, starred: it.starred, note: note } }).then(function () { toast('已保存'); }).catch(function (e) { toast(e.message); }); render(); }

/* ---------- 孩子与备份 ---------- */
function settingsView() {
  return [
    pageHead('孩子与备份', '管理孩子档案，导出或导入全部数据。'),
    h('div', { class: 'grid g2', style: 'align-items:start' },
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', { class: 'grow' }, '孩子档案'), h('button', { class: 'btn sm', type: 'button', onclick: function () { editChild(null); } }, '添加孩子')),
        h('div', { class: 'list' }, S.children.map(function (c) {
          return h('div', { class: 'list-item' }, h('span', { class: 'kid' }, h('span', { class: 'av' }, c.name.slice(0, 1))), h('div', { class: 'grow' }, h('b', null, c.name), h('div', { class: 'faint small' }, c.grade + ' · ' + c.subjects.join('、'))),
            h('button', { class: 'btn sm', type: 'button', onclick: function () { editChild(c); } }, '编辑'));
        }))),
      h('section', { class: 'card stack' }, h('h2', null, '备份'),
        h('p', { class: 'muted', style: 'margin:0' }, '数据保存在这台电脑的 admin/.local 文件夹里（错题、复习记录和照片）。建议每周导出一次，存到网盘或 U 盘。'),
        h('div', { class: 'row' }, h('a', { class: 'btn primary', href: '/api/export' }, '导出全部数据'),
          h('label', { class: 'btn', for: 'imp' }, '从备份恢复', h('input', { id: 'imp', type: 'file', accept: 'application/json,.json', style: 'display:none', onchange: function (e) { importFile(e.target.files[0]); } }))),
        h('div', { class: 'faint small' }, '恢复会用备份覆盖现在的全部数据。'),
        h('hr', { class: 'sep' }),
        h('h2', null, 'AI 识别'),
        S.meta.ai.enabled ? h('div', { class: 'notice ok' }, '已启用。拍题后点“AI 识别”会自动填好题目、答案、错因和出错的一步。') :
          h('div', { class: 'stack' }, h('div', { class: 'notice info' }, S.meta.ai.reason || '未启用'),
            h('div', { class: 'small muted' }, '启用方法：在 admin 目录运行 npm install，然后用 ant auth login 登录 Claude 控制台（或设置 ANTHROPIC_API_KEY），重启后台即可。'))))
  ];
}
function editChild(c) {
  var e = c ? { name: c.name, grade: c.grade, subjects: c.subjects.join('、') } : { name: '', grade: '', subjects: '语文、数学' };
  S.dialog = function () {
    return h('div', { class: 'dialog', style: 'width:min(460px,100%)' }, h('div', { class: 'head' }, h('h2', { class: 'grow' }, c ? '编辑孩子' : '添加孩子')),
      h('div', { class: 'stack' },
        h('label', { class: 'field' }, '名字', h('input', { id: 'ch-name', value: e.name, oninput: function (x) { e.name = x.target.value; } })),
        h('label', { class: 'field' }, '年级', h('input', { id: 'ch-grade', value: e.grade, placeholder: '例如：三年级', oninput: function (x) { e.grade = x.target.value; } })),
        h('label', { class: 'field' }, '学科（用顿号分开）', h('input', { id: 'ch-subj', value: e.subjects, oninput: function (x) { e.subjects = x.target.value; } }))),
      h('div', { class: 'row', style: 'margin-top:16px' },
        c ? h('button', { class: 'btn bad', type: 'button', onclick: function () { confirmDialog('删除' + c.name + '？', '这个孩子的所有错题和复习记录都会删除，不能恢复。', '删除', function () { return api('/api/children/' + c.id, { method: 'DELETE' }).then(function () { toast('已删除'); return loadAll(); }); }); } }, '删除') : null,
        h('span', { class: 'grow' }), h('button', { class: 'btn', type: 'button', onclick: closeDialog }, '取消'),
        h('button', { class: 'btn primary', type: 'button', onclick: function () {
          var body = { name: e.name, grade: e.grade, subjects: e.subjects.split(/[、,，\s]+/).filter(Boolean) };
          (c ? api('/api/children/' + c.id, { method: 'PUT', body: body }) : api('/api/children', { body: body })).then(function () { closeDialog(); toast('已保存'); loadAll(); }).catch(function (x) { toast(x.message); });
        } }, '保存')));
  };
  render();
}
function importFile(file) {
  if (!file) return;
  var reader = new FileReader();
  reader.onload = function () {
    var data; try { data = JSON.parse(reader.result); } catch (e) { toast('文件格式不对'); return; }
    confirmDialog('用这个备份覆盖现在的数据？', '备份里有 ' + ((data.mistakes || []).length) + ' 道错题。现在的数据会被全部替换。', '恢复', function () {
      return api('/api/import', { body: data }).then(function (r) { toast('已恢复 ' + r.mistakes + ' 道错题'); S.research = null; detailCache = {}; return loadAll(); });
    });
  };
  reader.readAsText(file);
}

/* ---------- 渲染 ---------- */
function parseRoute() {
  var raw = (location.hash || '#/today').slice(2), qi = raw.indexOf('?'), path = qi >= 0 ? raw.slice(0, qi) : raw, params = {};
  if (qi >= 0) raw.slice(qi + 1).split('&').forEach(function (kv) { var p = kv.split('='); params[p[0]] = decodeURIComponent(p[1] || ''); });
  return { path: path || 'today', params: params };
}
function render() {
  var app = document.getElementById('app'), active = document.activeElement, focusId = active && active.id, selStart = active && active.selectionStart, selEnd = active && active.selectionEnd;
  var scroll = window.scrollY;
  app.innerHTML = '';
  if (S.fatal) { app.appendChild(h('div', { class: 'empty' }, h('b', null, '后台连不上'), S.fatal)); return; }
  var r = parseRoute(), view;
  if (S.loading) view = [h('div', { class: 'empty' }, '加载中…')];
  else if (r.path === 'today') view = todayView();
  else if (r.path === 'pending') view = pendingView();
  else if (r.path === 'new') view = addView();
  else if (r.path === 'library') view = libraryView(r.params);
  else if (r.path.indexOf('m/') === 0) view = detailView(r.path.slice(2));
  else if (r.path === 'review') view = reviewView();
  else if (r.path === 'report') view = reportView();
  else if (r.path === 'research') view = researchView();
  else if (r.path === 'settings') view = settingsView();
  else view = [h('div', { class: 'empty' }, h('b', null, '没有这个页面'), h('a', { href: '#/today' }, '回到今日工作台'))];
  var navKey = r.path.indexOf('m/') === 0 ? 'library' : r.path;
  app.appendChild(h('div', { class: 'shell' }, sideView(navKey), h('main', { class: 'main' }, view)));
  if (S.dialog) app.appendChild(h('div', { class: 'mask', onclick: function (e) { if (e.target === e.currentTarget) closeDialog(); } }, S.dialog()));
  if (S.viewer) app.appendChild(h('div', { class: 'viewer', onclick: function () { S.viewer = ''; render(); } }, h('img', { src: S.viewer, alt: '原图' })));
  if (S.toast) app.appendChild(h('div', { class: 'toast', role: 'status' }, S.toast));
  window.scrollTo(0, scroll);
  if (focusId) { var el = document.getElementById(focusId); if (el) { el.focus(); try { if (selStart != null) el.setSelectionRange(selStart, selEnd); } catch (e) {} } }
}
var lastPath = '';
window.addEventListener('hashchange', function () {
  var p = parseRoute().path;
  if (p !== lastPath) { lastPath = p; S.dialog = null; if (p.indexOf('m/') === 0 && detailCache[p.slice(2)]) detailCache[p.slice(2)]._stale = true; render(); window.scrollTo(0, 0); }
});
document.addEventListener('paste', function (e) {
  if (parseRoute().path !== 'new' || !e.clipboardData) return;
  var f = [].slice.call(e.clipboardData.files || []).find(function (x) { return /^image\//.test(x.type); });
  if (f) { if (!S.add) S.add = freshAdd(); S.add.items = null; pickFile(f); }
});
document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && (S.dialog || S.viewer)) { S.dialog = null; S.viewer = ''; render(); } });
lastPath = parseRoute().path;
render();
loadAll();
})();
