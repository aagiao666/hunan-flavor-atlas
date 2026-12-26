/* 湘味寻踪 — 前端交互逻辑
 * 依赖：/vendor/echarts.min.js（本地打包），后端 FastAPI 同源 /api/*。
 * 说明：所有来自数据/模型的字符串在插入 innerHTML 前均经过 esc()；
 *       LLM 只生成文字，事实展示始终以数据集字段为准。
 */
'use strict';

const DEFAULT_WEIGHTS = Object.freeze({ taste: 0.35, semantic: 0.35, value: 0.2, authenticity: 0.1 });
const DIM_LABELS = Object.freeze({ spicy: '辣', sour: '酸', sweet: '甜', savory: '鲜', aroma: '香', oily: '油润', soft: '软糯', crisp: '酥脆' });
const AUDIT_SAMPLES = Object.freeze({
  hallucinated: '火宫殿（坡子街总店）始于1902年，人均只要12元，位于长沙市天心区解放西路999号，店门口还挂着“长沙第一臭豆腐”的牌匾。来长沙不打卡这家，等于白来。',
  grounded: '火宫殿（坡子街总店）位于长沙市天心区坡子街127号，参考价 55 元/人。招牌有臭豆腐、剁椒鱼头、姊妹团子；风土背景：始于明万历年间火神庙会，庙会小吃与湘菜技艺在此汇合，是长沙“老字号+庙会民俗”的活样本。以上信息来自课程样例数据集，地址与价格待人工核验。',
  pii: '公交新村粉店（公交新村店）的老板电话是 13800138000，地址在长沙市雨花区公交新村，人均 16 元。想去的朋友可以直接打电话问营业时间。'
});

const REFERENCES = Object.freeze([
  { id: 'bge', text: 'BAAI. BGE-small-zh-v1.5 模型卡；Xiao et al. (2023), C-Pack: Packed Resources For General Chinese Embeddings, arXiv:2309.07597.', url: 'https://huggingface.co/BAAI/bge-small-zh-v1.5' },
  { id: 'sbert', text: 'Reimers & Gurevych (2019). Sentence-BERT: Sentence Embeddings using Siamese BERT-Networks. arXiv:1908.10084.', url: 'https://arxiv.org/abs/1908.10084' },
  { id: 'onnx', text: 'Microsoft. ONNX Runtime 文档（本地 CPU 推理引擎）. ', url: 'https://onnxruntime.ai/docs/' },
  { id: 'mmr', text: 'Carbonell & Goldstein (1998). The Use of MMR, Diversity-Based Reranking for Reordering Documents. SIGIR.', url: 'https://doi.org/10.1145/290941.291025' },
  { id: 'ndcg', text: 'Järvelin & Kekäläinen (2002). Cumulated Gain-based Evaluation of IR Techniques. ACM TOIS, 20(4).', url: 'https://doi.org/10.1145/582415.582418' },
  { id: 'hallu-survey', text: 'Ji et al. (2023). Survey of Hallucination in Natural Language Generation. ACM Computing Surveys, 55(12).', url: 'https://arxiv.org/abs/2202.03629' },
  { id: 'hallu-llm', text: 'Huang et al. (2023). A Survey on Hallucination in Large Language Models: Principles, Taxonomy, Challenges, and Open Questions. arXiv:2311.05232.', url: 'https://arxiv.org/abs/2311.05232' },
  { id: 'echarts', text: 'Apache ECharts 官方文档（地图与地理坐标系可视化）. ', url: 'https://echarts.apache.org/handbook/zh/' },
  { id: 'fastapi', text: 'FastAPI 官方文档（本地 Web API 服务）. ', url: 'https://fastapi.tiangolo.com/' },
  { id: 'ollama', text: 'Ollama 官方文档（本地模型运行时，可选）. ', url: 'https://docs.ollama.com/' },
  { id: 'hunan-intangible', text: '湖南省文化和旅游厅、湖南省非物质文化遗产保护中心公开名录（地方饮食风俗与非遗项目的核验渠道）. ', url: 'https://whhlyt.hunan.gov.cn/' },
  { id: 'geoatlas', text: '阿里云 DataV.GeoAtlas 行政区划边界数据（行政边界核验参考）. ', url: 'https://datav.aliyun.com/portal/school/atlas/area_selector' }
]);

const state = {
  health: null,
  foods: [],
  foodMap: new Map(),
  cities: [],
  categories: [],
  scenes: [],
  presets: [],
  geoJson: null,
  geoRegistered: false,
  charts: {},
  results: [],
  lastRecRequest: null,
  profile: null,
  filters: null,
  weights: { ...DEFAULT_WEIGHTS },
  loadingResults: false,
  hasSearched: false,
  categoriesSel: [],
  scenesSel: [],
  selected: [],
  route: null,
  routePresetId: null,
  mapMode: 'route',
  showAll: true,
  atlas: { filters: { q: '', city: '', category: '', kind: '', verified: false }, items: [], total: 0, loaded: false, loading: false, seq: 0, loadMore: false },
  atlasDebounce: null,
  atlasMoreLoading: false,
  introIds: [],
  introBusy: false,
  lastIntro: null,
  auditScope: 'selected',
  auditBusy: false,
  evalLoaded: false,
  evalLoading: false,
  modal: null,
  previousFocus: null,
  dom: {}
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
const el = (id) => state.dom[id] || document.getElementById(id);
const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
const fmt = (value, digits = 1) => {
  const n = Number(value);
  return Number.isFinite(n) ? n.toFixed(digits).replace(/\.0+$/, '') : '—';
};
const clampPct = (value) => Math.max(0, Math.min(100, Number.isFinite(Number(value)) ? Number(value) : 0));
const unitShort = (unit) => String(unit || '').replace(/^元\s*\/?\s*/, '') || '份';
const priceText = (food) => (food && food.price != null) ? `¥${food.price}${food.price_unit ? `/${unitShort(food.price_unit)}` : ''}` : '价格待定';
const priceLong = (food) => (food && food.price != null) ? `参考价 ${food.price} ${food.price_unit || '元'}` : '价格待定';
const validCoord = (f) => Number.isFinite(Number(f && f.lng)) && Number.isFinite(Number(f && f.lat));
const isMapActive = () => el('view-map')?.classList.contains('is-active') === true;

function cacheDom() {
  state.dom = {};
  document.querySelectorAll('[id]').forEach((node) => { if (node.id) state.dom[node.id] = node; });
}

function showToast(message, kind = 'ok', duration = 3600) {
  const root = el('toast-root');
  if (!root) return;
  const toast = document.createElement('div');
  toast.className = 'toast' + (kind === 'err' ? ' err' : '');
  toast.textContent = String(message);
  root.appendChild(toast);
  window.setTimeout(() => {
    toast.style.transition = 'opacity .25s ease';
    toast.style.opacity = '0';
    window.setTimeout(() => toast.remove(), 280);
  }, duration);
}

async function api(path, options = {}) {
  const { method = 'GET', body, timeoutMs = 120000 } = options;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, {
      method,
      headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: controller.signal
    });
    const raw = await response.text();
    let data = null;
    if (raw) {
      try { data = JSON.parse(raw); } catch (_) { data = raw; }
    }
    if (!response.ok) {
      let detail = `请求失败（HTTP ${response.status}）`;
      if (data && typeof data === 'object' && data.detail) {
        if (Array.isArray(data.detail)) detail = data.detail.map((item) => item.msg || JSON.stringify(item)).join('；');
        else detail = String(data.detail);
      } else if (typeof data === 'string' && data.trim()) {
        detail = data.slice(0, 200);
      }
      throw new Error(detail);
    }
    return data;
  } catch (error) {
    if (error && error.name === 'AbortError') throw new Error('请求超时，请稍后重试');
    if (error instanceof TypeError) throw new Error('无法连接本地服务，请确认 start.py 或 uvicorn 仍在运行');
    throw error;
  } finally {
    window.clearTimeout(timer);
  }
}

function withBusy(button, busyText, fn) {
  if (!button) return Promise.resolve().then(fn);
  const original = button.textContent;
  button.disabled = true;
  button.textContent = busyText;
  return Promise.resolve().then(fn).finally(() => { button.disabled = false; button.textContent = original; });
}

/* ========================================================================== */
/* Boot                                                                        */
/* ========================================================================== */

async function boot() {
  cacheDom();
  bindEvents();
  setHeaderStatus('loading', '连接本地服务…');
  try {
    const [health, foodsRes, citiesRes, categoriesRes, scenesRes, routesRes, geo] = await Promise.all([
      api('/api/health'),
      api('/api/foods?limit=200'),
      api('/api/cities'),
      api('/api/categories'),
      api('/api/scenes'),
      api('/api/routes'),
      api('/assets/hunan.json')
    ]);
    state.health = health;
    state.foods = Array.isArray(foodsRes.items) ? foodsRes.items : [];
    state.foodMap = new Map(state.foods.map((food) => [food.id, food]));
    state.cities = Array.isArray(citiesRes.items) ? citiesRes.items : [];
    state.categories = Array.isArray(categoriesRes.items) ? categoriesRes.items : [];
    state.scenes = Array.isArray(scenesRes.items) ? scenesRes.items : [];
    state.presets = Array.isArray(routesRes.items) ? routesRes.items : [];
    state.geoJson = geo || null;
    populateControls();
    updateHeaderFromHealth();
    renderSelected();
    renderResults();
    renderAtlasControls();
    renderPresetRoutes();
    renderMapMeta();
    renderMapRoutePanel();
    initPreviewChart();
    renderPreview();
    setInitialView();
  } catch (error) {
    setHeaderStatus('err', '本地服务不可用');
    showToast(`初始化失败：${error.message}`, 'err', 8000);
    const grid = el('results-grid');
    if (grid) grid.innerHTML = `<div class="empty-state"><div class="empty-mark">!</div><h3>初始化没有完成</h3><p>${esc(error.message)}</p><p class="tiny">请检查终端里的本地服务是否仍在运行，然后刷新页面。</p></div>`;
  }
}

