'use strict';
/* ==========================================================================
   SQLBank frontend — vanilla JS single-page app.
   Sections: utilities · storage · api · toasts · theme · routing · filters ·
   problems explorer · SQL Track · progress · workspace · splitters · boot.
   ========================================================================== */

const PAGE_SIZE = 40;
const RESULT_RENDER_LIMIT = 500;
const DIFFICULTY_ORDER = ['Easy', 'Medium', 'Hard', 'Expert'];
const ENGINE_LABELS = {
  sqlite: 'SQLite · development',
  postgresql: 'PostgreSQL · native',
  mysql: 'MySQL · native',
};

const state = {
  theme: 'dark',
  catalog: null,
  health: null,
  route: null,
  // problems explorer
  currentFilters: emptyFilters(),
  browserPage: 0,
  browserTotal: 0,
  browserToken: 0,
  lastBrowserUrl: '/problems',
  // learnsql
  learn: null,
  learnOpen: new Set(),
  // workspace
  id: null,
  question: null,
  neighbors: null,
  editor: null,
  restoring: false,
  busy: null,
  openToken: 0,
  history: {},          // per-question, in-memory session history
  solutionLoaded: false,
  mobilePane: 'problem',
};

/* ---------- utilities ---------------------------------------------------- */
const $ = id => document.getElementById(id);
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[c]));
const boolParam = v => (v === '' || v == null ? null : v === 'true');
const ic = (name, cls = '') => `<svg class="ic ${cls}" aria-hidden="true"><use href="#i-${name}"/></svg>`;
const fmt = n => Number(n || 0).toLocaleString();
const pct = (a, b) => (b ? Math.min(100, (a / b) * 100) : 0);
const pctLabel = v => (v > 0 && v < 0.1 ? '<0.1' : v >= 99.95 || v === 0 ? String(Math.round(v)) : v.toFixed(1));
const isMac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
const diffClass = d => `diff-${(d || 'unknown').toLowerCase()}`;
const cleanModuleTitle = t => String(t || '').replace(/^\d+\.\s*/, '');

function emptyFilters() {
  return { q: '', difficulty: '', topic: '', status: '', bookmarked: null, solved: null, dialect: '', has_dataset: null, auto_judge: null };
}

function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

/* ---------- storage (always guarded) ------------------------------------- */
const store = {
  get(area, key) { try { return window[area].getItem(key); } catch { return null; } },
  set(area, key, value) { try { window[area].setItem(key, value); } catch { /* storage unavailable */ } },
};
const queryKey = id => `sqlbank-query:${id}`;
const engineKey = id => `sqlbank-engine:${id}`;

/* ---------- api ---------------------------------------------------------- */
async function api(path, options = {}) {
  const response = await fetch(path, { headers: { 'Content-Type': 'application/json', ...(options.headers || {}) }, ...options });
  let data = {};
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok) {
    const detail = typeof data.detail === 'string' ? data.detail : null;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return data;
}

/* ---------- toasts ------------------------------------------------------- */
function toast(message, type = 'info') {
  const region = $('toastRegion');
  const icon = type === 'success' ? 'circle-check' : type === 'error' ? 'alert' : 'info';
  const el = document.createElement('div');
  el.className = `toast toast-${type}`;
  el.innerHTML = `${ic(icon)}<span>${esc(message)}</span>`;
  region.appendChild(el);
  while (region.children.length > 3) region.firstElementChild.remove();
  setTimeout(() => {
    el.classList.add('is-leaving');
    el.addEventListener('animationend', () => el.remove(), { once: true });
    setTimeout(() => el.remove(), 400);
  }, 2600);
}

/* ---------- theme -------------------------------------------------------- */
function applyTheme() {
  document.documentElement.dataset.theme = state.theme;
  const next = state.theme === 'dark' ? 'light' : 'dark';
  $('themeBtn').setAttribute('aria-label', `Switch to ${next} theme`);
  $('themeBtn').dataset.tip = `Switch to ${next} theme`;
}
function toggleTheme() {
  state.theme = state.theme === 'dark' ? 'light' : 'dark';
  store.set('localStorage', 'sqlbank-theme', state.theme);
  applyTheme();
  // The editor theme is token-driven, so it follows automatically; refresh measures.
  state.editor?.refresh?.();
}

/* ---------- small render helpers ----------------------------------------- */
function ringHTML(value, top, bottom) {
  const c = 2 * Math.PI * 42;
  const shown = value > 0 ? Math.max(value, 1.2) : 0;
  return `<div class="ring" role="img" aria-label="${esc(`${top} ${bottom || ''}`.trim())}">
    <svg viewBox="0 0 100 100"><circle class="ring-track" cx="50" cy="50" r="42"/>
    <circle class="ring-value" cx="50" cy="50" r="42" stroke-dasharray="${c.toFixed(2)}" style="stroke-dashoffset:${(c * (1 - shown / 100)).toFixed(2)}"/></svg>
    <div class="ring-label"><div><strong>${esc(top)}</strong>${bottom ? `<span>${esc(bottom)}</span>` : ''}</div></div></div>`;
}
// Bars and rings render in their final state so numbers and visuals always agree,
// even when animations are throttled (background tabs, reduced motion, headless capture).
const barHTML = (value, cls = '') => `<div class="bar ${cls}"><span style="width:${value.toFixed(2)}%"></span></div>`;

function statusIcon(item) {
  if (item.solved) {
    const label = item.manually_completed ? 'Marked as done' : 'Solved';
    return `<span class="status-icon status-solved" title="${label}">${ic('circle-check')}<span class="sr-only">${label}</span></span>`;
  }
  if (item.attempted) return `<span class="status-icon status-attempted" title="Attempted">${ic('circle-half')}<span class="sr-only">Attempted</span></span>`;
  return `<span class="status-icon status-new" title="Not started">${ic('circle-dashed')}<span class="sr-only">Not started</span></span>`;
}
function diffHTML(d, badge = false) {
  const label = d || 'Unknown';
  return badge
    ? `<span class="diff-badge ${diffClass(d)}"><i class="dot"></i>${esc(label)}</span>`
    : `<span class="diff ${diffClass(d)}"><i class="dot"></i>${esc(label)}</span>`;
}
function emptyHTML(icon, title, text, action = '') {
  return `<div class="empty"><div class="empty-icon">${ic(icon)}</div><div class="empty-title">${esc(title)}</div>${text ? `<div class="empty-text">${esc(text)}</div>` : ''}${action}</div>`;
}

/* ---------- routing ------------------------------------------------------ */
function parseRoute() {
  const p = location.pathname.replace(/\/+$/, '');
  if (p === '/progress') return { page: 'progress' };
  if (p === '/sql-track' || p === '/learnsql') return { page: 'learn' };
  if (p === '/problems' || p === '') return { page: 'browser' };
  const match = p.match(/^\/problems\/(.+)$/);
  return match ? { page: 'workspace', id: decodeURIComponent(match[1]) } : { page: 'browser' };
}

function go(url, { replace = false } = {}) {
  (replace ? history.replaceState : history.pushState).call(history, { route: true }, '', url);
  return route();
}

const PAGE_IDS = { browser: 'browserPage', learn: 'learnPage', progress: 'progressPage', workspace: 'workspacePage' };
function showPage(page) {
  const changed = state.route !== page;
  for (const [key, id] of Object.entries(PAGE_IDS)) {
    const el = $(id);
    el.hidden = key !== page;
    if (key === page && changed && key !== 'workspace') {
      el.classList.remove('page-enter'); void el.offsetWidth; el.classList.add('page-enter');
      el.scrollTop = 0;
    }
  }
  document.querySelectorAll('.topnav-link').forEach(a => {
    const active = a.dataset.nav === page || (page === 'workspace' && a.dataset.nav === (isLearnSQLNavigation() ? 'learn' : 'browser'));
    if (active) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  });
  state.route = page;
}

async function route() {
  const r = parseRoute();
  state.currentFilters = readFilters();
  showPage(r.page);
  try {
    if (r.page === 'browser') { document.title = 'Problems · SQLBank'; await loadBrowser(); }
    else if (r.page === 'learn') { document.title = 'SQL Track · SQLBank'; await loadLearnSQL(); }
    else if (r.page === 'progress') { document.title = 'Progress · SQLBank'; await loadProgressPage(); }
    else if (r.page === 'workspace') await openProblem(r.id);
  } catch (err) {
    console.error(err);
    toast(err.message || 'Something went wrong', 'error');
  }
}

/* ---------- filters & URL state ------------------------------------------ */
function currentUrlParams() { return new URLSearchParams(location.search); }
function readFilters() {
  const u = currentUrlParams();
  return {
    q: u.get('q') || '', difficulty: u.get('difficulty') || '', topic: u.get('topic') || '', status: u.get('status') || '',
    bookmarked: boolParam(u.get('bookmarked')), solved: boolParam(u.get('solved')), dialect: u.get('dialect') || '',
    has_dataset: boolParam(u.get('has_dataset')), auto_judge: boolParam(u.get('auto_judge')),
  };
}
function readPage() {
  const n = parseInt(currentUrlParams().get('page') || '1', 10);
  return Number.isFinite(n) && n > 1 ? n - 1 : 0;
}
function filterParams(f = state.currentFilters) {
  const p = new URLSearchParams();
  if (f.q) p.set('q', f.q);
  if (f.difficulty) p.set('difficulty', f.difficulty);
  if (f.topic) p.set('topic', f.topic);
  if (f.status) p.set('status', f.status);
  if (f.bookmarked !== null) p.set('bookmarked', String(f.bookmarked));
  if (f.solved !== null) p.set('solved', String(f.solved));
  if (f.dialect) p.set('dialect', f.dialect);
  if (f.has_dataset !== null) p.set('has_dataset', String(f.has_dataset));
  if (f.auto_judge !== null) p.set('auto_judge', String(f.auto_judge));
  return p;
}
function browserUrl(f = state.currentFilters, page = state.browserPage) {
  const p = filterParams(f);
  if (page > 0) p.set('page', String(page + 1));
  const s = p.toString();
  return '/problems' + (s ? `?${s}` : '');
}
function writeFilters(f, { replace = true } = {}) {
  (replace ? history.replaceState : history.pushState).call(history, { route: true }, '', browserUrl(f));
  state.lastBrowserUrl = browserUrl(f);
}
function isLearnSQLNavigation() { const u = currentUrlParams(); return u.get('track') === '1' || u.get('learnsql') === '1'; }
function filtersForNavigation() {
  const p = filterParams();
  if (isLearnSQLNavigation()) p.set('learnsql', '1');
  return p;
}
function problemUrl(id, f = state.currentFilters) {
  const s = filterParams(f).toString();
  return `/problems/${encodeURIComponent(id)}${s ? `?${s}` : ''}`;
}

