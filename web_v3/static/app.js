'use strict';

// Strict safe DOM helper using createElement + textContent (CSP Trusted Types compliant).
function el(tag, attrs = {}, text = null) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'className') node.className = v;
    else node.setAttribute(k, String(v));
  }
  if (text !== null && text !== undefined) node.textContent = String(text);
  return node;
}

function clear(node) {
  while (node.firstChild) node.removeChild(node.firstChild);
}

function kv(label, value, valueClass = '') {
  const row = el('div', { className: 'kv-row' });
  row.appendChild(el('span', { className: 'muted' }, label));
  row.appendChild(el('strong', { className: valueClass }, value === null || value === undefined ? 'unavailable' : value));
  return row;
}

// Accessible tab controller (keyboard arrows + hidden="until-found" beforematch sync).
const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
const panels = Array.from(document.querySelectorAll('[role="tabpanel"]'));

function activateTab(targetTab, focusTab = false) {
  for (const tab of tabs) {
    const selected = tab === targetTab;
    tab.setAttribute('aria-selected', selected ? 'true' : 'false');
    tab.tabIndex = selected ? 0 : -1;
  }
  for (const panel of panels) {
    const active = panel.id === targetTab.dataset.panel;
    if (active) {
      panel.removeAttribute('hidden');
      panel.tabIndex = 0;
    } else {
      panel.setAttribute('hidden', 'until-found');
      panel.removeAttribute('tabindex');
    }
  }
  if (focusTab) targetTab.focus();
  targetTab.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

for (const tab of tabs) {
  tab.tabIndex = tab.getAttribute('aria-selected') === 'true' ? 0 : -1;
  tab.addEventListener('click', () => activateTab(tab));
  tab.addEventListener('keydown', (e) => {
    const idx = tabs.indexOf(tab);
    let nextIdx = null;
    if (e.key === 'ArrowRight') nextIdx = (idx + 1) % tabs.length;
    else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + tabs.length) % tabs.length;
    else if (e.key === 'Home') nextIdx = 0;
    else if (e.key === 'End') nextIdx = tabs.length - 1;
    if (nextIdx !== null) {
      e.preventDefault();
      activateTab(tabs[nextIdx], true);
    }
  });
}

for (const panel of panels) {
  panel.addEventListener('beforematch', () => {
    const owner = tabs.find((t) => t.dataset.panel === panel.id);
    if (owner) activateTab(owner);
  });
}

async function fetchJson(url, options) {
  const resp = await fetch(url, options);
  const data = await resp.json();
  if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
  return data;
}

// 0. Automated Ticker + Expiration Analysis Console
let _pollTimer = null;

document.getElementById('btn-load-expiries').addEventListener('click', async () => {
  const ticker = document.getElementById('auto-ticker').value.trim().toUpperCase();
  const out = document.getElementById('auto-output');
  const sel = document.getElementById('auto-expiration');
  if (!ticker) {
    clear(out);
    out.appendChild(el('p', { className: 'warn-text' }, '請先輸入股票代碼（例如 AAPL）。'));
    return;
  }
  clear(out);
  out.appendChild(el('p', { className: 'muted' }, `正在向 IBKR Paper (4002) 查詢 ${ticker} 到期日…`));
  try {
    const res = await fetchJson(`/api/analyze/expirations?ticker=${encodeURIComponent(ticker)}`);
    clear(sel);
    sel.appendChild(el('option', { value: '' }, '自動挑選到期日'));
    for (const exp of (res.expirations || [])) {
      sel.appendChild(el('option', { value: exp }, exp));
    }
    clear(out);
    out.appendChild(kv(`${ticker} 可用到期日數`, (res.expirations || []).length, 'ok-text'));
  } catch (err) {
    clear(out);
    out.appendChild(el('p', { className: 'bad-text' }, `載入到期日失敗：${err.message}`));
  }
});