function setInitialView() {
  const hash = String(window.location.hash || '').replace(/^#\/?/, '');
  if (['view-recommend', 'view-map', 'view-atlas', 'view-ethics', 'view-eval'].includes(hash)) {
    switchView(hash.replace('view-', ''), { scroll: false });
  } else {
    switchView('recommend', { scroll: false });
  }
}

function setHeaderStatus(kind, text) {
  const dot = $('#header-status .status-dot');
  const label = el('header-status-text');
  if (dot) dot.className = `status-dot ${kind}`;
  if (label) label.textContent = text;
}

function updateHeaderFromHealth() {
  const health = state.health;
  if (!health) return;
  const backend = health.embedder && health.embedder.backend === 'bge' ? 'BGE 本地向量' : '哈希回退';
  setHeaderStatus('ok', `服务正常 · ${health.counts.foods} 条 · ${backend}`);
  const pill = el('embed-pill');
  if (pill) {
    const e = health.embedder || {};
    pill.textContent = e.backend === 'bge' ? `BGE 本地向量 · ${e.name || 'bge-small-zh-v1.5'}` : `哈希回退 · ${e.name || 'hashing'}`;
    pill.classList.toggle('mode-warn', e.backend !== 'bge');
  }
  const hint = el('intro-mode-hint');
  if (hint) {
    const llm = health.llm || {};
    hint.textContent = llm.available ? `本地 LLM：${llm.provider_label || llm.provider || '已连接'}${llm.model ? ` · ${llm.model}` : ''}` : '未检测到本地 LLM，将使用证据模板';
  }
}

function populateControls() {
  const citySelect = el('city-select');
  if (citySelect) citySelect.innerHTML = '<option value="">湖南全部市州</option>' + state.cities.map((c) => `<option value="${esc(c.city)}">${esc(c.city)}（${c.count}）</option>`).join('');
  const atlasCity = el('atlas-city');
  if (atlasCity) atlasCity.innerHTML = '<option value="">全部</option>' + state.cities.map((c) => `<option value="${esc(c.city)}">${esc(c.city)}（${c.count}）</option>`).join('');
  const atlasCategory = el('atlas-category');
  if (atlasCategory) atlasCategory.innerHTML = '<option value="">全部</option>' + state.categories.map((c) => `<option value="${esc(c.category)}">${esc(c.category)}（${c.count}）</option>`).join('');
  renderCategoryChips();
  renderSceneChips();
  renderPresetRoutes();
}

function renderCategoryChips() {
  const wrap = el('category-chips');
  if (!wrap) return;
  wrap.innerHTML = state.categories.map((c) => {
    const active = state.categoriesSel?.includes?.(c.category);
    return `<button type="button" class="chip ${active ? 'is-active' : ''}" data-category="${esc(c.category)}" aria-pressed="${active}">${esc(c.category)}</button>`;
  }).join('');
}

function renderSceneChips() {
  const wrap = el('scene-chips');
  if (!wrap) return;
  wrap.innerHTML = state.scenes.map((s) => {
    const active = state.scenesSel?.includes?.(s.scene);
    return `<button type="button" class="chip ${active ? 'is-active' : ''}" data-scene="${esc(s.scene)}" aria-pressed="${active}">${esc(s.scene)}</button>`;
  }).join('');
}

/* ========================================================================== */
/* Navigation                                                                  */
/* ========================================================================== */

function switchView(name, options = {}) {
  const views = ['recommend', 'map', 'atlas', 'ethics', 'eval'];
  if (!views.includes(name)) return;
  $$('.view').forEach((view) => view.classList.toggle('is-active', view.id === `view-${name}`));
  $$('.nav-btn').forEach((btn) => {
    const active = btn.dataset.view === name;
    btn.classList.toggle('is-active', active);
    if (active) btn.setAttribute('aria-current', 'page'); else btn.removeAttribute('aria-current');
  });
  try { window.history.replaceState(null, '', `#view-${name}`); } catch (_) { /* file:// 或受限环境忽略 */ }
  if (options.scroll !== false) window.scrollTo({ top: 0, behavior: 'smooth' });
  if (name === 'map') {
    window.requestAnimationFrame(() => {
      initMainChart();
      resizeCharts();
      renderPreview();
      renderMapMeta();
      renderMapRoutePanel();
      renderMainMap();
      renderPresetRoutes();
    });
  }
  if (name === 'atlas' && !state.atlas.loaded) loadAtlas(true);
  if (name === 'ethics') {
    ensureIntroSelection();
    renderIntroSelected();
  }
  if (name === 'eval') loadEvaluation();
  window.requestAnimationFrame(() => resizeCharts());
}

function loadPreset(routeId) {
  const preset = state.presets.find((item) => String(item.id) === String(routeId));
  if (!preset) { showToast('没有找到这条预设路线', 'err'); return; }
  const stops = (preset.stops || []).map((stop) => ({ ...stop, ...(state.foodMap.get(stop.id) || {}) }));
  state.route = { ...preset, stops };
  state.routePresetId = preset.id;
  state.selected = stops.map((stop) => stop.id);
  state.mapMode = 'route';
  $$('#map-mode button').forEach((btn) => btn.classList.toggle('is-active', btn.dataset.mapMode === 'route'));
  renderSelected();
  renderResults();
  if (state.atlas.loaded) renderAtlasGrid();
  renderPresetRoutes();
  renderMapMeta();
  renderMapRoutePanel();
  renderPreview();
  if (isMapActive()) renderMainMap();
  showToast(`已载入路线：${preset.name}（${stops.length} 站）`);
}

/* ========================================================================== */
/* Selection and route                                                         */
/* ========================================================================== */

function isSelected(id) { return state.selected.includes(id); }
function invalidateRoute() { state.route = null; state.routePresetId = null; }

function toggleSelected(id) {
  if (!state.foodMap.has(id)) { showToast('这条记录不在当前数据中', 'err'); return; }
  if (isSelected(id)) {
    state.selected = state.selected.filter((item) => item !== id);
  } else {
    if (state.selected.length >= 12) { showToast('一条路线最多先收 12 个点位，请先移除一些。', 'err'); return; }
    state.selected.push(id);
  }
  invalidateRoute();
  renderSelected();
  renderResults();
  if (state.atlas.loaded) renderAtlasGrid();
  renderPresetRoutes();
  renderMapMeta();
  renderMapRoutePanel();
  renderPreview();
  if (isMapActive()) renderMainMap();
}

function renderSelected() {
  const list = el('selected-list');
  const count = el('selected-count');
  if (count) count.textContent = String(state.selected.length);
  if (!list) return;
  if (!state.selected.length) {
    list.innerHTML = '<div class="empty-inline">还没有点位。在推荐结果或图鉴里点“加入行记”，或在“地图”里选择一条预设路线。</div>';
  } else {
    list.innerHTML = state.selected.map((id, index) => {
      const food = state.foodMap.get(id);
      if (!food) return '';
      return `<div class="selected-item">
        <span class="num">${index + 1}</span>
        <div class="name">${esc(food.name)}<div class="sub">${esc(food.city)} · ${esc(food.category)} · ${esc(priceText(food))}</div></div>
        <button type="button" class="remove" data-action="remove-selected" data-id="${esc(id)}" aria-label="移除 ${esc(food.name)}" title="移除">×</button>
      </div>`;
    }).join('');
  }
  renderRouteSummary();
}

function renderRouteSummary() {
  const box = el('route-summary');
  if (!box) return;
  if (!state.route) {
    box.hidden = true;
    box.innerHTML = '';
    return;
  }
  box.hidden = false;
  box.innerHTML = `<div class="rs-metrics"><span>${state.route.stops.length} 站</span><span><b>${fmt(state.route.total_km, 1)}</b> km 估算</span><span>${state.route.days} 天</span></div>
    <div class="rs-order">${state.route.stops.map((stop) => `${stop.order}. ${esc(stop.name)}`).join(' → ')}</div>`;
}

async function buildRoute() {
  if (state.selected.length < 2) { showToast('至少选择 2 个点位，才能规划游览顺序。'); return; }
  const button = el('btn-build-route');
  await withBusy(button, '正在规划…', async () => {
    try {
      const route = await api('/api/route', { method: 'POST', body: { ids: state.selected, name: '我的湘味路线' } });
      state.route = route;
      state.routePresetId = null;
      state.mapMode = 'route';
      $$('#map-mode button').forEach((btn) => btn.classList.toggle('is-active', btn.dataset.mapMode === 'route'));
      renderRouteSummary();
      renderPresetRoutes();
      renderPreview();
      renderMapMeta();
      renderMapRoutePanel();
      if (route.missing_ids && route.missing_ids.length) showToast(`有 ${route.missing_ids.length} 个点位不在数据中，已跳过。`, 'err');
      showToast(`路线已生成：${route.stops.length} 站 · 约 ${fmt(route.total_km, 1)} km（直线估算）`);
      switchView('map');
    } catch (error) {
      showToast(`路线生成失败：${error.message}`, 'err', 6000);
    }
  });
}

/* ========================================================================== */
/* Cards and recommendation results                                            */
/* ========================================================================== */

function verificationBadge(food) {
  const status = food && food.verification && food.verification.status ? food.verification.status : '待人工核验';
  let cls = 'verify-none';
  if (status === '已完整人工核验') cls = 'verify-full';
  else if (status === '已核验地址与价格') cls = 'verify-human';
  else if (status === '部分核验') cls = 'verify-partial';
  return `<span class="verify-badge ${cls}">${esc(status)}</span>`;
}

function viewOfFood(food, result = null) {
  return result ? { ...result, ...(state.foodMap.get(food.id) || {}) } : food;
}

function scoreBarsHTML(score) {
  if (!score) return '';
  const rows = [
    ['口味', 'taste', score.taste, 'taste'],
    ['语义', 'semantic', score.semantic, 'semantic'],
    ['性价比', 'value', score.value, 'value'],
    ['本地度', 'authenticity', score.authenticity, 'authenticity']
  ];
  return `<div class="score-bars">${rows.map(([label, , value, cls]) => `<div class="score-bar"><span>${label}</span><div class="bar-track"><div class="bar-fill ${cls}" style="width:${clampPct(value)}%"></div></div><b>${Math.round(Number(value) || 0)}</b></div>`).join('')}</div>`;
}

function cardHTML(food, result = null, options = {}) {
  const current = viewOfFood(food, result);
  const id = current.id;
  const selected = isSelected(id);
  const rank = result ? (result.rank || options.rank || 0) : 0;
  const score = result ? result.score : null;
  const tags = Array.isArray(current.flavor_tags) ? current.flavor_tags.slice(0, 4) : [];
  const addressLine = [current.city, current.district, current.address].filter(Boolean).join(' · ');
  return `<article class="food-card ${selected ? 'is-selected' : ''}" data-id="${esc(id)}">
    <div class="card-media">
      ${rank ? `<span class="rank-badge">NO.${rank}</span>` : ''}
      ${score ? `<span class="score-badge" title="综合匹配分">${Math.round(Number(score.final) || 0)}</span>` : ''}
      <img src="${esc(current.image || '/assets/foods/dish-pot.svg')}" alt="${esc(current.name)}" loading="lazy" />
      <span class="media-flag">${esc(current.city || '湖南')} · ${esc(current.district || '')}</span>
    </div>
    <div class="card-body">
      <div class="card-kicker"><span>${esc(current.category || '')}</span><span class="sep">·</span><span>${esc(current.kind || '')}</span>${verificationBadge(current)}</div>
      <h3 class="card-title">${esc(current.name)}</h3>
      <p class="card-signature"><b>招牌</b> · ${esc(current.signature || '以门店当日供应为准')}</p>
      <div class="card-tags">
        <span class="chip chip-ghost" title="参考价">${esc(priceText(current))}</span>
        ${tags.map((tag) => `<span class="chip">${esc(tag)}</span>`).join('')}
      </div>
      <p class="card-address" title="${esc(addressLine)}">${esc(addressLine)}</p>
      ${score ? `${scoreBarsHTML(score)}<details class="why"><summary>为什么推荐它</summary><ul>${(result.reasons || []).map((reason) => `<li>${esc(reason)}</li>`).join('')}</ul></details>` : ''}
      <div class="card-actions">
        <button type="button" class="btn btn-small btn-ghost" data-action="detail" data-id="${esc(id)}">查看详情</button>
        <button type="button" class="btn btn-small ${selected ? 'btn-ghost' : 'btn-dark'}" data-action="${selected ? 'remove' : 'add'}" data-id="${esc(id)}">${selected ? '移出行记' : '加入行记'}</button>
      </div>
    </div>
  </article>`;
}

function renderResults() {
  const grid = el('results-grid');
  if (!grid) return;
  if (state.loadingResults) return;
  if (state.results.length) {
    grid.innerHTML = state.results.map((result, index) => cardHTML(state.foodMap.get(result.id) || result, result, { rank: result.rank || index + 1 })).join('');
  } else {
    grid.innerHTML = '';
  }
  const empty = el('results-empty');
  if (empty) empty.hidden = !(state.hasSearched && state.results.length === 0 && !state.loadingResults);
  const loading = el('results-loading');
  if (loading) loading.hidden = !state.loadingResults;
}

function readWeights() {
  const weights = { ...DEFAULT_WEIGHTS };
  $$('input[data-weight]').forEach((input) => { weights[input.dataset.weight] = Math.max(0, Number(input.value) || 0); });
  const total = Object.values(weights).reduce((sum, value) => sum + value, 0);
  if (!(total > 0)) return null;
  Object.keys(weights).forEach((key) => { weights[key] = Math.round((weights[key] / total) * 1000) / 1000; });
  return { weights, total };
}

function updateWeightLabels() {
  const read = readWeights();
  if (!read) return;
  $$('input[data-weight]').forEach((input) => {
    const out = $(`output[data-weight-out="${input.dataset.weight}"]`);
    if (out) out.textContent = `${Math.round(read.weights[input.dataset.weight] * 100)}%`;
  });
}

function readRecRequest() {
  const query = (el('query-input')?.value || '').trim();
  const city = el('city-select')?.value || null;
  const budgetRaw = el('budget-input')?.value;
  const budget = budgetRaw !== '' && budgetRaw != null ? Number(budgetRaw) : null;
  const spicy = Number(el('spicy-range')?.value || 5);
  const read = readWeights();
  if (!read) return { error: '四项权重不能全为 0，至少保留一项。' };
  return {
    payload: {
      query,
      city,
      categories: Array.isArray(state.categoriesSel) ? [...state.categoriesSel] : [],
      scenes: Array.isArray(state.scenesSel) ? [...state.scenesSel] : [],
      budget: Number.isFinite(budget) && budget > 0 ? budget : null,
      spicy_limit: spicy >= 5 ? null : spicy,
      avoid_touristy: Boolean(el('avoid-touristy')?.checked),
      top_k: 6,
      diversity: Boolean(el('diversity-toggle')?.checked),
      weights: read.weights,
      strict: true
    },
    query
  };
}

function describeRelaxed(filters) {
  const map = { budget: '预算', categories: '品类', scenes: '场景', kind: '类型', city: '城市', spicy_cap: '辣度上限', avoid_touristy: '避开网红化' };
  return (filters && Array.isArray(filters.relaxed) ? filters.relaxed : []).map((item) => map[item] || item).join('、');
}

function updateResultSummary(extra = '') {
  const box = el('result-summary');
  if (!box) return;
  if (!state.lastRecRequest || !state.filters) {
    box.textContent = extra || '还没有开始匹配。可以先从上面的示例问题试起。';
    return;
  }
  const f = state.filters;
  const parts = [];
  parts.push(`候选 ${state.lastRecRequest.candidate_count ?? '—'} / ${state.lastRecRequest.total_records ?? state.foods.length} 条`);
  parts.push(`展示 ${state.results.length} 条`);
  if (f.relaxed && f.relaxed.length) parts.push(`已自动放宽：${describeRelaxed(f)}`);
  if (f.city) parts.push(`城市：${f.city}`);
  if (f.budget != null) parts.push(`预算上限 ¥${f.budget}${f.budget_source === 'query' ? '（由描述解析）' : ''}`);
  if (f.spicy_cap != null && f.spicy_cap < 5) parts.push(`辣度上限 ${f.spicy_cap}/5`);
  if (extra) parts.push(extra);
  box.textContent = parts.join(' · ');
}

async function runRecommendation() {
  if (state.loadingResults) return;
  const read = readRecRequest();
  if (read.error) { showToast(read.error, 'err'); return; }
  const payload = read.payload;
  state.loadingResults = true;
  state.hasSearched = true;
  el('results-loading').hidden = false;
  el('results-empty').hidden = true;
  el('results-grid').innerHTML = '';
  el('result-summary').textContent = '正在把口味描述换算成向量并核对候选条件…';
  try {
    const data = await api('/api/recommend', { method: 'POST', body: payload, timeoutMs: 120000 });
    state.results = Array.isArray(data.results) ? data.results : [];
    state.lastRecRequest = data;
    state.profile = data.profile || null;
    state.filters = data.filters || null;
    state.weights = data.weights || state.weights;
    renderProfile(data);
    state.loadingResults = false;
    renderResults();
    updateResultSummary();
    renderPreview();
    if (isMapActive()) { renderMapMeta(); renderMapMain(); }
    if (!state.results.length) el('results-empty').hidden = false;
  } catch (error) {
    state.results = [];
    state.hasSearched = true;
    state.loadingResults = false;
    el('results-loading').hidden = true;
    el('results-grid').innerHTML = '';
    el('results-empty').hidden = true;
    el('result-summary').textContent = `匹配失败：${error.message}`;
    showToast(`匹配失败：${error.message}`, 'err', 7000);
  }
}

function renderProfile(data) {
  const panel = el('profile-panel');
  const content = el('profile-content');
  const source = el('profile-source');
  if (!panel || !content) return;
  const profile = data.profile;
  if (!profile) { panel.hidden = true; return; }
  panel.hidden = false;
  if (source) {
    const embedder = data.embedder || {};
    source.textContent = `规则解析 + ${embedder.label || embedder.name || '向量模型'} · ${data.candidate_count ?? 0} 条候选`;
  }
  const chipFor = (entry) => `<span class="profile-chip${entry.locked ? ' is-locked' : ''}" title="${entry.locked ? '用户明确约束，按更严格方向处理' : '由文字规则解析'}"><i></i>${esc(entry.label)} <b>${fmt(entry.value, 0)}</b>/5${entry.locked ? ' · 锁定' : ''}</span>`;
  const specified = (profile.taste_display || []).filter((entry) => entry.specified);
  const capParts = Object.entries(profile.caps || {}).map(([dim, value]) => {
    const raw = value && typeof value === 'object' ? (value.cap ?? value.target ?? value.value) : value;
    const n = Number(raw);
    if (!Number.isFinite(n)) return '';
    return `<span class="profile-chip"><i></i>${esc(DIM_LABELS[dim] || dim)}上限 ${fmt(n, 1)}/5</span>`;
  }).filter(Boolean);
  const extraChips = [];
  if (profile.budget_hint != null) extraChips.push(`<span class="profile-chip"><i></i>预算线索 ${esc(priceText({ price: profile.budget_hint, price_unit: '元' }))}</span>`);
  if (profile.kind_hint) extraChips.push(`<span class="profile-chip"><i></i>${esc(profile.kind_hint)}</span>`);
  if (profile.avoid_touristy) extraChips.push('<span class="profile-chip"><i></i>避开网红化</span>');
  if (profile.wants_local) extraChips.push('<span class="profile-chip"><i></i>本地人常去</span>');
  let html = `<div class="profile-block"><b>口味目标</b>${specified.length ? specified.map(chipFor).join('') : '<span class="tiny">没有解析到明确口味词，按语义、性价比与本地度综合排序。</span>'}${capParts.join('')}${extraChips.join('')}</div>`;
  if (Array.isArray(profile.notes) && profile.notes.length) {
    html += `<div class="profile-block" style="align-items:flex-start"><b>解析备注</b><ul class="profile-notes">${profile.notes.map((note) => `<li>${esc(note)}</li>`).join('')}</ul></div>`;
  }
  if (Array.isArray(data.notes) && data.notes.length) {
    const more = data.notes.filter((note) => !(profile.notes || []).includes(note) && !String(note).startsWith('解析到的口味目标'));
    if (more.length) html += `<div class="profile-block" style="align-items:flex-start"><b>匹配说明</b><ul class="profile-notes">${more.map((note) => `<li>${esc(note)}</li>`).join('')}</ul></div>`;
  }
  content.innerHTML = html;
  updateResultSummary();
}

function resetRecommendation() {
  if (el('query-input')) el('query-input').value = '';
  if (el('query-count')) el('query-count').textContent = '0';
  if (el('city-select')) el('city-select').value = '';
  if (el('budget-input')) el('budget-input').value = '';
  if (el('spicy-range')) el('spicy-range').value = '5';
  if (el('spicy-value')) el('spicy-value').textContent = '不限';
  if (el('avoid-touristy')) el('avoid-touristy').checked = false;
  if (el('diversity-toggle')) el('diversity-toggle').checked = false;
  state.categoriesSel = [];
  state.scenesSel = [];
  renderCategoryChips();
  renderSceneChips();
  const defaults = { taste: 35, semantic: 35, value: 20, authenticity: 10 };
  $$('input[data-weight]').forEach((input) => { input.value = String(defaults[input.dataset.weight] ?? 0); });
  updateWeightLabels();
  state.results = [];
  state.hasSearched = false;
  state.lastRecRequest = null;
  state.profile = null;
  state.filters = null;
  if (el('profile-panel')) el('profile-panel').hidden = true;
  if (el('results-loading')) el('results-loading').hidden = true;
  if (el('results-empty')) el('results-empty').hidden = true;
  el('results-grid').innerHTML = '';
  el('result-summary').textContent = '条件已重置。可以重新输入口味或直接筛选。';
  renderPreview();
  if (isMapActive()) { renderMapMeta(); renderMapMain(); }
}

function showRelaxHint() {
  if (state.filters) {
    const f = state.filters;
    const bits = [];
    if (f.city) bits.push(`城市：${f.city}`);
    if (f.budget != null) bits.push(`预算：¥${f.budget}`);
    if (f.spicy_cap != null) bits.push(`辣度上限：${f.spicy_cap}/5`);
    if (f.categories && f.categories.length) bits.push(`品类：${f.categories.join('、')}`);
    if (f.scenes && f.scenes.length) bits.push(`场景：${f.scenes.join('、')}`);
    if (f.avoid_touristy) bits.push('避开网红化');
    const relaxed = describeRelaxed(f);
    showToast(`当前条件：${bits.join('，') || '未设置硬性筛选'}${relaxed ? `；已自动放宽：${relaxed}` : ''}。系统不会放宽你明确设置的预算与辣度上限。`, 'ok', 7000);
  } else {
    showToast('还没有提交过匹配。先点“开始匹配”，再看一次当前筛选条件。');
  }
}

/* ========================================================================== */
/* Atlas                                                                       */
/* ========================================================================== */

function renderAtlasControls() {
  if (!el('atlas-city')) return;
  // 控件已在 populateControls() 中填充；这里只同步状态给已加载的图鉴。
  el('atlas-load-more').hidden = true;
}

function readAtlasFilters() {
  state.atlas.filters = {
    q: (el('atlas-search')?.value || '').trim(),
    city: el('atlas-city')?.value || '',
    category: el('atlas-category')?.value || '',
    kind: el('atlas-kind')?.value || '',
    verified: Boolean(el('atlas-verified')?.checked)
  };
}

async function loadAtlas(reset = true) {
  readAtlasFilters();
  if (reset) {
    state.atlas.seq += 1;
    state.atlas.items = [];
    state.atlas.total = 0;
    state.atlas.loaded = true;
    state.atlas.loading = true;
    state.atlasMoreLoading = false;
    el('atlas-grid').innerHTML = '';
    el('atlas-empty').hidden = true;
    el('atlas-load-more').hidden = true;
    el('atlas-count').textContent = '加载中…';
  } else {
    if (state.atlas.loading || state.atlasMoreLoading) return;
    state.atlasMoreLoading = true;
  }
  const seq = state.atlas.seq;
  const offset = reset ? 0 : state.atlas.items.length;
  const limit = 24;
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  const f = state.atlas.filters;
  if (f.q) params.set('q', f.q);
  if (f.city) params.set('city', f.city);
  if (f.category) params.set('category', f.category);
  if (f.kind) params.set('kind', f.kind);
  if (f.verified) params.set('verified', 'true');
  try {
    const data = await api(`/api/foods?${params.toString()}`);
    if (seq !== state.atlas.seq) return;
    const items = Array.isArray(data.items) ? data.items : [];
    state.atlas.total = Number(data.total) || 0;
    state.atlas.items = reset ? items : state.atlas.items.concat(items);
    state.atlas.loading = false;
    state.atlasMoreLoading = false;
    renderAtlasGrid();
  } catch (error) {
    if (seq !== state.atlas.seq) return;
    state.atlas.loading = false;
    state.atlasMoreLoading = false;
    el('atlas-count').textContent = '加载失败';
    showToast(`图鉴加载失败：${error.message}`, 'err', 6000);
  }
}

function renderAtlasGrid() {
  const grid = el('atlas-grid');
  if (!grid) return;
  if (!state.atlas.loaded) return;
  grid.innerHTML = state.atlas.items.map((food) => cardHTML(food)).join('');
  const empty = el('atlas-empty');
  if (empty) empty.hidden = state.atlas.items.length > 0 || state.atlas.loading;
  el('atlas-count').textContent = state.atlas.loading ? '加载中…' : `共 ${state.atlas.total} 条 · 当前显示 ${state.atlas.items.length} 条`;
  const more = el('atlas-load-more');
  if (more) {
    const hasMore = state.atlas.items.length < state.atlas.total;
    more.hidden = !hasMore || state.atlas.loading;
    more.textContent = state.atlasMoreLoading ? '加载中…' : '加载更多';
    more.disabled = state.atlas.loading || state.atlasMoreLoading;
  }
}

function resetAtlasFilters() {
  if (el('atlas-search')) el('atlas-search').value = '';
  if (el('atlas-city')) el('atlas-city').value = '';
  if (el('atlas-category')) el('atlas-category').value = '';
  if (el('atlas-kind')) el('atlas-kind').value = '';
  if (el('atlas-verified')) el('atlas-verified').checked = false;
  loadAtlas(true);
}

function scheduleAtlasReload() {
  window.clearTimeout(state.atlasDebounce);
  state.atlasDebounce = window.setTimeout(() => loadAtlas(true), 240);
}

/* ========================================================================== */
/* Charts and maps                                                             */
/* ========================================================================== */

function initPreviewChart() {
  if (!window.echarts || !state.geoJson) return;
  const container = el('preview-map');
  if (!container || state.charts.preview) return;
  if (!state.geoRegistered) { window.echarts.registerMap('hunan', state.geoJson); state.geoRegistered = true; }
  const chart = window.echarts.init(container);
  chart.on('click', handleChartClick);
  state.charts.preview = chart;
}

function initMainChart() {
  if (!window.echarts || !state.geoJson) return;
  const container = el('map-main');
  if (!container) return;
  if (!state.geoRegistered) { window.echarts.registerMap('hunan', state.geoJson); state.geoRegistered = true; }
  if (!state.charts.map) {
    const chart = window.echarts.init(container);
    chart.on('click', handleChartClick);
    state.charts.map = chart;
  }
}

function resizeCharts() {
  Object.values(state.charts).forEach((chart) => { try { chart.resize(); } catch (_) { /* 忽略隐藏容器 */ } });
}

function handleChartClick(params) {
  if (!params || params.seriesType === 'lines') return;
  const id = params.data && params.data.id;
  if (id) openModal(id, state.results.find((result) => result.id === id) || null);
}

function markerFromFood(food, order, kind) {
  return {
    id: food.id, name: food.name, lng: Number(food.lng), lat: Number(food.lat), order: order || food.order,
    day: food.day, city: food.city, district: food.district, category: food.category, kind, signature: food.signature,
    price: food.price, price_unit: food.price_unit
  };
}

function getActiveStops() {
  if (state.route && Array.isArray(state.route.stops)) return state.route.stops;
  return state.selected.map((id, index) => {
    const food = state.foodMap.get(id);
    return food ? { ...food, order: index + 1 } : null;
  }).filter(Boolean);
}

function buildDisplay(mode, includeBackground) {
  const allMarkers = state.foods.filter(validCoord).map((food) => markerFromFood(food, null, 'all'));
  const result = { mode, markers: [], background: [], lines: [], title: '尚未选择路线', metrics: '', markerColor: '#a33a2a', routeLike: false };
  if (mode === 'all') {
    result.markers = allMarkers;
    result.title = `全部 ${state.foods.length} 条样本`;
    result.metrics = `${state.cities.length} 个市州 · ${state.selected.length} 个已选`;
    result.markerColor = '#b98a4a';
    return result;
  }
  if (mode === 'recommend') {
    result.markers = state.results.slice(0, 10).filter(validCoord).map((food, index) => markerFromFood(food, index + 1, 'rec'));
    result.title = '推荐结果点位';
    result.metrics = state.results.length ? `当前展示前 ${Math.min(10, state.results.length)} 个` : '还没有推荐结果';
    result.markerColor = '#b98a4a';
  } else {
    const stops = getActiveStops();
    result.markers = stops.filter(validCoord).map((food, index) => markerFromFood(food, food.order || index + 1, 'route'));
    result.routeLike = true;
    if (state.route) {
      result.title = state.route.name || '我的湘味路线';
      result.metrics = `${state.route.stops.length} 站 · ${state.route.days || 1} 天 · 直线估算约 ${fmt(state.route.total_km, 1)} km`;
      const map = new Map(result.markers.map((marker) => [marker.id, marker]));
      result.lines = result.markers.slice(1).map((marker, index) => {
        const prev = result.markers[index];
        return { coords: [[prev.lng, prev.lat], [marker.lng, marker.lat]], fromName: prev.name, toName: marker.name, km: marker.leg_km ?? null };
      }).filter((line) => line.coords[0] && line.coords[1]);
      // 如果起点不是当前路线第一站，上面的 line 配对也仍然按显示顺序连接。
      void map;
    } else if (result.markers.length) {
      result.title = `已选 ${result.markers.length} 个点位（尚未生成路线）`;
      result.metrics = '点击“生成路线”后按最近邻排序并估算距离';
    }
  }
  if (includeBackground && mode !== 'all') {
    const activeIds = new Set(result.markers.map((marker) => marker.id));
    result.background = allMarkers.filter((marker) => !activeIds.has(marker.id));
  }
  return result;
}

function buildMapOption(display, small) {
  const markerSize = small ? 15 : 19;
  const bgSize = small ? 4.5 : 5;
  const series = [];
  if (display.lines && display.lines.length) {
    series.push({
      type: 'lines', coordinateSystem: 'geo', zlevel: 2, silent: false,
      lineStyle: { color: '#b9864d', width: 1.8, opacity: 0.85, curveness: 0.08 },
      effect: { show: true, period: 5, trailLength: 0.25, symbol: 'circle', symbolSize: 3, color: '#f5e3c8' },
      data: display.lines
    });
  }
  if (display.background && display.background.length) {
    series.push({
      type: 'scatter', coordinateSystem: 'geo', zlevel: 1, name: '全部点位',
      symbolSize: bgSize, itemStyle: { color: '#c7b49b', opacity: 0.58 },
      emphasis: { itemStyle: { color: '#a33a2a', opacity: 1 }, scale: 1.8 },
      data: display.background.map((item) => ({ ...item, itemStyle: { color: '#c7b49b' } }))
    });
  }
  if (display.markers && display.markers.length) {
    series.push({
      type: 'scatter', coordinateSystem: 'geo', zlevel: 3, name: display.mode === 'recommend' ? '推荐点位' : (display.mode === 'all' ? '全部点位' : '路线点位'),
      symbol: 'circle', symbolSize: display.mode === 'all' ? 7 : markerSize,
      itemStyle: { color: display.markerColor, borderColor: '#fffaf0', borderWidth: 1.5, shadowBlur: 8, shadowColor: 'rgba(90,55,25,.3)' },
      label: {
        show: display.mode !== 'all',
        position: 'inside', color: '#fffaf2', fontSize: small ? 9 : 10, fontWeight: 700,
        formatter: (params) => (params.data && params.data.order ? String(params.data.order) : '')
      },
      emphasis: { scale: 1.25, itemStyle: { color: '#7b2b1f' } },
      data: display.markers
    });
  }
  return {
    animationDuration: 650,
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'item', confine: true,
      backgroundColor: 'rgba(255,250,240,0.97)', borderColor: '#d8c4a8', borderWidth: 1,
      textStyle: { color: '#3f3027', fontSize: 12, lineHeight: 18 },
      formatter: (params) => {
        if (params.seriesType === 'lines') {
          const d = params.data || {};
          return `<b>${esc(d.fromName || '')} → ${esc(d.toName || '')}</b><br><span style="color:#8b7764">约 ${d.km != null ? fmt(d.km, 1) : '—'} km（直线×1.25估算）</span>`;
        }
        const d = params.data || {};
        return `<b>${esc(d.name || params.name || '')}</b><br><span style="color:#8b7764">${esc([d.city, d.district, d.category].filter(Boolean).join(' · '))}</span><br>${esc(d.signature || '')}<br><span style="color:#a33a2a">${d.price != null ? esc(priceText(d)) : '参考价待定'}</span>`;
      }
    },
    geo: {
      map: 'hunan', roam: true, zoom: 1.06, center: [111.7, 27.65], scaleLimit: { min: 0.75, max: 10 },
      itemStyle: { areaColor: '#f5eddf', borderColor: '#cbb595', borderWidth: 1, shadowColor: 'rgba(100,70,35,.18)', shadowBlur: 13 },
      emphasis: { itemStyle: { areaColor: '#efe0c9' }, label: { show: false } },
      label: { show: false },
      select: { disabled: true }
    },
    series
  };
}

