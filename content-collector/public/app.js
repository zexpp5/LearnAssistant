const $ = selector => document.querySelector(selector);
const state = { jobsPage: 1, recordsPage: 1, pageSize: 10 };

const labels = { xhs: '小红书', douyin: '抖音', kuaishou: '快手' };
const statusText = { ready: '待开始', queued: '排队中', running: '采集中', stopping: '停止中', stopped: '已停止', done: '已完成', blocked: '待处理' };

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
}
async function request(path, options = {}) {
  const response = await fetch(path, { headers: { 'content-type': 'application/json' }, ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || ('请求失败 ' + response.status));
  return data;
}
function setMessage(text, error = false) {
  const node = $('#task-message') || $('#device-message');
  if (!node) return;
  node.textContent = text;
  node.style.color = error ? '#b73737' : '#315efb';
}
function platformName(platform) { return labels[platform] || platform; }
function jobTitle(job) {
  return job.kind === 'author' ? (job.query + ' · ' + job.author_id) : job.query;
}
function pagination(target, page, pages, load) {
  const node = $(target);
  node.innerHTML = '';
  if (pages <= 1) return;
  const prev = document.createElement('button');
  prev.className = 'secondary small';
  prev.textContent = '上一页';
  prev.disabled = page <= 1;
  prev.onclick = () => load(page - 1);
  const next = document.createElement('button');
  next.className = 'secondary small';
  next.textContent = '下一页';
  next.disabled = page >= pages;
  next.onclick = () => load(page + 1);
  const label = document.createElement('span');
  label.textContent = page + ' / ' + pages;
  node.append(prev, label, next);
}

async function loadNodes() {
  const data = await request('/api/state');
  const node = $('#nodes');
  if (!data.nodes.length) {
    node.innerHTML = '<div class="empty">还没有采集设备，请先创建设备凭据。</div>';
    return;
  }
  node.innerHTML = data.nodes.map(one => `
    <div class="node-card">
      <div>
        <div class="job-title">${escapeHtml(one.name)}</div>
        <div class="node-meta">${one.online ? '在线' : '离线'} · ${one.platforms.map(platformName).join('、') || '尚未报告已安装平台'}</div>
      </div>
      <span class="status ${one.online ? 'online' : 'offline'}">${one.online ? '在线' : '离线'}</span>
    </div>
  `).join('');
  $('#server-status').textContent = '工作台在线';
  $('#server-status').className = 'status online';
}

function jobActions(job) {
  if (['queued', 'running', 'stopping'].includes(job.status)) {
    return '<button class="danger small" data-action="stop" data-id="' + job.id + '">停止</button>';
  }
  const buttons = [];
  if (['ready', 'blocked', 'stopped'].includes(job.status)) {
    buttons.push('<button class="small" data-action="start" data-id="' + job.id + '">开始</button>');
  }
  if (['blocked', 'stopped'].includes(job.status)) {
    buttons.push('<button class="secondary small" data-action="retry" data-id="' + job.id + '">重试</button>');
  }
  buttons.push('<button class="danger small" data-action="delete-job" data-id="' + job.id + '">删除任务</button>');
  return buttons.join('');
}

async function loadJobs(page = state.jobsPage) {
  const data = await request('/api/jobs?page=' + page + '&pageSize=' + state.pageSize);
  state.jobsPage = page;
  const node = $('#jobs');
  if (!data.jobs.length) {
    node.innerHTML = '<div class="empty">还没有任务。</div>';
  } else {
    node.innerHTML = '<div class="job-list">' + data.jobs.map(job => `
      <article class="job-card">
        <div class="job-head">
          <div>
            <div class="job-title">${escapeHtml(jobTitle(job))}</div>
            <div class="job-meta">${platformName(job.platform)} · ${job.kind === 'author' ? '博主' : '关键词'} · ${job.count} 条结果 · 近 ${job.within || '不限'} 天</div>
          </div>
          <span class="badge ${job.status}">${statusText[job.status] || job.status}</span>
        </div>
        <div class="job-meta">${escapeHtml(job.detail || '')}</div>
        <div class="job-actions">${jobActions(job)}</div>
      </article>
    `).join('') + '</div>';
  }
  pagination('#jobs-pagination', data.page, data.pages, loadJobs);
}

function recordText(item) {
  return item.body || item.title || item.desc || '';
}

function selectPage(page) {
  const selected = page === 'records' ? 'records' : 'devices';
  document.querySelectorAll('[data-page]').forEach(button => {
    button.classList.toggle('active', button.dataset.page === selected);
  });
  document.querySelectorAll('[data-page-content]').forEach(section => {
    section.classList.toggle('active', section.dataset.pageContent === selected);
  });
  if (window.location.hash !== '#' + selected) window.history.replaceState(null, '', '#' + selected);
}

document.querySelectorAll('[data-page]').forEach(button => {
  button.addEventListener('click', () => selectPage(button.dataset.page));
});
selectPage(window.location.hash.slice(1));

async function loadRecords(page = state.recordsPage) {
  const query = encodeURIComponent($('#record-search').value.trim());
  const platform = encodeURIComponent($('#record-platform').value);
  const data = await request('/api/records?page=' + page + '&pageSize=10&q=' + query + '&platform=' + platform);
  state.recordsPage = page;
  const node = $('#records');
  if (!data.records.length) {
    node.innerHTML = '<div class="empty">还没有采集数据。</div>';
  } else {
    node.innerHTML = '<div class="record-list">' + data.records.map(item => `
      <article class="record-card">
        <div class="record-head">
          <div>
            <div class="record-title">${escapeHtml(item.title || item.body || '未读取到标题')}</div>
            <div class="record-meta">${platformName(item.platform)} · ${escapeHtml(item.author || '未知作者')} · 任务 ${escapeHtml(item.job_id.slice(0, 8))}</div>
          </div>
          <button class="danger small" data-action="delete-record" data-job="${item.job_id}" data-index="${item.item_index}">删除</button>
        </div>
        <div class="record-meta">点赞 ${item.likes ?? '-'} · 评论 ${item.comments ?? '-'} · 收藏 ${item.collects ?? item.favorites ?? '-'} · ${escapeHtml(item.published || '')}</div>
        <div class="record-body">${escapeHtml(recordText(item))}</div>
      </article>
    `).join('') + '</div>';
  }
  pagination('#records-pagination', data.page, data.pages, loadRecords);
}

async function refresh() {
  try {
    await Promise.all([loadNodes(), loadJobs(), loadRecords()]);
  } catch (error) {
    $('#server-status').textContent = error.message;
    $('#server-status').className = 'status offline';
  }
}

$('#task-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  const platforms = form.getAll('platforms');
  try {
    const data = await request('/api/tasks', {
      method: 'POST',
      body: JSON.stringify({
        kind: form.get('kind'),
        query: form.get('query'),
        author_id: form.get('author_id'),
        platforms,
        limit: Number(form.get('limit')),
        within: Number(form.get('within')),
      }),
    });
    setMessage('已加入 ' + data.created + ' 个待开始任务');
    event.currentTarget.reset();
    event.currentTarget.querySelector('[value="xhs"]').checked = true;
    await loadJobs(1);
  } catch (error) {
    setMessage(error.message, true);
  }
});