async function pollAnalysisJob(jobId) {
  const out = document.getElementById('auto-output');
  const btn = document.getElementById('btn-run-auto');
  try {
    const job = await fetchJson(`/api/analyze/status/${encodeURIComponent(jobId)}`);
    clear(out);
    out.appendChild(kv('任務 ID', job.job_id));
    out.appendChild(kv('標的 / 到期日', `${job.ticker} / ${job.expiration || '自動'}`));
    out.appendChild(kv('狀態', job.status, job.status === 'completed' ? 'ok-text' : (job.status === 'error' ? 'bad-text' : 'warn-text')));

    if (job.status === 'queued' || job.status === 'running') {
      out.appendChild(el('p', { className: 'muted' }, '正在執行完整分析流程（抓數據 → 68% 區間 → 四方向評分 → Net EV → 自動存檔）…'));
      _pollTimer = setTimeout(() => pollAnalysisJob(jobId), 2000);
      return;
    }

    btn.disabled = false;
    if (job.status === 'error') {
      out.appendChild(el('p', { className: 'bad-text' }, job.error || '分析執行失敗'));
      return;
    }
    const r = job.result || {};
    out.appendChild(kv('目前股價', r.current_price ?? 'unavailable'));
    out.appendChild(kv('期權鏈來源', r.option_chain_source || 'unavailable'));
    const dirLabel = r.direction
      ? `${r.direction}${r.direction_confidence ? `（信心：${r.direction_confidence}）` : ''}${r.technical_score != null ? ` | 日線技術 ${r.technical_score} 分` : ''}`
      : 'unavailable';
    out.appendChild(kv('綜合方向', dirLabel, r.direction === 'Bullish' ? 'ok-text' : (r.direction === 'Bearish' ? 'bad-text' : 'warn-text')));
    if (r.fundamental_grade) {
      const fScore = r.fundamental_score_pct != null ? ` (${r.fundamental_score_pct}%)` : '';
      out.appendChild(kv('基本面評級', `${r.fundamental_grade}${fScore}`));
    }
    if (r.implied_volatility_pct != null || r.historical_volatility_pct != null) {
      const ivText = r.implied_volatility_pct != null ? `IV ${Number(r.implied_volatility_pct).toFixed(2)}%` : 'IV —';
      const hvText = r.historical_volatility_pct != null ? `HV ${Number(r.historical_volatility_pct).toFixed(2)}%` : 'HV —';
      const ratioText = r.iv_hv_ratio != null ? `IV/HV ${Number(r.iv_hv_ratio).toFixed(2)}` : '';
      out.appendChild(kv('波動率環境', `${ivText} | ${hvText}${ratioText ? ` | ${ratioText}` : ''}${r.iv_environment ? ` (${r.iv_environment})` : ''}`));
    }
    if (r.risk_free_rate_pct != null || r.risk_free_rate_status) {
      const rateText = r.risk_free_rate_pct != null
        ? `${Number(r.risk_free_rate_pct).toFixed(3)}% (${r.risk_free_rate_source || 'unknown'})`
        : `unavailable (${r.risk_free_rate_source || 'unknown'})`;
      out.appendChild(kv('無風險利率', rateText, r.risk_free_rate_pct != null ? 'ok-text' : 'warn-text'));
    }
    if (r.expected_range_68 && r.expected_range_68.support != null && r.expected_range_68.resistance != null) {
      const movePct = r.expected_range_68.move_percentage != null ? ` (±${r.expected_range_68.move_percentage}%)` : '';
      out.appendChild(kv('68% 預期區間', `$${r.expected_range_68.support} ～ $${r.expected_range_68.resistance}${movePct}`));
    }
    out.appendChild(kv('最終決策', r.trade_recommendation || 'NO_TRADE', r.trade_recommendation === 'TRADE' ? 'ok-text' : 'warn-text'));
    out.appendChild(kv('建議策略', r.recommended_strategy || 'Observe / Wait'));
    out.appendChild(kv('建議行使價', r.recommended_strike ?? '無（未通過或觀望）'));
    if (r.structure_diagnostic && r.structure_diagnostic.preferred_structure) {
      out.appendChild(kv('診斷結構比較', `${r.structure_diagnostic.preferred_structure} — ${r.structure_diagnostic.reason || ''}`));
    }
    const reasons = Array.isArray(r.blocking_reasons) && r.blocking_reasons.length > 0
      ? r.blocking_reasons
      : (r.trade_reason ? [r.trade_reason] : []);
    if (reasons.length > 0) {
      out.appendChild(el('h3', {}, '決策 / 阻擋原因'));
      const ul = el('ul');
      for (const reason of reasons) {
        ul.appendChild(el('li', { className: 'muted' }, reason));
      }
      out.appendChild(ul);
    }
    if (Array.isArray(r.four_directions) && r.four_directions.length > 0) {
      out.appendChild(el('h3', {}, `四方向行使價評分（Module 22：${r.module22_status || 'unknown'} / ${r.module22_session_type || 'unknown'} / ${r.module22_execution_mode || 'unknown'}）`));
      const wrap = el('div', { className: 'table-scroll' });
      const table = el('table');
      const thead = el('thead');
      const headRow = el('tr');
      for (const h of ['方向', '狀態', '最佳行使價', '評分', '說明']) {
        headRow.appendChild(el('th', { scope: 'col' }, h));
      }
      thead.appendChild(headRow);
      table.appendChild(thead);
      const tbody = el('tbody');
      for (const d of r.four_directions) {
        const tr = el('tr');
        tr.appendChild(el('th', { scope: 'row' }, d.label || d.key));
        tr.appendChild(el('td', { className: d.status === 'analyzed' ? 'ok-text' : 'warn-text' }, d.status || 'unavailable'));
        tr.appendChild(el('td', { className: 'mono' }, d.best_strike != null ? `$${d.best_strike}` : '—'));
        tr.appendChild(el('td', { className: 'mono' }, d.score != null ? String(d.score) : '—'));
        tr.appendChild(el('td', { className: 'muted' }, d.reason || '—'));
        tbody.appendChild(tr);
      }
      table.appendChild(tbody);
      wrap.appendChild(table);
      out.appendChild(wrap);
    }
    if (r.report_files && r.report_files.json_file) {
      out.appendChild(kv('已存檔報告', r.report_files.json_file));
    }
    loadOverview().catch(() => {});
    loadArchive().catch(() => {});
  } catch (err) {
    btn.disabled = false;
    clear(out);
    out.appendChild(el('p', { className: 'bad-text' }, `查詢狀態失敗：${err.message}`));
  }
}