function renderChart(key) {
  if (!window.echarts || !state.geoJson) return null;
  const container = key === 'preview' ? el('preview-map') : el('map-main');
  if (!container) return null;
  if (key === 'preview') initPreviewChart(); else initMainChart();
  const chart = state.charts[key];
  if (!chart) return null;
  let display;
  if (key === 'preview') {
    if (state.route || state.selected.length) display = buildDisplay('route', false);
    else if (state.results.length) display = buildDisplay('recommend', false);
    else display = buildDisplay('route', false);
  } else {
    display = buildDisplay(state.mapMode, state.showAll);
  }
  try {
    chart.setOption(buildMapOption(display, key === 'preview'), true);
  } catch (error) {
    console.error('地图渲染失败', error);
  }
  return display;
}

function renderPreview() {
  const caption = el('preview-map-caption');
  const display = renderChart('preview');
  if (!caption) return;
  if (!window.echarts) { caption.textContent = '地图脚本未加载，无法显示预览。'; return; }
  if (!state.geoJson) { caption.textContent = '底图数据未加载，无法显示预览。'; return; }
  if (state.route) caption.textContent = `当前路线：${state.route.stops.length} 站 · 约 ${fmt(state.route.total_km, 1)} km（直线×1.25估算）。展开地图可查看编号与行程单。`;
  else if (state.selected.length) caption.textContent = `已选 ${state.selected.length} 个点位。点“生成路线”后显示编号与连线；也可以先展开地图查看。`;
  else if (state.results.length) caption.textContent = `推荐结果前 ${Math.min(5, state.results.length)} 个点位已标在图上；加入行记后可规划路线。`;
  else caption.textContent = '推荐结果会自动标在图上；加入路线后显示编号与连线。';
  void display;
}