function setFilters(patch) {
  state.currentFilters = { ...state.currentFilters, ...patch };
  state.browserPage = 0;
  writeFilters(state.currentFilters);
  loadBrowser();
}
function clearAllFilters() {
  $('browserSearch').value = '';
  state.currentFilters = emptyFilters();
  state.browserPage = 0;
  writeFilters(state.currentFilters);
  loadBrowser();
}

/* ---------- problems explorer -------------------------------------------- */
function populateCatalog(cat) {
  const topic = $('browserTopic'), dialect = $('browserDialect');
  topic.insertAdjacentHTML('beforeend', cat.topics.map(t => `<option value="${esc(t)}">${esc(t)}</option>`).join(''));
  dialect.insertAdjacentHTML('beforeend', cat.dialects.map(d => `<option value="${esc(d)}">${esc(d)}</option>`).join(''));
  $('expertSeg').hidden = !cat.difficulties.includes('Expert');
  $('questionCount').textContent = `${fmt(cat.counts.questions)} questions`;
  $('browserEyebrow').textContent = `Question bank · ${fmt(cat.counts.questions)} problems`;
}

function statusValue(f) {
  if (f.bookmarked === true) return 'bookmarked';
  if (f.solved === true) return 'solved';
  if (f.solved === false) return 'unsolved';
  return '';
}

function syncBrowserControls() {
  const f = state.currentFilters;
  const search = $('browserSearch');
  if (document.activeElement !== search) search.value = f.q || '';
  $('searchClear').hidden = !search.value;
  $('browserTopic').value = f.topic || '';
  $('browserDialect').value = f.dialect || '';
  $('browserDataset').value = f.has_dataset === null ? '' : String(f.has_dataset);
  $('browserJudge').value = f.auto_judge === null ? '' : String(f.auto_judge);
  document.querySelectorAll('#difficultySeg button').forEach(b => b.setAttribute('aria-checked', String(b.dataset.difficulty === (f.difficulty || ''))));
  const sv = statusValue(f);
  document.querySelectorAll('#statusSeg button').forEach(b => b.setAttribute('aria-checked', String(b.dataset.status === sv)));
  // Ensure a difficulty set by URL but missing from the segmented control still shows as a chip.
  const advanced = [f.topic, f.dialect, f.has_dataset !== null, f.auto_judge !== null, f.status].filter(Boolean).length;
  $('advancedCount').hidden = !advanced;
  $('advancedCount').textContent = advanced;
  renderActiveFilters();
}

function renderActiveFilters() {
  const f = state.currentFilters;
  const chips = [];
  const chip = (key, label, value) => chips.push(`<button type="button" class="chip" data-clear="${key}" aria-label="Remove filter ${esc(label)}: ${esc(value)}"><b>${esc(label)}</b>${esc(value)}<span class="chip-x">${ic('x')}</span></button>`);
  if (f.q) chip('q', 'Search', `“${f.q}”`);
  if (f.difficulty) chip('difficulty', 'Difficulty', f.difficulty);
  const sv = statusValue(f);
  if (sv) chip('statusSeg', 'Status', sv[0].toUpperCase() + sv.slice(1));
  if (f.topic) chip('topic', 'Topic', f.topic);
  if (f.dialect) chip('dialect', 'Dialect', f.dialect);
  if (f.has_dataset !== null) chip('has_dataset', 'Dataset', f.has_dataset ? 'Available' : 'None');
  if (f.auto_judge !== null) chip('auto_judge', 'Judging', f.auto_judge ? 'Auto-judged' : 'Practice mode');
  if (f.status) chip('status', 'Validation', f.status);
  const box = $('activeFilters');
  box.hidden = !chips.length;
  box.innerHTML = chips.join('') + (chips.length > 1 ? '<button type="button" class="link-btn" data-clear="all">Clear all</button>' : '');
}

function skeletonRows(n = 8) {
  return Array.from({ length: n }, (_, i) => `<div class="skeleton-row" aria-hidden="true"><span class="qc-status"><span class="skeleton" style="width:16px;height:16px;border-radius:50%"></span></span><span class="qc-id"><span class="skeleton" style="width:58px"></span></span><span class="qc-title" style="display:grid;gap:8px"><span class="skeleton" style="width:${55 + ((i * 17) % 35)}%"></span><span class="skeleton" style="width:22%;height:10px"></span></span><span class="qc-diff"><span class="skeleton" style="width:54px"></span></span><span class="qc-flags"><span class="skeleton" style="width:60px"></span></span></div>`).join('');
}

function browserItem(q) {
  const topics = q.topics || [];
  const shown = topics.slice(0, 4);
  const more = topics.length - shown.length;
  const tags = shown.length
    ? shown.map(t => `<span class="tag">${esc(t)}</span>`).join('') + (more > 0 ? `<span class="more">+${more}</span>` : '')
    : `<span class="tag">${esc(q.question_type || 'SQL')}</span>`;
  const judge = q.can_auto_judge
    ? `<span class="flag flag-judge" title="Auto-judged">${ic('shield')}<span class="sr-only">Auto-judged</span></span>`
    : `<span class="flag flag-practice" title="Practice mode">${ic('flask')}<span class="sr-only">Practice mode</span></span>`;
  const dataset = `<span class="flag flag-dataset ${q.has_dataset ? '' : 'flag-off'}" title="${q.has_dataset ? 'Dataset available' : 'No dataset'}">${ic('database')}<span class="sr-only">${q.has_dataset ? 'Dataset available' : 'No dataset'}</span></span>`;
  const bookmark = q.bookmarked ? `<span class="flag flag-bookmark" title="Bookmarked">${ic('bookmark')}<span class="sr-only">Bookmarked</span></span>` : '';
  return `<a class="qrow" href="${esc(problemUrl(q.id))}" data-id="${esc(q.id)}">
    <span class="qc-status">${statusIcon(q)}</span>
    <span class="qc-id">${esc(q.id)}</span>
    <span class="qc-title"><span class="q-title">${esc(q.title)}</span><span class="q-tags">${tags}</span></span>
    <span class="qc-diff">${diffHTML(q.difficulty)}</span>
    <span class="qc-flags">${bookmark}${judge}${dataset}</span>
  </a>`;
}

function renderPager(total) {
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const cur = state.browserPage;
  const from = total ? cur * PAGE_SIZE + 1 : 0;
  const to = Math.min(total, (cur + 1) * PAGE_SIZE);
  $('browserPageInfo').textContent = total ? `${fmt(from)}–${fmt(to)} of ${fmt(total)}` : 'No results';
  $('browserPrev').disabled = cur === 0;
  $('browserNext').disabled = (cur + 1) * PAGE_SIZE >= total;
  const set = new Set([0, pages - 1, cur - 1, cur, cur + 1].filter(n => n >= 0 && n < pages));
  const list = [...set].sort((a, b) => a - b);
  let html = '', prev = -1;
  for (const n of list) {
    if (n - prev > 1) html += '<span class="page-gap" aria-hidden="true">…</span>';
    html += `<button type="button" class="page-btn" data-page="${n}" ${n === cur ? 'aria-current="page"' : ''} aria-label="Page ${n + 1}">${n + 1}</button>`;
    prev = n;
  }
  $('browserPages').innerHTML = pages > 1 ? html : '';
  document.querySelector('.pager').hidden = pages <= 1 && !total;
}

async function loadBrowser() {
  state.currentFilters = readFilters();
  state.browserPage = readPage();
  state.lastBrowserUrl = location.pathname + location.search;
  syncBrowserControls();
  const token = ++state.browserToken;
  const list = $('browserList');
  list.setAttribute('aria-busy', 'true');
  const skeletonTimer = setTimeout(() => { if (token === state.browserToken) list.innerHTML = skeletonRows(); }, list.children.length ? 140 : 0);
  const params = filterParams();
  params.set('limit', String(PAGE_SIZE));
  params.set('offset', String(state.browserPage * PAGE_SIZE));
  let data;
  try {
    [data] = await Promise.all([api('/api/questions?' + params), refreshProgress()]);
  } catch (err) {
    clearTimeout(skeletonTimer);
    if (token !== state.browserToken) return;
    list.innerHTML = emptyHTML('alert', 'Could not load problems', err.message, '<button type="button" class="btn btn-secondary btn-sm" data-action="retry-browser">Try again</button>');
    list.setAttribute('aria-busy', 'false');
    return;
  }
  clearTimeout(skeletonTimer);
  if (token !== state.browserToken) return;
  // Page beyond the end (e.g. after filters changed in another tab): clamp to the last page.
  if (!data.items.length && data.total > 0 && state.browserPage > 0) {
    state.browserPage = Math.max(0, Math.ceil(data.total / PAGE_SIZE) - 1);
    history.replaceState({ route: true }, '', browserUrl());
    return loadBrowser();
  }
  state.browserTotal = data.total;
  const hasFilters = filterParams().toString() !== '';
  $('browserResultCount').innerHTML = hasFilters
    ? `<strong>${fmt(data.total)}</strong> matching problem${data.total === 1 ? '' : 's'}`
    : `<strong>${fmt(data.total)}</strong> problems`;
  list.innerHTML = data.items.length
    ? data.items.map(browserItem).join('')
    : emptyHTML('search', 'No problems match these filters', hasFilters ? 'Try a broader search or remove a filter or two.' : 'The question bank is empty.', hasFilters ? '<button type="button" class="btn btn-secondary btn-sm" data-clear="all">Clear all filters</button>' : '');
  list.setAttribute('aria-busy', 'false');
  renderPager(data.total);
}

async function refreshProgress() {
  const p = await api('/api/progress');
  renderProgressSummary(p);
  return p;
}

function renderProgressSummary(p) {
  const total = state.catalog?.counts.questions || 0;
  const solved = p.solved || 0;
  const value = pct(solved, total);
  const box = $('browserProgress');
  box.innerHTML = `<div class="pw-top">${ringHTML(value, `${pctLabel(value)}%`)}
      <div class="pw-headline"><span class="pw-label">Problems solved</span>
      <span class="pw-value">${fmt(solved)}<small> / ${fmt(total)}</small></span>
      <span class="pw-sub">${p.manually_completed ? `${fmt(p.manually_completed)} marked done manually` : 'Solve or mark problems done to track them'}</span></div></div>
    <div class="pw-stats">
      <div class="pw-stat"><strong>${fmt(p.attempted)}</strong><span>Attempted</span></div>
      <div class="pw-stat"><strong>${fmt(p.bookmarked)}</strong><span>Bookmarked</span></div>
      <div class="pw-stat"><strong>${fmt(p.submissions)}</strong><span>Submissions</span></div>
    </div>`;
}

async function randomQuestion() {
  try {
    const base = filterParams();
    base.set('limit', '1');
    const head = await api('/api/questions?' + base);
    if (!head.total) { toast('No questions in the current filter.'); return; }
    base.set('offset', String(Math.floor(Math.random() * head.total)));
    const pick = await api('/api/questions?' + base);
    if (pick.items[0]) navigateProblem(pick.items[0].id);
  } catch (err) { toast(err.message, 'error'); }
}

