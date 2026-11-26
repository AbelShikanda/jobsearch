/* JobSearch local UI — vanilla JS, no build step. */
'use strict';

const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => Array.from(document.querySelectorAll(sel));

const state = {
  stats: null, jobs: [], orgs: [], reports: [], profile: null, flags: null,
  view: 'dashboard', runTimer: null, currentReport: null,
};

const TITLES = {
  setup: ['Setup profile', 'Tell the app who you are and which jobs you want'],
  dashboard: ['Dashboard', 'Your local job pipeline at a glance'],
  jobs: ['Jobs', 'Browse, filter and act on every saved job lead'],
  orgs: ['Organizations', 'Local businesses with BI improvement memos'],
  reports: ['Reports', 'Generated text reports from past runs'],
  profile: ['Profile', 'The resume profile used for scoring'],
  flags: ['Flags & settings', 'Every configuration flag that shapes a run'],
  run: ['Run pipeline', 'Configure the message sent to each source, then run'],
};

/* ── theme ───────────────────────────────────────────────── */
function setTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem('js-theme', theme); } catch (_) { /* private mode */ }
  const btn = $('#btn-theme');
  if (btn) {
    btn.textContent = theme === 'dark' ? '☀ Light' : '☾ Dark';
    btn.title = theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme';
  }
}

/* ── helpers ─────────────────────────────────────────────── */
async function api(path, options = {}) {
  const res = await fetch(path, options);
  let data = {};
  try { data = await res.json(); } catch (_) { data = {}; }
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}

function toast(msg, isError = false) {
  const el = $('#toast');
  el.textContent = msg;
  el.className = 'toast show' + (isError ? ' error' : '');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { el.className = 'toast'; }, 2600);
}

function empty(text) {
  return `<div class="empty"><div class="big">∅</div>${esc(text)}</div>`;
}

function scoreClass(n) { return n >= 60 ? 'high' : n >= 45 ? 'mid' : 'low'; }