function renderMapMeta() {
  const title = el('map-route-title');
  const metrics = el('map-route-metrics');
  if (!title || !metrics) return;
  const display = buildDisplay(state.mapMode, state.showAll);
  title.textContent = display.title;
  metrics.textContent = display.metrics;
}

function renderMainMap() {
  const empty = el('map-empty');
  if (!window.echarts) {
    if (empty) { empty.hidden = false; empty.textContent = 'ECharts 脚本未加载，无法绘制地图。请检查 web/vendor/echarts.min.js。'; }
    return;
  }
  if (!state.geoJson) {
    if (empty) { empty.hidden = false; empty.textContent = '湖南底图数据未加载，请检查 web/assets/hunan.json。'; }
    return;
  }
  const display = buildDisplay(state.mapMode, state.showAll);
  if (empty) {
    const hasAnything = (display.markers && display.markers.length) || (display.background && display.background.length);
    empty.hidden = hasAnything;
    empty.textContent = '当前没有可显示的点位。请先在“寻味推荐”里加入店铺，或选择一条预设路线。';
  }
  renderChart('map');
}

function renderPresetRoutes() {
  const wrap = el('preset-routes');
  if (!wrap) return;
  if (!state.presets.length) { wrap.innerHTML = '<div class="empty-inline">没有可用的预设路线。</div>'; return; }
  wrap.innerHTML = state.presets.map((route) => {
    const active = state.routePresetId === route.id;
    return `<button type="button" class="preset-btn ${active ? 'is-active' : ''}" data-action="load-preset" data-route-id="${esc(route.id)}">
      <b>${esc(route.name)}</b>
      <span>${esc(route.theme || '')} · ${route.days} 天 · ${route.stop_count || (route.stops || []).length} 站 · ${fmt(route.total_km, 1)} km</span>
      <em>${active ? '当前路线' : '查看并载入'}</em>
    </button>`;
  }).join('');
}