document.getElementById('form-auto-analyze').addEventListener('submit', async (e) => {
  e.preventDefault();
  if (_pollTimer) clearTimeout(_pollTimer);
  const ticker = document.getElementById('auto-ticker').value.trim().toUpperCase();
  const expiration = document.getElementById('auto-expiration').value.trim() || null;
  const useIbkr = document.getElementById('auto-use-ibkr').checked;
  const out = document.getElementById('auto-output');
  const btn = document.getElementById('btn-run-auto');
  btn.disabled = true;
  clear(out);
  out.appendChild(el('p', { className: 'muted' }, `已送出 ${ticker} 自動分析任務…`));
  try {
    const res = await fetchJson('/api/analyze/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ticker, expiration, use_ibkr: useIbkr }),
    });
    pollAnalysisJob(res.job_id);
  } catch (err) {
    btn.disabled = false;
    clear(out);
    out.appendChild(el('p', { className: 'bad-text' }, err.message));
  }
});

// 1. Overview
async function loadOverview() {
  const data = await fetchJson('/api/overview');
  document.getElementById('kpi-commit').textContent = (data.head_commit || 'unknown').slice(0, 7);
  document.getElementById('kpi-weights').textContent = `${data.active_weights_version || '—'} (${data.active_weights_status || '—'})`;
  document.getElementById('kpi-logs').textContent = String(data.followup_log_count ?? 0);
  document.getElementById('kpi-archive').textContent = String(data.archive_record_count ?? 0);
  document.getElementById('pill-weights').textContent = `weights: ${data.active_weights_version || '—'}`;

  const smokeEl = document.getElementById('smoke-summary');
  clear(smokeEl);
  if (data.paper_smoke) {
    const s = data.paper_smoke;
    smokeEl.appendChild(kv('探測時間 (UTC)', s.captured_at || '—'));
    smokeEl.appendChild(kv('IBKR Paper (4002)', s.ibkr?.status || '—', s.ibkr?.status === 'connected' ? 'ok-text' : 'bad-text'));
    smokeEl.appendChild(kv('Finviz', s.finviz?.status || '—', s.finviz?.status === 'available' ? 'ok-text' : 'warn-text'));
    const fh = s.finnhub?.endpoints || {};
    smokeEl.appendChild(kv('Finnhub Quote / Earnings', `${fh.quote?.status || '—'} / ${fh.earnings?.status || '—'}`));
    smokeEl.appendChild(kv('Finnhub Candles / Dividends', `${fh.candles?.status || '—'} / ${fh.dividends?.status || '—'}`, 'warn-text'));
  } else {
    smokeEl.appendChild(el('p', { className: 'muted' }, '尚未找到 Paper 冒煙紀錄。'));
  }

  const tbody = document.getElementById('logs-tbody');
  clear(tbody);
  for (const log of (data.followup_logs || [])) {
    const tr = el('tr');
    tr.appendChild(el('th', { scope: 'row', className: 'mono' }, log.name));
    tr.appendChild(el('td', { className: 'mono' }, log.file));
    tr.appendChild(el('td', {}, log.summary || '—'));
    tbody.appendChild(tr);
  }
}