/* ── navigation ──────────────────────────────────────────── */
function switchView(name) {
  if (!TITLES[name]) return;
  state.view = name;
  $$('#nav .nav-item').forEach((b) => b.classList.toggle('active', b.dataset.view === name));
  $$('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${name}`));
  $('#page-title').textContent = TITLES[name][0];
  $('#page-subtitle').textContent = TITLES[name][1];
  if (name === 'jobs') loadJobs();
  if (name === 'run') pollRun(true);
}

/* ── dashboard ───────────────────────────────────────────── */
function renderDashboard() {
  const s = state.stats;
  if (!s) return;
  const cards = [
    ['Total jobs', s.total, 'saved in jobs.db', ''],
    ['Unmarked', s.actions.new, 'awaiting your decision', 'accent-blue'],
    ['Applied', s.actions.applied, 'marked applied', 'accent-green'],
    ['Avg score', s.avg_score, 'match strength', 'accent-amber'],
    ['Organizations', s.organizations, 'distinct companies', ''],
    ['Reports', s.reports, 'generated files', ''],
  ];
  $('#stat-grid').innerHTML = cards.map(([label, value, note, accent]) => `
    <div class="stat ${accent}">
      <div class="stat-label">${esc(label)}</div>
      <div class="stat-value">${esc(value)}</div>
      <div class="stat-note">${esc(note)}</div>
    </div>`).join('');

  const bars = (rows) => {
    const max = Math.max(1, ...rows.map((r) => r.count));
    return rows.map((r) => `
      <div class="bar-row">
        <span class="bar-label" title="${esc(r.name || r.label)}">${esc(r.name || r.label)}</span>
        <span class="bar-track"><span class="bar-fill" style="width:${Math.round(r.count / max * 100)}%"></span></span>
        <span class="bar-value">${r.count}</span>
      </div>`).join('') || empty('No data yet');
  };
  $('#chart-sources').innerHTML = bars(s.sources);
  $('#chart-scores').innerHTML = bars(s.score_buckets);

  $('#top-orgs').innerHTML = s.top_orgs.length ? s.top_orgs.map((o) => `
    <div class="mini-row">
      <div class="mini-main"><div class="mini-title">${esc(o.company)}</div>
        <div class="mini-sub">${o.count} role${o.count === 1 ? '' : 's'} · avg ${o.avg_score}</div></div>
      <span class="mini-score">${o.avg_score}</span>
    </div>`).join('') : empty('No organizations yet');

  const latest = state.jobs.filter((j) => j.score >= 0).slice(0, 6);
  $('#latest-jobs').innerHTML = latest.length ? latest.map((j) => `
    <div class="mini-row">
      <div class="mini-main"><div class="mini-title">${esc(j.title)}</div>
        <div class="mini-sub">${esc(j.company)} · ${esc(j.location)}</div></div>
      <span class="mini-score">${j.score}</span>
    </div>`).join('') : empty('No jobs saved yet');

  $('#nav-jobs-count').textContent = s.actions.new;
  $('#nav-reports-count').textContent = s.reports;
}

/* ── jobs ────────────────────────────────────────────────── */
function jobFilters() {
  return {
    search: $('#f-search').value,
    source: $('#f-source').value,
    status: $('#f-status').value,
    min_score: $('#f-score').value,
    sort: $('#f-sort').value,
  };
}

async function loadJobs() {
  const f = jobFilters();
  const q = new URLSearchParams(Object.entries(f).filter(([, v]) => v));
  try {
    const data = await api('/api/jobs?' + q);
    state.jobs = data.jobs;
    $('#jobs-count').textContent = `${data.total} job${data.total === 1 ? '' : 's'} found`;
    $('#job-list').innerHTML = data.jobs.length
      ? data.jobs.map(jobCard).join('')
      : empty('No jobs match these filters');
  } catch (e) { toast(e.message, true); }
}

function jobCard(j) {
  const status = j.user_action
    ? `<span class="badge status-${esc(j.user_action)}">${esc(j.user_action)}</span>` : '';
  return `
  <article class="job">
    <div class="job-top">
      <div class="score ${scoreClass(j.score)}">${j.score}</div>
      <div class="job-head">
        <div class="job-title">${esc(j.title)}</div>
        <div class="job-company">${esc(j.company || 'Unknown company')}</div>
        <div class="job-meta">
          <span class="badge loc">📍 ${esc(j.location || '—')}</span>
          <span class="badge source">${esc(j.source)}</span>
          ${j.salary ? `<span class="badge">${esc(j.salary)}</span>` : ''}
          ${j.posted_at ? `<span class="badge">${esc(j.posted_at)}</span>` : ''}
          ${status}
        </div>
      </div>
    </div>
    ${j.description ? `<div class="job-desc clamp" title="Click a job to expand">${esc(j.description)}</div>` : ''}
    ${j.reasons.length ? `<div class="tag-row">${j.reasons.map((r) => `<span class="tag">${esc(r)}</span>`).join('')}</div>` : ''}
    ${j.bi_recommendation ? `<div class="memo"><span class="memo-label">BI recommendation</span>${esc(j.bi_recommendation)}</div>` : ''}
    <div class="job-actions">
      <button class="act applied ${j.user_action === 'applied' ? 'on' : ''}" data-fp="${esc(j.fingerprint)}" data-action="applied">✓ Applied</button>
      <button class="act ignored ${j.user_action === 'ignored' ? 'on' : ''}" data-fp="${esc(j.fingerprint)}" data-action="ignored">– Ignored</button>
      <button class="act rejected ${j.user_action === 'rejected' ? 'on' : ''}" data-fp="${esc(j.fingerprint)}" data-action="rejected">✕ Rejected</button>
      ${j.user_action ? `<button class="act clear" data-fp="${esc(j.fingerprint)}" data-action="none">Clear</button>` : ''}
      ${j.apply_link ? `<a class="job-link" href="${esc(j.apply_link)}" target="_blank" rel="noopener">Apply / view ↗</a>` : ''}
    </div>
  </article>`;
}

async function markAction(fp, action) {
  try {
    await api('/api/action', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ fingerprint: fp, action }),
    });
    toast(`Marked as ${action === 'none' ? 'unmarked' : action}`);
    const s = await api('/api/stats');
    state.stats = s;
    renderDashboard();
    loadJobs();
  } catch (e) { toast(e.message, true); }
}