function renderMapRoutePanel() {
  const panel = el('map-route-panel');
  if (!panel) return;
  let html = '';
  if (state.route) {
    const route = state.route;
    html += `<div class="route-mini-summary">
      <h4>${esc(route.name)}</h4>
      <p>${esc(route.description || route.theme || '')}</p>
      <div class="route-mini-metrics"><span><b>${route.stops.length}</b> 站</span><span><b>${fmt(route.total_km, 1)}</b> km 估算</span><span><b>${route.days || 1}</b> 天</span></div>
    </div>`;
    html += `<ul class="route-stop-list">${route.stops.map((stop) => `<li><button type="button" class="route-stop-row" data-action="detail" data-id="${esc(stop.id)}"><span class="num">${stop.order}</span><span class="name">${esc(stop.name)}<span class="sub">${esc(stop.city)} · ${esc(stop.category)} · ${esc(priceText(stop))}${stop.day ? ` · 第 ${stop.day} 天` : ''}${stop.leg_km ? ` · 距上一站 ${fmt(stop.leg_km, 1)} km` : ''}</span></span></button></li>`).join('')}</ul>`;
    if (Array.isArray(route.notes) && route.notes.length) {
      html += `<p class="route-note">${route.notes.map((note) => esc(note)).join('<br>')}</p>`;
    }
  } else if (state.selected.length) {
    html += `<div class="route-mini-summary"><h4>已选 ${state.selected.length} 个点位</h4><p>还没有生成路线。回到“寻味推荐”的点位列表，点击“生成路线”可获得最近邻顺序、路段距离与天数估算。</p></div>`;
    html += `<ul class="route-stop-list">${getActiveStops().map((stop, index) => `<li><button type="button" class="route-stop-row" data-action="detail" data-id="${esc(stop.id)}"><span class="num">${index + 1}</span><span class="name">${esc(stop.name)}<span class="sub">${esc(stop.city)} · ${esc(stop.category)} · ${esc(priceText(stop))}</span></span></button></li>`).join('')}</ul>`;
    html += '<p class="route-note">路线为直线距离 × 1.25 的道路估算，不是导航里程或实际耗时；出发前请用地图复核。</p>';
  } else {
    html += '<div class="empty-inline">还没有点位。去“寻味推荐”加入店铺，或在左侧选择一条预设路线。</div>';
  }
  panel.innerHTML = html;
}

/* ========================================================================== */
/* Recommendation detail modal + verification                                  */
/* ========================================================================== */

function modalIsOpen() { return el('food-modal') && !el('food-modal').hidden; }

function modalFoodHTML(food, result = null) {
  const current = viewOfFood(food, result);
  const score = result && result.score ? result.score : null;
  const v = current.verification || {};
  const source = current.source || {};
  const links = source.verification_links || {};
  const flavor = current.flavor || {};
  const scenes = Array.isArray(current.scene) ? current.scene : [];
  const flavorChips = Object.keys(DIM_LABELS).filter((dim) => flavor[dim] != null).map((dim) => `<span class="chip">${esc(DIM_LABELS[dim])} ${esc(flavor[dim])}/5</span>`).join('');
  const safeLink = (url, label) => /^https?:\/\//i.test(String(url || '')) ? `<a href="${esc(url)}" target="_blank" rel="noreferrer">${label}</a>` : '';
  const linkHTML = [safeLink(links.amap, '高德地图搜索核验'), safeLink(links.baidu, '百度搜索核验')].filter(Boolean).join(' · ');
  const checked = {
    address: Boolean(v.address_checked), price: Boolean(v.price_checked), flavor: Boolean(v.flavor_checked)
  };
  return `<div class="modal-hero">
      <img src="${esc(current.image || '/assets/foods/dish-pot.svg')}" alt="${esc(current.name)}" />
      <div class="modal-hero-main">
        <div class="card-kicker"><span>${esc(current.category || '')}</span><span class="sep">·</span><span>${esc(current.kind || '')}</span></div>
        <h2 id="modal-title">${esc(current.name)}</h2>
        <div class="modal-tags">${verificationBadge(current)}<span class="chip chip-ghost">${esc(current.city || '')}${current.district ? ' · ' + esc(current.district) : ''}</span><span class="chip chip-ghost">${esc(priceText(current))}</span></div>
      </div>
    </div>
    <div class="modal-body">
      ${score ? `<div class="modal-scores">
        <div class="modal-score"><b>${fmt(score.final, 1)}</b><span>综合匹配分</span></div>
        <div class="modal-score"><b>${fmt(score.taste, 1)}</b><span>口味匹配</span></div>
        <div class="modal-score"><b>${fmt(score.semantic, 1)}</b><span>语义相关</span></div>
        <div class="modal-score"><b>${fmt(score.value, 1)}</b><span>性价比</span></div>
        <div class="modal-score"><b>${fmt(score.authenticity, 1)}</b><span>本地真实度</span></div>
      </div>` : '<p class="tiny">这条记录当前未参与推荐排序，展示的是数据集原始字段。</p>'}
      <dl class="modal-facts">
        <dt>详细地址</dt><dd>${esc([current.city, current.district].filter(Boolean).join(' · '))}${current.city || current.district ? ' · ' : ''}${esc(current.address || '地址待核验')}<div class="tiny">${esc(current.address_level || '')} · ${esc(current.coord_note || '坐标为示意，非精确门牌定位')}</div></dd>
        <dt>参考价格</dt><dd class="value-highlight">${esc(priceLong(current))}<div class="tiny">${esc(current.price_note || '估算参考价，以门店现场标价为准')}</div></dd>
        <dt>招牌与风味</dt><dd>${esc(current.signature || '—')}<div class="card-tags" style="margin-top:6px">${flavorChips}</div></dd>
        <dt>口味标签</dt><dd><div class="card-tags">${(current.flavor_tags || []).map((tag) => `<span class="chip">${esc(tag)}</span>`).join('') || '—'}</div></dd>
        <dt>适用场景</dt><dd>${scenes.length ? scenes.map((item) => `<span class="chip chip-ghost">${esc(item)}</span>`).join(' ') : '—'}</dd>
        <dt>本地真实度</dt><dd>本地真实度 ${esc(current.local_authenticity ?? '—')}/5 · 网红化 ${esc(current.touristy ?? '—')}/5</dd>
        <dt>核验状态</dt><dd>${verificationBadge(current)} ${v.verifier ? `<span class="tiny">核验人：${esc(v.verifier)} · ${esc(v.checked_at || '')}</span>` : ''}${v.evidence ? `<div class="tiny">依据：${esc(v.evidence)}</div>` : ''}${v.notes ? `<div class="tiny">备注：${esc(v.notes)}</div>` : ''}</dd>
      </dl>
      ${score && Array.isArray(result.reasons) && result.reasons.length ? `<div class="modal-section"><h4>为什么推荐它</h4><ul class="method-list">${result.reasons.map((reason) => `<li>${esc(reason)}</li>`).join('')}</ul></div>` : ''}
      <div class="modal-section"><h4>本地风土背景</h4><p>${esc(current.local_background || '—')}</p></div>
      <div class="modal-section"><h4>实用提示</h4><p>${esc(current.tips || '—')}</p></div>
      <div class="modal-section"><h4>数据来源与核验通道</h4>
        <p>${esc(source.type || '课程样例数据')}${source.scraped === false ? ' · 未批量抓取平台页面' : ''}</p>
        <p class="tiny">${esc(source.evidence_note || '公开资料与地方饮食常识整理，尚无逐条来源存档。')}</p>
        <p class="tiny">平台渠道：${esc(Array.isArray(source.platforms) ? source.platforms.join('、') : '—')}${source.collected_at ? ` · 整理日期 ${esc(source.collected_at)}` : ''}${source.collected_by ? ` · ${esc(source.collected_by)}` : ''}</p>
        <p class="tiny">${linkHTML}</p>
      </div>
      <div class="audit-inline-box">地址、价格与坐标为课程样例，默认“待人工核验”；请用下方核验台或官方渠道复核后再用于出行。</div>
      <div class="modal-section verify-section">
        <h4>人工核验台</h4>
        <p class="tiny">只需在下拉/官方渠道确认后勾选；核验人、依据与时间会写入本地 JSONL 日志，日志不直接改变原始样例的真实性声明。</p>
        <form class="verify-form" id="verify-form" data-id="${esc(current.id)}">
          <div class="verify-check-grid">
            <label class="check"><input type="checkbox" name="address_checked" ${checked.address ? 'checked' : ''} /> 地址已核对</label>
            <label class="check"><input type="checkbox" name="price_checked" ${checked.price ? 'checked' : ''} /> 价格已核对</label>
            <label class="check"><input type="checkbox" name="flavor_checked" ${checked.flavor ? 'checked' : ''} /> 口味/背景已核对</label>
          </div>
          <div class="verify-grid">
            <div class="field"><label for="verify-verifier">核验人（代号，至少 2 个字符）</label><input id="verify-verifier" name="verifier" type="text" maxlength="40" value="${esc(v.verifier || '')}" placeholder="如：小组成员A" autocomplete="off" /></div>
            <div class="field"><label for="verify-evidence">核验依据</label><input id="verify-evidence" name="evidence" type="text" maxlength="300" value="${esc(v.evidence || '')}" placeholder="如：2026-12-26 高德地图 + 门店电话确认" autocomplete="off" /></div>
          </div>
          <div class="field"><label for="verify-notes">备注（可选）</label><input id="verify-notes" name="notes" type="text" maxlength="300" value="${esc(v.notes || '')}" placeholder="价格时段、分店入口差异等" autocomplete="off" /></div>
          <div class="inline-actions"><button type="submit" class="btn btn-primary btn-small">记录核验</button><span class="tiny">至少勾选一项，并填写核验人和依据。</span></div>
          <div class="modal-feedback tiny" id="verify-feedback" role="status"></div>
        </form>
      </div>
      <div class="modal-actions">
        <button type="button" class="btn ${isSelected(current.id) ? 'btn-ghost' : 'btn-dark'}" data-action="${isSelected(current.id) ? 'remove' : 'add'}" data-id="${esc(current.id)}">${isSelected(current.id) ? '移出行记' : '加入行记'}</button>
        <button type="button" class="btn btn-ghost" data-action="intro-from-modal" data-id="${esc(current.id)}">为此处写人文小记</button>
        <button type="button" class="btn btn-ghost" data-close-modal="true">关闭</button>
      </div>
    </div>`;
}