// 2. Range & TP/SL Calculators
document.getElementById('form-range').addEventListener('submit', async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const body = {
    stock_price: Number(fd.get('stock_price')),
    implied_volatility_pct: Number(fd.get('implied_volatility_pct')),
    days_to_expiration: Number(fd.get('days_to_expiration')),
    target_price: fd.get('target_price') ? Number(fd.get('target_price')) : null,
  };
  const out = document.getElementById('range-output');
  clear(out);
  try {
    const res = await fetchJson('/api/tools/range-anchor', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    const levels = res.ranges?.results || {};
    for (const key of ['68%', '80%', '90%', '95%']) {
      if (levels[key]) {
        out.appendChild(kv(`${key} 區間`, `$${levels[key].support} ～ $${levels[key].resistance} (±${levels[key].move_percentage}%)`));
      }
    }
    if (res.target_anchor) {
      const a = res.target_anchor;
      out.appendChild(kv('目標價 σ 距離', `${a.distance_in_sigma} σ（${a.position_label}）`, a.within_68_pct ? 'ok-text' : 'warn-text'));
    }
  } catch (err) {
    out.appendChild(el('p', { className: 'bad-text' }, err.message));
  }
});

document.getElementById('form-tpsl').addEventListener('submit', async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const body = {
    strategy_type: fd.get('strategy_type'),
    option_type: fd.get('option_type'),
    strike: Number(fd.get('strike')),
    entry_premium: Number(fd.get('entry_premium')),
    remaining_days_at_exit: Number(fd.get('remaining_days_at_exit')),
    implied_volatility_pct: Number(fd.get('implied_volatility_pct')),
    underlying_target_price: fd.get('underlying_target_price') ? Number(fd.get('underlying_target_price')) : null,
    underlying_stop_price: fd.get('underlying_stop_price') ? Number(fd.get('underlying_stop_price')) : null,
    iv_shift_pct: Number(fd.get('iv_shift_pct') || 0),
    risk_free_rate_pct: Number(fd.get('risk_free_rate_pct') || 0),
    use_american: fd.get('use_american') === 'on',
  };
  const out = document.getElementById('tpsl-output');
  clear(out);
  try {
    const res = await fetchJson('/api/tools/tp-sl-translate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (res.status !== 'available') {
      out.appendChild(el('p', { className: 'warn-text' }, `unavailable: ${res.reason}`));
      return;
    }
    out.appendChild(kv('定價模型', res.pricing_model));
    if (res.take_profit) {
      out.appendChild(kv(
        `止盈 @ $${res.take_profit.underlying_price}`,
        `權利金 $${res.take_profit.estimated_option_premium} | 每張 $${res.take_profit.pnl_per_contract} (${res.take_profit.return_pct_on_entry_premium}%)`,
        res.take_profit.pnl_per_contract >= 0 ? 'ok-text' : 'bad-text'
      ));
    }
    if (res.stop_loss) {
      out.appendChild(kv(
        `止損 @ $${res.stop_loss.underlying_price}`,
        `權利金 $${res.stop_loss.estimated_option_premium} | 每張 $${res.stop_loss.pnl_per_contract} (${res.stop_loss.return_pct_on_entry_premium}%)`,
        res.stop_loss.pnl_per_contract >= 0 ? 'ok-text' : 'bad-text'
      ));
    }
  } catch (err) {
    out.appendChild(el('p', { className: 'bad-text' }, err.message));
  }
});

