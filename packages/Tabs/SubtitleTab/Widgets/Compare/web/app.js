/* Viewer only: batches come preloaded from the muxer (session.json). */
/* No file management here: compare starts empty, user picks episode(s). */
const api = (...a) => window.pywebview.api;

const I18N = { lang: "en", strings: {} };
function t(key, params) {
  let text = Object.prototype.hasOwnProperty.call(I18N.strings, key)
    ? I18N.strings[key] : key;
  if (params) {
    text = text.replace(/\{(\w+)\}/g, (match, name) =>
      Object.prototype.hasOwnProperty.call(params, name)
        ? String(params[name]) : match);
  }
  return text;
}
function applyStaticI18n() {
  if (typeof document === "undefined") return;
  document.documentElement.lang = I18N.lang;
  document.querySelectorAll("[data-i18n]").forEach(el => {
    el.textContent = t(el.getAttribute("data-i18n"));
  });
  document.querySelectorAll("[data-i18n-title]").forEach(el => {
    el.title = t(el.getAttribute("data-i18n-title"));
  });
  document.querySelectorAll("[data-i18n-aria]").forEach(el => {
    el.setAttribute("aria-label", t(el.getAttribute("data-i18n-aria")));
  });
}
async function initI18n() {
  try {
    const loc = await api().ui_i18n();
    if (loc && typeof loc.lang === "string") I18N.lang = loc.lang;
    if (loc && loc.strings && typeof loc.strings === "object") {
      I18N.strings = loc.strings;
    }
  } catch (e) {}
  applyStaticI18n();
}

const state = {
  pairs: [], ep: -1, vseq: 0, cache: {}, diffEls: [], diffPos: -1,
  pollTimer: null, bulkTimer: null, renderedEp: null,
  batches: [], activeBatch: null, allPairs: {}, begun: {}, selKey: null,
  optKey: {}, optsTimer: null, pickTab: null, pickData: [],
  mode: "replace", freeSources: [], freeSel: { a: null, b: null },
  freeSeq: 0, epInfo: {}, markedCount: 0, overviewSeq: 0,
};
function isFree() {
  return state.mode === "free";
}
function optsKey(o) {
  return JSON.stringify([!!o.fmt, !!o.ws, !!o.num, o.tol | 0, !!o.fast,
    !!o.showCodes, !!o.pairSlots]);
}
function isStale() {
  if (!state.begun[state.activeBatch]) return false;
  const k = state.optKey[state.activeBatch];
  return k !== undefined && k !== optsKey(readOpts());
}
function refreshStale() {
  if (isStale()) showBar(t("Options changed — re-comparing automatically…"), null);
  else hideBar();
}
function epInfoAt(idx) {
  return (state.epInfo || {})[idx] || null;
}
function epOptionText(idx) {
  const short = state.pairs[idx] ?? "";
  const info = epInfoAt(idx);
  const ready = !!info && info.status === "ready";
  const errored = !!info && info.status === "error";
  let text = (ready || errored ? "● " : "○ ") + short;
  if (errored) text += " — ERROR";
  if (!isFree() && info && info.replace) text += " " + t("[REPLACE]");
  return text;
}
function applyEpOptionClass(opt, info) {
  if (!opt) return;
  opt.classList.toggle(
    "ep-diff", !!info && info.status === "ready" && (info.diff || 0) > 0);
  opt.classList.toggle("ep-error", !!info && info.status === "error");
}
function updateEpOption(idx) {
  const s = document.getElementById("v-ep");
  const opt = s && s.options[idx + 1];
  if (!opt) return;
  opt.textContent = epOptionText(idx);
  applyEpOptionClass(opt, epInfoAt(idx));
}
function paintEpOptions() {
  for (let i = 0; i < state.pairs.length; i++) {
    const s = document.getElementById("v-ep");
    const opt = s && s.options[i + 1];
    if (!opt) continue;
    const info = epInfoAt(i);
    opt.textContent = epOptionText(i);
    applyEpOptionClass(opt, info);
  }
  updateReplaceCount();
}
function countLocalMarks() {
  let n = 0;
  for (const info of Object.values(state.epInfo || {})) {
    if (info && info.replace) n++;
  }
  return n;
}
function setEpResultInfo(idx, ep) {
  const old = epInfoAt(idx);
  const info = {
    idx: idx,
    replace: isFree() ? false
      : (old ? !!old.replace : !!ep.replace),
    status: ep.error ? "error" : "ready",
    diff: ep.error ? 0 : (ep.diffCount || 0),
  };
  state.epInfo[idx] = info;
  if (!isFree() && state.cache[idx]) state.cache[idx].replace = info.replace;
  updateEpOption(idx);
  if (!isFree()) {
    updateReplaceCount();
    if (!old) refreshOverview();
  }
}
async function refreshOverview() {
  const seq = ++state.overviewSeq;
  const key = state.activeBatch;
  let ov;
  try { ov = await api().ui_overview(); }
  catch (e) { return; }
  if (seq !== state.overviewSeq) return;
  if (state.activeBatch !== key) return;
  if (ov && ov.key != null && String(ov.key) !== String(key)) return;
  const infos = {};
  for (const item of ((ov && ov.episodes) || [])) {
    infos[item.idx] = {
      idx: item.idx,
      replace: !isFree() && !!item.replace,
      status: item.status || "pending",
      diff: item.diff || 0,
    };
  }
  state.epInfo = infos;
  state.markedCount = isFree() ? 0 : ((ov && ov.marked) || 0);
  for (const idx of Object.keys(state.cache)) {
    const ep = state.cache[idx];
    if (ep && infos[idx]) ep.replace = infos[idx].replace;
  }
  paintEpOptions();
  if (!isFree() && state.ep >= 0) {
    syncReplaceUI(state.cache[state.ep] || { error: true });
  } else {
    updateReplaceCount();
  }
}