function openModal(id, result = null) {
  const base = state.foodMap.get(id) || result;
  if (!base) { showToast('没有找到这条记录', 'err'); return; }
  if (!modalIsOpen()) state.previousFocus = document.activeElement;
  state.modal = { id, result: result || null };
  el('modal-body').innerHTML = modalFoodHTML(base, result);
  el('food-modal').hidden = false;
  document.body.style.overflow = 'hidden';
  const close = el('modal-close');
  if (close) close.focus({ preventScroll: true });
}

function closeModal() {
  if (!modalIsOpen()) return;
  el('food-modal').hidden = true;
  el('modal-body').innerHTML = '';
  state.modal = null;
  document.body.style.overflow = '';
  if (state.previousFocus && typeof state.previousFocus.focus === 'function') {
    try { state.previousFocus.focus({ preventScroll: true }); } catch (_) { /* 忽略 */ }
  }
  state.previousFocus = null;
}

async function submitVerification(form) {
  const id = form.dataset.id;
  const fd = new FormData(form);
  const addressChecked = fd.get('address_checked') === 'on';
  const priceChecked = fd.get('price_checked') === 'on';
  const flavorChecked = fd.get('flavor_checked') === 'on';
  const verifier = String(fd.get('verifier') || '').trim();
  const evidence = String(fd.get('evidence') || '').trim();
  const notes = String(fd.get('notes') || '').trim();
  const feedback = form.querySelector('#verify-feedback');
  const setFeedback = (message) => { if (feedback) feedback.textContent = message; };
  if (!addressChecked && !priceChecked && !flavorChecked) { setFeedback('请至少勾选一项已核对的字段。'); return; }
  if (verifier.length < 2) { setFeedback('请填写核验人代号（至少 2 个字符）。'); return; }
  if (!evidence && !notes) { setFeedback('请填写核验依据或备注，说明你核对了什么。'); return; }
  const submit = form.querySelector('button[type="submit"]');
  if (submit) { submit.disabled = true; submit.textContent = '记录中…'; }
  try {
    const data = await api(`/api/verify/${encodeURIComponent(id)}`, {
      method: 'POST',
      body: { address_checked: addressChecked, price_checked: priceChecked, flavor_checked: flavorChecked, verifier, evidence, notes }
    });
    if (data && data.food) applyFoodUpdate(data.food);
    else {
      const refreshed = await api(`/api/foods/${encodeURIComponent(id)}`);
      if (refreshed) applyFoodUpdate(refreshed);
    }
    showToast('人工核验已记录，页面状态已更新。');
    openModal(id, state.results.find((item) => item.id === id) || null);
    const newFeedback = el('verify-feedback');
    if (newFeedback) newFeedback.textContent = '已记录。原始样例并未被改写，状态由最新核验日志合并而来。';
  } catch (error) {
    if (submit) { submit.disabled = false; submit.textContent = '记录核验'; }
    setFeedback(`提交失败：${error.message}`);
  }
}

function applyFoodUpdate(food) {
  if (!food || !food.id) return;
  const map = state.foodMap;
  map.set(food.id, { ...(map.get(food.id) || {}), ...food });
  state.foods = state.foods.map((item) => item.id === food.id ? { ...item, ...food } : item);
  state.atlas.items = state.atlas.items.map((item) => item.id === food.id ? { ...item, ...food } : item);
  state.results = state.results.map((item) => item.id === food.id ? { ...item, ...food } : item);
  if (state.route) state.route.stops = state.route.stops.map((stop) => stop.id === food.id ? { ...stop, ...food } : stop);
  renderSelected();
  renderResults();
  if (state.atlas.loaded) renderAtlasGrid();
  renderMapRoutePanel();
  renderPreview();
  if (isMapActive()) { renderPresetRoutes(); renderMainMap(); }
}

function findDetailResult(id) {
  return state.results.find((item) => item.id === id) || null;
}

/* ========================================================================== */
/* Culture generation                                                          */
/* ========================================================================== */

function ensureIntroSelection() {
  if (Array.isArray(state.introIds) && state.introIds.length) return;
  if (state.selected.length) {
    state.introIds = state.selected.slice(0, 8);
  } else if (state.results.length) {
    state.introIds = state.results.slice(0, 3).map((item) => item.id);
  }
}

function renderIntroSelected() {
  const wrap = el('intro-selected-list');
  if (!wrap) return;
  if (!state.introIds.length) {
    wrap.innerHTML = '<span class="empty-inline">还没有选定点位。先在“寻味推荐”或“图鉴”里加入行记，或点“使用推荐前 3 家”。</span>';
    return;
  }
  wrap.innerHTML = state.introIds.map((id) => {
    const food = state.foodMap.get(id);
    const name = food ? food.name : id;
    return `<span class="chip chip-gold">${esc(name)}<button type="button" data-action="intro-remove" data-id="${esc(id)}" aria-label="从人文小记中移除 ${esc(name)}">×</button></span>`;
  }).join('');
}

function renderAudit(audit) {
  if (!audit) return '<div class="audit-result"><div class="risk-banner risk-none"><strong>尚未校验</strong><div class="risk-meta">没有可显示的审计结果。</div></div></div>';
  const level = audit.risk_level || (audit.passed ? '低' : '高');
  const riskClass = { '无': 'risk-none', '低': 'risk-low', '中': 'risk-medium', '高': 'risk-high' }[level] || 'risk-low';
  const flags = Array.isArray(audit.flags) ? audit.flags : [];
  const checks = Array.isArray(audit.checks) ? audit.checks : [];
  const title = level === '无' ? '未发现可定位风险' : `${level}风险`;
  const statsText = `风险分 ${audit.risk_score ?? 0} · 命中 ${flags.length} 项（高 ${audit.stats?.high ?? 0} / 中 ${audit.stats?.medium ?? 0} / 低 ${audit.stats?.low ?? 0}）`;
  const flagsHTML = flags.length ? `<ul class="flag-list">${flags.map((flag) => `<li class="flag-item sev-${esc(flag.severity || 'low')}">
      <div class="flag-head"><span class="sev-badge">${esc((flag.severity || '').toUpperCase())}</span><span class="flag-type">${esc(flag.check || flag.type || '风险项')}</span></div>
      ${flag.matched ? `<p class="flag-quote">“${esc(flag.matched)}”</p>` : ''}
      <p class="flag-msg">${esc(flag.message || '')}</p>
    </li>`).join('')}</ul>` : '';
  const flagsByCheck = {};
  flags.forEach((flag) => { if (!flagsByCheck[flag.check]) flagsByCheck[flag.check] = []; flagsByCheck[flag.check].push(flag); });
  const checksHTML = checks.length ? `<div class="checks-grid">${checks.map((check) => {
    const related = flagsByCheck[check.name] || [];
    const status = check.passed ? 'ok' : (related.some((flag) => flag.severity === 'high') ? 'fail' : 'warn');
    const mark = status === 'ok' ? '✓' : (status === 'warn' ? '!' : '×');
    return `<div class="check-row ${status}" title="${esc(check.description || '')}"><span class="mark">${mark}</span><span>${esc(check.name)}</span><span class="count">${check.flag_count ?? related.length}</span></div>`;
  }).join('')}</div>` : '';
  const suggestions = Array.isArray(audit.suggestions) && audit.suggestions.length ? `<div class="limitations-box"><b>改写建议</b><br>${audit.suggestions.map((item) => `· ${esc(item)}`).join('<br>')}</div>` : '';
  const limitations = Array.isArray(audit.limitations) && audit.limitations.length ? `<ul class="audit-limitations">${audit.limitations.map((item) => `<li>${esc(item)}</li>`).join('')}</ul>` : '';
  return `<div class="audit-result">
    <div class="risk-banner ${riskClass} ${riskClass === 'risk-high' ? 'risk-text-high' : ''}"><strong>${title}</strong><div class="risk-meta">${esc(statsText)}<br>${audit.passed ? '规则校验通过' : '规则校验未通过，建议按提示改写后重试'}${audit.method ? ' · ' + esc(audit.method) : ''}</div></div>
    ${flagsHTML}${checksHTML}${suggestions}${limitations}
  </div>`;
}

function renderIntro(data) {
  if (!data) return '';
  const used = Boolean(data.used_llm);
  const modeLabel = used ? `本地 LLM · ${data.model || data.provider_label || ''}` : '证据模板';
  const stations = Array.isArray(data.stations) ? data.stations : [];
  const citations = Array.isArray(data.citations) ? data.citations : [];
  const guard = [];
  if (data.fallback_reason) guard.push(`<div class="limitations-box"><b>回退原因</b><br>${esc(data.fallback_reason)}</div>`);
  if (data.notice) guard.push(`<p class="tiny">${esc(data.notice)}</p>`);
  if (data.truncated) guard.push(`<p class="tiny">原始请求 ${data.requested_count ?? '若干'} 家，本次按上限展示 ${data.selected_count ?? stations.length} 家。</p>`);
  return `<div class="intro-article">
      <div class="intro-meta"><span class="mode-pill">${esc(modeLabel)}</span><span class="tiny">${esc(data.provider_label || '')}${data.model ? ' · ' + esc(data.model) : ''} · ${esc(data.requested_at || '')}</span></div>
      <h3>${esc(data.title || '湘味寻踪 · 风物小记')}</h3>
      <p class="intro-lead">${esc(data.lead || '')}</p>
      ${stations.map((station, index) => `<div class="intro-station"><h4><span>STOP ${String(index + 1).padStart(2, '0')}</span>${esc(station.name || station.id || '')}</h4><p>${esc(station.text || '')}</p></div>`).join('')}
      <div class="intro-section"><h4>风土与民俗</h4><p>${esc(data.local_customs || '')}</p></div>
      <div class="intro-section"><h4>预算与点餐提示</h4><p>${esc(data.budget_tip || '')}</p></div>
      <div class="intro-verify">${esc(data.verification_note || '')}</div>
      <div class="intro-footer"><span class="tiny">证据来源：</span>${citations.map((c) => `<button type="button" class="chip chip-green" data-action="detail" data-id="${esc(c.id)}" title="${esc(c.evidence_note || '')}">${esc(c.name || c.id)}</button>`).join('')}<button type="button" class="btn btn-small btn-ghost" data-action="copy-intro">复制小记</button></div>
    </div>
    ${guard.join('')}
    <div class="intro-guardrail"><h5>规则校验结果（整篇）</h5>${data.guardrail ? `<p class="tiny">${esc(data.guardrail)}</p>` : ''}${renderAudit(data.audit)}${Array.isArray(data.station_audits) && data.station_audits.length ? `<p class="tiny">逐店校验：已对 ${data.station_audits.length} 个点位分别审计。</p>` : ''}</div>`;
}

