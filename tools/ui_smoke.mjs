/* 可选 UI 冒烟测试：通过 Chrome/Edge DevTools Protocol 驱动已启动的本地页面。
 * 用法：先启动本地服务，再以 --remote-debugging-port=9234 启动浏览器，然后：
 *   node tools/ui_smoke.mjs 9234 http://127.0.0.1:8010
 * 依赖 Node 22+ 内置 WebSocket 与已运行的 Edge/Chrome，不需要额外 npm 包。
 */
import fs from 'node:fs/promises';
import fsSync from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawn } from 'node:child_process';

const port = process.argv[2] || '9234';
const base = (process.argv[3] || 'http://127.0.0.1:8010').replace(/\/$/, '');
const outDir = path.resolve('artifacts');
await fs.mkdir(outDir, { recursive: true });

let browserProc = null;
async function cdpReady(debugPort) {
  try {
    const response = await fetch(`http://127.0.0.1:${debugPort}/json/version`);
    return response.ok;
  } catch (_) { return false; }
}
if (!(await cdpReady(port))) {
  const candidates = [
    process.env.CHROME_PATH,
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe'
  ].filter(Boolean);
  const exe = candidates.find((candidate) => fsSync.existsSync(candidate));
  if (!exe) throw new Error('未找到 Edge/Chrome；请设置 CHROME_PATH，或自行以远程调试端口启动浏览器。');
  const profile = path.join(os.tmpdir(), `hunan-atlas-ui-${Date.now()}`);
  browserProc = spawn(exe, [
    '--headless=new', '--disable-gpu', '--no-sandbox', `--remote-debugging-port=${port}`,
    `--user-data-dir=${profile}`, '--window-size=1440,1100', '--no-first-run', '--hide-scrollbars', 'about:blank'
  ], { stdio: 'ignore' });
  const start = Date.now();
  while (Date.now() - start < 20000) {
    if (await cdpReady(port)) break;
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  if (!(await cdpReady(port))) throw new Error(`浏览器调试端口 ${port} 未就绪。`);
  console.log(`已启动无头浏览器（PID ${browserProc.pid}）进行冒烟测试。`);
}

const target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json();
const ws = new WebSocket(target.webSocketDebuggerUrl);
const pending = new Map();
const exceptions = [];
const consoleErrors = [];
const logErrors = [];
let nextId = 1;

ws.addEventListener('message', (event) => {
  const message = JSON.parse(event.data);
  if (message.id && pending.has(message.id)) {
    const { resolve, reject } = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) reject(new Error(`${message.error.code}: ${message.error.message}`)); else resolve(message.result);
    return;
  }
  if (message.method === 'Runtime.exceptionThrown') {
    exceptions.push(message.params.exceptionDetails.text || message.params.exceptionDetails.exception?.description || 'exception');
  }
  if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') {
    consoleErrors.push(message.params.args.map((arg) => arg.value ?? arg.description ?? '').join(' '));
  }
  if (message.method === 'Log.entryAdded' && message.params.entry.level === 'error') {
    logErrors.push(`${message.params.entry.text} ${message.params.entry.url || ''}`.trim());
  }
});
await new Promise((resolve, reject) => { ws.addEventListener('open', resolve); ws.addEventListener('error', reject); });

function send(method, params = {}) {
  const id = nextId++;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    ws.send(JSON.stringify({ id, method, params }));
  });
}

async function evaluate(expression) {
  const result = await send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
  return result.result.value;
}

async function waitFor(expression, timeout = 20000, step = 250) {
  const start = Date.now();
  let lastError = null;
  while (Date.now() - start < timeout) {
    try { if (await evaluate(expression)) return true; } catch (error) { lastError = error; }
    await new Promise((resolve) => setTimeout(resolve, step));
  }
  throw new Error(`waitFor 超时：${expression}${lastError ? `（${lastError.message}）` : ''}`);
}

async function screenshot(name) {
  const { data } = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  const file = path.join(outDir, name);
  await fs.writeFile(file, Buffer.from(data, 'base64'));
  return file;
}