/* ── organizations ───────────────────────────────────────── */
function renderOrgs() {
  const term = ($('#o-search').value || '').toLowerCase().trim();
  const orgs = state.orgs.filter((o) =>
    !term || o.company.toLowerCase().includes(term) || o.location.toLowerCase().includes(term));
  $('#org-list').innerHTML = orgs.length ? orgs.map((o) => `
    <div class="org-card">
      <div class="org-title">${esc(o.company)}</div>
      <div class="muted">${esc(o.location || '—')}</div>
      <div class="org-stats">
        <span class="badge">${o.roles} role${o.roles === 1 ? '' : 's'}</span>
        <span class="badge">avg ${o.avg_score}</span>
        <span class="badge">best ${o.best}</span>
      </div>
      <div class="org-roles">${o.titles.slice(0, 8).map((t) => `<span class="tag">${esc(t)}</span>`).join('')}</div>
      ${o.memo ? `<div class="memo"><span class="memo-label">BI improvement memo</span>${esc(o.memo)}</div>` : ''}
    </div>`).join('') : empty('No organizations match');
}

/* ── reports ─────────────────────────────────────────────── */
function renderReports() {
  $('#report-count').textContent = `${state.reports.length} file(s)`;
  $('#report-list').innerHTML = state.reports.length ? state.reports.map((r) => `
    <button class="report-item" data-name="${esc(r.name)}">
      <div class="report-item-name">${esc(r.name)}</div>
      <div class="report-item-meta">${esc(r.modified)} · ${(r.size / 1024).toFixed(1)} KB</div>
    </button>`).join('') : empty('No reports generated yet');
}

async function openReport(name) {
  try {
    const data = await api('/api/report?name=' + encodeURIComponent(name));
    state.currentReport = name;
    $('#report-title').textContent = name;
    $('#report-content').textContent = data.content;
    $$('.report-item').forEach((b) => b.classList.toggle('active', b.dataset.name === name));
  } catch (e) { toast(e.message, true); }
}

/* ── profile ─────────────────────────────────────────────── */
function renderProfile() {
  const d = state.profile;
  if (!d) return;
  const p = d.profile, t = d.target;
  const initials = p.name.split(/\s+/).map((x) => x[0]).slice(0, 2).join('').toUpperCase();
  $('#p-avatar').textContent = initials || '—';
  $('#p-name').textContent = p.name || '—';
  $('#p-meta').textContent = `${p.email || '—'} · ${p.years} years experience`;
  $('#p-titles').innerHTML = p.titles.map((x) => `<span class="tag">${esc(x)}</span>`).join('');
  $('#p-target').innerHTML = `
    <div class="kv-row"><span class="kv-key">Country</span><span class="kv-val">${esc(t.country)}</span></div>
    <div class="kv-row"><span class="kv-key">Region</span><span class="kv-val">${esc(t.region)}</span></div>
    <div class="kv-row"><span class="kv-key">Qualify threshold</span><span class="kv-val">${t.threshold}</span></div>
    <div class="kv-row"><span class="kv-key">Top N outputs</span><span class="kv-val">${t.top_n}</span></div>
    <div class="kv-row"><span class="kv-key">Database</span><span class="kv-val"><code>${esc(d.meta.db_path)}</code></span></div>
    <div class="kv-row"><span class="kv-key">LLM BI memos</span><span class="kv-val">${d.meta.llm_bi ? 'On' : 'Off'}</span></div>`;
  $('#p-skills').innerHTML = p.skills.map((x) => `<span class="tag">${esc(x)}</span>`).join('');
  $('#p-skill-count').textContent = `${p.skills.length} skills`;
  $('#p-summary').textContent = p.summary || '—';
  $('#p-highlights').innerHTML = p.highlights.map((h) => `<li>${esc(h)}</li>`).join('');
  $('#p-terms').innerHTML = t.search_terms.map((x) => `<span class="tag">${esc(x)}</span>`).join('');
}

/* ── profile setup ───────────────────────────────────────── */
function renderSetupState() {
  const complete = state.profile && state.profile.setup_complete;
  $('#setup-banner').style.display = complete ? 'none' : 'flex';
  $('#nav-setup-badge').style.display = complete ? 'none' : '';
}