function navigateProblem(id) {
  if (state.route === 'browser') state.lastBrowserUrl = location.pathname + location.search;
  go(problemUrl(id));
}

/* ---------- SQL Track (served by /api/learnsql) -------------------------- */
async function loadLearnSQL() {
  const data = await api('/api/learnsql');
  if (parseRoute().page !== 'learn') return;
  state.learn = data;
  const total = data.question_count;
  const value = data.progress_percent || 0;
  const currentIdx = data.modules.findIndex(m => m.questions.some(q => q.id === data.next_question));
  if (!state.learnOpen.size && currentIdx >= 0) state.learnOpen.add(data.modules[currentIdx].id);

  $('learnMeta').innerHTML = `
    <div class="fact"><strong>${fmt(data.module_count)}</strong><span>modules</span></div>
    <div class="fact"><strong>${fmt(total)}</strong><span>real questions</span></div>
    <div class="fact"><strong>${fmt(data.solved)}</strong><span>solved so far</span></div>`;

  let next = null, nextModule = null;
  for (const m of data.modules) { const q = m.questions.find(x => x.id === data.next_question); if (q) { next = q; nextModule = m; break; } }
  const strip = data.modules.map(m => {
    const w = pct(m.solved, m.question_count);
    const done = m.question_count && m.solved === m.question_count;
    return `<span class="${done ? 'is-done' : ''}" title="${esc(cleanModuleTitle(m.title))}: ${m.solved}/${m.question_count}"><i style="width:${w}%"></i></span>`;
  }).join('');
  $('learnProgress').innerHTML = `
    <div class="lp-head"><span class="pw-label">Course progress</span><span class="lp-pct">${pctLabel(value)}%</span></div>
    <div class="pw-value">${fmt(data.solved)}<small> / ${fmt(total)} solved</small></div>
    <div class="module-strip" aria-hidden="true">${strip}</div>
    ${next ? `<div class="lp-next"><span class="lp-next-label">Up next</span><span class="lp-next-title">${esc(next.title)}</span><span class="lp-next-module">Module ${currentIdx + 1} · ${esc(cleanModuleTitle(nextModule.title))}</span></div>
      <a class="btn btn-primary" id="learnContinue" href="/problems/${encodeURIComponent(next.id)}?track=1">${ic('arrow-right')}<span>Continue learning</span></a>`
    : `<div class="lp-next"><span class="lp-next-label">Complete</span><span class="lp-next-title">Every SQL Track question is solved.</span></div>
      <button class="btn btn-secondary" id="learnContinue" type="button" disabled>${ic('circle-check')}<span>Course complete</span></button>`}`;

  $('learnModules').innerHTML = data.modules.map((m, i) => moduleHTML(m, i, currentIdx, data.next_question)).join('');
  updateToggleAll();
}

function moduleHTML(m, i, currentIdx, nextId) {
  const complete = m.question_count > 0 && m.solved === m.question_count;
  const current = i === currentIdx;
  const open = state.learnOpen.has(m.id);
  const cls = ['module', complete ? 'is-complete' : '', current ? 'is-current' : '', open ? 'is-open' : ''].join(' ');
  const node = complete ? ic('check', 'ic-sm') : String(i + 1).padStart(2, '0');
  const stateTag = complete ? '<span class="pill pill-success">Completed</span>' : current ? '<span class="pill pill-accent">In progress</span>' : '';
  const qs = m.questions.map(q => {
    const isNext = q.id === nextId;
    return `<a class="lq ${q.solved ? 'is-solved' : ''} ${isNext ? 'is-next' : ''}" href="/problems/${encodeURIComponent(q.id)}?track=1">
      <span class="lq-seq">${q.sequence}</span>${statusIcon(q)}
      <span class="lq-main"><span class="lq-title">${esc(q.title)}</span><span class="lq-topics">${esc((q.topics || []).slice(0, 4).join(' · ') || 'SQL')}</span></span>
      <span class="lq-meta">${isNext ? '<span class="up-next">Up next</span>' : ''}${diffHTML(q.difficulty)}</span></a>`;
  }).join('');
  return `<li class="${cls}" data-module="${esc(m.id)}">
    <div class="module-node" aria-hidden="true">${node}</div>
    <div class="module-card">
      <button class="module-toggle" type="button" aria-expanded="${open}" aria-controls="mod-${esc(m.id)}">
        <span class="module-copy">
          <span class="module-kicker"><span class="module-subtitle">Module ${i + 1} · ${esc(m.subtitle)}</span>${stateTag}</span>
          <span class="module-title">${esc(cleanModuleTitle(m.title))}</span>
          <span class="module-desc">${esc(m.description)}</span>
          <span class="module-skills">${m.skills.map(s => `<span class="tag tag-mono">${esc(s)}</span>`).join('')}</span>
        </span>
        <span class="module-side">
          <span class="module-progress"><strong>${m.solved}<small> / ${m.question_count}</small></strong>${barHTML(pct(m.solved, m.question_count), complete ? 'bar-success bar-thin' : 'bar-thin')}</span>
          ${ic('chevron-down', 'module-chevron')}
        </span>
      </button>
      <div class="module-body" id="mod-${esc(m.id)}" ${open ? '' : 'hidden'}>${qs}</div>
    </div></li>`;
}

function toggleModule(li, force) {
  const id = li.dataset.module;
  const open = force ?? !li.classList.contains('is-open');
  li.classList.toggle('is-open', open);
  li.querySelector('.module-toggle').setAttribute('aria-expanded', String(open));
  li.querySelector('.module-body').hidden = !open;
  if (open) state.learnOpen.add(id); else state.learnOpen.delete(id);
}
function updateToggleAll() {
  const all = document.querySelectorAll('#learnModules .module');
  const allOpen = all.length && [...all].every(li => li.classList.contains('is-open'));
  $('learnToggleAll').innerHTML = allOpen ? `${ic('collapse')}<span>Collapse all</span>` : `${ic('expand')}<span>Expand all</span>`;
  $('learnToggleAll').dataset.mode = allOpen ? 'collapse' : 'expand';
}

/* ---------- progress dashboard ------------------------------------------- */
async function loadProgressPage() {
  const root = $('progressContent');
  if (!root.children.length) root.innerHTML = '<div class="skeleton" style="height:200px;border-radius:12px"></div><div class="skeleton" style="height:110px;border-radius:12px"></div>';
  const difficulties = (state.catalog?.difficulties || []).slice().sort((a, b) => DIFFICULTY_ORDER.indexOf(a) - DIFFICULTY_ORDER.indexOf(b));
  const count = params => api('/api/questions?' + new URLSearchParams({ ...params, limit: '1' })).then(r => r.total);
  const [p, learn, bookmarks, ...diffCounts] = await Promise.all([
    api('/api/progress'),
    api('/api/learnsql').catch(() => null),
    api('/api/questions?bookmarked=true&limit=8'),
    ...difficulties.flatMap(d => [count({ difficulty: d }), count({ difficulty: d, solved: 'true' })]),
  ]);
  if (parseRoute().page !== 'progress') return;
  renderProgressSummary(p);
  const total = state.catalog?.counts.questions || 0;
  const value = pct(p.solved, total);
  const rate = p.submissions ? Math.round((p.accepted / p.submissions) * 100) : null;
  const stat = (icon, label, val, note) => `<div class="card stat"><span class="stat-label">${ic(icon)}${esc(label)}</span><span class="stat-value">${val}</span><span class="stat-note">${note}</span></div>`;

  const breakdown = difficulties.map((d, i) => {
    const t = diffCounts[i * 2], s = diffCounts[i * 2 + 1];
    return `<div class="breakdown-row ${diffClass(d)}"><span>${diffHTML(d)}</span>${barHTML(pct(s, t))}<span class="num">${fmt(s)} / ${fmt(t)}</span></div>`;
  }).join('');

  const learnPanel = learn ? (() => {
    const next = learn.next_question;
    const rows = learn.modules.map((m, i) => `<div class="module-bar"><span class="idx">${String(i + 1).padStart(2, '0')}</span><span class="name" title="${esc(cleanModuleTitle(m.title))}">${esc(cleanModuleTitle(m.title))}</span><span class="right">${barHTML(pct(m.solved, m.question_count), m.question_count && m.solved === m.question_count ? 'bar-success bar-thin' : 'bar-thin')}<span class="num">${m.solved}/${m.question_count}</span></span></div>`).join('');
    return `<div class="card dash-panel">
      <div class="dash-panel-head"><h3>SQL Track</h3><span class="faint">${fmt(learn.solved)} / ${fmt(learn.question_count)} · ${pctLabel(learn.progress_percent || 0)}%</span></div>
      <div class="module-bars">${rows}</div>
      ${next ? `<a class="btn btn-secondary btn-sm" href="/problems/${encodeURIComponent(next)}?track=1">${ic('arrow-right')}<span>Continue with the next lesson</span></a>` : ''}
    </div>`;
  })() : '';

  const bookmarkPanel = `<div class="card dash-panel">
    <div class="dash-panel-head"><h3>Bookmarks</h3><span class="faint">${fmt(bookmarks.total)} saved</span></div>
    ${bookmarks.items.length
      ? `<div class="mini-list">${bookmarks.items.map(q => `<a class="mini-item" href="/problems/${encodeURIComponent(q.id)}"><span class="mini-id">${esc(q.id)}</span><span class="mini-title">${esc(q.title)}</span>${diffHTML(q.difficulty)}</a>`).join('')}</div>
         ${bookmarks.total > bookmarks.items.length ? `<a class="btn btn-ghost btn-sm" href="/problems?bookmarked=true">${ic('arrow-right')}<span>View all ${fmt(bookmarks.total)} bookmarks</span></a>` : ''}`
      : emptyHTML('bookmark', 'No bookmarks yet', 'Bookmark a problem from the workspace toolbar to keep it here.')}
  </div>`;

  root.innerHTML = `
    <div class="card dash-hero">
      ${ringHTML(value, `${pctLabel(value)}%`, 'of the bank')}
      <div class="dash-hero-copy">
        <h2>${fmt(p.solved)} of ${fmt(total)} problems solved</h2>
        <p>A problem counts as solved once the judge accepts it or you mark it done${p.manually_completed ? ` (${fmt(p.manually_completed)} marked done manually)` : ''}. ${learn ? `In the SQL Track you have solved ${fmt(learn.solved)} of ${fmt(learn.question_count)} curriculum questions.` : ''}</p>
        <div class="intro-actions"><a class="btn btn-primary btn-sm" href="/problems?solved=false">${ic('target')}<span>Practice unsolved problems</span></a></div>
      </div>
    </div>
    <div class="stat-grid">
      ${stat('circle-check', 'Solved', fmt(p.solved), `${pctLabel(value)}% of ${fmt(total)}`)}
      ${stat('check', 'Marked done', fmt(p.manually_completed), 'Manual completions')}
      ${stat('circle-half', 'Attempted', fmt(p.attempted), 'Questions submitted at least once')}
      ${stat('send', 'Submissions', fmt(p.submissions), 'All recorded submit attempts')}
      ${stat('shield', 'Accepted', fmt(p.accepted), rate === null ? 'No submissions yet' : `${rate}% of submissions`)}
      ${stat('bookmark', 'Bookmarked', fmt(p.bookmarked), 'Saved for later')}
    </div>
    <div class="dash-cols">
      <div class="card dash-panel"><div class="dash-panel-head"><h3>By difficulty</h3><span class="faint">solved / total</span></div><div class="breakdown">${breakdown}</div></div>
      ${learnPanel}
    </div>
    ${bookmarkPanel}`;
}

