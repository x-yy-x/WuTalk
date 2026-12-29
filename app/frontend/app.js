/* WuTalk 沪语通 — 前端逻辑（原生 JS，无构建、无外部依赖） */
(() => {
  'use strict';

  // ============================================================ 常量
  const EXAMPLES = {
    other: ['阿姨，今朝还有豇豆炒肉伐？', '请问有 gang 豆炒肉伐？', '搿个几钿一份？'],
    me: ['这个小笼多少钱一份？', '来两碗牛肉面，不要放香菜。', '谢谢你！'],
  };
  const MODE_LABELS = { rules: '规则词典', llm: 'LLM 生成', rules_fallback: '规则兜底', bailian_ast: '百炼 AST' };
  const STYLE_LABELS = { polite: '礼貌', casual: '日常' };
  const LANGUAGE_LABELS = { shanghainese: '沪语', mandarin: '普通话', code_mixed: '沪普混说' };
  const COMM_SCENE_LABELS = { hospital: '医院问诊' };
  const COMM_STATUS_LABELS = {
    in_progress: '进行中',
    waiting_confirmation: '待确认',
    ready: '可执行 · 信息齐备',
  };
  const STATE_LABEL_MAP = {
    UNDERSTOOD: '信息明确',
    UNCERTAIN: '识别不确定',
    AMBIGUOUS: '存在歧义',
    INCOMPLETE: '信息不完整',
    CONFIRMED: '已确认',
  };
  const FIELD_LABEL_MAP = {
    medicine_name: '药名', dosage: '剂量', allergy: '过敏史', duration: '持续时间',
    appointment_time: '预约时间', food: '菜品', materials: '材料',
  };
  const FACT_LABELS = {
    symptom: '症状',
    duration: '持续时间',
    medicine_name: '药名',
    dosage: '剂量',
    allergy: '过敏史',
    appointment_time: '预约时间',
    food: '菜品',
    materials: '材料',
    quantity: '数量',
    price: '价格',
    location: '地点',
    deadline: '时间',
  };
  const MAX_TEXT = 500;
  const MAX_AUDIO = 20 * 1024 * 1024;

  // ============================================================ 工具
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (c) => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));

  class ApiError extends Error {
    constructor(message, code, status, data) {
      super(message);
      this.name = 'ApiError';
      this.code = code || null;
      this.status = status || 0;
      this.data = data || null;
    }
  }

  async function api(path, options = {}) {
    const init = { method: options.method || 'GET', headers: {} };
    if (options.formData) {
      init.body = options.formData;
    } else if (options.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(options.body);
    }
    let response;
    try {
      response = await fetch(path, init);
    } catch (err) {
      throw new ApiError('无法连接应用服务，请确认后端（8000 端口）仍在运行。');
    }
    let data = null;
    try { data = await response.json(); } catch (err) { /* 非 JSON 响应 */ }
    if (!response.ok) {
      const error = data && data.error ? data.error : null;
      const message = (error && error.message)
        || (data && typeof data.detail === 'string' ? data.detail : '')
        || `请求失败（HTTP ${response.status}）`;
      throw new ApiError(message, error && error.code, response.status, data);
    }
    return data;
  }

  function toast(message, kind = 'info') {
    if (!message) return;
    const stack = $('#toast-stack');
    if (!stack) return;
    const el = document.createElement('div');
    el.className = `toast ${kind}`;
    el.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    el.textContent = message;
    el.title = '点击关闭';
    el.addEventListener('click', () => el.remove());
    stack.appendChild(el);
    while (stack.children.length > 4) stack.firstElementChild.remove();
    setTimeout(() => el.remove(), kind === 'error' ? 6500 : 4200);
  }

  function formatClock(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false });
  }

  function formatShortDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    return d.toDateString() === new Date().toDateString()
      ? formatClock(iso)
      : `${d.getMonth() + 1}月${d.getDate()}日`;
  }

  function confClass(value) {
    if (value === 'high') return 'conf-high';
    if (value === 'medium') return 'conf-medium';
    if (value === 'low') return 'conf-low';
    return 'conf-neutral';
  }

  function confLabel(value) {
    if (value === null || value === undefined) return '未提供';
    if (typeof value === 'number') return Number.isFinite(value) ? `${Math.round(value * 100)}%` : '未提供';
    return { high: '高', medium: '中', low: '低' }[value] || String(value);
  }

  function modeTag(mode) {
    if (!mode) return '';
    return `<span class="mode-tag" title="该轮理解/翻译结果的生成方式">${esc(MODE_LABELS[mode] || mode)}</span>`;
  }

  function languageLabel(code) {
    return LANGUAGE_LABELS[code] || code || '';
  }

  function displayTextOf(turn) {
    return turn.corrected_text || turn.text || (turn.asr && turn.asr.dialect_text) || '';
  }

  function normalizeTurn(data) {
    return {
      id: data.turn_id, session_id: data.session_id, seq: data.seq, speaker: data.speaker,
      input_type: data.input_type, text: data.text, asr: data.asr || null,
      understanding: data.understanding || null, generation: data.generation || null,
      error: data.error || null, mode: data.mode || null, corrected_text: data.corrected_text || null,
      created_at: data.created_at, input_audio_url: data.input_audio_url || null,
    };
  }

  // ============================================================ 状态
  const state = {
    mode: 'mock',
    health: null,
    scenarios: {},
    activeTab: 'dialogue',
    speaker: 'other',
    engine: 'local',
    style: 'polite',
    sessionId: null,
    sceneDescription: '',
    autoEnd: true,
    live: null,
    personalTerms: [],
    turns: [],
    sessions: [],
    busy: false,
    pendingText: '',
    recording: false,
    recorder: null,
    recStream: null,
    recChunks: [],
    recStartedAt: 0,
    recTimer: null,
    favorites: [],
    dictLoaded: false,
    dictEntries: [],
    dictTotal: 0,
    dictQuery: '',
    lexiconCache: {},
    lexLoaded: false,
    lexEntries: [],
    lexTotal: 0,
    lexQuery: '',
    lexEditing: null,
    lexBusy: false,
    composeStyle: 'polite',
    composeResult: null,
    composeBusy: false,
    ttsBusy: new Set(),
    ttsErrors: {},
    correcting: {},
    playingKey: null,
    currentAudio: null,
    modalEntry: null,
    sessionQuery: '',
    summary: null,
    summaryBusy: false,
    communicationState: null,
  };

  let dictSearchTimer = null;
  let lexSearchTimer = null;
  let sessionSearchTimer = null;

  // ============================================================ 渲染：通用
  function updateModeBadge() {
    const badge = $('#mode-badge');
    const label = $('#mode-text');
    const demo = $('#demo-note');
    const health = state.health;
    if (!badge || !label) return;
    if (!health) {
      badge.dataset.mode = 'error';
      label.textContent = '服务未连接';
      badge.title = '无法读取 /api/health，点击重试';
      if (demo) demo.hidden = true;
      return;
    }
    const services = health.services || {};
    const names = { asr: '语音识别', understanding: '理解/翻译', tts: '语音合成' };
    const notes = [];
    let down = 0;
    Object.keys(names).forEach((key) => {
      const svc = services[key] || {};
      if (svc.reachable === false) down += 1;
      let detail = '';
      if (svc.detail && typeof svc.detail === 'object') {
        detail = Object.entries(svc.detail)
          .map(([a, b]) => `${a}=${b && typeof b === 'object' ? JSON.stringify(b) : b}`)
          .join(', ');
      }
      notes.push(`${names[key]}：${svc.status || '未知'}${detail ? `（${detail}）` : ''}`);
    });
    if (state.mode === 'mock') {
      badge.dataset.mode = 'mock';
      label.textContent = '演示模式 · Mock';
      badge.title = `演示模式：语音识别为固定样例，语音合成为预生成音频，理解与翻译走本地规则。\n${notes.join('\n')}\n点击重新检查。`;
      if (demo) demo.hidden = false;
    } else if (down > 0) {
      badge.dataset.mode = 'warn';
      label.textContent = `实时模式 · ${down} 个服务离线`;
      badge.title = `${notes.join('\n')}\n点击重新检查。`;
      if (demo) demo.hidden = true;
    } else {
      badge.dataset.mode = 'live';
      label.textContent = '实时模式 · Live';
      badge.title = `${notes.join('\n')}\n点击重新检查。`;
      if (demo) demo.hidden = true;
    }
  }

  function renderExamples() {
    const list = EXAMPLES[state.speaker] || [];
    const root = $('#example-chips');
    if (!root) return;
    root.innerHTML = list.map((t) => (
      `<button type="button" class="example-chip" data-example-text="${esc(t)}">${esc(t)}</button>`
    )).join('');
  }

  function renderSessions() {
    const list = $('#session-list');
    if (!list) return;
    list.innerHTML = state.sessions.map((s) => {
      const active = s.id === state.sessionId;
      const meta = `${s.turn_count ? `${s.turn_count} 轮` : '暂无内容'} · ${formatShortDate(s.updated_at)}`;
      return `<li class="session-item ${active ? 'is-active' : ''}">
        <button type="button" class="session-load" data-session-id="${esc(s.id)}" title="${esc(s.title)}">
          <span class="session-title">${esc(s.title || '新对话')}</span>
          <span class="session-meta">${esc(meta)}</span>
        </button>
        <button type="button" class="session-delete" data-delete-session="${esc(s.id)}" aria-label="删除会话" title="删除会话">×</button>
      </li>`;
    }).join('');
    const empty = $('#session-empty');
    if (empty) {
      empty.hidden = state.sessions.length > 0;
      empty.textContent = state.sessionQuery
        ? `没有找到包含「${state.sessionQuery}」的会话。`
        : '还没有会话。开始第一句对话吧。';
    }
    updateSessionActions();
  }

  function updateSessionActions() {
    const hasSession = Boolean(state.sessionId) && state.turns.length > 0;
    const summaryBtn = $('#summary-btn');
    if (summaryBtn) {
      summaryBtn.disabled = !hasSession || state.summaryBusy;
      summaryBtn.textContent = state.summaryBusy ? '⏳ 生成中…' : '📋 对话小结';
    }
    const md = $('#export-md-btn');
    const json = $('#export-json-btn');
    if (md) {
      md.classList.toggle('is-disabled', !hasSession);
      md.setAttribute('href', hasSession ? `/api/history/${encodeURIComponent(state.sessionId)}/export?format=md` : '#');
    }
    if (json) {
      json.classList.toggle('is-disabled', !hasSession);
      json.setAttribute('href', hasSession ? `/api/history/${encodeURIComponent(state.sessionId)}/export?format=json` : '#');
    }
  }

  function summaryItemHtml(item) {
    const evidence = Array.isArray(item.evidence) ? item.evidence : [];
    const refs = evidence.map((id) => {
      const turn = state.turns.find((t) => t.id === id);
      const label = turn && turn.seq != null ? `第 ${turn.seq} 轮` : `依据 ${id}`;
      return `<button type="button" class="evidence-ref" data-goto-turn="${esc(id)}" title="回到原话">${esc(label)}</button>`;
    }).join('');
    return `<li class="summary-item"><span class="summary-item-text">${esc(item.text || '')}</span><span class="summary-status">${esc(item.status || '待确认')}</span>${refs}</li>`;
  }

  function summarySectionHtml(title, items) {
    if (!Array.isArray(items) || items.length === 0) return '';
    return `<div class="summary-section"><p class="summary-section-title">${esc(title)}</p><ul class="summary-list">${items.map(summaryItemHtml).join('')}</ul></div>`;
  }

  function renderSummary() {
    const panel = $('#summary-panel');
    if (!panel) return;
    const s = state.summary;
    if (!s) { panel.hidden = true; panel.innerHTML = ''; return; }
    panel.innerHTML = `
      <div class="summary-head">
        <span class="result-kicker">📋 对话小结</span>
        <span class="mode-tag">${esc(MODE_LABELS[s.mode] || s.mode || '—')}</span>
        ${s.turns_used ? `<span class="hint">基于最近 ${esc(String(s.turns_used))} 轮</span>` : ''}
        ${s.timing_ms != null ? `<span class="hint">耗时 ${Math.round(s.timing_ms)} ms</span>` : ''}
        <button type="button" class="summary-close" data-close-summary aria-label="关闭小结" title="关闭小结">✕</button>
      </div>
      <p class="summary-text">${esc(s.summary || '（没有摘要内容）')}</p>
      ${summarySectionHtml('待办', s.todos)}
      ${summarySectionHtml('关键信息', s.facts)}
      ${summarySectionHtml('材料清单', s.materials)}
      <p class="hint summary-note">以上内容由${s.mode === 'llm' ? '本地 LLM ' : '规则'}基于对话整理，标「待确认」；请以原文为准。点击「第 N 轮」可回到原话核对。</p>
    `;
    panel.hidden = false;
  }

  async function requestSummary() {
    if (state.summaryBusy || state.busy) return;
    if (!state.sessionId || state.turns.length === 0) { toast('当前还没有可小结的对话。', 'info'); return; }
    state.summaryBusy = true;
    updateSessionActions();
    try {
      const data = await api('/api/summary', { method: 'POST', body: { session_id: state.sessionId } });
      const s = data.summary || {};
      state.summary = {
        summary: s.summary || '',
        todos: Array.isArray(s.todos) ? s.todos : [],
        facts: Array.isArray(s.facts) ? s.facts : [],
        materials: Array.isArray(s.materials) ? s.materials : [],
        mode: data.mode || 'rules',
        turns_used: data.turns_used,
        timing_ms: data.timing_ms,
      };
      renderSummary();
      const panel = $('#summary-panel');
      if (panel) panel.scrollIntoView({ behavior: 'smooth', block: 'start' });
      if (data.mode === 'rules_fallback') toast('LLM 暂时不可用，本次小结为规则兜底（仅轮次统计）。', 'warn');
    } catch (err) {
      toast(err.message || '生成对话小结失败，请稍后重试。', 'error');
    } finally {
      state.summaryBusy = false;
      updateSessionActions();
    }
  }

  // ============================================================ 会话沟通状态
  function factValueText(value) {
    if (Array.isArray(value)) {
      return value.map((v) => {
        if (v && typeof v === 'object') {
          const inner = v.value !== undefined ? v.value : (v.text !== undefined ? v.text : v);
          return Array.isArray(inner) ? inner.join('、') : (typeof inner === 'string' ? inner : JSON.stringify(inner));
        }
        return String(v);
      }).filter(Boolean).join('、');
    }
    if (value && typeof value === 'object') {
      if (value.value !== undefined) return factValueText(value.value);
      return JSON.stringify(value);
    }
    return value === null || value === undefined ? '' : String(value);
  }

  function renderCommunicationState() {
    const panel = $('#comm-state-card');
    if (!panel) return;
    const cs = state.communicationState;
    if (!cs || typeof cs !== 'object') {
      panel.hidden = true;
      panel.innerHTML = '';
      return;
    }
    const sceneCode = cs.scene || '';
    const sceneName = cs.scene_name || COMM_SCENE_LABELS[sceneCode] || sceneCode || '当前场景';
    const status = cs.status || 'in_progress';
    const statusLabel = COMM_STATUS_LABELS[status] || status;

    const facts = (cs.confirmed_facts && typeof cs.confirmed_facts === 'object') ? cs.confirmed_facts : {};
    const factItems = Object.entries(facts).map(([field, item]) => {
      const raw = item && typeof item === 'object' && !Array.isArray(item) ? item.value : item;
      const text = factValueText(raw);
      if (!text) return '';
      const label = FACT_LABELS[field] || field;
      const turnId = item && typeof item === 'object' && !Array.isArray(item) ? item.turn_id : null;
      const turn = turnId ? state.turns.find((t) => t.id === turnId) : null;
      const turnLabel = turn && turn.seq != null ? `第 ${turn.seq} 轮` : '';
      return `<li class="comm-fact"><span class="comm-fact-key">${esc(label)}</span><span class="comm-fact-val">${esc(text)}</span>${turnLabel ? `<span class="comm-fact-turn">${esc(turnLabel)}</span>` : ''}</li>`;
    }).filter(Boolean);

    const pending = Array.isArray(cs.pending) ? cs.pending : [];
    const pendingItems = pending.filter((p) => p && typeof p === 'object').map((p) => {
      const label = p.label || FACT_LABELS[p.field] || p.field || '待确认信息';
      const question = p.question || '';
      const sev = p.severity === 'high' ? ' is-high' : '';
      return `<li class="comm-pending-item${sev}">
        <span class="comm-pending-text"><strong>${esc(label)}</strong>${question ? `：${esc(question)}` : ''}</span>
        ${question ? `<button type="button" class="btn btn-ghost btn-sm comm-ask-btn" data-use-reply="${esc(question)}">用这句话问对方 →</button>` : ''}
      </li>`;
    });

    const factsHtml = factItems.length
      ? `<div class="comm-section"><span class="comm-section-label">已确认信息</span><ul class="comm-fact-list">${factItems.join('')}</ul></div>`
      : '';
    const pendingHtml = pendingItems.length
      ? `<div class="comm-section"><span class="comm-section-label">待确认 / 待补充</span><ul class="comm-pending-list">${pendingItems.join('')}</ul></div>`
      : '';

    panel.innerHTML = `
      <div class="comm-state-head">
        <span class="comm-state-title">🗂 本会话沟通状态</span>
        <span class="scene-badge comm-scene" data-scene="${esc(sceneCode)}">场景 · ${esc(sceneName)}</span>
        <span class="comm-status status-${esc(status)}">${esc(statusLabel)}</span>
      </div>
      ${factsHtml}
      ${pendingHtml}
    `;
    panel.hidden = false;
  }

  function syncCommunicationState(dataOrState) {
    let cs = null;
    if (dataOrState && typeof dataOrState === 'object') {
      if (Object.prototype.hasOwnProperty.call(dataOrState, 'communication_state')) {
        cs = dataOrState.communication_state || null;
      } else if (dataOrState.session && typeof dataOrState.session === 'object'
        && Object.prototype.hasOwnProperty.call(dataOrState.session, 'communication_state')) {
        cs = dataOrState.session.communication_state || null;
      } else if (dataOrState.confirmed_facts || Array.isArray(dataOrState.pending)
        || ['in_progress', 'waiting_confirmation', 'ready'].includes(dataOrState.status)
        || dataOrState.scene_name) {
        cs = dataOrState;
      }
    }
    state.communicationState = cs && typeof cs === 'object' ? cs : null;
    renderCommunicationState();
    return state.communicationState;
  }

  async function refreshCommunicationState() {
    if (!state.sessionId) {
      syncCommunicationState({ communication_state: null });
      return null;
    }
    const sessionId = state.sessionId;
    try {
      const data = await api(`/api/history/${encodeURIComponent(sessionId)}/state`);
      if (state.sessionId !== sessionId) return null;
      return syncCommunicationState(data && typeof data === 'object' ? data : { communication_state: null });
    } catch (err) {
      // 静默忽略：获取状态失败不影响对话主流程
      return null;
    }
  }

  function highlightTerms(text, terms, turnId, lowSpans) {
    const source = String(text || '');
    const explain = new Set((terms || []).filter((t) => typeof t === 'string' && t.length > 0));
    const lowMap = new Map();
    for (const span of (lowSpans || [])) {
      if (span && typeof span.term === 'string' && span.term.length > 0) lowMap.set(span.term, span.confidence);
    }
    const candidates = Array.from(new Set([...explain, ...lowMap.keys()]))
      .filter((t) => source.includes(t))
      .sort((a, b) => b.length - a.length);
    if (!candidates.length) return esc(source);
    let html = '';
    let i = 0;
    while (i < source.length) {
      let matched = null;
      for (const term of candidates) {
        if (source.startsWith(term, i)) { matched = term; break; }
      }
      if (matched) {
        const low = lowMap.has(matched);
        const conf = low ? confLabel(lowMap.get(matched)) : '';
        if (explain.has(matched)) {
          const title = low ? `低置信片段（声学后验 ${conf}），点击查看词条` : '点击查看词条';
          html += `<button type="button" class="term-link${low ? ' lowconf' : ''}" data-open-term="${esc(matched)}"${turnId ? ` data-turn-id="${esc(turnId)}"` : ''} title="${esc(title)}">${esc(matched)}</button>`;
        } else {
          html += `<span class="lowconf-token" title="低置信片段（声学后验 ${esc(conf)}），请核对原话或与对方确认">${esc(matched)}</span>`;
        }
        i += matched.length;
      } else {
        html += esc(source[i]);
        i += 1;
      }
    }
    return html;
  }

  // ============================================================ 渲染：对话
  function inputAudioButton(turn) {
    if (!turn.input_audio_url) return '';
    return `<button type="button" class="btn btn-ghost btn-sm" data-play-url="${esc(turn.input_audio_url)}" data-play-key="in:${esc(turn.id)}" data-label-start="▶ 原声" data-label-stop="⏸ 暂停"><span class="play-label">▶ 原声</span></button>`;
  }

  function ttsControls(turn) {
    const gen = turn.generation;
    if (!gen) return '';
    const busy = state.ttsBusy.has(turn.id);
    const error = state.ttsErrors[turn.id];
    const key = `tts:${turn.id}`;
    const parts = [];
    const referenceOnly = gen.reference_only === true;
    const clarificationConfirm = !!(gen.clarification && gen.clarification.requires_confirmation);
    if (referenceOnly || clarificationConfirm) {
      const why = referenceOnly
        ? '当前为参考译文（待确认），请先补充/确认关键信息'
        : '还有关键信息待确认，请先补充/确认';
      parts.push(`<button type="button" class="btn btn-primary btn-sm" disabled title="${esc(why)}">▶ 播放沪语</button>`);
      parts.push('<span class="hint">请先补充/确认关键信息后再合成沪语。</span>');
    } else if (gen.tts_audio_url) {
      const playing = state.playingKey === key;
      parts.push(`<button type="button" class="btn btn-primary btn-sm ${playing ? 'is-playing' : ''}" data-play-url="${esc(gen.tts_audio_url)}" data-play-key="${esc(key)}" data-label-start="▶ 播放沪语" data-label-stop="⏸ 暂停"><span class="play-label">${playing ? '⏸ 暂停' : '▶ 播放沪语'}</span></button>`);
      parts.push(`<a class="btn btn-ghost btn-sm" href="${esc(gen.tts_audio_url)}" download="wutalk-${esc(turn.id)}.wav">⬇ 下载 WAV</a>`);
    } else if (gen.needs_confirmation) {
      parts.push('<button type="button" class="btn btn-primary btn-sm" disabled title="原话里有不确定的词，请先确认">▶ 播放沪语</button>');
      parts.push('<span class="hint">请先确认原话，再合成语音。</span>');
    } else if (busy) {
      parts.push('<button type="button" class="btn btn-primary btn-sm" disabled><span class="spinner small" aria-hidden="true"></span> 合成中…</button>');
    } else {
      parts.push(`<button type="button" class="btn btn-primary btn-sm" data-action="tts" data-turn-id="${esc(turn.id)}">${error ? '↻ 重新合成沪语' : '▶ 合成并播放沪语'}</button>`);
    }
    if (busy) parts.push('<p class="hint tts-hint" style="flex-basis:100%">首次合成可能需要加载模型，通常十几秒，请稍候…</p>');
    if (error && !busy) parts.push(`<p class="inline-error" style="flex-basis:100%">${esc(error)}</p>`);
    if (gen.tts_audio_url) {
      const extra = [];
      if (gen.tts_duration_s) extra.push(`约 ${Number(gen.tts_duration_s).toFixed(1)} 秒`);
      if (gen.tts_timing_ms) extra.push(`合成 ${Math.round(gen.tts_timing_ms)} ms`);
      if (extra.length) parts.push(`<span class="hint" style="flex-basis:100%">${esc(extra.join(' · '))}</span>`);
      if (state.mode === 'mock') parts.push('<p class="hint" style="flex-basis:100%">演示模式：播放的是预生成样例音频，不是当前文本的实时合成。</p>');
    }
    return parts.join('');
  }

  function renderUnderstanding(turn, u) {
    const explanations = Array.isArray(u.explanations) ? u.explanations : [];
    const entities = u.entities && typeof u.entities === 'object' ? u.entities : {};
    const chips = [];
    const pushChip = (label, value) => {
      if (value) chips.push(`<span class="entity-chip"><strong>${esc(label)}</strong>${esc(value)}</span>`);
    };
    if (Array.isArray(entities.food) && entities.food.length) pushChip('菜品', entities.food.join('、'));
    if (Array.isArray(entities.materials) && entities.materials.length) pushChip('食材 / 材料', entities.materials.join('、'));
    if (entities.quantity) pushChip('数量', entities.quantity);
    if (entities.price) pushChip('价格', entities.price);
    const extraLabels = { symptom: '症状', medicine_name: '药名', dosage: '剂量', allergy: '过敏', duration: '持续时间', appointment_time: '预约时间' };
    for (const [key, label] of Object.entries(extraLabels)) {
      const val = entities[key];
      if (Array.isArray(val) && val.length) pushChip(label, val.join('、'));
      else if (typeof val === 'string' && val) pushChip(label, val);
    }

    const sceneCode = u.scene || 'general';
    const sceneName = (state.scenarios[sceneCode] && state.scenarios[sceneCode].name) || sceneCode;
    const expChips = explanations.map((e) => `
      <button type="button" class="explain-chip" data-open-term="${esc(e.term)}" data-turn-id="${esc(turn.id)}" title="点击查看词条：${esc(e.term)}">
        <span class="ec-term">${esc(e.term)}</span>
        ${e.meaning ? `<span class="ec-meaning">${esc(e.meaning)}</span>` : ''}
        <span class="ec-dot ${confClass(e.confidence)}" title="词条置信度：${esc(confLabel(e.confidence))}"></span>
      </button>`).join('');

    const clarifications = Array.isArray(u.clarifications) ? u.clarifications : [];
    const clarification = (u.clarification && typeof u.clarification === 'object') ? u.clarification : null;
    const stateLabelMap = STATE_LABEL_MAP;
    const fieldLabelMap = FIELD_LABEL_MAP;
    let clarifyHtml = '';
    let stateChip = '';
    if (clarification) {
      const st = clarification.state || 'UNDERSTOOD';
      stateChip = `<span class="state-chip state-${esc(st)}" title="沟通状态（信息明确/识别不确定/存在歧义/信息不完整/已确认）">状态 · ${esc(stateLabelMap[st] || st)}</span>`;
      const issues = Array.isArray(clarification.issues) ? clarification.issues : [];
      const warnings = Array.isArray(clarification.warnings) ? clarification.warnings : [];
      if (issues.length || warnings.length || clarification.safety_note) {
        let issueHtml = '';
        let needTextConfirm = false;
        issues.forEach((issue) => {
          if (issue.type === 'low_asr_confidence' || issue.type === 'ambiguous_term') {
            needTextConfirm = true;
            const term = issue.term || '';
            const conf = (issue.confidence !== null && issue.confidence !== undefined)
              ? `声学置信度 ${Math.round(Number(issue.confidence) * 100)}%` : '';
            const cands = (Array.isArray(issue.candidates) ? issue.candidates : []).filter((c) => c && c !== term);
            issueHtml += `<div class="clarify-item">
              <span>${issue.type === 'ambiguous_term' ? '这里有歧义：' : '我听到的是'}</span><span class="clarify-term">“${esc(term)}”</span>
              ${conf ? `<span class="hint">${esc(conf)}</span>` : ''}
              <button type="button" class="btn btn-ghost btn-sm" data-confirm-turn="${esc(turn.id)}" data-confirm-text="${esc(displayTextOf(turn))}">✓ 对，就这样</button>
              ${cands.map((c) => `<button type="button" class="btn btn-ghost btn-sm" data-confirm-turn="${esc(turn.id)}" data-confirm-from="${esc(issue.term)}" data-confirm-to="${esc(c)}">改成「${esc(c)}」</button>`).join('')}
            </div>`;
          } else if (issue.type === 'missing_field') {
            const label = fieldLabelMap[issue.field] || issue.field;
            issueHtml += `<div class="clarify-item">
              <span>缺少关键信息：<b>${esc(label)}</b></span>
              ${issue.question ? `<button type="button" class="btn btn-ghost btn-sm" data-use-reply="${esc(issue.question)}">用这句话问对方 →</button>` : ''}
            </div>`;
          }
        });
        clarifyHtml = `<div class="clarify-card${clarification.strict ? ' is-strict' : ''}" data-clarify-turn="${esc(turn.id)}">
          <div class="clarify-title">⚠ 沟通确认 · ${esc(stateLabelMap[st] || st)}</div>
          ${issueHtml}
          ${warnings.map((w) => `<p class="alert alert-warn">⚠ ${esc(w)}</p>`).join('')}
          <div class="clarify-actions">
            ${needTextConfirm ? `<button type="button" class="btn btn-primary btn-sm" data-confirm-turn="${esc(turn.id)}" data-confirm-text="${esc(displayTextOf(turn))}">✓ 原话没错，继续</button>` : ''}
            <button type="button" class="btn btn-ghost btn-sm" data-action="correct" data-turn-id="${esc(turn.id)}">✎ 改一下原话</button>
          </div>
          <p class="hint">确认/补充后会重新计算普通话释义、场景和回应建议。${clarification.safety_note ? ' ' + esc(clarification.safety_note) : ''}</p>
        </div>`;
      }
    } else if (u.needs_confirmation) {
      const items = clarifications.length ? clarifications.map((item) => {
        const conf = (item.confidence !== null && item.confidence !== undefined)
          ? `声学置信度 ${Math.round(Number(item.confidence) * 100)}%` : '';
        const cands = (Array.isArray(item.candidates) ? item.candidates : []).filter((c) => c && c !== item.term);
        return `<div class="clarify-item">
          <span>我听到的是</span><span class="clarify-term">“${esc(item.term)}”</span>
          ${conf ? `<span class="hint">${esc(conf)}</span>` : ''}
          <button type="button" class="btn btn-ghost btn-sm" data-confirm-turn="${esc(turn.id)}" data-confirm-text="${esc(displayTextOf(turn))}">✓ 对，就这样</button>
          ${cands.map((c) => `<button type="button" class="btn btn-ghost btn-sm" data-confirm-turn="${esc(turn.id)}" data-confirm-from="${esc(item.term)}" data-confirm-to="${esc(c)}">改成「${esc(c)}」</button>`).join('')}
        </div>`;
      }).join('') : `<div class="clarify-item">${esc(u.suggested_response || '请确认一下原话')}</div>`;
      clarifyHtml = `<div class="clarify-card" data-clarify-turn="${esc(turn.id)}">
        <div class="clarify-title">⚠ 这句话里有不确定的词，请确认原话：</div>
        ${items}
        <div class="clarify-actions">
          <button type="button" class="btn btn-primary btn-sm" data-confirm-turn="${esc(turn.id)}" data-confirm-text="${esc(displayTextOf(turn))}">✓ 原话没错，继续</button>
          <button type="button" class="btn btn-ghost btn-sm" data-action="correct" data-turn-id="${esc(turn.id)}">✎ 改一下</button>
        </div>
        <p class="hint">确认后会重新计算普通话释义、场景和回应建议；改过的词会自动记住。</p>
      </div>`;
    }
    const dialectTerms = Array.isArray(u.dialect_terms) ? u.dialect_terms : [];
    const dialectTermsHtml = dialectTerms.length ? `
      <div class="dialect-terms">
        <div class="section-title">沪语词理解</div>
        <ul class="dialect-term-list">
          ${dialectTerms.filter((t) => t && typeof t === 'object').map((t) => {
            const surface = t.surface || '';
            const canonical = t.canonical || '';
            const uncertain = t.confidence === 'low' || t.source === 'llm_guess';
            const pairHtml = (surface && canonical && canonical !== surface)
              ? `${esc(surface)}<span class="dt-arrow">→</span>${esc(canonical)}`
              : esc(surface || canonical);
            const meta = [];
            if (t.meaning) meta.push(`<span class="dt-meaning">${esc(t.meaning)}</span>`);
            if (t.reading) meta.push(`<span class="dt-reading">读音 /${esc(t.reading)}/</span>`);
            if (t.confidence) meta.push(`<span class="conf-chip ${confClass(t.confidence)}">置信度 ${esc(confLabel(t.confidence))}</span>`);
            if (t.source) meta.push(`<span class="dt-source">来源：${esc(t.source)}</span>`);
            const evidence = Array.isArray(t.evidence) ? t.evidence : [];
            const evidenceHtml = evidence.length
              ? `<span class="dt-evidence">依据：${evidence.map((e) => {
                if (e && typeof e === 'object') {
                  const text = e.text || e.snippet || e.turn_id || e.value || '';
                  return esc(typeof text === 'string' ? text : JSON.stringify(text));
                }
                return esc(String(e));
              }).join(' · ')}</span>`
              : '';
            return `<li class="dialect-term${uncertain ? ' is-guess' : ''}">
              <span class="dt-pair">${pairHtml}</span>
              ${meta.join('')}
              ${uncertain ? '<span class="dt-guess">推测，请确认</span>' : ''}
              ${evidenceHtml}
            </li>`;
          }).join('')}
        </ul>
      </div>` : '';
    const outputCards = Array.isArray(u.output_cards) ? u.output_cards : [];
    const outputCardsHtml = outputCards.map((card) => {
      const items = Array.isArray(card.items) ? card.items : [];
      const copyText = [card.title, ...items.map((i) => `${i.label}：${i.value}`), card.note || ''].filter(Boolean).join('\n');
      return `<div class="output-card">
        <div class="output-card-head"><span>📋 ${esc(card.title || '信息卡')}</span><button type="button" class="link-btn" data-copy-text="${esc(copyText)}">复制信息卡</button></div>
        <ul class="output-card-items">${items.map((i) => `<li><span class="oc-label">${esc(i.label)}</span><span class="${i.status === '缺少' ? 'oc-missing' : 'oc-value'}">${esc(i.value)}</span></li>`).join('')}</ul>
        ${card.note ? `<p class="hint">${esc(card.note)}</p>` : ''}
      </div>`;
    }).join('');
    return `
      <div class="understanding-block">
        <div class="understanding-head">
          <span class="scene-badge" data-scene="${esc(sceneCode)}">场景 · ${esc(sceneName)}</span>
          <span class="intent-chip">意图 · ${esc(u.intent || '—')}</span>
          <span class="conf-chip ${confClass(u.confidence)}" title="规则/模型给出的理解置信等级，不是声学概率">理解置信度 ${esc(confLabel(u.confidence))}</span>
          ${stateChip}
          ${modeTag(turn.mode)}
          ${u.timing_ms != null ? `<span class="hint">耗时 ${Math.round(u.timing_ms)} ms</span>` : ''}
        </div>
        ${clarifyHtml}
        ${outputCardsHtml}
        ${chips.length ? `<div class="entities">${chips.join('')}</div>` : ''}
        ${explanations.length ? `<div class="explanations"><div class="section-title">方言词语 · 点击看词条</div><div class="explain-list">${expChips}</div></div>` : ''}
        ${dialectTermsHtml}
        ${u.suggested_response ? `
          <div class="suggest-card">
            <div class="suggest-head"><span title="这是给“我”（普通话使用者）的回应建议；点击后切到「我说普通话」并填入">💬 建议“我”这样回应（普通话）</span><button type="button" class="link-btn" data-use-reply="${esc(u.suggested_response)}">用这句话回复 →</button></div>
            <p>${esc(u.suggested_response)}</p>
            ${u.suggested_response_alt && u.suggested_response_alt !== u.suggested_response ? `<div class="suggest-alt"><span class="hint">也可以说（换成普通话后由我说）：</span><button type="button" class="link-btn" data-use-reply="${esc(u.suggested_response_alt)}">${esc(u.suggested_response_alt)}</button></div>` : ''}
          </div>` : ''}
        <div class="evidence-line">依据：${(Array.isArray(u.evidence) && u.evidence.length) ? u.evidence.map(esc).join(' · ') : '—'}</div>
      </div>`;
  }

  function renderGeneration(turn) {
    const g = turn.generation;
    return `
      <div class="result-block">
        <div class="result-head">
          <span class="result-kicker">沪语表达</span>
          <span class="intent-chip">${esc(STYLE_LABELS[g.style] || g.style || '日常')}语气</span>
          ${modeTag(g.mode || turn.mode)}
          ${g.reference_only ? '<span class="ref-only-badge" title="当前场景需要先补充/确认关键信息，此译文仅供参考">参考译文（待确认）</span>' : ''}
          <button type="button" class="link-btn" data-copy-text="${esc(g.wu_text)}" style="margin-left:auto">复制</button>
        </div>
        <p class="wu-text${g.reference_only ? ' is-reference' : ''}">${esc(g.wu_text)}</p>
        ${g.note ? `<p class="gen-note">${esc(g.note)}</p>` : ''}
        ${g.needs_confirmation ? '<p class="alert alert-warn">⚠ 原话里有不确定的词，翻译可能不准确。请先确认原话，再合成语音。</p>' : ''}
        ${(g.clarification && ((g.clarification.issues || []).length || (g.clarification.warnings || []).length)) ? `<div class="clarify-card${g.clarification.strict ? ' is-strict' : ''}">
          <div class="clarify-title">⚠ 沟通确认 · ${esc(STATE_LABEL_MAP[g.clarification.state] || g.clarification.state)}</div>
          ${(g.clarification.warnings || []).map((w) => `<p class="alert alert-warn">⚠ ${esc(w)}</p>`).join('')}
          ${(g.clarification.issues || []).filter((i) => i.type === 'missing_field').map((i) => `<div class="clarify-item"><span>缺少关键信息：<b>${esc(FIELD_LABEL_MAP[i.field] || i.field)}</b></span>${i.question ? `<button type="button" class="btn btn-ghost btn-sm" data-use-reply="${esc(i.question)}">用这句话问对方 →</button>` : ''}</div>`).join('')}
          ${g.clarification.safety_note ? `<p class="hint">${esc(g.clarification.safety_note)}</p>` : ''}
        </div>` : ''}
        ${g.confidence ? `<div class="bubble-meta"><span class="conf-chip ${confClass(g.confidence)}">翻译置信度 ${esc(confLabel(g.confidence))}</span>${(g.evidence || []).length ? `<span>依据：${esc((g.evidence || []).join(' · '))}</span>` : ''}</div>` : ''}
        <div class="result-actions">${ttsControls(turn)}</div>
      </div>`;
  }

  function renderCorrectionForm(turn, draft) {
    return `
      <form class="correction-form" data-correct-form="${esc(turn.id)}">
        <label for="corr-${esc(turn.id)}">纠正这段转写（会作为反馈保存，并用于后续对话的上下文）</label>
        <textarea id="corr-${esc(turn.id)}" name="corrected" rows="2" maxlength="500">${esc(draft)}</textarea>
        <div class="correction-actions">
          <button type="submit" class="btn btn-primary btn-sm">保存纠正</button>
          <button type="button" class="btn btn-ghost btn-sm" data-action="cancel-correct" data-turn-id="${esc(turn.id)}">取消</button>
        </div>
      </form>`;
  }

  function renderTurn(turn) {
    const time = formatClock(turn.created_at);
    const uid = turn.id;
    const errorBlock = turn.error
      ? `<p class="inline-error" role="alert">${esc(turn.error.message || '该模块暂时不可用，其余内容仍可查看。')}</p>`
      : '';

    if (turn.speaker === 'me') {
      const gen = turn.generation;
      return `
        <article class="turn turn--me" data-turn="${esc(uid)}">
          <header class="turn-head">
            <span class="who who-me">🙋 我 · 普通话</span>
            <span class="turn-time">${esc(time)}</span>
            <span class="turn-tools">${inputAudioButton(turn)}</span>
          </header>
          <div class="bubble bubble-me">
            <div class="bubble-label">${turn.input_type === 'audio' ? '录音识别 · 普通话' : '文字输入 · 普通话'}</div>
            <p class="turn-text">${esc(turn.text || '')}</p>
            ${turn.asr && turn.asr.dialect_text && turn.asr.dialect_text !== turn.text ? `<div class="bubble-meta"><span>识别原文：${esc(turn.asr.dialect_text)}</span></div>` : ''}
          </div>
          ${errorBlock}
          ${gen ? renderGeneration(turn) : ''}
        </article>`;
    }

    const text = displayTextOf(turn);
    const exps = turn.understanding && Array.isArray(turn.understanding.explanations)
      ? turn.understanding.explanations : [];
    const terms = exps.map((e) => e.term).filter(Boolean);
    const asr = turn.asr || null;
    const engineKey = asr && asr.source === 'bailian_ast' ? 'ast' : (asr && asr.source === 'text_input' ? 'text' : 'local');
    const engineLabel = engineKey === 'ast' ? '百炼 AST 纯直译'
      : (engineKey === 'text' ? '文字输入 · 本地理解' : '本地 ASR+LLM');
    const isAst = engineKey === 'ast';
    const lowSpans = asr && Array.isArray(asr.low_conf_spans) ? asr.low_conf_spans.filter((s) => s && s.term) : [];
    const corrections = asr && Array.isArray(asr.corrections) ? asr.corrections.filter((c) => c && c.from && c.to) : [];
    const appliedCorrections = corrections.filter((c) => c.applied);
    const pendingCorrections = corrections.filter((c) => !c.applied);
    const metaBits = [];
    if (asr) {
      if (asr.source === 'bailian_ast') {
        metaBits.push(`引擎：百炼 AST${asr.ast_model ? `（${asr.ast_model}）` : ''}`);
        if (asr.timing_ms != null) metaBits.push(`AST ${Math.round(asr.timing_ms)} ms`);
      } else if (asr.source === 'text_input') {
        metaBits.push('文字输入');
      } else {
        if (asr.language) metaBits.push(`语言判断：${languageLabel(asr.language)}`);
        metaBits.push(`声学置信度：${asr.confidence === null || asr.confidence === undefined ? '模型未提供' : confLabel(asr.confidence)}`);
        if (asr.timing_ms != null) metaBits.push(`识别 ${Math.round(asr.timing_ms)} ms`);
        if (asr.duration_s) metaBits.push(`时长 ${Number(asr.duration_s).toFixed(1)} 秒`);
      }
    }
    const mandarin = asr && typeof asr.mandarin === 'string' ? asr.mandarin.trim() : '';
    const draft = state.correcting[uid];
    const showCorrection = typeof draft === 'string';

    return `
      <article class="turn turn--other turn--engine-${engineKey}" data-turn="${esc(uid)}">
        <header class="turn-head">
          <span class="who who-other">🧑‍🍳 对方 · 沪语</span>
          <span class="turn-time">${esc(time)}</span>
          <span class="turn-tools">${inputAudioButton(turn)}</span>
        </header>
        <div class="bubble bubble-other">
          <div class="bubble-label"><span class="engine-pill engine-pill--${engineKey}">${engineLabel}</span>${isAst ? 'AST 输出的沪语转写' : '听到的沪语转写'} ${(turn.corrected_text || appliedCorrections.length) ? '<span class="tag tag-corrected">已纠正</span>' : ''}</div>
          <p class="transcript">${highlightTerms(text, terms, uid, lowSpans)}</p>
          ${(appliedCorrections.length || (asr && asr.dialect_text && asr.dialect_text !== text)) ? `<div class="correction-box">
            <div class="correction-title">🔧 已按语境纠错</div>
            ${appliedCorrections.map((c) => `<span class="correction-item">${esc(c.from)} → <b>${esc(c.to)}</b>${(c.evidence && c.evidence.length) ? `<span class="correction-evidence">${esc(c.evidence.join(' · '))}</span>` : ''}</span>`).join('')}
            ${asr && asr.dialect_text && asr.dialect_text !== text ? `<div class="correction-original">识别原文：${esc(asr.dialect_text)}</div>` : ''}
            <div class="correction-hint">如纠错不对，可点下方「纠正转写」改回原话。</div>
          </div>` : ''}
          ${pendingCorrections.length ? `<div class="candidate-box"><span class="lowconf-title">可能的纠正</span>${pendingCorrections.map((c) => `<button type="button" class="candidate-chip" data-apply-correction="1" data-corr-from="${esc(c.from)}" data-corr-to="${esc(c.to)}" data-turn-id="${esc(uid)}">${esc(c.from)} → ${esc(c.to)}？</button>`).join('')}</div>` : ''}
          ${metaBits.length ? `<div class="bubble-meta">${metaBits.map((b) => `<span>${esc(b)}</span>`).join('')}</div>` : ''}
          ${lowSpans.length ? `<div class="lowconf-row"><span class="lowconf-title">低置信片段</span>${lowSpans.map((s) => `<span class="lowconf-pill" title="声学后验概率，不是词条/理解置信度">${esc(s.term)} · ${esc(confLabel(s.confidence))}</span>`).join('')}<span class="lowconf-hint">声学后验偏低，请核对原话或向对方确认</span></div>` : ''}
        </div>
        ${mandarin ? `<div class="meaning"><span class="meaning-tag">${isAst ? '百炼 AST 普通话译文' : '普通话释义'}</span><span class="meaning-text">${esc(mandarin)}</span></div>` : ''}
        ${isAst ? '<p class="engine-note engine-note--ast">纯 AST 对照：本句只展示百炼 AST 的转写与译文，不调用本地 ASR、读音纠错、LLM 理解、场景判断或建议回复。</p>' : ''}
        ${errorBlock}
        ${turn.understanding ? renderUnderstanding(turn, turn.understanding) : ''}
        <div class="turn-foot">
          <span class="spacer"></span>
          ${isAst ? '' : `<button type="button" class="link-btn" data-action="correct" data-turn-id="${esc(uid)}">✎ 纠正转写</button>`}
          <button type="button" class="link-btn" data-copy-text="${esc(text)}">复制原文</button>
        </div>
        ${showCorrection ? renderCorrectionForm(turn, draft) : ''}
      </article>`;
  }

  function updateChatVisibility() {
    const welcome = $('#welcome');
    const pending = $('#pending-card');
    if (welcome) welcome.hidden = state.turns.length > 0 || state.busy;
    if (pending) pending.hidden = !state.busy;
    if (state.busy && state.pendingText) {
      const label = $('#pending-text');
      if (label) label.textContent = state.pendingText;
    }
  }

  function renderTurns() {
    const list = $('#turn-list');
    if (!list) return;
    list.innerHTML = state.turns.map(renderTurn).join('');
    updateChatVisibility();
    updatePlayButtons();
    syncComposerState();
  }

  function updateEngineHint() {
    const hint = $('#engine-hint');
    if (!hint) return;
    let text = '';
    if (state.speaker === 'me') {
      text = '当前“我说普通话”始终走本地链路生成沪语表达';
    } else if (state.engine === 'bailian_ast') {
      text = '百炼 AST：纯直译对照，不经过本地纠错、LLM 或建议回复';
    } else {
      text = '本地 ASR+LLM：保留原文、读音纠错、场景理解与建议回复';
    }
    hint.textContent = text;
    hint.classList.toggle('is-ast', state.speaker !== 'me' && state.engine === 'bailian_ast');
  }

  function setEngine(engine, { persist = true, silent = false } = {}) {
    if (!['local', 'bailian_ast'].includes(engine)) return;
    state.engine = engine;
    for (const btn of $$('.engine-btn')) {
      const on = btn.dataset.engine === engine;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    }
    try { if (persist) localStorage.setItem('wutalk_engine', engine); } catch (err) { /* ignore */ }
    updateEngineHint();
  }

  function setSpeaker(speaker) {
    if (speaker !== 'other' && speaker !== 'me') return;
    state.speaker = speaker;
    for (const btn of $$('.speaker-btn')) {
      const on = btn.dataset.speaker === speaker;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', String(on));
    }
    const input = $('#text-input');
    if (input) {
      input.placeholder = speaker === 'other'
        ? '输入对方说的沪语（或点下方录音/上传），例如：今朝有生煎馒头伐？'
        : '输入你想说的普通话，例如：这个小笼多少钱一份？';
    }
    const styleField = $('#style-field');
    if (styleField) styleField.classList.toggle('is-dim', speaker !== 'me');
    const recordLabel = $('#record-label');
    if (recordLabel && !state.recording) recordLabel.textContent = speaker === 'me' ? '录我说' : '录对方说';
    const uploadLabel = $('#upload-label');
    if (uploadLabel) uploadLabel.textContent = speaker === 'me' ? '上传我的语音' : '上传对方语音';
    const roleHint = $('#role-hint');
    if (roleHint) {
      roleHint.textContent = speaker === 'other'
        ? '当前：对方（沪语使用者）在说 → 系统自动转写、按场景纠错并理解，给出“我”（普通话使用者）的回应建议。'
        : '当前：我（普通话使用者）在说 → 生成沪语表达，并可合成沪语语音给对面听（语气选择生效）。';
    }
    updateEngineHint();
    renderExamples();
  }

  function setComposerStatus(text, isError = false) {
    const el = $('#composer-status');
    if (!el) return;
    el.textContent = text || '';
    el.classList.toggle('is-error', !!isError);
  }

  function autoResizeTextarea() {
    const ta = $('#text-input');
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = `${Math.min(ta.scrollHeight, 150)}px`;
  }

  function syncComposerState() {
    const busy = state.busy;
    const input = $('#text-input');
    const hasText = input && input.value.trim().length > 0;
    const send = $('#send-btn');
    if (send) send.disabled = busy || !hasText;
    const record = $('#record-btn');
    if (record) record.disabled = busy;
    const upload = $('#upload-btn');
    if (upload) upload.disabled = busy;
    const undo = $('#undo-btn');
    if (undo) undo.disabled = busy || !state.sessionId || !state.turns.length;
    const style = $('#style-select');
    if (style) style.disabled = busy;
    for (const btn of $$('.speaker-btn')) btn.disabled = busy;
    for (const btn of $$('.engine-btn')) btn.disabled = busy;
    const newBtn = $('#new-session-btn');
    if (newBtn) newBtn.disabled = busy;
  }

  function applyUseReply(text, message) {
    if (!text) return;
    setSpeaker('me');
    const input = $('#text-input');
    if (input) {
      input.value = text;
      syncComposerState();
      autoResizeTextarea();
      input.focus();
    }
    scrollToBottom();
    toast(message || '已切到「我说普通话」并填入建议回应；点「发送」即可生成沪语表达和语音。', 'info');
  }

  function scrollToBottom(smooth = true) {
    requestAnimationFrame(() => {
      const el = $('#chat-scroll');
      if (!el) return;
      const reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      if (smooth && !reduce) el.scrollTo({ top: el.scrollHeight, behavior: 'smooth' });
      else el.scrollTop = el.scrollHeight;
    });
  }

  // ============================================================ 音频播放
  function updatePlayButtons() {
    for (const btn of $$('[data-play-key]')) {
      const on = state.playingKey === btn.dataset.playKey;
      btn.classList.toggle('is-playing', on);
      const label = btn.querySelector('.play-label');
      if (label) label.textContent = on ? (btn.dataset.labelStop || '⏸ 暂停') : (btn.dataset.labelStart || '▶ 播放');
    }
  }

  function stopAudio() {
    if (state.currentAudio) {
      try { state.currentAudio.pause(); } catch (err) { /* ignore */ }
      state.currentAudio = null;
    }
    state.playingKey = null;
    updatePlayButtons();
  }

  function playAudioFor(key, url) {
    if (state.currentAudio && state.playingKey === key) { stopAudio(); return; }
    if (state.currentAudio) {
      try { state.currentAudio.pause(); } catch (err) { /* ignore */ }
      state.currentAudio = null;
    }
    let audio;
    try { audio = new Audio(url); } catch (err) {
      state.playingKey = null; updatePlayButtons(); toast('无法播放音频。', 'error'); return;
    }
    state.currentAudio = audio;
    state.playingKey = key;
    audio.addEventListener('ended', () => {
      if (state.currentAudio === audio) { state.currentAudio = null; state.playingKey = null; updatePlayButtons(); }
    });
    audio.addEventListener('error', () => {
      if (state.currentAudio === audio) { state.currentAudio = null; state.playingKey = null; updatePlayButtons(); toast('音频播放失败，请重新合成或检查文件。', 'error'); }
    });
    updatePlayButtons();
    const promise = audio.play();
    if (promise && promise.catch) {
      promise.catch((err) => {
        if (state.currentAudio === audio) { state.currentAudio = null; state.playingKey = null; updatePlayButtons(); }
        toast(`浏览器未能播放音频：${(err && err.message) || '请重试'}`, 'error');
      });
    }
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      toast('已复制到剪贴板', 'success');
    } catch (err) {
      try {
        const ta = document.createElement('textarea');
        ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select();
        document.execCommand('copy'); ta.remove();
        toast('已复制到剪贴板', 'success');
      } catch (err2) { toast('复制失败，请手动选择文本复制。', 'error'); }
    }
  }

  // ============================================================ 确认 / 个人纠错词
  async function confirmTurn(turnId, correctedText) {
    try {
      const data = await api(`/api/turns/${encodeURIComponent(turnId)}/confirm`, {
        method: 'POST', body: { corrected_text: correctedText },
      });
      if (data.turn) {
        const updated = normalizeTurn({ ...data.turn, turn_id: data.turn.id });
        const idx = state.turns.findIndex((x) => x.id === turnId);
        if (idx >= 0) state.turns[idx] = updated;
      }
      if (data.communication_state !== undefined) syncCommunicationState(data);
      else await refreshCommunicationState();
      renderTurns(); renderSummary();
      await loadSessions();
      await loadPersonalTerms();
      toast('已按确认后的原话重新理解。', 'success');
    } catch (err) {
      toast(err.message || '确认失败，请重试。', 'error');
    }
  }

  async function loadPersonalTerms() {
    try {
      const data = await api('/api/personal-terms');
      state.personalTerms = Array.isArray(data.terms) ? data.terms : [];
      renderPersonalTerms();
    } catch (err) { /* 忽略：不影响主流程 */ }
  }

  function renderPersonalTerms() {
    const list = $('#personal-terms-list');
    const empty = $('#personal-terms-empty');
    const count = $('#personal-terms-count');
    if (!list) return;
    const terms = state.personalTerms || [];
    if (count) count.textContent = String(terms.length);
    if (empty) empty.hidden = terms.length > 0;
    list.innerHTML = terms.map((t) => `
      <li>
        <span class="pt-pair">${esc(t.from)} → ${esc(t.to)}</span>
        <span class="hint">${t.source === 'manual' ? '手动添加' : '来自纠错反馈'}</span>
        ${t.count > 1 ? `<span class="hint">×${esc(String(t.count))}</span>` : ''}
        <button type="button" class="btn btn-ghost btn-sm" data-delete-pt="${esc(String(t.id))}">删除</button>
      </li>`).join('');
  }

  async function addPersonalTerm() {
    const fromEl = $('#pt-from');
    const toEl = $('#pt-to');
    const src = ((fromEl && fromEl.value) || '').trim();
    const dst = ((toEl && toEl.value) || '').trim();
    if (!src || !dst) { toast('请填写「听错/错写」和「正确写法」。', 'info'); return; }
    if (src === dst) { toast('前后两个词不能相同。', 'info'); return; }
    try {
      await api('/api/personal-terms', { method: 'POST', body: { from: src, to: dst } });
      if (fromEl) fromEl.value = '';
      if (toEl) toEl.value = '';
      await loadPersonalTerms();
      toast(`已记住：${src} → ${dst}`, 'success');
    } catch (err) { toast(err.message || '添加失败', 'error'); }
  }

  // ============================================================ 会话场景描述
  const SCENE_PRESETS = [
    '食堂点餐：我在学校食堂窗口点菜，对方是食堂阿姨。',
    '社区服务：我在社区事务受理中心办事，对方工作人员习惯说沪语。',
    '家庭交流：我在家里和上海长辈聊天。',
    '医院问诊：我在医院和医生沟通，对方习惯说沪语。',
  ];

  function syncSceneUI() {
    const input = $('#scene-description-input');
    const select = $('#scene-preset');
    const value = state.sceneDescription || '';
    if (input && input.value !== value) input.value = value;
    if (select) {
      if (!value) select.value = '';
      else if (SCENE_PRESETS.includes(value)) select.value = value;
      else select.value = '__custom__';
    }
  }

  async function saveSceneDescription(value) {
    state.sceneDescription = (value || '').trim().slice(0, 200);
    syncSceneUI();
    if (!state.sessionId) return;
    try {
      const data = await api(`/api/history/${encodeURIComponent(state.sessionId)}/scene`, {
        method: 'POST', body: { scene_description: state.sceneDescription || null },
      });
      if (data.session) {
        const s = state.sessions.find((x) => x.id === state.sessionId);
        if (s) s.scene_description = data.session.scene_description;
      }
    } catch (err) { toast(err.message || '保存场景描述失败', 'error'); }
  }

  // ============================================================ 会话与轮次
  async function refreshHealth() {
    try {
      const health = await api('/api/health');
      state.health = health;
      state.mode = health.mode === 'live' ? 'live' : 'mock';
    } catch (err) {
      state.health = null;
    }
    updateModeBadge();
  }

  async function loadSessions() {
    try {
      const q = (state.sessionQuery || '').trim();
      const url = q ? '/api/history?q=' + encodeURIComponent(q) : '/api/history';
      const data = await api(url);
      state.sessions = Array.isArray(data.sessions) ? data.sessions : [];
      renderSessions();
    } catch (err) { toast('加载会话列表失败：' + err.message, 'error'); }
  }

  function closeSidebar() {
    const sidebar = $('#sidebar');
    const scrim = $('#sidebar-scrim');
    if (sidebar) sidebar.classList.remove('is-open');
    if (scrim) scrim.hidden = true;
  }

  function openSidebar() {
    const sidebar = $('#sidebar');
    const scrim = $('#sidebar-scrim');
    if (sidebar) sidebar.classList.add('is-open');
    if (scrim) scrim.hidden = false;
  }

  function resetChatState() {
    stopAudio();
    state.sessionId = null;
    state.turns = [];
    state.correcting = {};
    state.ttsErrors = {};
    state.ttsBusy = new Set();
    state.summary = null;
    state.summaryBusy = false;
    state.communicationState = null;
    renderCommunicationState();
  }

  function clearSessionSearch() {
    if (!state.sessionQuery && !($('#session-search-input') && $('#session-search-input').value)) return;
    state.sessionQuery = '';
    const search = $('#session-search-input');
    if (search) search.value = '';
    loadSessions();
  }

  function newSession() {
    if (state.busy) { toast('正在处理上一句，请稍等…', 'info'); return; }
    resetChatState();
    state.sceneDescription = '';
    syncSceneUI();
    clearSessionSearch();
    renderTurns(); renderSummary(); renderSessions(); closeSidebar();
    scrollToBottom(false);
    const input = $('#text-input');
    if (input) input.focus();
  }

  async function openSession(id) {
    if (state.busy) { toast('正在处理上一句，请稍等…', 'info'); return; }
    try {
      const data = await api('/api/history?session_id=' + encodeURIComponent(id));
      resetChatState();
      state.sessionId = id;
      state.turns = Array.isArray(data.turns) ? data.turns : [];
      state.sceneDescription = (data.session && data.session.scene_description) || '';
      syncCommunicationState(data);
      syncSceneUI();
      clearSessionSearch();
      renderTurns(); renderSummary(); renderSessions(); closeSidebar();
      scrollToBottom(false);
    } catch (err) {
      toast(err.message || '加载会话失败', 'error');
      syncSceneUI();
    await loadSessions();
    }
  }

  async function submitTurn({ text = null, file = null }) {
    if (state.busy) return false;
    state.busy = true;
    state.pendingText = file
      ? '正在识别语音，请稍候…'
      : (state.speaker === 'me' ? '正在生成沪语表达…' : '正在理解这句话…');
    updateChatVisibility();
    syncComposerState();
    setComposerStatus(state.pendingText);
    scrollToBottom();
    try {
      let data;
      if (file) {
        const fd = new FormData();
        fd.append('file', file, file.name || 'audio.webm');
        fd.append('speaker', state.speaker);
        fd.append('style', state.style);
        fd.append('engine', state.engine);
        if (state.sessionId) fd.append('session_id', state.sessionId);
        fd.append('scene_description', (state.sceneDescription || '').trim());
        data = await api('/api/dialogue/turn', { method: 'POST', formData: fd });
      } else {
        const body = { text, speaker: state.speaker, style: state.style, engine: state.engine,
          scene_description: (state.sceneDescription || '').trim() };
        if (state.sessionId) body.session_id = state.sessionId;
        data = await api('/api/dialogue/turn', { method: 'POST', body });
      }
      if (data.session_id) state.sessionId = data.session_id;
      if (data.scene_description !== undefined) {
        state.sceneDescription = data.scene_description || '';
        syncSceneUI();
      }
      if (data.turn_id) {
        state.turns.push(normalizeTurn(data));
        state.summary = null;
        renderSummary();
        if (data.error) toast(data.error.message || '部分结果暂不可用，已保留可看的内容。', 'warn');
        if (data.communication_state !== undefined) syncCommunicationState(data);
        else if (state.sessionId) await refreshCommunicationState();
        await loadSessions();
        return true;
      }
      if (data.communication_state !== undefined) syncCommunicationState(data);
      else if (state.sessionId) await refreshCommunicationState();
      toast((data.error && data.error.message) || '没有拿到识别结果，请重试。', 'error');
      return false;
    } catch (err) {
      toast(err.message || '发送失败，请重试。', 'error');
      return false;
    } finally {
      state.busy = false;
      state.pendingText = '';
      setComposerStatus('');
      renderTurns();
      syncComposerState();
      updateSessionActions();
      scrollToBottom();
    }
  }

  async function undoLastTurn() {
    if (state.busy) return;
    if (!state.sessionId || !state.turns.length) {
      toast('当前没有可撤回的消息。', 'info');
      return;
    }
    const last = state.turns[state.turns.length - 1];
    state.busy = true;
    syncComposerState();
    try {
      const data = await api(`/api/history/${encodeURIComponent(state.sessionId)}/undo`, { method: 'POST' });
      state.turns = state.turns.filter((t) => t.id !== data.removed_turn_id);
      if (data.communication_state !== undefined) syncCommunicationState(data);
      else await refreshCommunicationState();
      if (last && last.input_type === 'text' && last.text) {
        const input = $('#text-input');
        if (input && !input.value.trim()) {
          input.value = last.text;
          autoResizeTextarea();
        }
      }
      state.summary = null;
      renderTurns();
      renderSummary();
      await loadSessions();
      updateSessionActions();
      toast('已撤回上一条消息', 'info');
    } catch (err) {
      toast(err.message || '撤回失败，请重试', 'error');
    } finally {
      state.busy = false;
      syncComposerState();
      updateSessionActions();
    }
  }

  async function sendText() {
    if (state.busy) return;
    const input = $('#text-input');
    const text = input.value.trim();
    if (!text) { toast('先说点什么，或者按「点击说话」录音。', 'info'); return; }
    if (text.length > MAX_TEXT) { toast(`文字不能超过 ${MAX_TEXT} 个字符。`, 'error'); return; }
    const ok = await submitTurn({ text });
    if (ok) { input.value = ''; autoResizeTextarea(); syncComposerState(); }
    input.focus();
  }

  async function handleFile(file) {
    if (!file) return;
    if (file.size === 0) { toast('这个文件是空的。', 'error'); return; }
    if (file.size > MAX_AUDIO) { toast('音频文件不能超过 20MB。', 'error'); return; }
    await submitTurn({ file });
  }

  async function requestTts(turnId) {
    const turn = state.turns.find((t) => t.id === turnId);
    if (!turn || !turn.generation) return;
    const gen = turn.generation;
    const gated = gen.reference_only === true
      || !!(gen.clarification && gen.clarification.requires_confirmation)
      || !!gen.needs_confirmation;
    if (gated) {
      const strict = gen.reference_only === true || !!(gen.clarification && gen.clarification.requires_confirmation);
      toast(strict ? '请先补充/确认关键信息后再合成沪语。' : '原话里有不确定的词，请先确认后再合成语音。', 'info');
      return;
    }
    if (state.ttsBusy.has(turnId)) return;
    state.ttsBusy.add(turnId);
    delete state.ttsErrors[turnId];
    renderTurns();
    try {
      const data = await api('/api/tts', {
        method: 'POST',
        body: { wu_text: gen.wu_text, style: gen.style || 'casual', turn_id: turnId },
      });
      gen.tts_audio_url = data.tts_audio_url;
      if (data.duration_s != null) gen.tts_duration_s = data.duration_s;
      if (data.timing_ms != null) gen.tts_timing_ms = data.timing_ms;
      state.ttsBusy.delete(turnId);
      renderTurns();
      playAudioFor('tts:' + turnId, data.tts_audio_url);
      if (data.mock) toast('演示模式：播放的是预生成样例音频，不是当前文本的实时合成。', 'info');
    } catch (err) {
      state.ttsBusy.delete(turnId);
      state.ttsErrors[turnId] = `${err.message || '语音合成失败'} 可以先看文字，稍后再试。`;
      renderTurns();
      toast(state.ttsErrors[turnId], 'error');
    }
  }

  // ============================================================ 准实时流式字幕
  function showLiveCaption(show) {
    const cap = $('#live-caption');
    if (cap) cap.hidden = !show;
    if (show) {
      const text = $('#live-text'); if (text) text.textContent = '';
      const meta = $('#live-meta'); if (meta) meta.textContent = '';
      const status = $('#live-status'); if (status) status.textContent = '正在听…';
    }
  }

  function updateLiveCaption(msg) {
    const textEl = $('#live-text');
    const metaEl = $('#live-meta');
    if (textEl) {
      const stable = msg.stable || '';
      const partial = msg.partial || '';
      const full = msg.text || '';
      if (full && !full.startsWith(stable)) {
        textEl.textContent = full;
      } else {
        textEl.innerHTML = (stable ? `<span class="live-stable">${esc(stable)}</span>` : '') +
          (partial ? `<span class="live-partial">${esc(partial)}</span>` : '');
      }
    }
    if (metaEl) {
      const bits = [];
      if (msg.elapsed_ms != null) bits.push(`已听 ${(msg.elapsed_ms / 1000).toFixed(1)}s`);
      if (msg.decode_ms != null) bits.push(`解码 ${Math.round(msg.decode_ms)}ms`);
      metaEl.textContent = bits.join(' · ');
      if (msg.elapsed_ms != null) {
        const status = $('#live-status');
        if (status && status.textContent === '正在听…' && msg.text) status.textContent = '识别中…';
      }
    }
  }

  function startLiveStream(stream) {
    // 仅“对方说沪语”启用实时字幕；失败时静默降级，不影响原有录音/上传流程
    if (!stream || typeof window.WebSocket === 'undefined') return;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return;
    try {
      const ctx = new Ctx();
      if (ctx.resume) { try { ctx.resume(); } catch (err) { /* ignore */ } }
      const source = ctx.createMediaStreamSource(stream);
      const proc = ctx.createScriptProcessor ? ctx.createScriptProcessor(4096, 1, 1) : null;
      if (!proc) { try { ctx.close(); } catch (err) {} return; }
      const sink = ctx.createGain();
      sink.gain.value = 0;
      let ws = null;
      try {
        const proto = window.location.protocol === 'https:' ? 'wss://' : 'ws://';
        const host = window.location.hostname || '127.0.0.1';
        ws = new WebSocket(`${proto}${host}:8001/ws/asr`);
      } catch (err) { ws = null; }
      const live = {
        ctx, source, proc, sink, ws, remainder: new Float32Array(0), buf: [],
        speechStarted: false, lastVoiceAt: 0, autoEnded: false, stopped: false,
      };
      state.live = live;
      if (ws) {
        ws.binaryType = 'arraybuffer';
        ws.onmessage = (ev) => {
          if (state.live !== live) return;
          try {
            const msg = JSON.parse(ev.data);
            if (msg && msg.type === 'partial') updateLiveCaption(msg);
          } catch (err) { /* ignore */ }
        };
        ws.onerror = () => {
          const meta = $('#live-meta');
          if (meta && state.live === live) meta.textContent = '实时字幕不可用，仍会正常识别';
        };
      }
      proc.onaudioprocess = (ev) => {
        if (!state.live || state.live !== live || live.stopped) return;
        const input = ev.inputBuffer.getChannelData(0);
        // RMS 用于简单 VAD / 自动断句
        let sum = 0;
        for (let i = 0; i < input.length; i += 1) sum += input[i] * input[i];
        const rms = Math.sqrt(sum / Math.max(1, input.length));
        const now = Date.now();
        if (rms >= 0.012) {
          live.lastVoiceAt = now;
          if (rms >= 0.02) live.speechStarted = true;
        }
        // 重采样到 16k 并转 int16
        const ratio = ctx.sampleRate / 16000;
        const mergedIn = new Float32Array(live.remainder.length + input.length);
        mergedIn.set(live.remainder);
        mergedIn.set(input, live.remainder.length);
        const outLen = Math.floor(mergedIn.length / ratio);
        if (outLen > 0) {
          const out = new Int16Array(outLen);
          for (let i = 0; i < outLen; i += 1) {
            const v = Math.max(-1, Math.min(1, mergedIn[Math.floor(i * ratio)]));
            out[i] = v < 0 ? Math.round(v * 32768) : Math.round(v * 32767);
          }
          live.remainder = mergedIn.slice(Math.floor(outLen * ratio));
          live.buf.push(out);
          let buffered = 0;
          for (const c of live.buf) buffered += c.length;
          if (buffered >= 4000) {
            const chunk = new Int16Array(buffered);
            let off = 0;
            for (const c of live.buf) { chunk.set(c, off); off += c.length; }
            live.buf = [];
            if (ws && ws.readyState === 1) ws.send(chunk.buffer);
          }
        }
        // 停顿 0.8s 自动结束本句（默认开启，可在输入区取消勾选）
        if (state.autoEnd && live.speechStarted && !live.autoEnded && state.recording && now - live.lastVoiceAt >= 800) {
          live.autoEnded = true;
          setComposerStatus('检测到停顿，正在整理这一句…');
          stopRecording();
        }
      };
      source.connect(proc);
      proc.connect(sink);
      sink.connect(ctx.destination);
      showLiveCaption(true);
    } catch (err) {
      state.live = null;
      showLiveCaption(false);
    }
  }

  function stopLiveStream() {
    const live = state.live;
    state.live = null;
    showLiveCaption(false);
    if (!live) return;
    live.stopped = true;
    try {
      if (live.buf && live.buf.length) {
        let buffered = 0;
        for (const c of live.buf) buffered += c.length;
        if (buffered > 0) {
          const chunk = new Int16Array(buffered);
          let off = 0;
          for (const c of live.buf) { chunk.set(c, off); off += c.length; }
          if (live.ws && live.ws.readyState === 1) live.ws.send(chunk.buffer);
        }
      }
      if (live.ws && live.ws.readyState === 1) live.ws.send(JSON.stringify({ type: 'end' }));
    } catch (err) { /* ignore */ }
    try { live.proc.disconnect(); live.source.disconnect(); live.sink.disconnect(); } catch (err) { /* ignore */ }
    try { if (live.ctx && live.ctx.state !== 'closed') live.ctx.close(); } catch (err) { /* ignore */ }
    try { setTimeout(() => { try { if (live.ws) live.ws.close(); } catch (err) { /* ignore */ } }, 800); } catch (err) { /* ignore */ }
  }

  // ============================================================ 录音 / 上传
  function updateRecordingUI() {
    const btn = $('#record-btn');
    const label = $('#record-label');
    if (!btn || !label) return;
    btn.classList.toggle('is-recording', state.recording);
    btn.setAttribute('aria-pressed', String(state.recording));
    if (state.recording) {
      const elapsed = Math.max(0, Math.floor((Date.now() - state.recStartedAt) / 1000));
      label.textContent = `停止 · ${String(Math.floor(elapsed / 60)).padStart(2, '0')}:${String(elapsed % 60).padStart(2, '0')}`;
      setComposerStatus('正在录音，再按一下停止并发送…');
    } else {
      label.textContent = state.speaker === 'me' ? '录我说' : '录对方说';
      const status = $('#composer-status');
      if (status && (status.textContent || '').startsWith('正在录音')) setComposerStatus('');
    }
  }

  function stopRecording() {
    const recorder = state.recorder;
    if (recorder && recorder.state !== 'inactive') {
      try { recorder.stop(); } catch (err) { /* ignore */ }
    }
  }

  async function toggleRecording() {
    if (state.busy) return;
    if (state.recording) { stopRecording(); return; }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof window.MediaRecorder === 'undefined') {
      toast('当前浏览器不支持录音，请改用「上传音频」或文字输入。', 'error');
      return;
    }
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (err) {
      const reason = err && err.name === 'NotAllowedError'
        ? '你拒绝了麦克风权限，请在浏览器地址栏允许麦克风后重试。'
        : ((err && err.message) || (err && err.name) || '未知错误');
      toast('无法使用麦克风：' + reason, 'error');
      return;
    }
    let mime = '';
    for (const m of ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus']) {
      if (window.MediaRecorder.isTypeSupported && window.MediaRecorder.isTypeSupported(m)) { mime = m; break; }
    }
    let recorder;
    try {
      recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    } catch (err) {
      stream.getTracks().forEach((t) => t.stop());
      toast('无法启动录音：' + ((err && err.message) || (err && err.name)), 'error');
      return;
    }
    state.recStream = stream;
    state.recorder = recorder;
    state.recChunks = [];
    state.recording = true;
    state.recStartedAt = Date.now();
    recorder.ondataavailable = (ev) => { if (ev.data && ev.data.size) state.recChunks.push(ev.data); };
    recorder.onerror = () => { toast('录音过程中出现错误，请重试。', 'error'); };
    recorder.onstop = () => {
      if (state.recTimer) { clearInterval(state.recTimer); state.recTimer = null; }
      stopLiveStream();
      stream.getTracks().forEach((t) => t.stop());
      state.recStream = null;
      state.recording = false;
      state.recorder = null;
      updateRecordingUI();
      const blob = new Blob(state.recChunks, { type: recorder.mimeType || mime || 'audio/webm' });
      state.recChunks = [];
      setComposerStatus('');
      if (blob.size < 800) { toast('录音太短了，请再说一次。', 'info'); return; }
      if (blob.size > MAX_AUDIO) { toast('录音超过 20MB，请缩短后重试。', 'error'); return; }
      const type = blob.type || 'audio/webm';
      const ext = type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm';
      const file = new File([blob], `recording.${ext}`, { type });
      submitTurn({ file });
    };
    recorder.start();
    if (state.speaker === 'other') startLiveStream(stream);
    state.recTimer = setInterval(() => {
      if (!state.recording) return;
      if (Date.now() - state.recStartedAt >= 60000) { stopRecording(); return; }
      updateRecordingUI();
    }, 250);
    updateRecordingUI();
  }

  // ============================================================ 收藏
  function favoritePayload(entry) {
    return {
      term: entry.term,
      meaning: entry.meaning ?? null,
      reading: entry.reading ?? null,
      example: entry.example ?? null,
      scene: entry.scene ?? null,
      confusable: entry.confusable ?? null,
      evidence: Array.isArray(entry.evidence) ? entry.evidence : [],
      confidence: entry.confidence ?? null,
      source_turn_id: entry.source_turn_id || null,
    };
  }

  async function loadFavorites() {
    try {
      const data = await api('/api/favorites');
      state.favorites = Array.isArray(data.favorites) ? data.favorites : [];
      renderFavorites();
      renderDictResults();
      if ($('#word-modal') && !$('#word-modal').hidden) renderWordModal();
    } catch (err) { toast('加载收藏失败：' + err.message, 'error'); }
  }

  function renderFavorites() {
    const list = $('#fav-list');
    if (!list) return;
    const count = $('#fav-count');
    if (count) count.textContent = String(state.favorites.length);
    const empty = $('#fav-empty');
    if (empty) empty.hidden = state.favorites.length > 0;
    list.innerHTML = state.favorites.map((f) => `
      <article class="fav-item">
        <div class="fav-main">
          <button type="button" class="fav-term" data-open-fav-term="${esc(f.term)}">${esc(f.term)}${f.reading ? `<small>${esc(f.reading)}</small>` : ''}</button>
          <p class="fav-meaning">${esc(f.meaning || '暂无释义')}</p>
          ${f.example ? `<p class="fav-example">例：${esc(f.example)}</p>` : ''}
        </div>
        <button type="button" class="star-btn is-active" data-fav-remove="${f.id}" title="取消收藏" aria-label="取消收藏 ${esc(f.term)}">★</button>
      </article>`).join('');
  }

  async function toggleFavorite(entry) {
    if (!entry || !entry.term) return;
    const existing = state.favorites.find((f) => f.term === entry.term);
    try {
      if (existing) {
        await api('/api/favorites/' + existing.id, { method: 'DELETE' });
        toast(`已取消收藏「${entry.term}」`, 'info');
      } else {
        await api('/api/favorites', { method: 'POST', body: favoritePayload(entry) });
        toast(`已收藏「${entry.term}」`, 'success');
      }
      await loadFavorites();
    } catch (err) { toast('收藏操作失败：' + (err.message || '请重试'), 'error'); }
  }

  async function removeFavoriteById(id) {
    try {
      await api('/api/favorites/' + id, { method: 'DELETE' });
      toast('已取消收藏', 'info');
      await loadFavorites();
    } catch (err) { toast(err.message || '取消收藏失败', 'error'); }
  }

  // ============================================================ 词条弹窗
  function renderWordModal() {
    const e = state.modalEntry;
    const body = $('#word-modal-body');
    if (!e || !body) return;
    const fav = state.favorites.some((f) => f.term === e.term);
    const badges = [];
    if (e.confidence) badges.push(`<span class="conf-chip ${confClass(e.confidence)}" title="词条置信等级，不是声学概率">词条置信度 ${esc(confLabel(e.confidence))}</span>`);
    if (e.scene) badges.push(`<span class="intent-chip">场景 · ${esc(e.scene)}</span>`);
    const evidence = Array.isArray(e.evidence) && e.evidence.length ? e.evidence.map(esc).join(' · ') : '—';
    body.innerHTML = `
      <div class="word-head">
        <div class="word-title-row">
          <h2 id="word-modal-title">${esc(e.term)}</h2>
          ${e.reading ? `<span class="reading">读音 /${esc(e.reading)}/</span>` : ''}
        </div>
        ${badges.length ? `<div class="word-badges">${badges.join('')}</div>` : ''}
      </div>
      <p class="word-meaning">${esc(e.meaning || '暂无释义')}</p>
      <dl class="word-facts">
        <div><dt>例句</dt><dd>${e.example ? `「${esc(e.example)}」` : '<span class="hint">词典暂未提供例句</span>'}</dd></div>
        <div><dt>使用场景</dt><dd>${esc(e.scene || '—')}</dd></div>
        <div><dt>易混淆词</dt><dd>${esc(e.confusable || '—')}</dd></div>
      </dl>
      <div class="word-evidence">依据：${evidence}</div>
      <div class="word-modal-actions">
        <button type="button" class="btn ${fav ? 'btn-ghost' : 'btn-primary'} btn-sm" id="modal-fav-btn" data-modal-fav>${fav ? '★ 已收藏（点击取消）' : '☆ 收藏这个词'}</button>
        <button type="button" class="btn btn-ghost btn-sm" data-close-modal>关闭</button>
      </div>`;
  }

  function openWordModal(entry, turnId = null) {
    if (!entry || !entry.term) return;
    const modalEntry = { ...entry };
    if (turnId && !modalEntry.source_turn_id) modalEntry.source_turn_id = turnId;
    if (!Array.isArray(modalEntry.evidence)) {
      modalEntry.evidence = modalEntry.evidence ? [String(modalEntry.evidence)] : [];
    }
    state.modalEntry = modalEntry;
    renderWordModal();
    const modal = $('#word-modal');
    modal.hidden = false;
    document.body.classList.add('modal-open');
    const closeBtn = modal.querySelector('.modal-close');
    if (closeBtn) closeBtn.focus();
  }

  function closeWordModal() {
    $('#word-modal').hidden = true;
    document.body.classList.remove('modal-open');
    state.modalEntry = null;
  }

  async function openLexiconTerm(term) {
    const cached = (state.lexiconCache && state.lexiconCache[term])
      || (state.dictEntries || []).find((e) => e.term === term);
    if (cached) { openWordModal(cached); return; }
    try {
      const data = await api('/api/lexicon/' + encodeURIComponent(term));
      state.lexiconCache[term] = data.entry;
      openWordModal(data.entry);
    } catch (err) { toast(err.message || '查词失败', 'error'); }
  }

  // ============================================================ 词典检索
  function renderDictResults() {
    const list = $('#dict-results');
    const meta = $('#dict-search-meta');
    if (!list || !meta) return;
    if (!state.dictLoaded) return;
    const entries = state.dictEntries || [];
    const total = state.dictTotal || 0;
    meta.textContent = state.dictQuery
      ? `「${state.dictQuery}」找到 ${total} 条词条${total > entries.length ? `，显示前 ${entries.length} 条` : ''}`
      : `共 ${total} 条词条，按常用程度排序${total > entries.length ? `，显示前 ${entries.length} 条` : ''}`;
    if (!entries.length) {
      list.innerHTML = '<li class="empty-hint">没有找到相关词条，换个关键词试试。</li>';
      return;
    }
    const favTerms = new Set(state.favorites.map((f) => f.term));
    list.innerHTML = entries.map((e) => {
      const fav = favTerms.has(e.term);
      return `<li class="dict-item">
        <button type="button" class="dict-open" data-dict-term="${esc(e.term)}">
          <span class="dict-term">${esc(e.term)}${e.reading ? `<small>${esc(e.reading)}</small>` : ''}</span>
          <span class="dict-meaning">${esc(e.meaning || '')}</span>
        </button>
        <button type="button" class="star-btn ${fav ? 'is-active' : ''}" data-fav-term="${esc(e.term)}" aria-label="${fav ? '取消收藏' : '收藏'} ${esc(e.term)}" title="${fav ? '已收藏，点击取消' : '收藏这个词'}">${fav ? '★' : '☆'}</button>
      </li>`;
    }).join('');
  }

  async function runDictSearch(q) {
    state.dictQuery = String(q || '').trim();
    try {
      const query = state.dictQuery ? '?q=' + encodeURIComponent(state.dictQuery) : '';
      const data = await api('/api/lexicon' + query);
      state.dictEntries = Array.isArray(data.entries) ? data.entries : [];
      state.dictTotal = typeof data.total === 'number' ? data.total : state.dictEntries.length;
      state.dictLoaded = true;
      state.lexiconCache = {};
      state.dictEntries.forEach((e) => { state.lexiconCache[e.term] = e; });
      renderDictResults();
    } catch (err) { toast('词典搜索失败：' + err.message, 'error'); }
  }

  function scheduleDictSearch() {
    clearTimeout(dictSearchTimer);
    dictSearchTimer = setTimeout(() => runDictSearch($('#dict-search-input').value), 260);
  }

  // ============================================================ 读音词典管理
  function lexConfLabel(value) {
    return { high: '高', medium: '中', low: '低' }[value] || value || '—';
  }

  function renderLexTable() {
    const tbody = $('#lex-tbody');
    const meta = $('#lex-meta');
    const empty = $('#lex-empty');
    if (!tbody || !meta) return;
    const entries = state.lexEntries || [];
    const total = state.lexTotal || 0;
    const q = String(state.lexQuery || '').trim();
    meta.textContent = `共 ${total} 条读音词条${q ? ` · 搜索「${q}」` : ''}${total > entries.length ? `，显示前 ${entries.length} 条` : ''}`;
    if (empty) empty.hidden = entries.length > 0;
    tbody.innerHTML = entries.map((e) => {
      const conf = e.reading_confidence || 'medium';
      const source = e.reading_source || '—';
      const example = e.example || '—';
      const sub = [];
      if (e.confusable) sub.push(`易混淆：${esc(e.confusable)}`);
      return `<tr>
        <td><button type="button" class="lex-term-btn" data-lex-open="${esc(e.term)}" title="查看词条卡">${esc(e.term)}</button></td>
        <td>${e.reading ? `<code class="lex-reading">${esc(e.reading)}</code>` : '<span class="lex-muted">未填写</span>'}</td>
        <td>${esc(e.meaning || '—')}</td>
        <td>
          <div class="lex-source-line"><span class="lex-source">${esc(source)}</span><span class="conf-chip ${confClass(conf)}" title="读音置信度">${esc(lexConfLabel(conf))}</span></div>
        </td>
        <td>${esc(e.scene || '—')}</td>
        <td>${esc(example)}${sub.length ? `<span class="lex-sub">${sub.join(' · ')}</span>` : ''}</td>
        <td>
          <div class="lex-actions">
            <button type="button" class="btn btn-ghost btn-sm" data-lex-edit="${esc(e.term)}">编辑</button>
            <button type="button" class="btn btn-ghost btn-sm lex-delete-btn" data-lex-delete="${esc(e.term)}">删除</button>
          </div>
        </td>
      </tr>`;
    }).join('');
  }

  async function runLexSearch(q) {
    state.lexQuery = String(q || '').trim();
    try {
      const params = new URLSearchParams({ limit: '500' });
      if (state.lexQuery) params.set('q', state.lexQuery);
      const data = await api('/api/lexicon?' + params.toString());
      state.lexEntries = Array.isArray(data.entries) ? data.entries : [];
      state.lexTotal = typeof data.total === 'number' ? data.total : state.lexEntries.length;
      state.lexLoaded = true;
      renderLexTable();
    } catch (err) {
      toast('读音词典加载失败：' + (err.message || '请重试'), 'error');
    }
  }

  function scheduleLexSearch() {
    clearTimeout(lexSearchTimer);
    lexSearchTimer = setTimeout(() => runLexSearch($('#lex-search-input').value), 260);
  }

  function openLexModal(entry = null) {
    const form = $('#lex-form');
    const modal = $('#lex-modal');
    if (!form || !modal) return;
    form.reset();
    state.lexEditing = entry ? entry.term : null;
    $('#lex-modal-title').textContent = entry ? `编辑词条 · ${entry.term}` : '新增读音词条';
    const termInput = $('#lex-term');
    termInput.value = entry ? entry.term : '';
    termInput.readOnly = !!entry;
    termInput.title = entry ? '编辑时词条名不可修改；如需更名请新增后删除旧词条' : '';
    $('#lex-reading').value = entry ? (entry.reading || '') : '';
    $('#lex-meaning').value = entry ? (entry.meaning || '') : '';
    $('#lex-source').value = entry ? (entry.reading_source || 'manual') : 'manual';
    $('#lex-confidence').value = ['high', 'medium', 'low'].includes(entry && entry.reading_confidence)
      ? entry.reading_confidence : 'medium';
    $('#lex-scene').value = entry ? (entry.scene || '日常') : '日常';
    $('#lex-confusable').value = entry ? (entry.confusable || '') : '';
    $('#lex-example').value = entry ? (entry.example || '') : '';
    modal.hidden = false;
    document.body.classList.add('modal-open');
    const focusEl = entry ? $('#lex-meaning') : termInput;
    setTimeout(() => focusEl && focusEl.focus(), 0);
  }

  function closeLexModal() {
    const modal = $('#lex-modal');
    if (!modal) return;
    modal.hidden = true;
    document.body.classList.remove('modal-open');
    state.lexEditing = null;
  }

  async function submitLexForm(event) {
    if (event) event.preventDefault();
    if (state.lexBusy) return;
    const term = $('#lex-term').value.trim();
    const meaning = $('#lex-meaning').value.trim();
    const reading = $('#lex-reading').value.trim();
    if (!term || !meaning || !reading) {
      toast('词条、释义和吴语读音都不能为空。', 'error');
      return;
    }
    const body = {
      term,
      meaning,
      reading,
      reading_source: $('#lex-source').value.trim() || 'manual',
      reading_confidence: $('#lex-confidence').value,
      scene: $('#lex-scene').value.trim() || '日常',
      confusable: $('#lex-confusable').value.trim(),
      example: $('#lex-example').value.trim(),
    };
    const editing = state.lexEditing;
    state.lexBusy = true;
    const btn = $('#lex-save-btn');
    if (btn) { btn.disabled = true; btn.textContent = '保存中…'; }
    try {
      const data = await api(editing ? '/api/lexicon/' + encodeURIComponent(editing) : '/api/lexicon', {
        method: editing ? 'PUT' : 'POST',
        body,
      });
      state.dictLoaded = false;
      state.lexiconCache = {};
      closeLexModal();
      await runLexSearch(state.lexQuery);
      if (data && data.b_reloaded === false) {
        toast(`已保存「${term}」，但理解服务缓存刷新失败；可稍后重试或重启 8003 服务。`, 'warn');
      } else {
        toast(editing ? `已更新读音词条「${term}」` : `已新增读音词条「${term}」`, 'success');
      }
    } catch (err) {
      toast(err.message || '保存失败，请重试', 'error');
    } finally {
      state.lexBusy = false;
      if (btn) { btn.disabled = false; btn.textContent = '保存词条'; }
    }
  }

  async function deleteLexTerm(term) {
    if (!term) return;
    if (!window.confirm(`确定删除读音词条「${term}」吗？删除后它会从读音相似度词典中移除。`)) return;
    try {
      const data = await api('/api/lexicon/' + encodeURIComponent(term), { method: 'DELETE' });
      state.dictLoaded = false;
      state.lexiconCache = {};
      await runLexSearch(state.lexQuery);
      if (data && data.b_reloaded === false) {
        toast(`已删除「${term}」，但理解服务缓存刷新失败；请稍后重试或重启 8003 服务。`, 'warn');
      } else {
        toast(`已删除读音词条「${term}」`, 'info');
      }
    } catch (err) {
      toast(err.message || '删除失败，请重试', 'error');
    }
  }

  // ============================================================ 普→沪表达
  async function runCompose() {
    if (state.composeBusy) return;
    const input = $('#compose-input');
    const text = input.value.trim();
    if (!text) { toast('请先输入一句普通话。', 'info'); input.focus(); return; }
    if (text.length > MAX_TEXT) { toast(`文字不能超过 ${MAX_TEXT} 个字符。`, 'error'); return; }
    state.composeBusy = true;
    const btn = $('#compose-go');
    btn.disabled = true;
    btn.textContent = '生成中…';
    try {
      const data = await api('/api/translate', {
        method: 'POST',
        body: { text, direction: 'cmn2wu', style: state.composeStyle },
      });
      const translation = data.translation || (data.generation && data.generation.wu_text) || '';
      state.composeResult = {
        text,
        translation,
        note: (data.generation && data.generation.note) || '',
        style: state.composeStyle,
        mode: data.mode || null,
        confidence: data.confidence || null,
        evidence: data.evidence || [],
        needs_confirmation: !!data.needs_confirmation,
        tts: { url: null, busy: false, error: null, duration: null },
      };
      renderComposeResult();
    } catch (err) { toast(err.message || '生成失败，请重试。', 'error'); }
    finally {
      state.composeBusy = false;
      btn.disabled = false;
      btn.textContent = '生成沪语表达';
    }
  }

  function renderComposeResult() {
    const card = $('#compose-result-card');
    const r = state.composeResult;
    if (!card) return;
    if (!r) { card.hidden = true; return; }
    const playing = state.playingKey === 'compose';
    let actions = '';
    if (r.tts.url) {
      actions += `<button type="button" class="btn btn-primary btn-sm ${playing ? 'is-playing' : ''}" data-play-url="${esc(r.tts.url)}" data-play-key="compose" data-label-start="▶ 播放沪语" data-label-stop="⏸ 暂停"><span class="play-label">${playing ? '⏸ 暂停' : '▶ 播放沪语'}</span></button>`;
      actions += `<a class="btn btn-ghost btn-sm" href="${esc(r.tts.url)}" download="wutalk-compose.wav">⬇ 下载 WAV</a>`;
    } else if (r.needs_confirmation) {
      actions += '<button type="button" class="btn btn-primary btn-sm" disabled>▶ 播放沪语</button>';
    } else if (r.tts.busy) {
      actions += '<button type="button" class="btn btn-primary btn-sm" disabled><span class="spinner small" aria-hidden="true"></span> 合成中…</button>';
    } else {
      actions += `<button type="button" class="btn btn-primary btn-sm" data-action="compose-tts">${r.tts.error ? '↻ 重新合成沪语' : '▶ 合成并播放沪语'}</button>`;
    }
    actions += `<button type="button" class="btn btn-ghost btn-sm" data-copy-text="${esc(r.translation)}">复制沪语</button>`;
    card.innerHTML = `
      <div class="result-head">
        <span class="result-kicker">沪语表达建议</span>
        <span class="intent-chip">${esc(STYLE_LABELS[r.style] || r.style)}</span>
        ${modeTag(r.mode)}
      </div>
      <p class="wu-text">${esc(r.translation || '（没有得到译文）')}</p>
      ${r.note ? `<p class="gen-note">${esc(r.note)}</p>` : ''}
      ${r.needs_confirmation ? '<p class="alert alert-warn">⚠ 原话里有不确定的词，翻译可能不准确。请先确认原话再合成语音。</p>' : ''}
      ${r.confidence ? `<div class="bubble-meta"><span class="conf-chip ${confClass(r.confidence)}">翻译置信度 ${esc(confLabel(r.confidence))}</span>${r.evidence && r.evidence.length ? `<span>依据：${esc(r.evidence.join(' · '))}</span>` : ''}</div>` : ''}
      <div class="result-actions">${actions}</div>
      ${r.tts.busy ? '<p class="hint tts-hint">首次合成可能需要加载模型，通常十几秒，请稍候…</p>' : ''}
      ${r.tts.error && !r.tts.busy ? `<p class="inline-error">${esc(r.tts.error)} 可以先复制文字，稍后再试。</p>` : ''}
      ${r.tts.url && state.mode === 'mock' ? '<p class="hint">演示模式：播放的是预生成样例音频，不是当前文本的实时合成。</p>' : ''}
      ${r.tts.url && r.tts.duration ? `<p class="hint">音频时长约 ${Number(r.tts.duration).toFixed(1)} 秒</p>` : ''}
    `;
    card.hidden = false;
    updatePlayButtons();
  }

  async function requestComposeTts() {
    const r = state.composeResult;
    if (!r || r.tts.busy) return;
    if (r.needs_confirmation) { toast('原话里有不确定的词，请先确认后再合成语音。', 'info'); return; }
    r.tts.busy = true;
    r.tts.error = null;
    renderComposeResult();
    try {
      const data = await api('/api/tts', { method: 'POST', body: { wu_text: r.translation, style: r.style } });
      r.tts.url = data.tts_audio_url;
      r.tts.duration = data.duration_s || null;
      r.tts.busy = false;
      renderComposeResult();
      playAudioFor('compose', r.tts.url);
      if (data.mock) toast('演示模式：播放的是预生成样例音频。', 'info');
    } catch (err) {
      r.tts.busy = false;
      r.tts.error = err.message || '语音合成失败';
      renderComposeResult();
      toast(r.tts.error, 'error');
    }
  }

  // ============================================================ 顶部标签
  function switchTab(tab) {
    if (!['dialogue', 'compose', 'phonetic', 'dictionary'].includes(tab)) return;
    state.activeTab = tab;
    for (const btn of $$('.tab-btn')) {
      const on = btn.dataset.tab === tab;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-selected', String(on));
    }
    for (const view of $$('.panel-view')) view.hidden = view.dataset.view !== tab;
    closeSidebar();
    if (tab === 'phonetic') {
      runLexSearch($('#lex-search-input').value);
    }
    if (tab === 'dictionary') {
      if (!state.dictLoaded) runDictSearch($('#dict-search-input').value);
      loadFavorites();
    }
  }

  // ============================================================ 事件
  function bindEvents() {
    for (const btn of $$('.tab-btn')) btn.addEventListener('click', () => switchTab(btn.dataset.tab));
    for (const el of $$('[data-tab-jump]')) {
      el.addEventListener('click', (e) => { e.preventDefault(); switchTab(el.dataset.tabJump); });
    }

    $('#mode-badge').addEventListener('click', async () => {
      await refreshHealth();
      if (!state.health) {
        toast('仍然无法连接应用服务，请确认 8000 端口。', 'error');
      } else if (state.mode === 'mock') {
        toast('当前是演示模式（mock）：语音为模拟数据，理解与翻译走本地规则。', 'info');
      } else {
        const names = { asr: '语音识别', understanding: '理解/翻译', tts: '语音合成' };
        const down = Object.entries(state.health.services || {})
          .filter(([, svc]) => svc && svc.reachable === false)
          .map(([key]) => names[key] || key);
        if (down.length) toast(`实时模式：${down.join('、')}暂不可用，其余模块仍可使用。`, 'warn');
        else toast('当前是实时模式（live），三个下游服务均在线。', 'success');
      }
    });
    $('#sidebar-toggle').addEventListener('click', () => {
      const sidebar = $('#sidebar');
      if (sidebar.classList.contains('is-open')) closeSidebar(); else openSidebar();
    });
    $('#sidebar-scrim').addEventListener('click', closeSidebar);
    $('#new-session-btn').addEventListener('click', newSession);

    $('#session-search-input').addEventListener('input', (e) => {
      clearTimeout(sessionSearchTimer);
      const value = e.target.value;
      sessionSearchTimer = setTimeout(() => { state.sessionQuery = value.trim(); loadSessions(); }, 250);
    });
    $('#summary-btn').addEventListener('click', requestSummary);
    for (const link of $$('#export-md-btn, #export-json-btn')) {
      link.addEventListener('click', (e) => { if (link.classList.contains('is-disabled')) e.preventDefault(); });
    }
    $('#summary-panel').addEventListener('click', (e) => {
      if (e.target.closest('[data-close-summary]')) {
        state.summary = null;
        renderSummary();
        updateSessionActions();
        return;
      }
      const ref = e.target.closest('[data-goto-turn]');
      if (!ref) return;
      const turnEl = Array.from($$('#turn-list .turn')).find((el) => el.dataset.turn === ref.dataset.gotoTurn);
      if (turnEl) {
        turnEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
        turnEl.classList.add('flash');
        setTimeout(() => turnEl.classList.remove('flash'), 1800);
      }
    });

    for (const btn of $$('.speaker-btn')) btn.addEventListener('click', () => setSpeaker(btn.dataset.speaker));
    for (const btn of $$('.engine-btn')) {
      btn.addEventListener('click', () => {
        if (state.busy) return;
        const next = btn.dataset.engine;
        if (next === state.engine) return;
        setEngine(next);
        toast(next === 'bailian_ast'
          ? '已切换为百炼 AST：仅对“对方说沪语”的录音/上传生效（实验功能）'
          : '已切换为本地 ASR+LLM 模式', 'info');
      });
    }

    const textInput = $('#text-input');
    textInput.addEventListener('input', () => { syncComposerState(); autoResizeTextarea(); });
    textInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
        e.preventDefault();
        sendText();
      }
    });
    $('#send-btn').addEventListener('click', sendText);
    const undoBtn = $('#undo-btn');
    if (undoBtn) undoBtn.addEventListener('click', undoLastTurn);
    $('#record-btn').addEventListener('click', toggleRecording);
    $('#upload-btn').addEventListener('click', () => $('#file-input').click());
    $('#file-input').addEventListener('change', async (e) => {
      const file = e.target.files && e.target.files[0];
      e.target.value = '';
      await handleFile(file);
    });
    $('#style-select').addEventListener('change', (e) => { state.style = e.target.value; });
    const autoEndToggle = $('#auto-end-toggle');
    if (autoEndToggle) {
      autoEndToggle.checked = state.autoEnd;
      autoEndToggle.addEventListener('change', () => { state.autoEnd = !!autoEndToggle.checked; });
    }

    const sceneSelect = $('#scene-preset');
    if (sceneSelect) {
      sceneSelect.addEventListener('change', () => {
        const v = sceneSelect.value;
        if (v === '__custom__') {
          const input = $('#scene-description-input');
          if (input) { input.value = state.sceneDescription || ''; input.focus(); }
          return;
        }
        const input = $('#scene-description-input');
        if (input) input.value = v;
        saveSceneDescription(v);
      });
    }
    const sceneInput = $('#scene-description-input');
    if (sceneInput) {
      sceneInput.addEventListener('change', () => saveSceneDescription(sceneInput.value));
      sceneInput.addEventListener('blur', () => saveSceneDescription(sceneInput.value));
    }

    $('#example-chips').addEventListener('click', (e) => {
      const chip = e.target.closest('[data-example-text]');
      if (!chip) return;
      const input = $('#text-input');
      input.value = chip.dataset.exampleText;
      syncComposerState();
      autoResizeTextarea();
      input.focus();
    });

    $('#session-list').addEventListener('click', async (e) => {
      const del = e.target.closest('[data-delete-session]');
      if (del) {
        e.stopPropagation();
        const id = del.dataset.deleteSession;
        const session = state.sessions.find((x) => x.id === id);
        if (!window.confirm(`删除会话「${(session && session.title) || ''}」？聊天记录会一并删除，且不可恢复。`)) return;
        try {
          await api('/api/history/' + encodeURIComponent(id), { method: 'DELETE' });
          toast('已删除会话', 'info');
          if (state.sessionId === id) {
            resetChatState();
            renderTurns();
            renderSummary();
            renderSessions();
          }
          await loadSessions();
        } catch (err) { toast(err.message || '删除失败', 'error'); }
        return;
      }
      const load = e.target.closest('[data-session-id]');
      if (load) await openSession(load.dataset.sessionId);
    });

    const turnList = $('#turn-list');
    turnList.addEventListener('click', async (e) => {
      const confirmBtn = e.target.closest('[data-confirm-turn]');
      if (confirmBtn) {
        e.preventDefault();
        const t = state.turns.find((x) => x.id === confirmBtn.dataset.confirmTurn);
        if (!t) return;
        let newText = confirmBtn.dataset.confirmText || displayTextOf(t);
        if (confirmBtn.dataset.confirmFrom && confirmBtn.dataset.confirmTo) {
          newText = newText.split(confirmBtn.dataset.confirmFrom).join(confirmBtn.dataset.confirmTo);
        }
        await confirmTurn(t.id, newText);
        return;
      }
      const termBtn = e.target.closest('[data-open-term]');
      if (termBtn) {
        const term = termBtn.dataset.openTerm;
        const tid = termBtn.dataset.turnId;
        let found = null;
        if (tid) {
          const t = state.turns.find((x) => x.id === tid);
          if (t && t.understanding && Array.isArray(t.understanding.explanations)) {
            const ex = t.understanding.explanations.find((x) => x.term === term);
            if (ex) found = { ...ex };
          }
        }
        if (found) openWordModal(found, tid); else await openLexiconTerm(term);
        return;
      }
      const ttsBtn = e.target.closest('[data-action="tts"]');
      if (ttsBtn) { await requestTts(ttsBtn.dataset.turnId); return; }
      const correctBtn = e.target.closest('[data-action="correct"]');
      if (correctBtn) {
        const t = state.turns.find((x) => x.id === correctBtn.dataset.turnId);
        if (t) {
          state.correcting[t.id] = displayTextOf(t);
          renderTurns();
          const ta = turnList.querySelector(`[data-correct-form="${t.id}"] textarea`);
          if (ta) { ta.focus(); ta.setSelectionRange(ta.value.length, ta.value.length); }
        }
        return;
      }
      const cancelBtn = e.target.closest('[data-action="cancel-correct"]');
      if (cancelBtn) { delete state.correcting[cancelBtn.dataset.turnId]; renderTurns(); return; }
      const applyCorr = e.target.closest('[data-apply-correction]');
      if (applyCorr) {
        const t = state.turns.find((x) => x.id === applyCorr.dataset.turnId);
        if (t) {
          const from = applyCorr.dataset.corrFrom || '';
          const to = applyCorr.dataset.corrTo || '';
          state.correcting[t.id] = String(displayTextOf(t) || '').split(from).join(to);
          renderTurns();
          const ta = turnList.querySelector(`[data-correct-form="${t.id}"] textarea`);
          if (ta) ta.focus();
        }
        return;
      }
      const useReply = e.target.closest('[data-use-reply]');
      if (useReply) {
        applyUseReply(useReply.dataset.useReply);
        return;
      }
    });

    const commCard = $('#comm-state-card');
    if (commCard) {
      commCard.addEventListener('click', (e) => {
        const askBtn = e.target.closest('[data-use-reply]');
        if (!askBtn) return;
        applyUseReply(askBtn.dataset.useReply, '已切到「我说普通话」并填入待确认问题；点「发送」即可生成沪语表达和语音。');
      });
    }

    turnList.addEventListener('input', (e) => {
      const form = e.target.closest('[data-correct-form]');
      if (form && e.target.name === 'corrected') state.correcting[form.dataset.correctForm] = e.target.value;
    });

    turnList.addEventListener('submit', async (e) => {
      const form = e.target.closest('[data-correct-form]');
      if (!form) return;
      e.preventDefault();
      const id = form.dataset.correctForm;
      const t = state.turns.find((x) => x.id === id);
      if (!t) return;
      const ta = form.querySelector('textarea[name="corrected"]');
      const after = ((ta && ta.value) || '').trim();
      if (!after) { toast('纠正后的文本不能为空。', 'error'); return; }
      if (after.length > 500) { toast('纠正后的文本不能超过 500 个字符。', 'error'); return; }
      if (after === displayTextOf(t)) { delete state.correcting[id]; renderTurns(); return; }
      try {
        if (t.speaker === 'other') {
          const data = await api(`/api/turns/${encodeURIComponent(id)}/confirm`, {
            method: 'POST', body: { corrected_text: after },
          });
          if (data.turn) {
            const idx = state.turns.findIndex((x) => x.id === id);
            if (idx >= 0) state.turns[idx] = normalizeTurn({ ...data.turn, turn_id: data.turn.id });
          }
          if (data.communication_state !== undefined) syncCommunicationState(data);
          else await refreshCommunicationState();
          delete state.correcting[id];
          renderTurns(); renderSummary();
          await loadSessions();
          await loadPersonalTerms();
          toast('已按纠正后的原话重新理解，并记住这次纠正。', 'success');
        } else {
          const data = await api('/api/feedback', { method: 'POST', body: { turn_id: id, before: t.text || '', after } });
          if (data.turn) Object.assign(t, data.turn);
          delete state.correcting[id];
          renderTurns();
          toast('已记录纠正，后续对话会使用纠正后的文本。', 'success');
        }
      } catch (err) { toast(err.message || '保存纠正失败', 'error'); }
    });

    // 普→沪表达
    $('#compose-form').addEventListener('submit', (e) => { e.preventDefault(); runCompose(); });
    for (const btn of $$('[data-compose-style]')) {
      btn.addEventListener('click', () => {
        state.composeStyle = btn.dataset.composeStyle;
        for (const x of $$('[data-compose-style]')) x.classList.toggle('is-active', x === btn);
      });
    }
    $('#view-compose').addEventListener('click', async (e) => {
      const example = e.target.closest('[data-compose-example]');
      if (example) {
        const input = $('#compose-input');
        input.value = example.dataset.composeExample;
        input.focus();
        return;
      }
      if (e.target.closest('[data-action="compose-tts"]')) await requestComposeTts();
    });

    // 读音词典管理
    const lexSearchBtn = $('#lex-search-btn');
    if (lexSearchBtn) lexSearchBtn.addEventListener('click', () => runLexSearch($('#lex-search-input').value));
    const lexSearchInput = $('#lex-search-input');
    if (lexSearchInput) {
      lexSearchInput.addEventListener('input', scheduleLexSearch);
      lexSearchInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          clearTimeout(lexSearchTimer);
          runLexSearch(e.target.value);
        }
      });
    }
    const lexAddBtn = $('#lex-add-btn');
    if (lexAddBtn) lexAddBtn.addEventListener('click', () => openLexModal(null));
    const lexForm = $('#lex-form');
    if (lexForm) lexForm.addEventListener('submit', submitLexForm);
    const lexTbody = $('#lex-tbody');
    if (lexTbody) {
      lexTbody.addEventListener('click', async (e) => {
        const edit = e.target.closest('[data-lex-edit]');
        if (edit) {
          const entry = (state.lexEntries || []).find((x) => x.term === edit.dataset.lexEdit);
          if (entry) openLexModal(entry);
          return;
        }
        const del = e.target.closest('[data-lex-delete]');
        if (del) { await deleteLexTerm(del.dataset.lexDelete); return; }
        const open = e.target.closest('[data-lex-open]');
        if (open) await openLexiconTerm(open.dataset.lexOpen);
      });
    }
    const lexModal = $('#lex-modal');
    if (lexModal) {
      lexModal.addEventListener('click', (e) => {
        if (e.target.closest('[data-close-lex-modal]')) closeLexModal();
      });
    }

    // 词典 / 收藏
    const ptAddBtn = $('#pt-add-btn');
    if (ptAddBtn) ptAddBtn.addEventListener('click', addPersonalTerm);
    for (const inp of ['#pt-from', '#pt-to']) {
      const el = $(inp);
      if (el) el.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); addPersonalTerm(); } });
    }
    const ptList = $('#personal-terms-list');
    if (ptList) {
      ptList.addEventListener('click', async (e) => {
        const del = e.target.closest('[data-delete-pt]');
        if (!del) return;
        try {
          await api(`/api/personal-terms/${encodeURIComponent(del.dataset.deletePt)}`, { method: 'DELETE' });
          await loadPersonalTerms();
          toast('已删除该个人纠错词', 'info');
        } catch (err) { toast(err.message || '删除失败', 'error'); }
      });
    }
    $('#dict-search-btn').addEventListener('click', () => runDictSearch($('#dict-search-input').value));
    $('#dict-search-input').addEventListener('input', scheduleDictSearch);
    $('#dict-search-input').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        clearTimeout(dictSearchTimer);
        runDictSearch(e.target.value);
      }
    });
    $('#dict-results').addEventListener('click', async (e) => {
      const favBtn = e.target.closest('[data-fav-term]');
      if (favBtn) {
        const entry = state.dictEntries.find((x) => x.term === favBtn.dataset.favTerm)
          || state.lexiconCache[favBtn.dataset.favTerm];
        if (entry) await toggleFavorite(entry);
        return;
      }
      const open = e.target.closest('[data-dict-term]');
      if (open) await openLexiconTerm(open.dataset.dictTerm);
    });
    $('#fav-list').addEventListener('click', async (e) => {
      const del = e.target.closest('[data-fav-remove]');
      if (del) { await removeFavoriteById(Number(del.dataset.favRemove)); return; }
      const open = e.target.closest('[data-open-fav-term]');
      if (open) {
        const fav = state.favorites.find((f) => f.term === open.dataset.openFavTerm);
        if (fav) openWordModal(fav);
      }
    });

    // 词条弹窗
    $('#word-modal').addEventListener('click', async (e) => {
      if (e.target.closest('[data-close-modal]')) { closeWordModal(); return; }
      if (e.target.closest('[data-modal-fav]') && state.modalEntry) await toggleFavorite(state.modalEntry);
    });
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape') return;
      if ($('#word-modal') && !$('#word-modal').hidden) closeWordModal();
      if ($('#lex-modal') && !$('#lex-modal').hidden) closeLexModal();
    });

    // 全局：播放 / 复制
    document.addEventListener('click', (e) => {
      const playBtn = e.target.closest('[data-play-url]');
      if (playBtn) {
        e.preventDefault();
        playAudioFor(playBtn.dataset.playKey, playBtn.dataset.playUrl);
        return;
      }
      const copyBtn = e.target.closest('[data-copy-text]');
      if (copyBtn) { e.preventDefault(); copyText(copyBtn.dataset.copyText); }
    });

    window.addEventListener('beforeunload', () => {
      if (state.recStream) state.recStream.getTracks().forEach((t) => t.stop());
      if (state.currentAudio) { try { state.currentAudio.pause(); } catch (err) { /* ignore */ } }
    });
  }

  // ============================================================ 启动
  async function init() {
    bindEvents();
    syncSceneUI();
    let savedEngine = 'local';
    try { savedEngine = localStorage.getItem('wutalk_engine') || 'local'; } catch (err) { /* ignore */ }
    setEngine(savedEngine, { persist: false });
    setSpeaker('other');
    state.style = $('#style-select').value || 'polite';
    updateRecordingUI();
    updateModeBadge();
    await refreshHealth();
    try {
      const data = await api('/api/scenarios');
      state.scenarios = data.scenarios || {};
    } catch (err) { /* 场景名称拿不到时退回显示场景代码 */ }
    await loadFavorites();
    await loadPersonalTerms();
    await loadSessions();
    renderTurns();
    renderSessions();
    renderSummary();
    renderCommunicationState();
    renderExamples();
    syncComposerState();
    updateSessionActions();
    updatePlayButtons();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