function readOpts() {
  const rawTol = parseInt(document.getElementById("opt-tol").value || "500", 10);
  const tol = Number.isFinite(rawTol) ? Math.max(0, rawTol) : 500;
  return {
    fmt: document.getElementById("opt-fmt").checked,
    ws: document.getElementById("opt-ws").checked,
    num: document.getElementById("opt-num").checked,
    tol: tol,
    fast: document.getElementById("opt-fast").checked,
    showCodes: document.getElementById("opt-codes").checked,
    pairSlots: document.getElementById("opt-xpair").checked,
  };
}
function applyOpts(o) {
  document.getElementById("opt-fmt").checked = o.fmt !== false;
  document.getElementById("opt-ws").checked = !!o.ws;
  document.getElementById("opt-num").checked = o.num !== false;
  document.getElementById("opt-tol").value = o.tol ?? 500;
  document.getElementById("opt-fast").checked = o.fast !== false;
  document.getElementById("opt-codes").checked = !!o.showCodes;
  document.getElementById("opt-xpair").checked = !!o.pairSlots;
}

/* ---------- modos: sustitucion / comparacion libre ---------- */
function applyModeUI() {
  const free = isFree();
  document.body.classList.toggle("free-mode", free);
  const titleA = document.getElementById("v-title-a");
  const titleB = document.getElementById("v-title-b");
  if (titleA) titleA.textContent = free ? t("Track A") : t("Internal MKV track");
  if (titleB) titleB.textContent = free ? t("Track B") : t("External MKV track");
  document.title = free
    ? t("Free subtitle comparison")
    : t("Batch subtitle comparator");
  const freeBar = document.getElementById("free-bar");
  if (freeBar) freeBar.hidden = !free;
  const compareAll = document.getElementById("v-compare-all");
  if (compareAll) compareAll.hidden = free;
  const compareTab = document.getElementById("v-compare-tab");
  if (compareTab) {
    compareTab.title = free
      ? t("Compare every episode between sources A and B")
      : t("Compare the episodes in the active batch");
  }
}
function paintFreeControls() {
  if (!isFree()) return;
  const sources = state.freeSources || [];
  const paint = (id, side) => {
    const sel = document.getElementById(id);
    if (!sel) return;
    const other = side === "a" ? state.freeSel.b : state.freeSel.a;
    const current = side === "a" ? state.freeSel.a : state.freeSel.b;
    sel.innerHTML = "";
    if (!sources.length) {
      const o = document.createElement("option");
      o.value = "";
      o.textContent = t("No sources");
      sel.appendChild(o);
      return;
    }
    const groups = [["internal", t("Embedded")], ["external", t("External")]];
    for (const [kind, groupLabel] of groups) {
      const items = sources.filter(src => src.kind === kind);
      if (!items.length) continue;
      const group = document.createElement("optgroup");
      group.label = groupLabel;
      for (const src of items) {
        const o = document.createElement("option");
        o.value = src.id;
        o.disabled = src.id === other;
        o.textContent = src.label + (src.count ? ` (${src.count})` : "");
        group.appendChild(o);
      }
      sel.appendChild(group);
    }
    if (current && sources.some(src => src.id === current)) sel.value = current;
    else if (sel.options.length) sel.value = sel.options[0].value;
  };
  paint("v-free-a", "a");
  paint("v-free-b", "b");
}
async function applyFreeSelection(sourceA, sourceB) {
  if (!isFree()) return;
  if (!sourceA || !sourceB || sourceA === sourceB) {
    alert(t("Choose two different sources (use ⇄ to swap them)."));
    paintFreeControls();
    return;
  }
  const activeIdx = state.ep;
  const prevSel = { a: state.freeSel.a, b: state.freeSel.b };
  // Optimistic desired selection: subsequent changes/swaps read this state
  // and the painted <select> values while the backend request is pending.
  state.freeSel = { a: sourceA, b: sourceB };
  paintFreeControls();
  const seq = ++state.freeSeq;
  bump();
  let st;
  try { st = await api().ui_free_select(sourceA, sourceB, seq); }
  catch (e) {
    if (seq !== state.freeSeq) return;
    alert("Error: " + (e && e.message ? e.message : e));
    state.freeSel = prevSel;
    paintFreeControls();
    return;
  }
  if (seq !== state.freeSeq) return; // superseded by a newer source choice
  if (st && st.error) {
    alert(st.error);
    state.freeSel = prevSel;
    paintFreeControls();
    return;
  }
  // Sync controls even if an unrelated bump() happened while awaiting.
  const resumeIdx = state.ep >= 0 ? state.ep : activeIdx;
  state.freeSources = st.freeSources || state.freeSources;
  state.freeSel = st.freeSelection || { a: sourceA, b: sourceB };
  state.pairs = st.pairs || [];
  state.activeBatch = st.activeBatch || state.activeBatch;
  state.begun[state.activeBatch] = !!st.begun;
  state.cache = {}; state.renderedEp = null; state.selKey = null;
  state.epInfo = {}; state.markedCount = 0;
  fillEpSelect(state.pairs);
  paintFreeControls();
  await refreshOverview();
  if (seq !== state.freeSeq) return;
  if (resumeIdx >= 0 && resumeIdx < state.pairs.length) await ensure(resumeIdx);
  else showIdleHint();
}
function onFreeSourceChange(side, value) {
  const aEl = document.getElementById("v-free-a");
  const bEl = document.getElementById("v-free-b");
  const a = side === "a" ? value : (aEl ? aEl.value : state.freeSel.a);
  const b = side === "b" ? value : (bEl ? bEl.value : state.freeSel.b);
  applyFreeSelection(a, b);
}
function swapFreeSources() {
  const aEl = document.getElementById("v-free-a");
  const bEl = document.getElementById("v-free-b");
  const a = aEl ? aEl.value : state.freeSel.a;
  const b = bEl ? bEl.value : state.freeSel.b;
  if (!a || !b) return;
  applyFreeSelection(b, a);
}