// 3. Layer-2 Environment Synthesis
document.getElementById('form-env').addEventListener('submit', async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const body = {
    fundamental_health_score: fd.get('fundamental_health_score') ? Number(fd.get('fundamental_health_score')) : null,
    trend: fd.get('trend') || null,
    momentum_score: fd.get('momentum_score') ? Number(fd.get('momentum_score')) : null,
    iv_hv_ratio: fd.get('iv_hv_ratio') ? Number(fd.get('iv_hv_ratio')) : null,
    iv_rank: fd.get('iv_rank') ? Number(fd.get('iv_rank')) : null,
    days_to_event: fd.get('days_to_event') ? Number(fd.get('days_to_event')) : null,
  };
  const out = document.getElementById('env-output');
  clear(out);
  try {
    const res = await fetchJson('/api/tools/environment', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    out.appendChild(kv('權重版本', res.weights_version));
    out.appendChild(kv('環境姿態', res.posture, res.posture === 'unavailable' ? 'warn-text' : 'ok-text'));
    out.appendChild(kv('偏好策略', (res.favored_strategies || []).join(', ') || '無（觀望）'));
    for (const [k, v] of Object.entries(res.components || {})) {
      out.appendChild(kv(k, v));
    }
    if ((res.reasons || []).length) {
      const ul = el('ul', { className: 'clean-list' });
      for (const r of res.reasons) ul.appendChild(el('li', {}, r));
      out.appendChild(ul);
    }
  } catch (err) {
    out.appendChild(el('p', { className: 'bad-text' }, err.message));
  }
});

// 4. Archive & Attribution
async function loadArchive(params = new URLSearchParams()) {
  const qs = params.toString();
  const data = await fetchJson(`/api/archive${qs ? '?' + qs : ''}`);

  const calEl = document.getElementById('cal-output');
  clear(calEl);
  const cal = data.calibration || {};
  calEl.appendChild(kv('校準判定', cal.calibration_verdict || 'not_calibrated', 'warn-text'));
  calEl.appendChild(kv('Brier Score', cal.brier_score ?? 'unavailable'));
  calEl.appendChild(kv('已標記樣本數', cal.sample_count ?? 0));

  const attrEl = document.getElementById('attr-output');
  clear(attrEl);
  const attr = data.error_attribution || {};
  attrEl.appendChild(kv('可歸因 / 總筆數', `${attr.attributed_count ?? 0} / ${attr.total_records ?? 0}`));
  for (const [cause, cnt] of Object.entries(attr.cause_counts || {})) {
    attrEl.appendChild(kv(cause, cnt));
  }

  const tbody = document.getElementById('archive-tbody');
  clear(tbody);
  if (!(data.records || []).length) {
    const tr = el('tr');
    tr.appendChild(el('td', { colspan: '6', className: 'muted' }, '目前尚無符合條件的 module63 分類存檔紀錄（Stage 6 啟動 Paper RTH 收集後會自動顯示）。'));
    tbody.appendChild(tr);
    return;
  }
  for (const rec of data.records) {
    const tr = el('tr');
    tr.appendChild(el('th', { scope: 'row', className: 'mono' }, rec.ticker || '—'));
    tr.appendChild(el('td', {}, rec.selected_strategy || '—'));
    tr.appendChild(el('td', { className: 'mono' }, rec.selected_expiry || '—'));
    tr.appendChild(el('td', { className: 'mono' }, rec.selected_strike ?? '—'));
    tr.appendChild(el('td', {}, rec.tags?.iv_regime || '—'));
    tr.appendChild(el('td', {}, rec.outcome_status || 'unlabeled'));
    tbody.appendChild(tr);
  }
}

document.getElementById('form-archive').addEventListener('submit', (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  const params = new URLSearchParams();
  for (const [k, v] of fd.entries()) {
    if (String(v).trim()) params.set(k, String(v).trim());
  }
  loadArchive(params);
});

// 5. Weights
async function loadWeights() {
  const data = await fetchJson('/api/weights');
  const container = document.getElementById('weights-list');
  clear(container);
  for (const cfg of (data.configs || [])) {
    const box = el('div', { className: 'result-box' });
    box.appendChild(kv('檔案', cfg.filename));
    box.appendChild(kv('版本 / 狀態', `${cfg.weights_version} / ${cfg.status}`, cfg.status === 'active_baseline' ? 'ok-text' : 'warn-text'));
    box.appendChild(kv('核准者', cfg.approved_by || 'pending_human_approval'));
    container.appendChild(box);
  }
}

Promise.all([loadOverview(), loadArchive(), loadWeights()]).catch((err) => {
  console.error('Initialization failed:', err);
});