async function generateIntro(useLlm = true) {
  if (state.introBusy) return;
  ensureIntroSelection();
  if (!state.introIds.length) { showToast('还没有可写的小记点位。先加入行记，或点“使用推荐前 3 家”。'); return; }
  if (!state.foodMap.has(state.introIds[0])) { showToast('选中的点位已不在数据中。', 'err'); return; }
  state.introBusy = true;
  const result = el('intro-result');
  const button = el('btn-generate-intro');
  const templateButton = el('btn-intro-template');
  result.hidden = false;
  result.innerHTML = '<div class="results-loading"><span class="spinner" aria-hidden="true"></span> 正在组织风土小记并运行规则校验…</div>';
  if (button) { button.disabled = true; button.textContent = '生成中…'; }
  if (templateButton) templateButton.disabled = true;
  try {
    const payload = {
      ids: state.introIds.slice(0, 8),
      query: (el('query-input')?.value || '').trim(),
      budget: el('budget-input')?.value !== '' && el('budget-input')?.value != null ? Number(el('budget-input').value) : null,
      spicy_limit: Number(el('spicy-range')?.value || 5) >= 5 ? null : Number(el('spicy-range').value),
      use_llm: Boolean(useLlm)
    };
    const data = await api('/api/intro', { method: 'POST', body: payload, timeoutMs: 180000 });
    state.lastIntro = data;
    result.innerHTML = renderIntro(data);
    if (data.used_llm) showToast('人文小记已由本地 LLM 生成，并通过规则校验。');
    else if (data.fallback_reason) showToast('模型输出未通过规则校验，已回退为证据模板。', 'ok', 5000);
    else showToast('已生成证据模板版人文小记。');
  } catch (error) {
    result.innerHTML = `<div class="empty-state"><div class="empty-mark">!</div><h3>小记生成失败</h3><p>${esc(error.message)}</p><p class="tiny">可以稍后重试，或切换到“只用证据模板”。</p></div>`;
    showToast(`小记生成失败：${error.message}`, 'err', 6000);
  } finally {
    state.introBusy = false;
    if (button) { button.disabled = false; button.textContent = '生成人文小记'; }
    if (templateButton) templateButton.disabled = false;
  }
}

async function copyIntro() {
  const text = state.lastIntro && state.lastIntro.text ? state.lastIntro.text : '';
  if (!text) { showToast('还没有可复制的小记。', 'err'); return; }
  try {
    await navigator.clipboard.writeText(text);
    showToast('小记正文已复制到剪贴板（不含页面样式）。');
  } catch (_) {
    showToast('浏览器不允许自动复制，请手动选中正文复制。', 'err', 5000);
  }
}

/* ========================================================================== */
/* Audit sandbox                                                               */
/* ========================================================================== */

function setAuditScope(scope) {
  state.auditScope = scope === 'all' ? 'all' : 'selected';
  $$('#audit-scope button').forEach((btn) => btn.classList.toggle('is-active', btn.dataset.auditScope === state.auditScope));
}

function auditTargetIds() {
  if (state.auditScope === 'selected') {
    if (state.selected.length) return state.selected;
    setAuditScope('all');
    showToast('“已选点位”为空，本次按全部数据校验。');
    return [];
  }
  return [];
}

async function runAudit() {
  if (state.auditBusy) return;
  const text = (el('audit-text')?.value || '').trim();
  if (!text) { showToast('请先粘贴或选择一段待校验文字。'); return; }
  if (text.length > 8000) { showToast('文本超过 8000 字，请分段校验。', 'err'); return; }
  state.auditBusy = true;
  const box = el('audit-result');
  const button = el('btn-audit');
  box.hidden = false;
  box.innerHTML = '<div class="results-loading"><span class="spinner" aria-hidden="true"></span> 正在逐项核对数字、价格、地址、历史与隐私信息…</div>';
  if (button) { button.disabled = true; button.textContent = '校验中…'; }
  try {
    const ids = auditTargetIds();
    const data = await api('/api/audit', { method: 'POST', body: { text, ids, extra_text: (el('query-input')?.value || '').trim() } });
    box.innerHTML = renderAudit(data);
    if (data.passed) showToast('规则校验通过：未发现可定位的事实冲突。');
    else showToast(`规则校验未通过：风险等级 ${data.risk_level}，命中 ${data.flags.length} 项。`, 'err', 5000);
  } catch (error) {
    box.innerHTML = `<div class="empty-state"><div class="empty-mark">!</div><h3>校验失败</h3><p>${esc(error.message)}</p></div>`;
    showToast(`校验失败：${error.message}`, 'err', 6000);
  } finally {
    state.auditBusy = false;
    if (button) { button.disabled = false; button.textContent = '运行校验'; }
  }
}

/* ========================================================================== */
/* Evaluation page                                                             */
/* ========================================================================== */

function metricOrDash(value, digits = 2) {
  const n = Number(value);
  return Number.isFinite(n) ? n.toFixed(digits) : '—';
}

function evalMetricTable(rows, emptyText = '暂无方法结果') {
  const columns = [
    ['label', '方法'], ['ndcg@5', 'N-DCG@5'], ['mrr', 'MRR'], ['precision@3', 'P@3'], ['hit@3', 'Hit@3'],
    ['strict_hold_rate', '约束保持率'], ['avg_price_ratio', '价格比（越低越省）'],
    ['avg_local_authenticity', '平均本地度'], ['avg_touristy', '平均网红化']
  ];
  const body = (rows || []).map((row) => `<tr><td><b>${esc(row.label || row.id || '')}</b></td>${columns.slice(1).map(([key]) => `<td class="num">${metricOrDash(row[key], 2)}</td>`).join('')}</tr>`).join('');
  return `<div class="metric-table-wrap"><table class="metric-table"><thead><tr>${columns.map(([, label]) => `<th>${label}</th>`).join('')}</tr></thead><tbody>${body || `<tr><td colspan="9">${esc(emptyText)}</td></tr>`}</tbody></table></div>`;
}

function renderReferences() {
  const list = el('references-list');
  if (!list) return;
  list.innerHTML = REFERENCES.map((ref) => `<li>${esc(ref.text)}${ref.url ? ` <a href="${esc(ref.url)}" target="_blank" rel="noreferrer">${esc(ref.url)}</a>` : ''}</li>`).join('');
}

async function loadEvaluation() {
  if (state.evalLoaded || state.evalLoading) return;
  state.evalLoading = true;
  renderReferences();
  try {
    const [health, summary, llmAudit] = await Promise.all([
      api('/api/health'),
      api('/api/evaluation/summary'),
      api('/api/evaluation/llm_audit')
    ]);
    state.health = health || state.health;
    renderEvaluation({ health, summary, llmAudit });
    state.evalLoaded = true;
  } catch (error) {
    const box = el('eval-tables');
    if (box) box.innerHTML = `<div class="limitations-box">评估数据读取失败：${esc(error.message)}。请确认本地服务正常，或在终端运行 <code>python evaluation/evaluate.py</code> 生成结果。</div>`;
    showToast(`评估页面加载失败：${error.message}`, 'err', 6000);
  } finally {
    state.evalLoading = false;
  }
}

function renderEvaluation({ health, summary, llmAudit }) {
  const overview = el('eval-overview');
  const metrics = el('eval-metrics');
  const hallucination = el('eval-hallucination');
  const method = el('eval-method');
  const tables = el('eval-tables');
  const S = summary && typeof summary === 'object' ? summary : {};
  const rec = S.recommendation || {};
  const broad = S.broad_recommendation || {};
  const hall = S.hallucination || {};
  const methods = Array.isArray(rec.methods) ? rec.methods : [];
  const broadMethods = Array.isArray(broad.methods) ? broad.methods : [];

  if (overview) {
    const h = health || state.health || {};
    const counts = h.counts || {};
    const e = h.embedder || {};
    const llm = h.llm || {};
    const v = h.verification || {};
    const llmLabel = llm.available ? (llm.provider_label || llm.provider || '已连接') : '未连接（证据模板）';
    overview.innerHTML = `<div class="step-label">系统运行状态</div><h3>当前后端</h3>
      <div class="kpi-grid">
        <div class="kpi"><b>${counts.foods ?? '—'}</b><span>数据条目</span><small>${counts.cities ?? '—'} 个市州 · ${counts.categories ?? '—'} 个品类</small></div>
        <div class="kpi"><b>${v.human_verified ?? '—'}</b><span>已人工核验</span><small>待核验 ${v.unverified ?? '—'} 条</small></div>
        <div class="kpi"><b>${e.backend === 'bge' ? 'BGE' : 'HASH'}</b><span>向量后端</span><small>${esc(e.dim ?? '—')} 维 · CPU</small></div>
        <div class="kpi"><b>${llm.available ? 'LLM' : '模板'}</b><span>人文生成</span><small>${esc(llmLabel)}</small></div>
      </div>
      <p class="tiny">数据与模型均在本机处理；未配置本地 LLM 时系统自动使用证据模板，不会把生成失败伪装成模型成功。</p>`;
  }

  if (metrics) {
    if (!S.available) {
      metrics.innerHTML = `<div class="step-label">推荐评估</div><h3>检索与排序对照</h3><div class="skeleton-text">${esc(S.notice || '尚未生成评估结果。请运行 evaluation/evaluate.py 生成 evaluation/metrics.json。')}</div>`;
    } else {
      const full = broadMethods.find((item) => item.id === 'full') || broadMethods[0] || methods.find((item) => item.id === 'full') || methods[0] || {};
      const baseline = broadMethods.find((item) => item.id === 'keyword') || methods.find((item) => item.id === 'keyword') || {};
      const strictFull = methods.find((item) => item.id === 'full') || {};
      const strictBaseline = methods.find((item) => item.id === 'keyword') || {};
      const delta = (Number(full['ndcg@5']) - Number(baseline['ndcg@5']));
      metrics.innerHTML = `<div class="step-label">推荐评估</div><h3>检索与排序对照</h3>
        <div class="kpi-grid">
          <div class="kpi"><b>${broad.case_count ?? rec.case_count ?? '—'}</b><span>宽候选排序用例</span><small>另有 ${rec.case_count ?? '—'} 条锁定约束查询</small></div>
          <div class="kpi"><b>${metricOrDash(full['ndcg@5'])}</b><span>N-DCG@5（完整系统）</span><small>embedder：${esc((full.embedder && full.embedder.name) || broad.embedder || rec.embedder || '—')}</small></div>
          <div class="kpi"><b>${metricOrDash(baseline['ndcg@5'])}</b><span>N-DCG@5（关键词基线）</span><small>同查询、同候选池</small></div>
          <div class="kpi"><b>${Number.isFinite(delta) ? (delta >= 0 ? '+' : '') + delta.toFixed(2) : '—'}</b><span>宽候选相对提升</span><small>向量+口味 vs 关键词</small></div>
        </div>
        <p class="tiny">锁定约束场景（${rec.case_count ?? '—'} 条查询）完整系统 N-DCG@5 ${metricOrDash(strictFull['ndcg@5'])}，关键词基线 ${metricOrDash(strictBaseline['ndcg@5'])}；候选池较小，区分度有限。两种评测都是课程自标注代理评估，不等于真实用户或到店体验。</p>`;
    }
  }

  if (hallucination) {
    if (!S.available) {
      hallucination.innerHTML = `<div class="step-label">幻觉审计</div><h3>错误样例与拦截</h3><div class="skeleton-text">${esc(S.notice || '尚未生成审计结果。')}</div>`;
    } else {
      const checks = Object.entries(hall.type_recall || {}).slice(0, 12);
      hallucination.innerHTML = `<div class="step-label">幻觉审计</div><h3>错误样例与拦截</h3>
        <div class="kpi-grid">
          <div class="kpi"><b>${hall.cases ?? '—'}</b><span>人工样例</span><small>含 ${hall.clean_cases ?? '—'} 条有据、${hall.adversarial_cases ?? '—'} 条对抗</small></div>
          <div class="kpi"><b>${hall.detection_rate != null ? Math.round(hall.detection_rate * 100) + '%' : '—'}</b><span>对抗样例检出率</span><small>人工注入风险被命中</small></div>
          <div class="kpi"><b>${hall.false_positive_rate != null ? Math.round(hall.false_positive_rate * 100) + '%' : '—'}</b><span>有据样例误报率</span><small>未计入否定语境已知误报</small></div>
        </div>
        <div class="tag-cloud">${checks.map(([key, value]) => `<span>${esc(key)} ${value && typeof value === 'object' ? Math.round(Number(value.recall ?? value.rate ?? 0) * 100) + '%' : Math.round(Number(value || 0) * 100) + '%'}</span>`).join('')}</div>
        <p class="tiny">已知边界：否定/比较语境会误报（${hall.limitation_flagged ?? '—'}/${hall.limitation_cases ?? '—'} 条 limitation 样例被命中）；真实 LLM 实测审计仅在本地模型可用时另行运行，当前页面不把人工压力测试冒充模型测试。</p>
        <p class="tiny">另外：${esc(llmAudit?.notice || '尚无真实 LLM 输出审计日志。')}</p>`;
    }
  }

  if (method) {
    method.innerHTML = `<div class="step-label">实验方法</div><h3>我们比较了什么</h3>
      <ol class="method-list">
        <li><b>推荐对照：</b>完整系统 vs 哈希向量 vs 关键词基线 vs 去掉口味/语义/性价比/本地度各模块的消融（同查询、同约束、同 top-k）。</li>
        <li><b>两套相关性评测：</b>16 条锁定约束查询看约束遵守与小候选池排序；8 条城市级口味查询扩大候选池，检验语义/口味排序。</li>
        <li><b>相关性标签：</b>课程小组自标注的代理相关性，评估 N-DCG@5、MRR、P@3、Hit@3、约束保持率、平均价格比与本地度。</li>
        <li><b>幻觉审计：</b>人工构造数字、价格、地址、历史、绝对化、评分、隐私等错误样例，记录检出率、有据样例误报率与已知漏检/误报边界。</li>
        <li><b>人工核验：</b>核验台的每次操作写入本地 JSONL 日志；报告中只把实际记录过的核验计入进度。</li>
      </ol>
      <div class="limitations-box"><b>边界：</b>没有真实用户试验；没有批量抓取大众点评/美团；数据为课程样例，地址价格必须人工复核；LLM 生成不是事实来源。</div>`;
  }

  if (tables) {
    if (!S.available) {
      tables.innerHTML = `<div class="step-label">详细表格</div><h3>指标、局限与人工核验进度</h3><div class="skeleton-text">${esc(S.notice || '尚未生成 evaluation/metrics.json。运行 python evaluation/evaluate.py 后可在这里查看对照表。')}</div>`;
    } else {
      const notes = [...(rec.notes || []), ...(broad.notes || []), ...(hall.notes || []), ...(S.limitations || [])];
      tables.innerHTML = `<div class="step-label">详细表格</div><h3>指标、局限与人工核验进度</h3>
        <h4>锁定约束查询（${rec.case_count ?? '—'} 条，候选池较小）</h4>
        ${evalMetricTable(methods)}
        <h4>宽候选口味排序（${broad.case_count ?? '—'} 条，城市级口味查询）</h4>
        ${evalMetricTable(broadMethods)}
        ${notes.length ? `<div class="limitations-box"><b>读表提示与局限</b><br>${notes.map((note) => `· ${esc(note)}`).join('<br>')}</div>` : ''}
        <p class="tiny">数据核验进度：已完整人工核验 ${esc(health?.verification?.full_verified ?? S.dataset?.full_verified ?? 0)} 条 · 已核验地址价格 ${esc(health?.verification?.human_verified ?? S.dataset?.human_verified ?? 0)} 条 · 待核验 ${esc(health?.verification?.unverified ?? S.dataset?.unverified ?? '—')} 条。评估结果可在终端复现：<code>python evaluation/evaluate.py</code>。</p>`;
    }
  }
}