function fillSetupForm() {
  const p = state.profile.profile;
  $('#s-name').value = p.name || '';
  $('#s-email').value = p.email || '';
  $('#s-years').value = p.years || 0;
  $('#s-titles').value = (p.titles || []).join('\n');
  $('#s-skills').value = (p.skills || []).join(', ');
  $('#s-summary').value = p.summary || '';
  $('#s-highlights').value = (p.highlights || []).join('\n');
  $('#s-country').value = flagValue('LOCAL_COUNTRY') || 'Kenya';
  $('#s-region').value = flagValue('LOCAL_REGION') || 'Nairobi';
  $('#s-locations').value = String(flagValue('LOCAL_TARGETS') || '');
  $('#s-terms').value = String(flagValue('SEARCH_TERMS') || '');
  $('#s-minsalary').value = flagValue('MIN_SALARY_USD');
  $('#s-threshold').value = flagValue('QUALIFY_THRESHOLD');
  const suggestions = (state.profile.suggestions && state.profile.suggestions.skills) || [];
  $('#s-suggestions').innerHTML = suggestions.slice(0, 50).map((s) =>
    `<button type="button" class="tag suggestion" data-skill="${esc(s)}">+ ${esc(s)}</button>`
  ).join('');
}

async function uploadResume() {
  const input = $('#s-file');
  const file = input.files && input.files[0];
  const status = $('#s-upload-status');
  if (!file) {
    status.textContent = 'Choose a PDF, DOCX or TXT file first.';
    status.className = 'muted error';
    return;
  }
  const btn = $('#s-upload');
  btn.disabled = true;
  status.className = 'muted busy';
  status.textContent = `Parsing ${file.name}…`;
  try {
    const dataUrl = await new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result);
      reader.onerror = () => reject(new Error('Could not read that file'));
      reader.readAsDataURL(file);
    });
    const content = String(dataUrl).split(',')[1] || '';
    await api('/api/resume/upload', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename: file.name, content }),
    });
    status.className = 'muted';
    status.textContent = 'Parsed — review and edit the fields below, then save.';
    toast('Resume parsed — review your profile');
    await refreshAll();
    switchView('setup');
  } catch (err) {
    status.className = 'muted error';
    status.textContent = err.message;
    toast(err.message, true);
  } finally { btn.disabled = false; }
}