const checks = [];
function check(label, ok, detail = '') {
  checks.push({ label, ok: Boolean(ok), detail });
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${label}${detail ? ` — ${detail}` : ''}`);
}

try {
  await send('Page.enable');
  await send('Runtime.enable');
  await send('Log.enable');
  await send('Page.navigate', { url: `${base}/` });
  await waitFor("document.readyState === 'complete' && window.state && state.health && state.foods.length === 100 && state.presets.length > 0", 30000);
  await waitFor("document.querySelector('#header-status-text').textContent.includes('服务正常')", 8000);
  check('首屏加载：100 条数据 / 路线 / 服务状态', true, await evaluate("document.querySelector('#header-status-text').textContent"));
  check('向量与生成模式徽标渲染', await evaluate("Boolean(document.querySelector('#embed-pill').textContent.trim()) && Boolean(document.querySelector('#intro-mode-hint').textContent.trim())"), await evaluate("document.querySelector('#intro-mode-hint').textContent"));
  await screenshot('ui-01-recommend-initial.png');

  // 推荐：示例查询 + 城市 + top3
  await evaluate(`(() => {
    const input = document.getElementById('query-input');
    input.value = '香辣 酸辣 米粉 本地人常去';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    document.getElementById('city-select').value = '长沙';
    const top = document.getElementById('top-k-select'); if (top) top.value = '3';
    document.getElementById('btn-recommend').click();
    return true;
  })()`);
  await waitFor("state.hasSearched && !state.loadingResults", 30000);
  const recInfo = await evaluate("({ count: state.results.length, html: document.querySelectorAll('#results-grid .food-card').length, summary: document.getElementById('result-summary').textContent, first: state.results[0]?.name, relaxed: state.filters?.relaxed || [] })");
  check('推荐流程：请求完成并渲染卡片', recInfo.count >= 1 && recInfo.html === recInfo.count, JSON.stringify(recInfo));
  check('推荐结果摘要可见', /候选/.test(recInfo.summary), recInfo.summary);
  await screenshot('ui-02-recommend-results.png');

  // 加入行记 + 结算槽
  await evaluate("document.querySelector('#results-grid [data-action=\"add\"]').click(); true");
  await waitFor("state.selected.length === 1", 5000);
  const selectedInfo = await evaluate("({ count: state.selected.length, label: document.getElementById('selected-count').textContent, chips: document.querySelectorAll('#selected-list .selected-item').length })");
  check('加入行记：选中计数与列表同步', selectedInfo.count === 1 && selectedInfo.chips === 1 && selectedInfo.label === '1', JSON.stringify(selectedInfo));
  check('预览地图已创建', await evaluate("Boolean(state.charts.preview) && document.querySelectorAll('#preview-map canvas').length > 0"), '');

  // 路线：自定义路线（先再加一个点）
  await evaluate("(() => { const btn = document.querySelectorAll('#results-grid [data-action=\"add\"]')[1]; if (btn) btn.click(); return true; })()");
  await waitFor("state.selected.length === 2", 5000);
  await evaluate("document.getElementById('btn-build-route').click(); true");
  await waitFor("state.route && state.route.stops && state.route.stops.length === 2", 15000);
  check('自定义路线：最近邻排序与地图切换', await evaluate("state.route.stops.length === 2 && state.route.total_km > 0 && document.getElementById('view-map').classList.contains('is-active')"), await evaluate("`${state.route.stops.map(s=>s.name).join(' → ')} | ${state.route.total_km} km | ${state.route.days} 天`"));
  await waitFor("Boolean(state.charts.map) && document.querySelectorAll('#map-main canvas').length > 0", 15000);
  await new Promise((resolve) => setTimeout(resolve, 500));
  check('地图：路线图层（点位数/连线/底图）', await evaluate("(() => { const opt = state.charts.map.getOption(); const counts = (opt.series||[]).map(s => [s.type, (s.data||[]).length]); return { counts, hasGeo: Boolean(opt.geo && opt.geo[0] && opt.geo[0].map === 'hunan'), empty: document.getElementById('map-empty').hidden }; })()").then((v) => v.counts.some(([type, n]) => type === 'scatter' && n >= 2) && v.hasGeo), JSON.stringify(await evaluate("(() => { const opt = state.charts.map.getOption(); return (opt.series||[]).map(s => [s.type, (s.data||[]).length]); })()")));
  await screenshot('ui-03-map-route.png');

  // 预设路线
  await evaluate("document.querySelector('#preset-routes [data-action=\"load-preset\"]').click(); true");
  await waitFor("state.route && state.routePresetId", 10000);
  const presetInfo = await evaluate("({ id: state.route.id, name: state.route.name, stops: state.route.stops.length, km: state.route.total_km, panelRows: document.querySelectorAll('#map-route-panel .route-stop-row').length })");
  check('预设路线载入并渲染行程单', presetInfo.stops >= 5 && presetInfo.panelRows === presetInfo.stops, JSON.stringify(presetInfo));
  await new Promise((resolve) => setTimeout(resolve, 350));
  await screenshot('ui-04-map-preset.png');

  // 切换地图图层
  await evaluate("document.querySelector('#map-mode [data-map-mode=\"all\"]').click(); true");
  await waitFor("state.mapMode === 'all'", 5000);
  await new Promise((resolve) => setTimeout(resolve, 350));
  const allLayer = await evaluate("({ title: document.getElementById('map-route-title').textContent, series: state.charts.map.getOption().series.map(s => [s.type, s.data.length]) })");
  check('地图图层切换：全部点位', /全部/.test(allLayer.title) && allLayer.series.some(([type, n]) => type === 'scatter' && n === 100), JSON.stringify(allLayer));
  await evaluate("document.querySelector('#map-mode [data-map-mode=\"route\"]').click(); true");

  // 图鉴
  await evaluate("document.querySelector('.nav-btn[data-view=\"atlas\"]').click(); true");
  await waitFor("state.atlas.loaded && !state.atlas.loading && state.atlas.items.length > 0", 15000);
  const atlasInfo = await evaluate("({ total: state.atlas.total, items: state.atlas.items.length, cards: document.querySelectorAll('#atlas-grid .food-card').length, count: document.getElementById('atlas-count').textContent, moreHidden: document.getElementById('atlas-load-more').hidden })");
  check('图鉴：分页载入 100 条', atlasInfo.total === 100 && atlasInfo.cards === atlasInfo.items && atlasInfo.items === 24 && !atlasInfo.moreHidden, JSON.stringify(atlasInfo));
  await evaluate("(() => { const input = document.getElementById('atlas-search'); input.value = '粉'; input.dispatchEvent(new Event('input', { bubbles: true })); return true; })()");
  await waitFor("state.atlas.filters.q === '粉' && !state.atlas.loading && state.atlas.total < 100", 10000);
  const atlasSearch = await evaluate("({ total: state.atlas.total, cards: document.querySelectorAll('#atlas-grid .food-card').length, count: document.getElementById('atlas-count').textContent, emptyHidden: document.getElementById('atlas-empty').hidden })");
  check('图鉴：搜索“粉”后结果数下降', atlasSearch.total > 0 && atlasSearch.total < 100 && atlasSearch.cards > 0, JSON.stringify(atlasSearch));
  await evaluate("document.getElementById('btn-atlas-reset').click(); true");
  await waitFor("state.atlas.total === 100 && !state.atlas.loading", 10000);
  await screenshot('ui-05-atlas.png');

  // 弹窗
  await evaluate("document.querySelector('#atlas-grid [data-action=\"detail\"]').click(); true");
  await waitFor("!document.getElementById('food-modal').hidden && document.querySelector('#modal-title')", 5000);
  const modalInfo = await evaluate("({ title: document.querySelector('#modal-title').textContent, hasVerify: Boolean(document.getElementById('verify-form')), bodyLen: document.getElementById('modal-body').innerText.length })");
  check('详情弹窗：标题、事实与核验台', modalInfo.title.length > 0 && modalInfo.hasVerify && modalInfo.bodyLen > 300, JSON.stringify(modalInfo));
  await screenshot('ui-06-modal.png');
  await evaluate("document.getElementById('modal-close').click(); true");
  await waitFor("document.getElementById('food-modal').hidden", 5000);
  check('详情弹窗可关闭并恢复滚动', await evaluate("document.body.style.overflow === ''"), '');

  // 人文小记 & 审计
  await evaluate("document.querySelector('.nav-btn[data-view=\"ethics\"]').click(); true");
  await waitFor("document.getElementById('view-ethics').classList.contains('is-active')", 5000);
  await evaluate("document.querySelector('#audit-samples [data-audit-sample=\"hallucinated\"]').click(); document.getElementById('btn-audit').click(); true");
  await waitFor("!document.getElementById('audit-result').hidden && document.querySelector('#audit-result .risk-banner')", 15000);
  const auditInfo = await evaluate("({ banner: document.querySelector('#audit-result .risk-banner strong').textContent, flags: document.querySelectorAll('#audit-result .flag-item').length, text: document.querySelector('#audit-result').innerText.slice(0, 160) })");
  check('幻觉审计沙盒：错误样例命中风险', /风险/.test(auditInfo.banner) && auditInfo.flags >= 3, JSON.stringify(auditInfo));
  await evaluate("document.getElementById('btn-intro-template').click(); true");
  await waitFor("!document.getElementById('intro-result').hidden && document.querySelector('#intro-result .intro-article')", 20000);
  const introInfo = await evaluate("({ title: document.querySelector('#intro-result .intro-article h3')?.textContent, stations: document.querySelectorAll('#intro-result .intro-station').length, audit: document.querySelector('#intro-result .audit-result .risk-banner strong')?.textContent, mode: state.lastIntro?.mode, ids: state.introIds })");
  check('人文小记：证据模板生成并附整篇审计', introInfo.stations >= 1 && introInfo.mode === 'template' && Boolean(introInfo.audit), JSON.stringify(introInfo));
  await screenshot('ui-07-ethics.png');

  // 评估页（尚未生成指标时应优雅显示占位）
  await evaluate("document.querySelector('.nav-btn[data-view=\"eval\"]').click(); true");
  await waitFor("state.evalLoaded || document.querySelector('#eval-tables .limitations-box')", 15000);
  const evalInfo = await evaluate("({ overview: document.getElementById('eval-overview').innerText.slice(0, 60), references: document.querySelectorAll('#references-list li').length, placeholders: document.querySelectorAll('#eval-metrics .skeleton-text').length })");
  check('评估页：后端状态、参考文献占位可显示', evalInfo.references >= 8 && evalInfo.overview.length > 0, JSON.stringify(evalInfo));
  await screenshot('ui-08-eval.png');

  // 无 JS 异常才通过
  check('运行时异常数', exceptions.length === 0, exceptions.join(' | ').slice(0, 500));
  check('Console error 数', consoleErrors.length === 0, consoleErrors.join(' | ').slice(0, 500));
  check('Log error 数', logErrors.length === 0, logErrors.join(' | ').slice(0, 500));

  const failed = checks.filter((item) => !item.ok);
  console.log(`\n汇总：${checks.length - failed.length}/${checks.length} 通过`);
  if (failed.length) {
    console.log('失败项：');
    for (const item of failed) console.log(`- ${item.label}: ${item.detail}`);
    process.exitCode = 1;
  }
} catch (error) {
  console.error('测试中断：', error.message);
  process.exitCode = 1;
} finally {
  try { ws.close(); } catch (_) { /* ignore */ }
  if (browserProc) {
    try {
      const killer = spawn('taskkill', ['/PID', String(browserProc.pid), '/T', '/F'], { stdio: 'ignore' });
      await new Promise((resolve) => { killer.on('exit', resolve); killer.on('error', resolve); });
    } catch (_) { /* ignore */ }
  }
}