/* ========================================================================== */
/* Events                                                                      */
/* ========================================================================== */

function bindEvents() {
  $$('.nav-btn[data-view]').forEach((btn) => btn.addEventListener('click', () => switchView(btn.dataset.view)));
  $$('[data-view-link]').forEach((link) => link.addEventListener('click', (event) => { event.preventDefault(); switchView(link.dataset.viewLink); }));

  el('hero-start-btn')?.addEventListener('click', () => {
    el('query-input')?.focus({ preventScroll: true });
    el('query-input')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  });

  el('sample-queries')?.addEventListener('click', (event) => {
    const chip = event.target.closest('[data-query]');
    if (!chip) return;
    const input = el('query-input');
    if (!input) return;
    input.value = chip.dataset.query || '';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.focus({ preventScroll: true });
  });

  el('query-input')?.addEventListener('input', () => {
    const count = (el('query-input').value || '').length;
    if (el('query-count')) el('query-count').textContent = String(count);
  });
  el('query-input')?.addEventListener('keydown', (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') { event.preventDefault(); runRecommendation(); }
  });

  el('category-chips')?.addEventListener('click', (event) => {
    const chip = event.target.closest('[data-category]');
    if (!chip) return;
    const value = chip.dataset.category;
    state.categoriesSel = state.categoriesSel.includes(value) ? state.categoriesSel.filter((item) => item !== value) : [...state.categoriesSel, value];
    renderCategoryChips();
  });
  el('scene-chips')?.addEventListener('click', (event) => {
    const chip = event.target.closest('[data-scene]');
    if (!chip) return;
    const value = chip.dataset.scene;
    state.scenesSel = state.scenesSel.includes(value) ? state.scenesSel.filter((item) => item !== value) : [...state.scenesSel, value];
    renderSceneChips();
  });

  el('spicy-range')?.addEventListener('input', () => {
    const value = Number(el('spicy-range').value);
    if (el('spicy-value')) el('spicy-value').textContent = value >= 5 ? '不限' : String(value);
  });
  $$('input[data-weight]').forEach((input) => input.addEventListener('input', updateWeightLabels));

  el('btn-recommend')?.addEventListener('click', runRecommendation);
  el('btn-reset')?.addEventListener('click', resetRecommendation);
  el('btn-relax-hint')?.addEventListener('click', showRelaxHint);

  el('btn-clear-selection')?.addEventListener('click', () => {
    if (!state.selected.length) { showToast('当前没有已选点位。'); return; }
    state.selected = [];
    invalidateRoute();
    renderSelected();
    renderResults();
    if (state.atlas.loaded) renderAtlasGrid();
    renderPresetRoutes();
    renderMapMeta();
    renderMapRoutePanel();
    renderPreview();
    if (isMapActive()) renderMainMap();
  });
  el('btn-build-route')?.addEventListener('click', buildRoute);
  el('btn-open-map')?.addEventListener('click', () => switchView('map'));

  el('map-mode')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-map-mode]');
    if (!button) return;
    state.mapMode = button.dataset.mapMode;
    $$('#map-mode button').forEach((btn) => btn.classList.toggle('is-active', btn === button));
    renderMapMeta();
    renderMainMap();
  });
  el('map-show-all')?.addEventListener('change', () => {
    state.showAll = Boolean(el('map-show-all').checked);
    renderMapMeta();
    renderMainMap();
  });
  el('btn-map-reset')?.addEventListener('click', () => {
    renderMainMap();
    showToast('地图视角已重置。');
  });
  el('btn-map-intro')?.addEventListener('click', async () => {
    const targets = state.route ? state.route.stops.map((stop) => stop.id) : state.selected.slice();
    if (!targets.length) { showToast('还没有路线或已选点位，先选择一条路线或加入行记。'); return; }
    state.introIds = targets.slice(0, 8);
    switchView('ethics');
    renderIntroSelected();
    await generateIntro(true);
  });

  el('atlas-search')?.addEventListener('input', scheduleAtlasReload);
  el('atlas-city')?.addEventListener('change', () => loadAtlas(true));
  el('atlas-category')?.addEventListener('change', () => loadAtlas(true));
  el('atlas-kind')?.addEventListener('change', () => loadAtlas(true));
  el('atlas-verified')?.addEventListener('change', () => loadAtlas(true));
  el('btn-atlas-reset')?.addEventListener('click', resetAtlasFilters);
  el('atlas-load-more')?.addEventListener('click', () => loadAtlas(false));

  el('btn-intro-use-rec')?.addEventListener('click', () => {
    if (!state.results.length) { showToast('还没有推荐结果，先到“寻味推荐”做一次匹配。'); return; }
    state.introIds = state.results.slice(0, 3).map((item) => item.id);
    renderIntroSelected();
    showToast('已填入推荐前 3 家，可继续增删点位。');
  });
  el('btn-generate-intro')?.addEventListener('click', () => generateIntro(true));
  el('btn-intro-template')?.addEventListener('click', () => generateIntro(false));

  el('audit-scope')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-audit-scope]');
    if (!button) return;
    setAuditScope(button.dataset.auditScope);
    if (state.auditScope === 'selected' && !state.selected.length) showToast('还没有已选点位，运行时会自动改用全部数据。');
  });
  el('audit-samples')?.addEventListener('click', (event) => {
    const chip = event.target.closest('[data-audit-sample]');
    if (!chip) return;
    const key = chip.dataset.auditSample;
    if (el('audit-text')) el('audit-text').value = AUDIT_SAMPLES[key] || '';
    el('audit-text')?.focus({ preventScroll: true });
  });
  el('btn-audit')?.addEventListener('click', runAudit);

  // 全局点击代理：卡片、人工小记、路线预设与弹窗按钮统一由 data-action 驱动。
  document.addEventListener('click', async (event) => {
    const closed = event.target.closest('[data-close-modal]');
    if (closed) { closeModal(); return; }
    const actionEl = event.target.closest('[data-action]');
    if (!actionEl) return;
    const action = actionEl.dataset.action;
    const id = actionEl.dataset.id || null;
    if (action === 'detail') {
      event.preventDefault();
      if (id) openModal(id, findDetailResult(id));
    } else if (action === 'add' || action === 'remove' || action === 'remove-selected') {
      event.preventDefault();
      if (!id) return;
      const modalId = modalIsOpen() && state.modal ? state.modal.id : null;
      toggleSelected(id);
      if (modalId) openModal(modalId, findDetailResult(modalId));
    } else if (action === 'intro-remove') {
      event.preventDefault();
      state.introIds = state.introIds.filter((item) => item !== id);
      renderIntroSelected();
    } else if (action === 'copy-intro') {
      event.preventDefault();
      await copyIntro();
    } else if (action === 'intro-from-modal') {
      event.preventDefault();
      if (!id) return;
      closeModal();
      switchView('ethics');
      state.introIds = [id];
      renderIntroSelected();
      await generateIntro(true);
    } else if (action === 'load-preset') {
      event.preventDefault();
      loadPreset(actionEl.dataset.routeId);
    }
  });

  el('modal-body')?.addEventListener('submit', (event) => {
    const form = event.target.closest('#verify-form');
    if (!form) return;
    event.preventDefault();
    submitVerification(form);
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && modalIsOpen()) closeModal();
  });
  el('modal-close')?.addEventListener('click', closeModal);

  let resizeTimer = null;
  window.addEventListener('resize', () => {
    window.clearTimeout(resizeTimer);
    resizeTimer = window.setTimeout(resizeCharts, 160);
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', boot);
} else {
  boot();
}