$('select[name="kind"]').addEventListener('change', event => {
  document.querySelector('.author-only').style.display = event.target.value === 'author' ? 'grid' : 'none';
});
document.querySelector('.author-only').style.display = 'none';

$('#create-node').addEventListener('click', async () => {
  try {
    const data = await request('/api/nodes', { method: 'POST', body: JSON.stringify({ name: '采集手机' }) });
    const box = $('#node-token');
    box.className = 'token-box';
    box.innerHTML = '<strong>设备凭据只显示这一次</strong><br><code>' + escapeHtml(data.token) + '</code><br><button id="download-token" class="small">下载节点配置</button>';
    $('#download-token').onclick = () => {
      const blob = new Blob([JSON.stringify({ id: data.id, name: data.name, token: data.token }, null, 2) + '\n'], { type: 'application/json' });
      const link = document.createElement('a');
      link.href = URL.createObjectURL(blob);
      link.download = 'android-node.json';
      link.click();
      URL.revokeObjectURL(link.href);
    };
    await loadNodes();
  } catch (error) {
    setMessage(error.message, true);
  }
});

document.body.addEventListener('click', async event => {
  const button = event.target.closest('[data-action]');
  if (!button) return;
  const action = button.dataset.action;
  try {
    if (action === 'delete-record') {
      if (!confirm('删除这条采集数据？')) return;
      await request('/api/records/' + button.dataset.job + '/' + button.dataset.index, { method: 'DELETE' });
      await loadRecords(state.recordsPage);
    } else {
      if (action === 'delete-job' && !confirm('删除这个任务及其全部数据？')) return;
      const path = action === 'start' ? '/api/jobs/' + button.dataset.id + '/start'
        : action === 'stop' ? '/api/jobs/' + button.dataset.id + '/stop'
        : action === 'retry' ? '/api/jobs/' + button.dataset.id + '/retry'
        : '/api/jobs/' + button.dataset.id;
      await request(path, { method: action === 'delete-job' ? 'DELETE' : 'POST', body: '{}' });
      await Promise.all([loadJobs(state.jobsPage), loadRecords(state.recordsPage), loadNodes()]);
    }
  } catch (error) {
    setMessage(error.message, true);
  }
});

$('#refresh-records').onclick = () => loadRecords(1);
$('#record-search').oninput = () => loadRecords(1);
$('#record-platform').onchange = () => loadRecords(1);
refresh();
setInterval(refresh, 5000);