/* ---------- batches ---------- */
async function boot() {
  const vs0 = state.vseq;
  await initI18n();
  try {
    const s = await api().ui_state();
    state.mode = s.mode || "replace";
    state.batches = isFree() ? [] : (s.batches || []);
    state.activeBatch = s.activeBatch || null;
    state.pairs = s.pairs || [];
    if (isFree()) {
      state.freeSources = s.freeSources || [];
      state.freeSel = s.freeSelection || { a: null, b: null };
    }
    applyModeUI();
    if (isFree()) paintFreeControls();
    if (state.activeBatch) state.begun[state.activeBatch] = !!s.begun;
    paintBatches();
    const w = document.getElementById("tools-warn");
    if (s.toolsWarn) {
      w.textContent = t("WARNING: ") + s.toolsWarn;
      w.hidden = false;
    } else w.hidden = true;
  } catch (e) {
    showBar(t("Error contacting the engine: ")
      + (e && e.message ? e.message : e), null);
  }
  try {
    applyOpts(await api().ui_get_options());
  } catch (e) {}
  fillEpSelect(state.pairs);
  await refreshOverview();
  if (vs0 !== state.vseq) return;
  showIdleHint();
}
function paintBatches() {
  const bar = document.getElementById("batch-bar");
  bar.innerHTML = "";
  if (isFree()) return;
  state.batches.forEach(b => {
    const btn = document.createElement("button");
    btn.textContent = `${b.label} (${b.countA}↔${b.countB})`;
    btn.className = b.key === state.activeBatch ? "active" : "";
    btn.onclick = () => selectBatch(b.key);
    bar.appendChild(btn);
  });
}
async function selectBatch(key) {
  if (isFree()) return;
  try {
    bump();
    const vs = state.vseq;
    if (!(await syncOptionsIfStale())) return;
    if (vs !== state.vseq) return;
    const s = await api().ui_select_batch(key);
    if (vs !== state.vseq) return;
    if (s && s.error) { alert(s.error); return; }
    state.activeBatch = key;
    state.batches = s.batches || state.batches;
    paintBatches();
    state.cache = {}; state.renderedEp = null; state.selKey = null;
    state.epInfo = {}; state.markedCount = 0;
    state.pairs = state.allPairs[key] || s.pairs || [];
    state.begun[key] = !!s.begun;
    fillEpSelect(state.pairs);
    await refreshOverview();
    if (vs !== state.vseq) return;
    showIdleHint();
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
  }
}
function bump() {
  state.vseq++;
  clearTimeout(state.pollTimer);
  clearTimeout(state.bulkTimer);
  clearTimeout(state.optsTimer);
  hideBar();
}
function setSources(a, b) {
  const ea = document.getElementById("v-src-a");
  const eb = document.getElementById("v-src-b");
  ea.textContent = a || "";
  eb.textContent = b || "";
  ea.title = a || (isFree() ? t("Track A") : t("Internal MKV track"));
  eb.title = b || (isFree() ? t("Track B") : t("External MKV track"));
}
function showIdleHint() {
  document.getElementById("v-info").textContent = "";
  hideBar();
  setSources("", "");
  refreshStale();
  document.getElementById("v-rows").innerHTML = "";
  state.diffEls = []; state.diffPos = -1;
  document.getElementById("v-pos").textContent = "";
  syncReplaceUI({ error: true });
}