async function saveProfile(e) {
  e.preventDefault();
  const skills = $('#s-skills').value.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
  const payload = {
    name: $('#s-name').value,
    email: $('#s-email').value,
    years: Number($('#s-years').value || 0),
    titles: lines('#s-titles'),
    skills,
    summary: $('#s-summary').value,
    highlights: lines('#s-highlights'),
    target: {
      country: $('#s-country').value,
      region: $('#s-region').value,
      locations: lines('#s-locations'),
      search_terms: lines('#s-terms'),
      min_salary: Number($('#s-minsalary').value || 0),
      threshold: Number($('#s-threshold').value || 0),
    },
  };
  try {
    await api('/api/profile', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    toast('Profile saved — now run the scraper');
    await refreshAll();
    switchView('dashboard');
  } catch (err) { toast(err.message, true); }
}

/* ── flags & settings ────────────────────────────────────── */
function flagInput(f) {
  const key = esc(f.key);
  if (f.type === 'bool') return `
    <label class="check"><input type="checkbox" class="flag-input" data-key="${key}" ${f.value ? 'checked' : ''}> Enabled</label>`;
  if (f.type === 'secret') return `
    <span class="flag-chip secret">${f.configured ? 'SET IN .env' : 'NOT SET'}</span>`;
  if (f.type === 'list') return `
    <textarea class="flag-input" data-key="${key}" rows="4">${esc(f.value)}</textarea>`;
  const type = f.type === 'int' ? 'number' : 'text';
  return `<input class="flag-input" type="${type}" data-key="${key}" value="${esc(f.value)}">`;
}

function renderFlags() {
  if (!state.flags) return;
  const overridden = Object.keys(state.flags.overrides).length;
  $('#flags-summary').textContent = `${overridden} override${overridden === 1 ? '' : 's'} active`;
  $('#flags-groups').innerHTML = state.flags.groups.map((g) => `
    <div class="card">
      <div class="card-head"><h2>${esc(g.group)}</h2><span class="muted">${g.items.length} flags</span></div>
      ${g.items.map((f) => `
        <div class="flag-item">
          <div class="flag-label">${esc(f.label)}
            ${f.overridden ? '<span class="flag-chip">overridden</span>' : ''}
            ${f.type === 'secret' && f.configured ? '<span class="flag-chip on">ready</span>' : ''}
          </div>
          <div class="flag-help">${esc(f.help)} <span class="flag-key">${esc(f.key)}</span></div>
          ${flagInput(f)}
        </div>`).join('')}
    </div>`).join('');
}

function collectFlagOverrides() {
  const out = {};
  $$('.flag-input').forEach((el) => {
    const key = el.dataset.key;
    if (el.type === 'checkbox') out[key] = el.checked;
    else if (el.tagName === 'TEXTAREA') out[key] = el.value.split(/\r?\n/).filter((x) => x.trim()).join('\n');
    else if (el.type === 'number') out[key] = Number(el.value);
    else out[key] = el.value;
  });
  return out;
}

/* ── run form ────────────────────────────────────────────── */
const WEIGHT_KEYS = [
  'STRONG_SKILL_WEIGHT', 'MEDIUM_SKILL_WEIGHT', 'TITLE_MATCH_WEIGHT',
  'LOCATION_WEIGHT', 'SALARY_WEIGHT', 'FRESH_WEIGHT', 'RECENT_WEIGHT', 'EMAIL_WEIGHT',
];
const WEIGHT_LABELS = {
  STRONG_SKILL_WEIGHT: 'Strong skill', MEDIUM_SKILL_WEIGHT: 'Medium skill',
  TITLE_MATCH_WEIGHT: 'Title match', LOCATION_WEIGHT: 'Location fit',
  SALARY_WEIGHT: 'Salary', FRESH_WEIGHT: 'Very fresh',
  RECENT_WEIGHT: 'Recent', EMAIL_WEIGHT: 'Direct email',
};

function flagValue(key) {
  for (const g of state.flags.groups) {
    const f = g.items.find((x) => x.key === key);
    if (f) return f.value;
  }
  return '';
}

function asLines(value) {
  return Array.isArray(value) ? value.join('\n') : String(value || '').replace(/,/g, '\n');
}

function fillRunForm() {
  $('#r-terms').value = asLines(flagValue('SEARCH_TERMS'));
  $('#r-region').value = flagValue('LOCAL_REGION');
  $('#r-country').value = flagValue('LOCAL_COUNTRY');
  $('#r-locations').value = asLines(flagValue('LOCAL_TARGETS'));
  $('#r-serper').checked = !!flagValue('SERPER_ENABLED');
  $('#r-brightdata').checked = !!flagValue('BRIGHTDATA_ENABLED');
  $('#r-boards').checked = true;
  $('#r-serper-max').value = flagValue('SERPER_MAX_TERMS');
  $('#r-bd-max').value = flagValue('BRIGHTDATA_MAX_TERMS');
  $('#r-serper-loc').value = flagValue('SERPER_LOCATION');
  $('#r-bd-loc').value = flagValue('BRIGHTDATA_LOCATION');
  $('#r-radius').value = flagValue('BRIGHTDATA_RADIUS_KM');
  $('#r-categories').value = asLines(flagValue('ORG_CATEGORIES'));
  $('#r-threshold').value = flagValue('QUALIFY_THRESHOLD');
  $('#r-minsalary').value = flagValue('MIN_SALARY_USD');
  $('#r-llm-bi').checked = !!flagValue('USE_LLM_BI');
  $('#r-llm-letters').checked = !!flagValue('USE_LLM_LETTERS');
  $('#r-bi-model').value = flagValue('BI_MODEL');
  $('#r-llm-model').value = flagValue('LLM_MODEL');
  $('#r-titles-blacklist').value = asLines(flagValue('TITLE_BLACKLIST'));
  $('#r-hard-reject').value = asLines(flagValue('HARD_REJECT'));
  $('#r-weights').innerHTML = WEIGHT_KEYS.map((k) => `
    <div class="form-field"><label>${WEIGHT_LABELS[k]}</label>
      <input type="number" data-weight="${k}" value="${esc(flagValue(k))}"></div>`).join('');
}

function lines(id) {
  return $(id).value.split(/\r?\n/).map((x) => x.trim()).filter(Boolean);
}

function runOverrides() {
  const overrides = {
    SEARCH_TERMS: lines('#r-terms'),
    LOCAL_REGION: $('#r-region').value,
    LOCAL_COUNTRY: $('#r-country').value,
    LOCAL_TARGETS: lines('#r-locations'),
    SERPER_ENABLED: $('#r-serper').checked,
    BRIGHTDATA_ENABLED: $('#r-brightdata').checked,
    SERPER_MAX_TERMS: Number($('#r-serper-max').value),
    BRIGHTDATA_MAX_TERMS: Number($('#r-bd-max').value),
    SERPER_LOCATION: $('#r-serper-loc').value,
    BRIGHTDATA_LOCATION: $('#r-bd-loc').value,
    BRIGHTDATA_RADIUS_KM: Number($('#r-radius').value),
    ORG_CATEGORIES: lines('#r-categories'),
    QUALIFY_THRESHOLD: Number($('#r-threshold').value),
    MIN_SALARY_USD: Number($('#r-minsalary').value),
    USE_LLM_BI: $('#r-llm-bi').checked,
    USE_LLM_LETTERS: $('#r-llm-letters').checked,
    BI_MODEL: $('#r-bi-model').value,
    LLM_MODEL: $('#r-llm-model').value,
    TITLE_BLACKLIST: lines('#r-titles-blacklist'),
    HARD_REJECT: lines('#r-hard-reject'),
  };
  $$('[data-weight]').forEach((el) => { overrides[el.dataset.weight] = Number(el.value); });
  return overrides;
}

async function startRun(e) {
  e.preventDefault();
  const btn = $('#btn-run');
  btn.disabled = true;
  try {
    await api('/api/run', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        force_resume: $('#r-force').checked,
        dry_run: $('#r-dry').checked,
        save_defaults: $('#r-save').checked,
        use_job_boards: $('#r-boards').checked,
        overrides: runOverrides(),
      }),
    });
    toast('Pipeline started — watch the console');
    $('#run-log').textContent = '';
    pollRun(true);
  } catch (err) { toast(err.message, true); }
  finally { btn.disabled = false; }
}