/* ---------- workspace: open & render ------------------------------------- */
function preferredEngine(q) {
  const runtime = state.health?.runtime || {};
  if (q.solution?.reference_dialect === 'generic') return 'sqlite';
  const ref = q.solution?.reference_dialect;
  if (ref && runtime[ref]?.available) return ref;
  if (q.dialect_support?.includes('postgresql') && runtime.postgresql?.available) return 'postgresql';
  return 'sqlite';
}
function buildEngineOptions(q) {
  const runtime = state.health?.runtime || {};
  const supported = (q.dialect_support || []).map(x => x.toLowerCase());
  const reference = (q.solution?.reference_dialect || '').toLowerCase();
  const generic = supported.length === 0 || supported.includes('generic') || reference === 'generic';
  const desired = ['postgresql', 'mysql', 'sqlite'].filter(e => e === 'sqlite' || generic || supported.includes(e) || reference === e);
  return desired.map(e => {
    const available = e === 'sqlite' || runtime[e]?.available;
    return `<option value="${e}" ${available ? '' : 'disabled'}>${ENGINE_LABELS[e]}${available ? '' : ' (unavailable)'}</option>`;
  }).join('');
}
function syncEngineIndicator() {
  const e = $('engineSelect').value;
  const runtime = state.health?.runtime?.[e];
  const dot = $('engineDot');
  dot.className = 'engine-dot ' + (e === 'sqlite' ? 'is-dev' : runtime?.available ? 'is-native' : '');
  $('engineSelect').closest('.engine-picker').dataset.tip = e === 'sqlite'
    ? 'SQLite development engine — never a substitute for native PostgreSQL/MySQL judging'
    : `${ENGINE_LABELS[e]}${runtime?.available ? '' : ' — not configured'}`;
}
function restoreEngine() {
  if (!state.id) return;
  const saved = store.get('sessionStorage', engineKey(state.id));
  if (saved && Array.from($('engineSelect').options).some(o => o.value === saved && !o.disabled)) $('engineSelect').value = saved;
  syncEngineIndicator();
}

async function openProblem(id) {
  const token = ++state.openToken;
  const switching = state.id !== id;
  if (switching) {
    $('problemTitle').innerHTML = '<span class="skeleton" style="display:block;height:26px;width:80%"></span>';
    $('problemStatement').innerHTML = '<div class="skeleton" style="height:14px;margin-bottom:10px"></div><div class="skeleton" style="height:14px;width:86%;margin-bottom:10px"></div><div class="skeleton" style="height:110px"></div>';
  }
  let q;
  try {
    q = await api(`/api/questions/${encodeURIComponent(id)}`);
  } catch (err) {
    if (token !== state.openToken) return;
    toast(err.message === 'Question not found' ? `Question “${id}” was not found` : err.message, 'error');
    return go('/problems', { replace: true });
  }
  if (token !== state.openToken) return;
  state.id = id;
  state.question = q;
  state.currentFilters = readFilters();
  document.title = `${q.id} · ${q.title} · SQLBank`;
  syncWorkspace(q);
  restoreEditor(q);
  renderHistory();
  if (switching) {
    clearConsole();
    setLeftTab('description');
    setMobilePane('problem');
    $('problemScroll').scrollTop = 0;
  }
  refreshNeighbors().catch(() => {});
}

function syncWorkspace(q) {
  const learn = isLearnSQLNavigation();
  $('backLink').setAttribute('href', learn ? '/sql-track' : state.lastBrowserUrl || '/problems');
  $('backLabel').textContent = learn ? 'SQL Track' : 'Problems';
  $('wbId').textContent = q.id;
  $('problemTitle').textContent = q.title;
  const tags = [
    diffHTML(q.difficulty, true),
    ...(q.topics || []).map(t => `<span class="tag">${esc(t)}</span>`),
    ...(q.dialect_support || []).map(d => `<span class="tag tag-mono">${esc(d)}</span>`),
  ];
  $('problemMeta').innerHTML = tags.join('');
  renderStatement(q.problem_statement);
  renderWorkspaceProgress(q.progress);
  renderBookmark(q.progress);
  $('engineSelect').innerHTML = buildEngineOptions(q);
  $('engineSelect').value = preferredEngine(q);
  syncEngineIndicator();
  const tableTotal = q.dataset_id ? (q.tables || []).length : 0;
  $('tableCount').hidden = !tableTotal;
  $('tableCount').textContent = tableTotal;
  renderRequirements(q);
  renderProblemNotes(q);
  renderSchema(q);
  renderHints(q);
  resetSolution(q);
}

function renderWorkspaceProgress(progress) {
  const manual = Boolean(progress.manually_completed);
  const label = manual ? 'Done' : progress.solved ? 'Solved' : progress.attempted ? 'Attempted' : 'Not started';
  const pill = $('problemStatus');
  pill.innerHTML = `${ic(progress.solved ? 'circle-check' : progress.attempted ? 'circle-half' : 'circle-dashed')}${label}`;
  pill.className = 'pill ' + (progress.solved ? 'pill-success' : progress.attempted ? 'pill-warning' : '');
  const btn = $('workspaceComplete');
  btn.querySelector('span').textContent = manual ? 'Done' : 'Mark as done';
  btn.dataset.tip = manual ? 'Mark as not done' : 'Mark as done';
  btn.setAttribute('aria-label', manual ? 'Done — mark as not done' : 'Mark as done');
  btn.setAttribute('aria-pressed', String(manual));
  btn.classList.toggle('is-complete', manual);
}
function renderBookmark(progress) {
  const b = $('workspaceBookmark');
  b.setAttribute('aria-pressed', String(Boolean(progress.bookmarked)));
  b.setAttribute('aria-label', progress.bookmarked ? 'Remove bookmark' : 'Bookmark');
  b.dataset.tip = progress.bookmarked ? 'Remove bookmark' : 'Bookmark';
}

function renderRequirements(q) {
  const lines = [];
  if (q.question_type) lines.push(['code', `Question type: ${q.question_type}`]);
  if (q.result_order_matters) lines.push(['list', 'Output row order matters for judging.']);
  if (q.deterministic === false) lines.push(['alert', 'Result behaviour is marked non-deterministic in the corpus.']);
  if (q.follow_ups?.length) lines.push(['arrow-right', `Follow-up: ${q.follow_ups[0]}`]);
  $('requirements').innerHTML = lines.length
    ? lines.map(([icon, text]) => `<li>${ic(icon)}<span>${esc(text)}</span></li>`).join('')
    : '<li><span></span><span class="faint">No explicit requirements or constraints were supplied in the source corpus.</span></li>';
}

function renderProblemNotes(q) {
  const ref = q.solution?.reference_dialect;
  const rows = [];
  rows.push(['Judging', q.can_auto_judge
    ? 'Automatic judging is enabled when the execution engine matches the stored reference dialect.'
    : 'Practice Mode — automatic judging is unavailable for this question.']);
  if (q.can_auto_judge && ref) {
    rows.push(['Reference', ref === 'generic'
      ? '<span class="mono">generic</span> SQL — judged on the SQLite development engine.'
      : `<span class="mono">${esc(ref)}</span> — judged only on a native ${esc(ref)} engine.`, true]);
  }
  rows.push(['Dataset', q.dataset_id ? `<span class="mono">${esc(q.dataset_id)}</span>` : 'No executable dataset is supplied for this question.', Boolean(q.dataset_id)]);
  rows.push(['Validation', `${esc(q.validation_status)}${q.validation_status_reason ? ` · ${esc(q.validation_status_reason)}` : ''}`, true]);
  if (q.companies?.length) rows.push(['Companies', q.companies.join(', ')]);
  $('problemNotes').innerHTML = rows.map(([k, v, html]) => `<div class="kv"><dt>${esc(k)}</dt><dd>${html ? v : esc(v)}</dd></div>`).join('');
}

function renderHints(q) {
  const hs = q.hints || [];
  $('hintsSection').hidden = !hs.length;
  $('hints').innerHTML = hs.map((h, i) => `<details class="hint"><summary>${ic('bulb')}Hint ${i + 1}${ic('chevron-down', 'chev')}</summary><p>${esc(h)}</p></details>`).join('');
}

/* Problem statements are plain text with ASCII tables. Convert them to
   readable structure: paragraphs, captions, example labels and real tables. */