/* ---------- comparar ---------- */
async function ensureSession() {
  if (state.begun[state.activeBatch]) return true;
  return beginActive(false);
}
async function invalidateAllSessions(opts) {
  // Recreate every batch session with the new options and empty comparison
  // caches, keeping substitution marks; never starts bulk comparisons.
  let r;
  try { r = await api().ui_begin_all(opts); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return false; }
  if (r && r.error) { alert(r.error); return false; }
  const all = (r && r.batches) || {};
  const active = state.activeBatch;
  state.allPairs = all;
  if (active && !Object.prototype.hasOwnProperty.call(all, active)) {
    state.pairs = [];
    state.begun[active] = false;
    delete state.optKey[active];
    fillEpSelect([]);
  } else {
    state.pairs = all[active] || [];
  }
  state.cache = {}; state.renderedEp = null; state.selKey = null;
  state.epInfo = {}; state.markedCount = 0;
  const key = optsKey(opts || readOpts());
  for (const k of Object.keys(all)) {
    state.begun[k] = true;
    state.optKey[k] = key;
  }
  await refreshOverview();
  return true;
}
function hasStaleOpts() {
  const key = optsKey(readOpts());
  return Object.keys(state.begun).some(
    k => state.begun[k] && state.optKey[k] !== key);
}
async function syncOptionsIfStale() {
  if (!hasStaleOpts()) return true;
  clearTimeout(state.optsTimer);
  return invalidateAllSessions(readOpts());
}
async function ensureFreshOpts() {
  if (!state.begun[state.activeBatch]) return true; // begin covers it
  const opts = readOpts();
  if (state.optKey[state.activeBatch] === optsKey(opts)) return true;
  clearTimeout(state.optsTimer);
  return invalidateAllSessions(opts);
}
async function beginActive(resetTitles) {
  const vs = state.vseq;
  const batchKey = state.activeBatch;
  const opts = readOpts();
  let r;
  try { r = await api().ui_begin(opts); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return false; }
  if (vs !== state.vseq || state.activeBatch !== batchKey) return false;
  if (r.error) { alert(r.error); return false; }
  if (optsKey(opts) !== optsKey(readOpts())) return beginActive(resetTitles);
  state.pairs = r.pairs; state.cache = {}; state.renderedEp = null; state.selKey = null;
  if (batchKey) {
    state.allPairs[batchKey] = r.pairs;
    state.begun[batchKey] = true;
    state.optKey[batchKey] = optsKey(opts);
  }
  if (resetTitles) fillEpSelect(state.pairs);
  await refreshOverview();
  refreshStale();
  return true;
}
async function compareTab() {
  bump();
  const vs = state.vseq;
  if (!(await syncOptionsIfStale())) return;
  if (vs !== state.vseq) return;
  if (!(await beginActive(true))) return;
  if (vs !== state.vseq) return;
  showIdleHint();
  try {
    const b = await api().ui_all();
    if (b && b.error) alert(b.error);
  } catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
  pollBulk();
}
async function compareAll() {
  if (isFree()) return compareTab();
  bump();
  const vs = state.vseq;
  const opts = readOpts();
  const key = optsKey(opts);
  let r;
  try { r = await api().ui_begin_all(opts); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
  if (vs !== state.vseq) return;
  if (r.error) { alert(r.error); return; }
  if (key !== optsKey(readOpts())) return compareAll();
  const all = r.batches || {};
  const active = state.activeBatch;
  state.allPairs = all;
  if (active && !Object.prototype.hasOwnProperty.call(all, active)) {
    state.pairs = [];
    state.begun[active] = false;
    delete state.optKey[active];
  } else {
    state.pairs = all[active] || [];
  }
  state.cache = {}; state.renderedEp = null; state.selKey = null;
  state.epInfo = {}; state.markedCount = 0;
  for (const k of Object.keys(state.allPairs)) {
    state.begun[k] = true;
    state.optKey[k] = key;
  }
  fillEpSelect(state.pairs);
  await refreshOverview();
  if (vs !== state.vseq) return;
  showIdleHint();
  try {
    const b = await api().ui_all_batches();
    if (b && b.error) { alert(b.error); return; }
    if (b && !b.started) return;
  } catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
  pollBulkAll();
}
function fillEpSelect(shorts) {
  const s = document.getElementById("v-ep");
  s.innerHTML = "";
  const ph = document.createElement("option");
  ph.value = "-1";
  ph.textContent = shorts.length
    ? t("Choose an episode or click Compare…")
    : t("No episodes in this batch");
  s.appendChild(ph);
  shorts.forEach((short, i) => {
    const o = document.createElement("option");
    o.value = i;
    o.textContent = epOptionText(i);
    applyEpOptionClass(o, epInfoAt(i));
    s.appendChild(o);
  });
  s.value = "-1";
  state.ep = -1; state.selKey = null;
}
function showBar(label, pct) {
  document.getElementById("v-loadbar").hidden = false;
  document.getElementById("v-loadlabel").textContent = label;
  const fill = document.getElementById("v-loadfill");
  fill.classList.toggle("indet", pct === null || pct === undefined || pct < 0);
  fill.style.width = (pct !== null && pct !== undefined && pct >= 0)
    ? Math.min(100, Math.max(0, pct)) + "%" : "";
}
function hideBar() {
  document.getElementById("v-loadbar").hidden = true;
}
async function ensure(i) {
  if (!state.pairs.length || i < 0 || i >= state.pairs.length) return;
  const vs = state.vseq;
  const batchKey = state.activeBatch;
  if (!(await ensureSession())) return;
  if (vs !== state.vseq || state.activeBatch !== batchKey) return;
  if (!(await ensureFreshOpts())) return;
  if (vs !== state.vseq || state.activeBatch !== batchKey) return;
  if (state.ep !== i) state.selKey = null;
  state.ep = i;
  document.getElementById("v-ep").value = String(i);
  if (state.cache[i]) { render(); return; }
  renderLoading();
  let req;
  try { req = await api().ui_request(i, false); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); renderIdle(); return; }
  if (vs !== state.vseq || state.activeBatch !== batchKey || state.ep !== i) return;
  if (req && req.error) { alert(req.error); renderIdle(); return; }
  pollEp();
}
function renderIdle() {
  if (state.ep < 0 || !state.pairs.length) { showIdleHint(); return; }
  showBar(`${state.pairs[state.ep]} · ${t("click ↻ Reload to retry")}`, null);
  document.getElementById("v-info").textContent = "";
  document.getElementById("v-pos").textContent = "";
}
async function pollEp() {
  const i = state.ep;
  if (i < 0 || i >= state.pairs.length) return;
  clearTimeout(state.pollTimer);
  const vs = state.vseq;
  let r;
  try { r = await api().ui_get(i); }
  catch (e) {
    if (vs === state.vseq && state.ep === i) {
      state.pollTimer = setTimeout(pollEp, 800);
    }
    return;
  }
  if (i !== state.ep || vs !== state.vseq) return; // visor cambiado
  if (!r || (r.status !== "ready" && r.status !== "pending")) {
    renderIdle();
    return;
  }
  if (r.status === "ready") {
    state.cache[i] = r.ep;
    setEpResultInfo(i, r.ep);
    render();
  } else {
    try {
      const p = await api().ui_progress(i);
      if (i === state.ep && vs === state.vseq && p && p.stage) showProgress(p);
    } catch (e) {}
    if (vs === state.vseq && state.ep === i) {
      state.pollTimer = setTimeout(pollEp, 500);
    }
  }
}
function showProgress(p) {
  if (state.ep < 0 || !state.pairs.length) return;
  const base = state.pairs[state.ep] ?? "";
  const prefix = base ? `${base} · ` : "";
  if (p.stage === "extract" && Number.isFinite(p.pct) && p.pct >= 0) showBar(`${prefix}${t("extracting track… {pct}%", { pct: p.pct })}`, p.pct);
  else if (p.stage === "align") showBar(`${prefix}${t("aligning…")}`, null);
  else if (p.stage === "cache") showBar(`${prefix}${t("comparing…")}`, null);
  else if (p.stage === "parse") showBar(`${prefix}${t("reading subtitles…")}`, null);
  else showBar(`${prefix}${t("loading…")}`, null);
}
async function reloadEp() {
  const i = state.ep;
  if (i < 0 || !state.pairs.length || i >= state.pairs.length) return;
  const vs = state.vseq;
  const batchKey = state.activeBatch;
  if (!(await ensureSession())) return;
  if (vs !== state.vseq || state.activeBatch !== batchKey) return;
  if (!(await ensureFreshOpts())) return;
  if (vs !== state.vseq || state.activeBatch !== batchKey) return;
  if (state.ep !== i) {
    if (state.ep < 0) showIdleHint();
    return;
  }
  delete state.cache[i];
  const old = epInfoAt(i);
  state.epInfo[i] = {
    idx: i,
    replace: old ? !!old.replace : false,
    status: "pending",
    diff: 0,
  };
  updateEpOption(i);
  renderLoading();
  let req;
  try { req = await api().ui_request(i, true); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); renderIdle(); return; }
  if (vs !== state.vseq || state.activeBatch !== batchKey || state.ep !== i) return;
  if (req && req.error) { alert(req.error); renderIdle(); return; }
  pollEp();
}
async function pollBulk() {
  const vs = state.vseq;
  let b;
  try { b = await api().ui_bulk(); }
  catch (e) { if (vs === state.vseq) state.bulkTimer = setTimeout(pollBulk, 800); return; }
  if (vs !== state.vseq) return;
  if (!b || !Array.isArray(b.ready)) {
    if (vs === state.vseq) state.bulkTimer = setTimeout(pollBulk, 800);
    return;
  }
  for (const idx of (b.ready || [])) {
    if (!state.cache[idx]) {
      try {
        const g = await api().ui_get(idx);
        if (vs !== state.vseq) return;
        if (g.status === "ready") {
          state.cache[idx] = g.ep;
          setEpResultInfo(idx, g.ep);
        }
      } catch (e) {
        if (vs !== state.vseq) return;
      }
    }
  }
  if (vs !== state.vseq) return;
  if (b.running) {
    const epLoading = state.ep >= 0 && !state.cache[state.ep];
    if (!epLoading) {
      const pct = b.total > 0 ? (b.done / b.total) * 100 : null;
      showBar(t("Comparing batch… {done}/{total}", { done: b.done, total: b.total }) +
        (b.loading ? t(" · {loading} in progress", { loading: b.loading }) : ""), pct);
    }
    if (vs === state.vseq) state.bulkTimer = setTimeout(pollBulk, 500);
  } else if (state.ep >= 0 && state.cache[state.ep]) render();
  else refreshStale();
}
async function pollBulkAll() {
  const vs = state.vseq;
  let b;
  try { b = await api().ui_bulk_all(); }
  catch (e) { if (vs === state.vseq) state.bulkTimer = setTimeout(pollBulkAll, 800); return; }
  if (vs !== state.vseq) return;
  if (!b || !Array.isArray(b.ready)) {
    if (vs === state.vseq) state.bulkTimer = setTimeout(pollBulkAll, 800);
    return;
  }
  for (const idx of (b.ready || [])) {
    if (!state.cache[idx]) {
      try {
        const g = await api().ui_get(idx);
        if (vs !== state.vseq) return;
        if (g.status === "ready") {
          state.cache[idx] = g.ep;
          setEpResultInfo(idx, g.ep);
        }
      } catch (e) {
        if (vs !== state.vseq) return;
      }
    }
  }
  if (vs !== state.vseq) return;
  if (b.running) {
    const epLoading = state.ep >= 0 && !state.cache[state.ep];
    if (!epLoading) {
      const pct = b.total > 0 ? (b.done / b.total) * 100 : null;
      showBar(t("Comparing all… {done}/{total}", { done: b.done, total: b.total }) +
        (b.loading ? t(" · {loading} in progress", { loading: b.loading }) : ""), pct);
    }
    if (vs === state.vseq) state.bulkTimer = setTimeout(pollBulkAll, 500);
  } else if (state.ep >= 0 && state.cache[state.ep]) render();
  else refreshStale();
}