async function pollRun(force = false) {
  if (state.runTimer && !force) return;
  const tick = async () => {
    try {
      const s = await api('/api/run/status');
      $('#run-log').textContent = s.logs.length ? s.logs.join('\n') : 'Waiting for output…';
      $('#run-log').scrollTop = $('#run-log').scrollHeight;
      const pill = s.running ? '<span class="status-pill running">● running</span>'
        : s.last_run === 'success' ? '<span class="status-pill success">✓ success</span>'
        : s.last_run === 'failed' ? '<span class="status-pill failed">✕ failed</span>'
        : '<span class="status-pill">idle</span>';
      $('#run-status').innerHTML = pill + (s.finished ? ` <span class="muted">last run ${esc(s.finished)}</span>` : '');
      $('#run-dot').textContent = s.running ? 'running' : (s.last_run || 'idle');
      $('#run-dot').className = 'console-state' + (s.running ? ' running' : '');
      if (s.running) return true;
      clearInterval(state.runTimer); state.runTimer = null;
      if (s.last_run) {
        refreshAll();
        toast(s.last_run === 'success' ? 'Pipeline finished' : 'Pipeline failed: ' + s.error,
              s.last_run !== 'success');
      }
      return false;
    } catch (_) { return false; }
  };
  if (state.runTimer) clearInterval(state.runTimer);
  state.runTimer = setInterval(async () => { if (!(await tick())) clearInterval(state.runTimer); }, 1200);
  await tick();
}