function renderStatement(text) {
  const el = $('problemStatement');
  if (!text) { el.innerHTML = '<p class="faint">No problem statement was supplied in the corpus.</p>'; return; }
  const lines = String(text).replace(/\r\n?/g, '\n').split('\n');
  const out = [];
  let para = [], list = [];
  const flushPara = () => { if (para.length) { out.push(`<p>${esc(para.join(' '))}</p>`); para = []; } };
  const flushList = () => { if (list.length) { out.push(`<ul>${list.map(x => `<li>${esc(x)}</li>`).join('')}</ul>`); list = []; } };
  const flush = () => { flushPara(); flushList(); };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    let m;
    if (!line) { flush(); continue; }
    if (/^[+|]/.test(line)) {
      flush();
      const block = [];
      while (i < lines.length && /^[+|]/.test(lines[i].trim())) { block.push(lines[i].trim()); i++; }
      i--;
      out.push(asciiTable(block));
      continue;
    }
    if ((m = line.match(/^Table:\s*(.+)$/i))) { flush(); out.push(`<div class="st-caption">${ic('table')}<span>${esc(m[1])}</span></div>`); continue; }
    if (/^Example\s*\d*\s*:?$/i.test(line)) { flush(); out.push(`<h3 class="st-h">${esc(line.replace(/:$/, ''))}</h3>`); continue; }
    if ((m = line.match(/^(Input|Output|Explanation|Note|Constraints|Follow[- ]up)\s*:\s*(.*)$/i))) { flush(); out.push(`<div class="st-label">${esc(m[1])}</div>`); if (m[2]) para.push(m[2]); continue; }
    if ((m = line.match(/^([\w.]+) table:$/i))) { flush(); out.push(`<div class="st-caption">${ic('table')}<span>${esc(m[1])}</span></div>`); continue; }
    if ((m = line.match(/^[-*•]\s+(.*)$/))) { flushPara(); list.push(m[1]); continue; }
    flushList();
    para.push(line);
  }
  flush();
  el.innerHTML = out.join('');
}
function asciiTable(block) {
  const rows = [];
  let separators = 0, headerEnd = -1;
  for (const l of block) {
    if (l.startsWith('+')) { separators++; if (separators === 2 && rows.length === 1) headerEnd = 1; continue; }
    rows.push(l.replace(/^\|/, '').replace(/\|$/, '').split('|').map(c => c.trim()));
  }
  if (!rows.length) return `<pre class="st-pre">${esc(block.join('\n'))}</pre>`;
  const width = Math.max(...rows.map(r => r.length));
  const pad = r => r.concat(Array(width - r.length).fill(''));
  const head = headerEnd === 1 ? rows[0] : null;
  const body = head ? rows.slice(1) : rows;
  return `<div class="st-table-wrap"><table class="st-table">${head ? `<thead><tr>${pad(head).map(c => `<th>${esc(c)}</th>`).join('')}</tr></thead>` : ''}<tbody>${body.map(r => `<tr>${pad(r).map(c => `<td>${c.toLowerCase() === 'null' ? '<span class="null">NULL</span>' : esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}

/* ---------- schema explorer ---------------------------------------------- */
function renderSchema(q) {
  const root = $('schemaTables');
  if (!q.dataset_id) {
    $('schemaSummary').innerHTML = '';
    root.innerHTML = emptyHTML('database', 'No dataset', 'This question has no executable schema or sample data, so Run is unavailable.');
    document.querySelector('.schema-tip').hidden = true;
    return;
  }
  document.querySelector('.schema-tip').hidden = false;
  const tables = q.tables || [];
  const data = q.sample_data || {};
  $('schemaSummary').innerHTML = `<div class="schema-summary-row"><span>Dataset</span><span class="pill pill-success">${ic('check')}Ready</span></div>
    <div class="schema-summary-row"><span>ID</span><span class="mono" title="${esc(q.dataset_id)}">${esc(q.dataset_id)}</span></div>
    <div class="schema-summary-row"><span>Tables</span><span class="mono">${tables.length}</span></div>`;
  root.innerHTML = tables.length
    ? tables.map((t, i) => schemaTable(t, data[t.table_name], i, tables.length)).join('')
    : emptyHTML('table', 'No table metadata', 'The dataset exists, but no table metadata was supplied.');
}
function schemaTable(table, rows, index, count) {
  const cols = table.columns || [];
  const sample = Array.isArray(rows) ? rows : [];
  const headers = cols.length ? cols.map(c => c.name) : (sample[0] && !Array.isArray(sample[0]) ? Object.keys(sample[0]) : []);
  const rowValues = sample.map(row => {
    if (Array.isArray(row)) return row;
    return headers.length && headers.every(h => h in row) ? headers.map(h => row[h]) : Object.values(row);
  });
  const sampleId = `sample-${index}`;
  const colItems = cols.map(c => `<li><button type="button" class="col ${c.primary_key ? 'col-pk' : ''}" data-insert="${esc(c.name)}" title="Insert ${esc(c.name)}"><span class="col-key">${c.primary_key ? `${ic('key')}<span class="sr-only">Primary key</span>` : ''}</span><span class="col-name" title="${esc(c.name)}">${esc(c.name)}</span><span class="col-type">${c.nullable === false ? '<span class="nn">NOT NULL</span>' : ''}${esc(c.type || '')}</span></button></li>`).join('');
  const preview = sample.length ? `
    <button type="button" class="sample-toggle" aria-expanded="${count <= 2}" aria-controls="${sampleId}">${ic('chevron-right')}Preview data · ${sample.length} row${sample.length === 1 ? '' : 's'}</button>
    <div class="sample-wrap" id="${sampleId}" ${count <= 2 ? '' : 'hidden'}>${dataTable(headers.length ? headers : rowValues[0].map((_, i) => `col_${i + 1}`), rowValues.slice(0, 30))}</div>` : '';
  return `<details class="tbl" ${count <= 4 ? 'open' : ''}>
    <summary>${ic('chevron-down', 'chev')}${ic('table', 'tbl-ic')}<span class="tbl-name">${esc(table.table_name)}</span><button type="button" class="tbl-insert" data-insert="${esc(table.table_name)}" aria-label="Insert ${esc(table.table_name)} into the editor" title="Insert table name">${ic('plus')}</button><span class="tbl-count">${cols.length} col${cols.length === 1 ? '' : 's'}</span></summary>
    ${cols.length ? `<ul class="cols">${colItems}</ul>` : ''}${preview}
  </details>`;
}
function cellHTML(v) {
  if (v === null || v === undefined) return '<td><span class="null">NULL</span></td>';
  if (typeof v === 'number') return `<td class="num">${esc(v)}</td>`;
  const s = String(v);
  return `<td${s.length > 48 ? ` title="${esc(s)}"` : ''}>${esc(s)}</td>`;
}
function dataTable(headers, rows) {
  return `<table class="data-table"><thead><tr>${headers.map(h => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(cellHTML).join('')}</tr>`).join('')}</tbody></table>`;
}

/* ---------- editorial ---------------------------------------------------- */
function resetSolution(q) {
  state.solutionLoaded = false;
  const btn = $('solutionBtn');
  $('solutionContent').hidden = true;
  $('solutionContent').innerHTML = '';
  btn.setAttribute('aria-expanded', 'false');
  btn.innerHTML = `${ic('eye')}<span>Reveal editorial</span>`;
  btn.disabled = !q.solution_available;
  $('solutionNote').textContent = q.solution_available
    ? 'The reference solution stays hidden until you choose to reveal it.'
    : 'No editorial is available for this question in the corpus.';
  $('solutionNote').hidden = false;
  $('solutionGate').classList.remove('is-open');
}
async function toggleSolution() {
  if (!state.id) return;
  const btn = $('solutionBtn');
  const content = $('solutionContent');
  if (!content.hidden) {
    content.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
    btn.innerHTML = `${ic('eye')}<span>Reveal editorial</span>`;
    $('solutionNote').hidden = false;
    $('solutionGate').classList.remove('is-open');
    return;
  }
  if (!state.solutionLoaded) {
    const qid = state.id;
    btn.classList.add('is-loading');
    btn.innerHTML = `${ic('loader')}<span>Loading…</span>`;
    try {
      const data = await api(`/api/questions/${encodeURIComponent(qid)}/solution`);
      if (qid !== state.id) return;
      if (!data.solution_available || !data.sql) {
        content.innerHTML = '<p class="doc-note">Editorial not available yet.</p>';
      } else {
        content.innerHTML = `<div class="code-block"><div class="code-block-head"><span>reference · ${esc(data.reference_dialect || 'sql')}</span><button type="button" class="btn btn-ghost btn-sm" data-action="copy-solution">Copy</button></div><pre>${esc(data.sql)}</pre></div>
          ${data.explanation ? `<div><h3>Why it works</h3><p>${esc(data.explanation)}</p></div>` : ''}
          ${data.learnings?.length ? `<div><h3>Key ideas</h3><ul>${data.learnings.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>` : ''}`;
        content.dataset.sql = data.sql;
      }
      state.solutionLoaded = true;
    } catch (err) {
      toast(err.message, 'error');
      btn.innerHTML = `${ic('eye')}<span>Reveal editorial</span>`;
      return;
    } finally {
      btn.classList.remove('is-loading');
    }
  }
  content.hidden = false;
  $('solutionNote').hidden = true;
  btn.setAttribute('aria-expanded', 'true');
  btn.innerHTML = `${ic('lock')}<span>Hide editorial</span>`;
  $('solutionGate').classList.add('is-open');
}

/* ---------- editor ------------------------------------------------------- */
function setEditorState(kind, label) {
  const el = $('editorState');
  el.dataset.state = kind;
  el.querySelector('span').textContent = label;
}
function readSavedQuery(id) {
  // Saved SQL used to live in sessionStorage; read it as a fallback so nothing is lost.
  return store.get('localStorage', queryKey(id)) ?? store.get('sessionStorage', queryKey(id));
}
function saveQuery() {
  if (!state.id || !state.editor) return;
  const value = state.editor.getValue();
  store.set('localStorage', queryKey(state.id), value);
  store.set('sessionStorage', queryKey(state.id), value);
}
function shortcutHandler(e) {
  if (!(e.ctrlKey || e.metaKey) || e.key !== 'Enter') return;
  e.preventDefault();
  if (e.shiftKey) submitQuery(); else runQuery();
}
function restoreEditor(q) {
  const saved = readSavedQuery(q.id);
  const content = saved ?? '';
  state.restoring = true;
  if (state.editor) {
    state.editor.setValue(content);
    state.editor.clearHistory?.();
  } else if (window.CodeMirror) {
    state.editor = CodeMirror.fromTextArea($('sqlEditor'), {
      mode: 'text/x-sql', theme: 'sqlbank', lineNumbers: true,
      indentUnit: 4, tabSize: 4, indentWithTabs: false,
      matchBrackets: true, styleActiveLine: true, lineWrapping: true, autocapitalize: 'off', spellcheck: false,
      placeholder: '-- Write your SQL here',
      // normalizeKeyMap lets multi-modifier bindings match regardless of modifier order.
      extraKeys: CodeMirror.normalizeKeyMap({
        'Ctrl-Enter': () => runQuery(), 'Cmd-Enter': () => runQuery(),
        'Ctrl-Shift-Enter': () => submitQuery(), 'Cmd-Shift-Enter': () => submitQuery(),
        Tab: cm => (cm.somethingSelected() ? cm.indentSelection('add') : cm.replaceSelection('    ')),
      }),
    });
    state.editor.setValue(content);
    state.editor.on('change', onEditorChange);
  } else {
    const el = $('sqlEditor');
    el.className = 'editor-fallback';
    el.placeholder = '-- Write your SQL here';
    el.value = content;
    state.editor = {
      getValue: () => el.value, setValue: v => { el.value = v; }, clearHistory: () => {},
      on: (_, cb) => el.addEventListener('input', cb), setOption: () => {}, refresh: () => {}, focus: () => el.focus(),
    };
    el.addEventListener('input', onEditorChange);
    el.addEventListener('keydown', shortcutHandler);
  }
  state.restoring = false;
  $('editorFile').textContent = `${q.id}.sql`;
  // The placeholder only shows while the editor is empty; it lists the question's real tables.
  const tableNames = (q.tables || []).map(t => t.table_name).filter(Boolean);
  const mod = isMac ? 'Cmd' : 'Ctrl';
  const placeholder = ['-- Write your SQL here',
    tableNames.length ? `-- Tables: ${tableNames.join(', ')}` : '-- This question has no executable dataset',
    `-- ${mod}+Enter to run · ${mod}+Shift+Enter to submit`].join('\n');
  if (state.editor.setOption) state.editor.setOption('placeholder', placeholder);
  else $('sqlEditor').placeholder = placeholder;
  setEditorState(content ? 'restored' : 'ready', content ? 'Restored' : 'Ready');
  setTimeout(() => state.editor.refresh?.(), 0);
  restoreEngine();
}
function onEditorChange() {
  if (state.restoring) return;
  saveQuery();
  if (!state.busy) setEditorState('edited', 'Edited · saved');
}
function formatSQL() {
  if (!state.editor) return;
  const sql = state.editor.getValue().trim();
  if (!sql) { toast('Nothing to format yet.'); return; }
  const formatted = sql.replace(/\b(SELECT|FROM|WHERE|GROUP BY|HAVING|ORDER BY|LIMIT|JOIN|LEFT JOIN|RIGHT JOIN|INNER JOIN|FULL JOIN|ON|UNION|UNION ALL)\b/gi, '\n$1').replace(/^\n/, '').replace(/\n{2,}/g, '\n');
  state.editor.setValue(formatted);
  saveQuery();
  toast('Formatted basic SQL clauses');
}

/* ---------- run & submit ------------------------------------------------- */
function setBusy(kind) {
  state.busy = kind;
  const run = $('runBtn'), submit = $('submitBtn');
  run.disabled = submit.disabled = Boolean(kind);
  run.classList.toggle('is-loading', kind === 'run');
  submit.classList.toggle('is-loading', kind === 'submit');
  run.querySelector('use').setAttribute('href', kind === 'run' ? '#i-loader' : '#i-play');
  submit.querySelector('use').setAttribute('href', kind === 'submit' ? '#i-loader' : '#i-send');
  run.querySelector('span').textContent = kind === 'run' ? 'Running' : 'Run';
  submit.querySelector('span').textContent = kind === 'submit' ? 'Submitting' : 'Submit';
}
function engineName(e) { return ({ sqlite: 'SQLite', postgresql: 'PostgreSQL', mysql: 'MySQL' })[e] || e || ''; }
function showRunning(kind) {
  const engine = engineName($('engineSelect').value);
  $('resultConsole').innerHTML = `<div class="console-empty">${ic('loader', 'spin')}<span>${kind === 'submit' ? 'Submitting and judging' : 'Running'} on ${esc(engine)}…</span></div>`;
  $('resultMeta').innerHTML = '';
  switchConsole('result');
  revealResults();
}
function revealResults() {
  setConsoleOpen(true);
  if (window.matchMedia('(max-width: 900px)').matches && state.mobilePane !== 'results') {
    $('resultsDot').hidden = false;
    setMobilePane('results');
  }
}
function setConsoleOpen(open) {
  const pane = $('resultsPane');
  pane.classList.toggle('is-collapsed', !open);
  const t = $('consoleToggle');
  t.setAttribute('aria-expanded', String(open));
  t.setAttribute('aria-label', open ? 'Collapse console' : 'Expand console');
  t.dataset.tip = open ? 'Collapse console' : 'Expand console';
  setTimeout(() => state.editor?.refresh?.(), 280);
}
const consoleIdleHTML = () => `<span class="console-idle">Run <kbd>${isMac ? '⌘' : 'Ctrl'}</kbd><kbd>↵</kbd> to see output here</span>`;

async function runQuery() {
  if (!state.id || !state.editor || state.busy) return;
  const sql = state.editor.getValue().trim();
  if (!sql) { toast('Write a SQL statement first.'); state.editor.focus?.(); return; }
  const qid = state.id, engine = $('engineSelect').value;
  setBusy('run'); setEditorState('busy', 'Running…'); showRunning('run');
  try {
    const data = await api(`/api/questions/${encodeURIComponent(qid)}/run`, { method: 'POST', body: JSON.stringify({ sql, engine }) });
    if (qid !== state.id) return;
    if (data.ok) {
      renderExecution(data.execution);
      setEditorState('ready', `Ran in ${data.execution.elapsed_ms} ms`);
      addHistory(qid, { kind: 'run', engine: data.execution.engine, rows: data.execution.row_count, ms: data.execution.elapsed_ms });
    } else {
      renderError('Execution error', data.error || 'Query failed.');
      setEditorState('error', 'Execution error');
      addHistory(qid, { kind: 'error', message: data.error, engine: data.engine });
    }
  } catch (err) {
    if (qid !== state.id) return;
    renderError('Request failed', err.message);
    setEditorState('error', 'Request failed');
  } finally {
    setBusy(null);
  }
}

async function submitQuery() {
  if (!state.id || !state.editor || state.busy) return;
  const sql = state.editor.getValue().trim();
  if (!sql) { toast('Write a SQL statement first.'); state.editor.focus?.(); return; }
  const qid = state.id, engine = $('engineSelect').value;
  setBusy('submit'); setEditorState('busy', 'Submitting…'); showRunning('submit');
  try {
    const data = await api(`/api/questions/${encodeURIComponent(qid)}/submit`, { method: 'POST', body: JSON.stringify({ sql, engine }) });
    if (qid !== state.id) return;
    renderVerdict(data);
    setEditorState(data.verdict === 'Runtime Error' ? 'error' : 'ready', data.verdict || 'Submitted');
    addHistory(qid, { kind: 'submit', verdict: data.verdict, message: data.message || data.comparison?.reason, engine: data.engine, rows: data.execution?.row_count, ms: data.execution?.elapsed_ms });
    // Refresh only the progress state so the verdict stays on screen.
    const [fresh] = await Promise.all([api(`/api/questions/${encodeURIComponent(qid)}`), refreshProgress()]);
    if (qid !== state.id) return;
    state.question.progress = fresh.progress;
    renderWorkspaceProgress(fresh.progress);
    renderBookmark(fresh.progress);
    if (data.verdict === 'Accepted') toast('Accepted — nice work', 'success');
  } catch (err) {
    if (qid !== state.id) return;
    renderError('Request failed', err.message);
    setEditorState('error', 'Request failed');
  } finally {
    setBusy(null);
  }
}

function clearConsole() {
  $('resultConsole').innerHTML = `<div class="console-empty">${ic('terminal')}<span>Run your SQL to see the result here.</span><span class="hint-keys"><kbd>${isMac ? '⌘' : 'Ctrl'}</kbd><kbd>↵</kbd></span></div>`;
  $('resultMeta').innerHTML = consoleIdleHTML();
  $('resultsDot').hidden = true;
  switchConsole('result');
  setConsoleOpen(false);
}
function metaHTML(execution, status) {
  const parts = [];
  if (status) parts.push(`<span class="pill ${status.cls}">${ic(status.icon)}${esc(status.label)}</span>`);
  if (execution) {
    parts.push(`<span class="meta-item">${ic('list')}${fmt(execution.row_count)} row${execution.row_count === 1 ? '' : 's'}</span>`);
    parts.push(`<span class="meta-item">${ic('clock')}${esc(execution.elapsed_ms)} ms</span>`);
    parts.push(`<span class="meta-item meta-engine">${ic('database')}${esc(engineName(execution.engine))}</span>`);
  }
  return parts.join('');
}
function resultTableHTML(execution, limit = RESULT_RENDER_LIMIT) {
  const rows = execution.rows.slice(0, limit);
  const body = rows.map((row, i) => `<tr><td class="rn">${i + 1}</td>${row.map(cellHTML).join('')}</tr>`).join('');
  const hidden = execution.rows.length - rows.length;
  const footer = [];
  if (hidden > 0) footer.push(`<div class="result-footer">${ic('info')}<span>Showing ${fmt(rows.length)} of ${fmt(execution.rows.length)} returned rows.</span><button type="button" class="btn btn-secondary btn-sm" data-action="show-all-rows">Show all rows</button></div>`);
  if (execution.truncated) footer.push(`<div class="result-footer">${ic('alert')}<span>Output truncated: only the first ${fmt(execution.rows.length)} rows were returned by the execution limit.</span></div>`);
  return `<div class="result-table-wrap"><table class="result-table"><thead><tr><th class="rn">#</th>${execution.columns.map(c => `<th>${esc(c)}</th>`).join('')}</tr></thead><tbody>${body}</tbody></table>${footer.join('')}</div>`;
}
function renderExecution(execution) {
  state.lastExecution = execution;
  const okStatus = { cls: 'pill-success', icon: 'check', label: 'Success' };
  $('resultMeta').innerHTML = metaHTML(execution, okStatus);
  if (!execution.columns.length) {
    $('resultConsole').innerHTML = `<div class="callout">${ic('info')}<div><div class="callout-title">Statement executed</div><div class="callout-body">${execution.affected_rows != null ? `Affected rows: ${fmt(execution.affected_rows)}.` : 'The statement returned no result set.'}</div></div></div>`;
  } else if (!execution.rows.length) {
    $('resultConsole').innerHTML = `${resultTableHTML(execution)}<div class="console-empty" style="min-height:96px">${ic('table')}<span>Query returned 0 rows.</span></div>`;
  } else {
    $('resultConsole').innerHTML = resultTableHTML(execution);
  }
  fadeConsole();
}
function renderError(title, message) {
  $('resultMeta').innerHTML = metaHTML(null, { cls: 'pill-danger', icon: 'x-circle', label: 'Error' });
  $('resultConsole').innerHTML = `<div class="callout callout-error">${ic('alert')}<div><div class="callout-title">${esc(title)}</div><div class="callout-body"><pre>${esc(message)}</pre></div></div></div>`;
  fadeConsole();
}
function fadeConsole() {
  const c = $('resultConsole');
  c.classList.remove('fade-in'); void c.offsetWidth; c.classList.add('fade-in');
  c.parentElement.scrollTop = 0;
}

const VERDICTS = {
  'Accepted': { cls: 'v-accepted', icon: 'circle-check', pill: 'pill-success' },
  'Wrong Answer': { cls: 'v-wrong', icon: 'x-circle', pill: 'pill-danger' },
  'Runtime Error': { cls: 'v-error', icon: 'alert', pill: 'pill-danger' },
  'Time Limit Exceeded': { cls: 'v-tle', icon: 'clock', pill: 'pill-warning' },
  'Practice Mode': { cls: 'v-practice', icon: 'flask', pill: 'pill-accent' },
  'Judging unavailable': { cls: 'v-unavailable', icon: 'info', pill: 'pill-warning' },
  'Execution Unavailable': { cls: 'v-unavailable', icon: 'alert', pill: 'pill-warning' },
};
function verdictStyle(v) { return VERDICTS[v] || { cls: '', icon: 'info', pill: '' }; }

function renderVerdict(data) {
  const v = data.verdict || 'Submission';
  const style = verdictStyle(v);
  const q = state.question || {};
  const ref = q.solution?.reference_dialect;
  let sub = esc(data.message || '');
  let extra = '';
  if (v === 'Accepted') {
    sub = `Your result matches the reference result on ${esc(engineName(data.engine))} using <span class="mono">${esc(data.judge_mode || 'automatic comparison')}</span>.`;
  } else if (v === 'Wrong Answer') {
    const c = data.comparison || {};
    sub = esc(c.reason ? c.reason.charAt(0).toUpperCase() + c.reason.slice(1) + '.' : 'The result differs from the reference result.');
    const check = (ok, label) => `<span class="${ok ? 'ok' : 'bad'}">${ic(ok ? 'check' : 'x')}${esc(label)}</span>`;
    extra = `<div class="compare">
        <div><span class="compare-label">Your output</span><span class="compare-value">${fmt(c.your_column_count)} cols · ${fmt(c.your_row_count)} rows</span></div>
        <div><span class="compare-label">Reference output</span><span class="compare-value">${fmt(c.expected_column_count)} cols · ${fmt(c.expected_row_count)} rows</span></div>
      </div>
      <div class="compare-checks">${'columns_match' in c ? check(c.columns_match, 'Column list') : ''}${'row_count_match' in c ? check(c.row_count_match, 'Row count') : ''}</div>
      <div class="verdict-foot">${ic('lock')}Expected cell values remain hidden.</div>`;
  } else if (v === 'Judging unavailable' && q.can_auto_judge && ref && ref !== 'generic' && ref !== data.engine) {
    extra = `<div class="verdict-foot">${ic('info')}This question's reference solution is ${esc(ref)}. It can only be judged on a native ${esc(engineName(ref))} engine.</div>`;
  }
  const meta = [data.engine ? `<span class="tag tag-mono">${esc(engineName(data.engine))}</span>` : '', data.judge_mode && v !== 'Accepted' ? `<span class="tag tag-mono">${esc(data.judge_mode)}</span>` : ''].join('');
  const verdictHTML = `<div class="verdict ${style.cls}"><div class="verdict-main"><div class="verdict-icon">${ic(style.icon)}</div><div><div class="verdict-title">${esc(v)}</div><div class="verdict-sub">${sub}</div>${meta ? `<div class="verdict-meta">${meta}</div>` : ''}</div></div>${extra}</div>`;
  const exec = data.execution;
  let output = '';
  if (exec && exec.columns?.length) {
    state.lastExecution = exec;
    output = `<div class="submitted-output"><div class="submitted-output-head"><span>Your submitted output</span><span class="mono">${fmt(exec.row_count)} row${exec.row_count === 1 ? '' : 's'} · ${esc(exec.elapsed_ms)} ms</span></div>${resultTableHTML(exec, 200)}</div>`;
  }
  $('resultMeta').innerHTML = metaHTML(exec, { cls: style.pill, icon: style.icon, label: v });
  $('resultConsole').innerHTML = verdictHTML + output;
  fadeConsole();
}

/* ---------- session history ---------------------------------------------- */
function addHistory(qid, entry) {
  (state.history[qid] ||= []).unshift({ ...entry, at: new Date() });
  renderHistory();
}
function historyClass(entry) {
  if (entry.kind === 'run') return 'h-run';
  if (entry.kind === 'error') return 'h-error';
  return { 'Accepted': 'h-accepted', 'Wrong Answer': 'h-wrong', 'Runtime Error': 'h-error', 'Time Limit Exceeded': 'h-tle', 'Practice Mode': 'h-practice', 'Judging unavailable': 'h-unavailable', 'Execution Unavailable': 'h-unavailable' }[entry.verdict] || '';
}
function renderHistory() {
  const items = state.history[state.id] || [];
  $('historyCount').hidden = !items.length;
  $('historyCount').textContent = items.length;
  if (!items.length) {
    $('historyConsole').innerHTML = `<div class="console-empty">${ic('history')}<span>No runs or submissions for this question in this session.</span></div>`;
    return;
  }
  $('historyConsole').innerHTML = `<ul class="history">${items.map(x => {
    const icon = x.kind === 'run' ? 'play' : x.kind === 'error' ? 'alert' : verdictStyle(x.verdict).icon;
    const title = x.kind === 'run' ? 'Run' : x.kind === 'error' ? 'Execution error' : (x.verdict || 'Submission');
    const bits = [engineName(x.engine), x.rows != null ? `${fmt(x.rows)} rows` : '', x.ms != null ? `${x.ms} ms` : '', x.message || ''].filter(Boolean).join(' · ');
    return `<li class="history-item ${historyClass(x)}"><span class="h-icon">${ic(icon)}</span><span class="h-main"><span class="h-title">${esc(title)}</span><span class="h-sub" title="${esc(bits)}">${esc(bits)}</span></span><span class="h-time">${x.at.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</span></li>`;
  }).join('')}</ul>`;
}
function switchConsole(name) {
  document.querySelectorAll('.console-tab').forEach(t => {
    const on = t.dataset.console === name;
    t.classList.toggle('active', on);
    t.setAttribute('aria-selected', String(on));
    t.tabIndex = on ? 0 : -1;
  });
  $('resultConsole').hidden = name !== 'result';
  $('historyConsole').hidden = name !== 'history';
}

/* ---------- bookmark, completion, navigation ----------------------------- */
async function toggleBookmark() {
  if (!state.id || !state.question) return;
  const btn = $('workspaceBookmark');
  const next = !state.question.progress.bookmarked;
  btn.disabled = true;
  try {
    const p = await api(`/api/questions/${encodeURIComponent(state.id)}/bookmark`, { method: 'POST', body: JSON.stringify({ bookmarked: next }) });
    state.question.progress = p;
    renderBookmark(p);
    toast(p.bookmarked ? 'Bookmarked' : 'Bookmark removed', p.bookmarked ? 'success' : 'info');
  } catch (err) { toast(`Could not update bookmark: ${err.message}`, 'error'); }
  finally { btn.disabled = false; }
}
async function toggleCompleted() {
  if (!state.id || !state.question) return;
  const button = $('workspaceComplete');
  const next = !state.question.progress.manually_completed;
  button.disabled = true;
  try {
    const p = await api(`/api/questions/${encodeURIComponent(state.id)}/complete`, { method: 'POST', body: JSON.stringify({ completed: next }) });
    state.question.progress = p;
    renderWorkspaceProgress(p);
    await Promise.allSettled([refreshProgress(), refreshNeighbors()]);
    toast(next ? 'Marked as done' : 'Marked as not done', next ? 'success' : 'info');
  } catch (err) { toast(`Could not update completion: ${err.message}`, 'error'); }
  finally { button.disabled = false; }
}
async function refreshNeighbors() {
  if (!state.id) return;
  const qid = state.id;
  const data = await api(`/api/questions/${encodeURIComponent(qid)}/neighbors?${filtersForNavigation()}`);
  if (qid !== state.id) return;
  $('prevQuestion').disabled = !data.previous;
  $('nextQuestion').disabled = !data.next;
  $('navPosition').textContent = data.position ? `${fmt(data.position)} / ${fmt(data.total)}${isLearnSQLNavigation() ? ' in SQL Track' : ''}` : '';
  state.neighbors = data;
}
function navigateNeighbor(which) {
  const id = state.neighbors?.[which];
  if (!id) return;
  const u = filterParams();
  if (isLearnSQLNavigation()) u.set('track', '1');
  go(`/problems/${encodeURIComponent(id)}${u.toString() ? `?${u}` : ''}`);
}

/* ---------- left panel tabs --------------------------------------------- */
const LEFT_PANELS = { description: 'problemScroll', schema: 'schemaPane', editorial: 'editorialPanel' };
function setLeftTab(name) {
  state.leftTab = name;
  document.querySelectorAll('#leftTabs .panel-tab').forEach(t => {
    const on = t.dataset.ltab === name;
    t.classList.toggle('active', on);
    t.setAttribute('aria-selected', String(on));
    t.tabIndex = on ? 0 : -1;
  });
  for (const [key, id] of Object.entries(LEFT_PANELS)) $(id).hidden = key !== name;
}
function insertIntoEditor(text) {
  if (!state.editor || !text) return;
  if (state.editor.replaceSelection) {
    state.editor.replaceSelection(text);
    state.editor.focus();
  } else {
    const el = $('sqlEditor');
    el.setRangeText(text, el.selectionStart, el.selectionEnd, 'end');
    el.dispatchEvent(new Event('input'));
    el.focus();
  }
  if (window.matchMedia('(max-width: 900px)').matches) setMobilePane('editor');
}

/* ---------- mobile panes ------------------------------------------------- */
function setMobilePane(name) {
  state.mobilePane = name;
  $('workspaceGrid').dataset.mobilePane = name;
  document.querySelectorAll('#mobileTabs [role="tab"]').forEach(t => {
    const on = t.dataset.pane === name;
    t.setAttribute('aria-selected', String(on));
    t.tabIndex = on ? 0 : -1;
  });
  if (name === 'results') $('resultsDot').hidden = true;
  if (name === 'editor') setTimeout(() => state.editor?.refresh?.(), 0);
}

/* ---------- splitters ---------------------------------------------------- */
function bindSplitters() {
  const rootStyle = document.documentElement.style;
  const grid = $('workspaceGrid');
  const setVar = (name, key, v) => { rootStyle.setProperty(name, `${Math.round(v)}px`); store.set('localStorage', key, `${Math.round(v)}px`); };
  const limits = {
    left: () => [320, Math.max(320, Math.min(860, innerWidth - 480))],
    results: () => [120, Math.max(160, $('workCol').getBoundingClientRect().height - 180)],
  };
  const clamp = (v, [lo, hi]) => Math.max(lo, Math.min(hi, v));
  const configs = [
    { el: $('leftSplitter'), axis: 'col', varName: '--left', key: 'sqlbank-left', limit: limits.left, compute: e => e.clientX - grid.getBoundingClientRect().left, current: () => $('problemPane').getBoundingClientRect().width, sign: 1 },
    { el: $('bottomSplitter'), axis: 'row', varName: '--results', key: 'sqlbank-results', limit: limits.results, compute: e => $('workCol').getBoundingClientRect().bottom - e.clientY, current: () => $('resultsPane').getBoundingClientRect().height, sign: -1 },
  ];
  for (const c of configs) {
    c.el.addEventListener('pointerdown', e => {
      if (e.button !== 0) return;
      e.preventDefault();
      c.el.setPointerCapture(e.pointerId);
      c.el.classList.add('is-dragging');
      document.body.classList.add('is-resizing', c.axis === 'col' ? 'resize-col' : 'resize-row');
      const move = ev => { setVar(c.varName, c.key, clamp(c.compute(ev), c.limit())); };
      const up = () => {
        c.el.removeEventListener('pointermove', move);
        c.el.removeEventListener('pointerup', up);
        c.el.removeEventListener('pointercancel', up);
        c.el.classList.remove('is-dragging');
        document.body.classList.remove('is-resizing', 'resize-col', 'resize-row');
        state.editor?.refresh?.();
      };
      c.el.addEventListener('pointermove', move);
      c.el.addEventListener('pointerup', up);
      c.el.addEventListener('pointercancel', up);
    });
    c.el.addEventListener('keydown', e => {
      // Arrow keys move the splitter; the pane grows in the direction it is dragged.
      const keys = c.axis === 'col' ? { ArrowLeft: -1, ArrowRight: 1 } : { ArrowUp: -1, ArrowDown: 1 };
      if (!(e.key in keys)) return;
      e.preventDefault();
      const step = (e.shiftKey ? 64 : 16) * keys[e.key] * c.sign;
      setVar(c.varName, c.key, clamp(c.current() + step, c.limit()));
      state.editor?.refresh?.();
    });
    c.el.addEventListener('dblclick', () => {
      rootStyle.removeProperty(c.varName);
      try { localStorage.removeItem(c.key); } catch { /* ignore */ }
      state.editor?.refresh?.();
    });
  }
  for (const [name, key] of [['--left', 'sqlbank-left'], ['--results', 'sqlbank-results']]) {
    const v = store.get('localStorage', key);
    if (v && /^\d+(\.\d+)?px$/.test(v)) rootStyle.setProperty(name, v);
  }
}

/* ---------- event binding ------------------------------------------------ */
function bind() {
  // Internal links use the SPA router (modifier clicks still open new tabs).
  document.addEventListener('click', e => {
    const a = e.target.closest('a[href]');
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || !/^\/(problems|sql-track|learnsql|progress)?(\/|$)/.test(url.pathname)) return;
    e.preventDefault();
    if (url.pathname.startsWith('/problems/') && state.route === 'browser') state.lastBrowserUrl = location.pathname + location.search;
    if (url.pathname + url.search === location.pathname + location.search && state.route !== 'workspace') return;
    go(url.pathname + url.search);
  });

  // Problems explorer
  const search = $('browserSearch');
  const pushSearch = debounce(() => setFilters({ q: search.value.trim() }), 220);
  search.addEventListener('input', () => { $('searchClear').hidden = !search.value; pushSearch(); });
  search.addEventListener('keydown', e => { if (e.key === 'Escape' && search.value) { search.value = ''; $('searchClear').hidden = true; setFilters({ q: '' }); } });
  $('searchClear').addEventListener('click', () => { search.value = ''; $('searchClear').hidden = true; setFilters({ q: '' }); search.focus(); });
  $('browserTopic').addEventListener('change', e => setFilters({ topic: e.target.value }));
  $('browserDialect').addEventListener('change', e => setFilters({ dialect: e.target.value }));
  $('browserDataset').addEventListener('change', e => setFilters({ has_dataset: boolParam(e.target.value) }));
  $('browserJudge').addEventListener('change', e => setFilters({ auto_judge: boolParam(e.target.value) }));
  $('difficultySeg').addEventListener('click', e => { const b = e.target.closest('button'); if (b) setFilters({ difficulty: b.dataset.difficulty }); });
  $('statusSeg').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    const s = b.dataset.status;
    setFilters({ solved: s === 'solved' ? true : s === 'unsolved' ? false : null, bookmarked: s === 'bookmarked' ? true : null });
  });
  for (const seg of [$('difficultySeg'), $('statusSeg')]) {
    seg.addEventListener('keydown', e => {
      if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
      const buttons = [...seg.querySelectorAll('button:not([hidden])')];
      const i = buttons.indexOf(document.activeElement);
      if (i < 0) return;
      e.preventDefault();
      const next = buttons[(i + (e.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length];
      next.focus(); next.click();
    });
  }
  $('filtersToggle').addEventListener('click', () => {
    const open = $('advancedFilters').hidden;
    $('advancedFilters').hidden = !open;
    $('filtersToggle').setAttribute('aria-expanded', String(open));
    if (open) $('browserTopic').focus();
  });
  document.addEventListener('click', e => {
    const clear = e.target.closest('[data-clear]');
    if (!clear) return;
    const key = clear.dataset.clear;
    if (key === 'all') return clearAllFilters();
    if (key === 'statusSeg') return setFilters({ solved: null, bookmarked: null });
    if (key === 'q') $('browserSearch').value = '';
    setFilters({ [key]: ['has_dataset', 'auto_judge'].includes(key) ? null : '' });
  });
  $('browserPrev').addEventListener('click', () => changePage(state.browserPage - 1));
  $('browserNext').addEventListener('click', () => changePage(state.browserPage + 1));
  $('browserPages').addEventListener('click', e => { const b = e.target.closest('[data-page]'); if (b) changePage(Number(b.dataset.page)); });
  $('browserList').addEventListener('click', e => { if (e.target.closest('[data-action="retry-browser"]')) loadBrowser(); });
  $('introRandom').addEventListener('click', randomQuestion);

  // SQL Track
  $('learnModules').addEventListener('click', e => {
    const toggle = e.target.closest('.module-toggle');
    if (toggle) { toggleModule(toggle.closest('.module')); updateToggleAll(); }
  });
  $('learnToggleAll').addEventListener('click', () => {
    const open = $('learnToggleAll').dataset.mode !== 'collapse';
    document.querySelectorAll('#learnModules .module').forEach(li => toggleModule(li, open));
    updateToggleAll();
  });

  // Workspace
  $('themeBtn').addEventListener('click', toggleTheme);
  $('runBtn').addEventListener('click', runQuery);
  $('submitBtn').addEventListener('click', submitQuery);
  $('formatBtn').addEventListener('click', formatSQL);
  $('prevQuestion').addEventListener('click', () => navigateNeighbor('previous'));
  $('nextQuestion').addEventListener('click', () => navigateNeighbor('next'));
  $('randomBtn').addEventListener('click', randomQuestion);
  $('workspaceBookmark').addEventListener('click', toggleBookmark);
  $('workspaceComplete').addEventListener('click', toggleCompleted);
  $('solutionBtn').addEventListener('click', toggleSolution);
  $('solutionContent').addEventListener('click', async e => {
    if (!e.target.closest('[data-action="copy-solution"]')) return;
    try { await navigator.clipboard.writeText($('solutionContent').dataset.sql || ''); toast('Solution copied', 'success'); }
    catch { toast('Clipboard is unavailable in this browser', 'error'); }
  });
  $('engineSelect').addEventListener('change', () => {
    if (state.id) store.set('sessionStorage', engineKey(state.id), $('engineSelect').value);
    syncEngineIndicator();
  });
  $('schemaTables').addEventListener('click', e => {
    const ins = e.target.closest('[data-insert]');
    if (ins) { e.preventDefault(); insertIntoEditor(ins.dataset.insert); return; }
    const t = e.target.closest('.sample-toggle');
    if (!t) return;
    const open = t.getAttribute('aria-expanded') !== 'true';
    t.setAttribute('aria-expanded', String(open));
    $(t.getAttribute('aria-controls')).hidden = !open;
  });
  $('resultConsole').addEventListener('click', e => {
    if (e.target.closest('[data-action="show-all-rows"]') && state.lastExecution) {
      const wrap = e.target.closest('.result-table-wrap');
      wrap.outerHTML = resultTableHTML(state.lastExecution, Infinity);
    }
  });
  const consoleTabs = document.querySelector('.console-tabs');
  consoleTabs.addEventListener('click', e => { const t = e.target.closest('.console-tab'); if (t) { switchConsole(t.dataset.console); setConsoleOpen(true); } });
  $('consoleToggle').addEventListener('click', () => setConsoleOpen($('resultsPane').classList.contains('is-collapsed')));
  const leftTabs = $('leftTabs');
  leftTabs.addEventListener('click', e => { const t = e.target.closest('.panel-tab'); if (t) setLeftTab(t.dataset.ltab); });
  leftTabs.addEventListener('keydown', e => {
    if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    const tabs = [...leftTabs.querySelectorAll('.panel-tab')];
    const i = tabs.findIndex(t => t.classList.contains('active'));
    const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
    setLeftTab(next.dataset.ltab); next.focus();
  });
  consoleTabs.addEventListener('keydown', e => {
    if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    const next = document.querySelector('.console-tab:not(.active)');
    next.focus(); switchConsole(next.dataset.console);
  });
  const mobileTabs = $('mobileTabs');
  mobileTabs.addEventListener('click', e => { const t = e.target.closest('[role="tab"]'); if (t) setMobilePane(t.dataset.pane); });
  mobileTabs.addEventListener('keydown', e => {
    if (!['ArrowLeft', 'ArrowRight'].includes(e.key)) return;
    const tabs = [...mobileTabs.querySelectorAll('[role="tab"]')];
    const i = tabs.findIndex(t => t.dataset.pane === state.mobilePane);
    const next = tabs[(i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
    setMobilePane(next.dataset.pane); next.focus();
  });

  // Global shortcuts: "/" focuses search on the problems page.
  document.addEventListener('keydown', e => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) || e.target.isContentEditable || e.target.closest?.('.CodeMirror');
    if (e.key === '/' && !typing && !e.metaKey && !e.ctrlKey && state.route === 'browser') { e.preventDefault(); search.focus(); search.select(); }
  });

  window.addEventListener('popstate', () => route());
  window.addEventListener('resize', debounce(() => state.editor?.refresh?.(), 150));
}

function changePage(page) {
  const pages = Math.max(1, Math.ceil(state.browserTotal / PAGE_SIZE));
  if (page < 0 || page >= pages || page === state.browserPage) return;
  state.browserPage = page;
  history.pushState({ route: true }, '', browserUrl());
  loadBrowser().then(() => {
    const table = document.querySelector('.qtable');
    const scroller = $('browserPage');
    if (table && table.getBoundingClientRect().top < 0) scroller.scrollTo({ top: scroller.scrollTop + table.getBoundingClientRect().top - 120, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  });
}

/* ---------- boot --------------------------------------------------------- */
async function boot() {
  const saved = store.get('localStorage', 'sqlbank-theme');
  state.theme = saved === 'light' ? 'light' : 'dark';
  applyTheme();
  document.querySelectorAll('.mod-key').forEach(k => { k.textContent = isMac ? '⌘' : 'Ctrl'; });
  bind();
  bindSplitters();
  try {
    const [health, catalog] = await Promise.all([api('/api/health'), api('/api/catalog')]);
    state.health = health;
    state.catalog = catalog;
    populateCatalog(catalog);
  } catch (err) {
    console.error(err);
    toast('Unable to reach the SQLBank API', 'error');
  }
  await route();
}

boot();