/* ---------- render del visor ---------- */
function curFilter() {
  return document.querySelector('input[name="vf"]:checked').value;
}
function visibleKind(k) {
  const f = curFilter();
  if (f === "all") return true;
  if (f === "diff") return ["modified", "added", "removed", "resync", "numbering"].includes(k);
  return ["modified", "added", "removed"].includes(k);
}
function renderLoading() {
  const label = state.pairs[state.ep] ?? "";
  showBar(label ? `${label} · ${t("loading…")}` : t("loading…"), null);
  document.getElementById("v-info").textContent = "";
  document.getElementById("v-rows").innerHTML = "";
  state.diffEls = []; state.diffPos = -1;
  document.getElementById("v-pos").textContent = "";
  syncReplaceUI({ error: true });
}
function tokenSpan(parent, text, changed) {
  const s = document.createElement("span");
  if (changed) s.className = "wdiff";
  s.textContent = text;
  parent.appendChild(s);
}
function cueDiv(side, data, kind, tdiff, delta) {
  // data: {num, hdr, tokens, moved} o null (hueco)
  const d = document.createElement("div");
  if (!data) {
    d.className = "cue gap";
    d.textContent = t("— — — (no match on this side) — — —");
    return d;
  }
  d.className = "cue" + (kind !== "equal" ? " k-" + kind : "");
  const h = document.createElement("div");
  const showDelta = tdiff && side === 1 && !!delta;
  h.className = "hdr" + (showDelta ? " tdiff" : "");
  const ns = document.createElement("span");
  ns.className = "hdrnum" + (data.moved ? " moved" : "");
  ns.textContent = "#" + data.num;
  if (data.moved) ns.title = t("Out of order in the file");
  h.appendChild(ns);
  h.appendChild(document.createTextNode("  " + data.hdr));
  if (showDelta) {
    const ds = document.createElement("span");
    ds.className = "delta";
    ds.textContent = "  " + delta;
    ds.title = delta.includes("/")
      ? t("Time shift (right minus left): start / end")
      : t("Time shift (right minus left)");
    h.appendChild(ds);
  }
  d.appendChild(h);
  const textDiv = document.createElement("div");
  for (const [txt, ch] of data.tokens) tokenSpan(textDiv, txt, ch);
  d.appendChild(textDiv);
  return d;
}
function rowDiv(l, r, key) {
  const row = document.createElement("div");
  row.className = "vrow";
  if (key) row.dataset.key = key;
  const cl = document.createElement("div");
  cl.className = "vcell";
  cl.appendChild(l);
  const cr = document.createElement("div");
  cr.className = "vcell";
  cr.appendChild(r);
  row.appendChild(cl); row.appendChild(cr);
  return row;
}
function pairKey(p) {
  return (p.a ? p.a.num : "-") + ":" + (p.b ? p.b.num : "-");
}
function render() {
  if (state.ep < 0) { showIdleHint(); return; }
  const ep = state.cache[state.ep];
  const box = document.getElementById("v-table");
  const rowsEl = document.getElementById("v-rows");
  const sameEp = state.renderedEp === state.ep;
  const prevTop = sameEp ? box.scrollTop : 0;
  state.renderedEp = state.ep;
  rowsEl.innerHTML = "";
  state.diffEls = []; state.diffPos = -1;
  if (!ep) { renderLoading(); return; }
  const info = document.getElementById("v-info");
  refreshStale();
  setSources(ep.srcA || "", ep.srcB || "");
  if (ep.error) {
    info.textContent = `${ep.short}: ERROR — ${ep.error}`;
    const row = document.createElement("div");
    row.className = "vrow";
    const cell = document.createElement("div");
    cell.className = "vrow-full";
    const d = document.createElement("div");
    d.className = "cue gap"; d.textContent = "ERROR\n" + ep.error;
    cell.appendChild(d);
    row.appendChild(cell);
    rowsEl.appendChild(row);
    syncReplaceUI(ep);
    if (sameEp) box.scrollTop = prevTop;
    document.getElementById("v-pos").textContent = "";
    return;
  }
  info.textContent = `${ep.summary} · ${t("{count} equal of {total}", { count: ep.equalCount, total: ep.total })}` +
    (ep.warn ? ` · ${t("Warning: {warn}", { warn: ep.warn })}` : "");
  syncReplaceUI(ep);
  for (const p of ep.pairs) {
    if (!visibleKind(p.kind)) continue;
    const l = cueDiv(0, p.a, p.kind, p.tdiff, p.delta);
    const r = cueDiv(1, p.b, p.kind, p.tdiff, p.delta);
    const row = rowDiv(l, r, pairKey(p));
    if (state.selKey && row.dataset.key === state.selKey) row.classList.add("sel");
    rowsEl.appendChild(row);
    if (p.kind !== "equal") state.diffEls.push(row);
  }
  if (!rowsEl.children.length) {
    const row = document.createElement("div");
    row.className = "vrow";
    const cell = document.createElement("div");
    cell.className = "vrow-full";
    const d = document.createElement("div");
    d.className = "cue cue-empty";
    d.textContent = t("No differences in this filter");
    cell.appendChild(d);
    row.appendChild(cell);
    rowsEl.appendChild(row);
  }
  if (sameEp) box.scrollTop = prevTop;
  updatePos();
}
function updatePos() {
  const n = state.diffEls.length;
  if (n === 0) { document.getElementById("v-pos").textContent = t("No differences in this filter"); return; }
  document.getElementById("v-pos").textContent = state.diffPos >= 0
    ? t("Difference {pos}/{n}", { pos: state.diffPos + 1, n: n })
    : t("Difference 0/{n}", { n: n });
}
function gotoDiff(i) {
  const n = state.diffEls.length;
  if (!n) return;
  state.diffPos = ((i % n) + n) % n;
  for (const el of document.querySelectorAll(".vrow.current")) {
    el.classList.remove("current");
  }
  for (const el of document.querySelectorAll("#v-rows .vrow.sel")) {
    el.classList.remove("sel");
  }
  state.selKey = null;
  const row = state.diffEls[state.diffPos];
  row.classList.add("current");
  const box = document.getElementById("v-table");
  const top = box.scrollTop + row.getBoundingClientRect().top
    - box.getBoundingClientRect().top
    - box.clientHeight / 2 + row.clientHeight / 2;
  box.scrollTo({ top, behavior: "auto" });
  updatePos();
}