/* ── init ────────────────────────────────────────────────── */
async function refreshAll() {
  try {
    const [stats, jobs, orgs, reports, profile, flags] = await Promise.all([
      api('/api/stats'), api('/api/jobs?status=all&sort=recent'),
      api('/api/organizations'), api('/api/reports'), api('/api/profile'), api('/api/flags'),
    ]);
    state.stats = stats;
    state.jobs = jobs.jobs;
    state.orgs = orgs;
    state.reports = reports;
    state.profile = profile;
    state.flags = flags;

    const src = $('#f-source');
    const current = src.value;
    src.innerHTML = '<option value="">All sources</option>' +
      stats.sources.map((s) => `<option value="${esc(s.name)}">${esc(s.name)} (${s.count})</option>`).join('');
    src.value = current;

    $('#foot-target').textContent = `${profile.target.region}, ${profile.target.country}`;
    renderDashboard();
    renderOrgs();
    renderReports();
    renderProfile();
    renderSetupState();
    fillSetupForm();
    renderFlags();
    fillRunForm();
    if (!state.profile.setup_complete) {
      let prompted = false;
      try { prompted = sessionStorage.getItem('js-setup-prompted') === '1'; } catch (_) { /* no storage */ }
      if (!prompted) {
        try { sessionStorage.setItem('js-setup-prompted', '1'); } catch (_) { /* no storage */ }
        switchView('setup');
      }
    }
    if (state.view === 'jobs') loadJobs();
    if (state.currentReport) openReport(state.currentReport);
  } catch (e) { toast('Could not load data: ' + e.message, true); }
}

function bindEvents() {
  setTheme(document.documentElement.dataset.theme || 'dark');
  $('#btn-theme').addEventListener('click', () => {
    setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
  });
  $('#nav').addEventListener('click', (e) => {
    const b = e.target.closest('.nav-item');
    if (b) switchView(b.dataset.view);
  });
  $$('.link-btn[data-view]').forEach((b) => b.addEventListener('click', () => switchView(b.dataset.view)));
  $('#btn-refresh').addEventListener('click', () => { refreshAll(); toast('Refreshed'); });
  $('#btn-run-top').addEventListener('click', () => switchView('run'));
  $('#btn-setup-banner').addEventListener('click', () => switchView('setup'));
  $('#setup-form').addEventListener('submit', saveProfile);
  $('#s-upload').addEventListener('click', uploadResume);
  $('#s-suggestions').addEventListener('click', (e) => {
    const b = e.target.closest('[data-skill]');
    if (!b) return;
    const field = $('#s-skills');
    const values = field.value.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
    if (!values.includes(b.dataset.skill)) values.push(b.dataset.skill);
    field.value = values.join(', ');
  });

  ['f-search', 'f-source', 'f-status', 'f-score', 'f-sort'].forEach((id) => {
    const el = $('#' + id);
    el.addEventListener(id === 'f-search' ? 'input' : 'change', () => loadJobs());
  });
  $('#btn-clear-filters').addEventListener('click', () => {
    $('#f-search').value = ''; $('#f-source').value = '';
    $('#f-status').value = 'new'; $('#f-score').value = '0'; $('#f-sort').value = 'score_desc';
    loadJobs();
  });
  $('#job-list').addEventListener('click', (e) => {
    const b = e.target.closest('[data-action]');
    if (b) markAction(b.dataset.fp, b.dataset.action);
  });

  $('#o-search').addEventListener('input', renderOrgs);
  $('#report-list').addEventListener('click', (e) => {
    const b = e.target.closest('.report-item');
    if (b) openReport(b.dataset.name);
  });
  $('#btn-copy-report').addEventListener('click', async () => {
    try { await navigator.clipboard.writeText($('#report-content').textContent); toast('Copied'); }
    catch (_) { toast('Clipboard unavailable', true); }
  });

  $('#btn-save-flags').addEventListener('click', async () => {
    try {
      await api('/api/flags', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ overrides: collectFlagOverrides() }),
      });
      toast('Flags saved as defaults');
      await refreshAll();
    } catch (e) { toast(e.message, true); }
  });
  $('#btn-reset-flags').addEventListener('click', async () => {
    try {
      await api('/api/reset-flags', { method: 'POST' });
      toast('Overrides reset — using config.py defaults');
      await refreshAll();
    } catch (e) { toast(e.message, true); }
  });

  $('#run-form').addEventListener('submit', startRun);
}

document.addEventListener('DOMContentLoaded', () => { bindEvents(); refreshAll(); pollRun(true); });