/* ---------- sustitucion (GUI principal) ---------- */
function syncReplaceUI(ep) {
  if (isFree()) return;
  const box = document.getElementById("v-replace");
  if (!box) return;
  const info = state.ep >= 0 ? epInfoAt(state.ep) : null;
  const marked = info ? !!info.replace : !!ep.replace;
  const can = !ep.error && (ep.diffCount || 0) > 0;
  box.disabled = !can;
  box.checked = marked;
  updateReplaceCount();
}
function updateReplaceCount() {
  const el = document.getElementById("v-replace-count");
  if (!el) return;
  const n = isFree() ? 0 : (state.markedCount || 0);
  el.textContent = n ? t("{n} marked in this batch", { n: n }) : "";
}
async function toggleReplace(on) {
  if (isFree()) return;
  if (!(await syncOptionsIfStale())) return;
  const ep = state.ep;
  const batchKey = state.activeBatch;
  try {
    const r = await api().ui_set_replace(ep, on);
    if (r && r.error) {
      alert(r.error);
      if (state.activeBatch === batchKey) {
        syncReplaceUI(state.cache[state.ep] || { error: true });
      }
      return;
    }
    if (state.activeBatch !== batchKey) {
      refreshOverview();
      return;
    }
    const old = epInfoAt(ep);
    const cached = state.cache[ep];
    state.epInfo[ep] = {
      idx: ep,
      replace: !!on,
      status: old ? old.status
        : (cached ? (cached.error ? "error" : "ready") : "pending"),
      diff: old ? (old.diff || 0)
        : (cached && !cached.error ? (cached.diffCount || 0) : 0),
    };
    if (cached) cached.replace = on;
    state.markedCount = countLocalMarks();
    updateEpOption(ep);
    if (state.ep === ep) {
      syncReplaceUI(state.cache[ep] || { error: true });
    } else {
      updateReplaceCount();
    }
    await refreshOverview();
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
    if (state.activeBatch === batchKey) {
      syncReplaceUI(state.cache[state.ep] || { error: true });
    }
  }
}
function setPickerVisible(on) {
  document.getElementById("v-pick-overlay").hidden = !on;
  const target = on ? "v-pick-ok" : "v-replace-pick";
  const el = document.getElementById(target);
  if (el) el.focus();
}
async function openReplacePicker() {
  if (isFree()) return;
  if (!(await syncOptionsIfStale())) return;
  let data;
  try { data = await api().ui_replace_candidates(); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
  if (!data || !data.batches || !data.batches.length) {
    alert(t("No batches to choose from."));
    return;
  }
  state.pickData = data.batches;
  state.pickTab = data.batches.some(b => b.key === state.activeBatch)
    ? state.activeBatch : data.batches[0].key;
  paintPickerTabs();
  paintPickerList();
  setPickerVisible(true);
}
function paintPickerTabs() {
  const tabs = document.getElementById("v-pick-tabs");
  tabs.innerHTML = "";
  for (const b of (state.pickData || [])) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = b.label || b.key;
    btn.dataset.batch = b.key;
    if (b.key === state.pickTab) btn.classList.add("active");
    btn.addEventListener("click", () => {
      state.pickTab = b.key;
      paintPickerTabs();
      paintPickerGroups();
      document.querySelectorAll("#v-pick-tabs button").forEach(t => {
        if (t.dataset.batch === b.key) t.focus();
      });
    });
    tabs.appendChild(btn);
  }
}
function paintPickerGroups() {
  document.querySelectorAll("#v-pick-list .pick-group").forEach(sec => {
    sec.hidden = sec.dataset.batch !== state.pickTab;
  });
}
function paintPickerList() {
  const list = document.getElementById("v-pick-list");
  list.innerHTML = "";
  for (const b of (state.pickData || [])) {
    const sec = document.createElement("div");
    sec.className = "pick-group";
    sec.dataset.batch = b.key;
    sec.hidden = b.key !== state.pickTab;
    const head = document.createElement("div");
    head.className = "pick-batch-head";
    const name = document.createElement("span");
    name.className = "pick-batch";
    name.textContent = b.label || b.key;
    head.appendChild(name);
    const all = document.createElement("button");
    all.type = "button";
    all.textContent = t("All in batch");
    all.title = t("Mark the compared episodes with changes in this batch");
    all.addEventListener("click", () => setPickerAll(true, b.key));
    head.appendChild(all);
    const none = document.createElement("button");
    none.type = "button";
    none.textContent = t("None in batch");
    none.title = t("Unmark this batch");
    none.addEventListener("click", () => setPickerAll(false, b.key));
    head.appendChild(none);
    sec.appendChild(head);
    if (!b.items || !b.items.length) {
      const p = document.createElement("div");
      p.className = "pick-item pick-pending";
      p.textContent = t("No episodes in this batch");
      sec.appendChild(p);
      list.appendChild(sec);
      continue;
    }
    for (const it of b.items) {
      const lab = document.createElement("label");
      const markable = !it.pending && !it.error && (it.diff > 0);
      const editable = markable || ((!!it.pending || !!it.error) && !!it.replace);
      lab.className = "pick-item" + (editable ? "" : " pick-pending");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.dataset.batch = b.key;
      cb.dataset.idx = it.idx;
      cb.disabled = !editable;
      cb.checked = editable ? !!it.replace : false;
      lab.appendChild(cb);
      const body = document.createElement("span");
      body.className = "pick-item-body";
      const txt = document.createElement("span");
      txt.className = "pick-item-name";
      txt.textContent = it.short || t("Episode {n}", { n: it.idx + 1 });
      body.appendChild(txt);
      if (markable && it.summary) {
        const sum = document.createElement("span");
        sum.className = "pick-sum";
        sum.textContent = it.summary;
        body.appendChild(sum);
      } else if (it.error) {
        const sum = document.createElement("span");
        sum.className = "pick-sum";
        sum.textContent = "ERROR — " + it.error;
        body.appendChild(sum);
      } else if (it.pending) {
        const sum = document.createElement("span");
        sum.className = "pick-sum";
        sum.textContent = t("not compared");
        body.appendChild(sum);
      } else if (!it.error) {
        const sum = document.createElement("span");
        sum.className = "pick-sum";
        sum.textContent = t("no changes");
        body.appendChild(sum);
      }
      lab.appendChild(body);
      sec.appendChild(lab);
    }
    list.appendChild(sec);
  }
}
function setPickerAll(on, batchKey) {
  document.querySelectorAll("#v-pick-list input[type=checkbox]").forEach(cb => {
    if (!cb.disabled && (!batchKey || cb.dataset.batch === batchKey)) cb.checked = on;
  });
}
async function acceptReplacePicker() {
  if (isFree()) return;
  const sel = {};
  document.querySelectorAll("#v-pick-list input[type=checkbox]").forEach(cb => {
    const k = cb.dataset.batch;
    if (!sel[k]) sel[k] = [];
    if (cb.checked && !cb.disabled) sel[k].push(+cb.dataset.idx);
  });
  let r;
  try { r = await api().ui_replace_set(sel); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
  if (r && r.error) { alert(r.error); return; }
  await refreshOverview();
  syncReplaceUI(state.cache[state.ep] || { error: true });
  updateReplaceCount();
  setPickerVisible(false);
  alert(t("Selection applied: {count} episodes marked in total.",
    { count: r ? r.marked : 0 })
    + (r && r.warn ? " " + t("Warning: {warn}.", { warn: r.warn }) : ""));
}
async function applyReplace() {
  if (isFree()) return;
  if (!(await syncOptionsIfStale())) return;
  try {
    const info = await api().ui_apply_replace(true);
    if (!info || info.error) {
      alert((info && info.error) || t("Could not apply"));
      return;
    }
    if (!info.count) {
      if (!info.scope) {
        alert(t("No episodes marked for replacement."));
        return;
      }
      if (!confirm(t("No episodes marked. Clear prepared substitutions and close?"))) {
        return;
      }
    } else if (!confirm(t("Write result.json with the marks from ALL batches and close?"))) {
      return;
    }
    const r = await api().ui_apply_replace(false, info.count, info.scope);
    if (!r || r.error) {
      alert((r && r.error) || t("Could not apply"));
      return;
    }
    try { await api().ui_close(); } catch (e) {}
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
  }
}

/* ---------- eventos ---------- */
document.addEventListener("DOMContentLoaded", () => {
  const bootFn = () => boot();
  if (window.pywebview) bootFn();
  else window.addEventListener("pywebviewready", bootFn, { once: true });
  const vReplace = document.getElementById("v-replace");
  if (vReplace) vReplace.addEventListener("change", e => toggleReplace(e.target.checked));
  const vApply = document.getElementById("v-apply");
  if (vApply) vApply.addEventListener("click", applyReplace);
  const vPick = document.getElementById("v-replace-pick");
  if (vPick) vPick.addEventListener("click", openReplacePicker);
  document.getElementById("v-pick-cancel").addEventListener("click", () => setPickerVisible(false));
  document.getElementById("v-pick-all").addEventListener("click", () => setPickerAll(true));
  document.getElementById("v-pick-none").addEventListener("click", () => setPickerAll(false));
  document.getElementById("v-pick-ok").addEventListener("click", acceptReplacePicker);
  document.getElementById("v-pick-overlay").addEventListener("click", e => {
    if (e.target.id === "v-pick-overlay") setPickerVisible(false);
  });

  // visor
  document.getElementById("v-rows").addEventListener("click", e => {
    const row = e.target.closest(".vrow");
    if (!row || !row.dataset.key) return;
    try {
      if (window.getSelection && window.getSelection().toString()) return;
    } catch (err) {}
    const was = row.classList.contains("sel");
    document.querySelectorAll("#v-rows .vrow.sel").forEach(x => x.classList.remove("sel"));
    if (was) state.selKey = null;
    else { row.classList.add("sel"); state.selKey = row.dataset.key; }
  });
  document.getElementById("v-ep").addEventListener("change", e => {
    const v = +e.target.value;
    if (v < 0) { state.ep = -1; showIdleHint(); }
    else ensure(v);
  });
  document.getElementById("v-prev-ep").addEventListener("click", () =>
    { if (state.ep > 0) ensure(state.ep - 1); });
  document.getElementById("v-next-ep").addEventListener("click", () =>
    { if (state.ep < state.pairs.length - 1) ensure(state.ep + 1); });
  document.getElementById("v-reload").addEventListener("click", reloadEp);
  document.getElementById("v-compare-tab").addEventListener("click", compareTab);
  document.getElementById("v-compare-all").addEventListener("click", compareAll);
  const vFreeA = document.getElementById("v-free-a");
  if (vFreeA) {
    vFreeA.addEventListener("change", e =>
      onFreeSourceChange("a", e.target.value));
  }
  const vFreeB = document.getElementById("v-free-b");
  if (vFreeB) {
    vFreeB.addEventListener("change", e =>
      onFreeSourceChange("b", e.target.value));
  }
  const vFreeSwap = document.getElementById("v-free-swap");
  if (vFreeSwap) vFreeSwap.addEventListener("click", swapFreeSources);
  document.querySelectorAll('input[name="vf"]').forEach(r =>
    r.addEventListener("change", render));
  document.getElementById("v-prev-diff").addEventListener("click", () => gotoDiff(state.diffPos - 1));
  document.getElementById("v-next-diff").addEventListener("click", () => gotoDiff(state.diffPos + 1));
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      if (!document.getElementById("v-pick-overlay").hidden) { setPickerVisible(false); return; }
      state.selKey = null;
      document.querySelectorAll("#v-rows .vrow.sel").forEach(x => x.classList.remove("sel"));
    }
  });
  for (const id of ["opt-fmt", "opt-ws", "opt-num", "opt-tol", "opt-codes", "opt-fast", "opt-xpair"]) {
    const el = document.getElementById(id);
    if (el) el.addEventListener("change", onOptsChange);
  }
});
async function recompareEp() {
  const ep = state.ep;
  bump();
  const vs = state.vseq;
  const batchKey = state.activeBatch;
  if (!(await invalidateAllSessions(readOpts()))) return;
  if (vs !== state.vseq || state.activeBatch !== batchKey) return;
  if (state.ep !== ep) {
    if (state.ep < 0) showIdleHint();
    return;
  }
  if (ep < 0 || ep >= state.pairs.length) {
    showIdleHint();
    return;
  }
  state.ep = ep;
  paintEpOptions();
  document.getElementById("v-ep").value = String(ep);
  renderLoading();
  let req;
  try { req = await api().ui_request(ep, true); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); renderIdle(); return; }
  if (vs !== state.vseq || state.activeBatch !== batchKey || state.ep !== ep) return;
  if (req && req.error) { alert(req.error); renderIdle(); return; }
  pollEp();
}
async function invalidateOptionsAndIdle() {
  bump();
  const vs = state.vseq;
  const batchKey = state.activeBatch;
  if (!(await invalidateAllSessions(readOpts()))) return;
  if (vs !== state.vseq || state.activeBatch !== batchKey) return;
  if (state.ep >= 0 && state.ep < state.pairs.length) {
    const wanted = state.ep;
    document.getElementById("v-ep").value = String(wanted);
    await ensure(wanted);
    return;
  }
  paintEpOptions();
  showIdleHint();
}
function onOptsChange() {
  refreshStale();
  // Best-effort persist of viewer defaults; failures stay silent by design.
  try { Promise.resolve(api().ui_set_options(readOpts())).catch(() => {}); }
  catch (e) {}
  if (!Object.values(state.begun).some(Boolean)) return;
  clearTimeout(state.optsTimer);
  state.optsTimer = setTimeout(() => {
    // Recompare only the current chapter; all other results are dropped and
    // recomputed on demand when the user switches to them.
    if (state.ep >= 0) recompareEp();
    else invalidateOptionsAndIdle();
  }, 400);
}
