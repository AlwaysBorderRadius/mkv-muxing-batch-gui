/* Viewer only: batches come preloaded from the muxer (session.json). */
/* No file management here: compare starts empty, user picks episode(s). */
const api = (...a) => window.pywebview.api;

const state = {
  pairs: [], ep: -1, vseq: 0, cache: {}, diffEls: [], diffPos: -1,
  pollTimer: null, bulkTimer: null, renderedEp: null,
  batches: [], activeBatch: null, allPairs: {}, begun: {}, selKey: null,
  optKey: {}, scope: null, optsTimer: null, pickTab: null, pickData: [],
  mode: "replace", freeSources: [], freeSel: { a: null, b: null },
  freeSeq: 0,
};
function isFree() {
  return state.mode === "free";
}
function optsKey(o) {
  return JSON.stringify([!!o.fmt, !!o.ws, !!o.num, o.tol | 0, !!o.fast,
    !!o.showCodes, !!o.pairSlots]);
}
const STALE_TXT = "Opciones cambiadas — re-comparando automáticamente…";
function isStale() {
  if (!state.begun[state.activeBatch]) return false;
  const k = state.optKey[state.activeBatch];
  return k !== undefined && k !== optsKey(readOpts());
}
function refreshStale() {
  if (isStale()) showBar(STALE_TXT, null);
  else hideBar();
}
function titleFor(ep) {
  const base = "● " + ep.short + (ep.error ? " — ERROR" : "");
  return isFree() ? base : base + (ep.replace ? " [SUSTITUIR]" : "");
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
  if (titleA) titleA.textContent = free ? "Pista A" : "Pista interna del MKV";
  if (titleB) titleB.textContent = free ? "Pista B" : "Pista externa del MKV";
  const freeBar = document.getElementById("free-bar");
  if (freeBar) freeBar.hidden = !free;
  const compareAll = document.getElementById("v-compare-all");
  if (compareAll) compareAll.hidden = free;
  const compareTab = document.getElementById("v-compare-tab");
  if (compareTab) {
    compareTab.title = free
      ? "Compara todos los capítulos de las fuentes A y B"
      : "Comparar los capítulos del batch activo";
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
      o.textContent = "Sin fuentes";
      sel.appendChild(o);
      return;
    }
    const groups = [["internal", "Embebidas"], ["external", "Externas"]];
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
  const summary = document.getElementById("v-free-summary");
  if (summary) {
    summary.textContent = state.pairs.length
      ? `${state.pairs.length} capítulos` : "Sin capítulos";
  }
}
async function applyFreeSelection(sourceA, sourceB) {
  if (!isFree()) return;
  if (!sourceA || !sourceB || sourceA === sourceB) {
    alert("Elige dos fuentes distintas (usa ⇄ para invertirlas).");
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
  fillEpSelect(state.pairs);
  paintFreeControls();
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
    if (s.toolsWarn) { w.textContent = "AVISO: " + s.toolsWarn; w.hidden = false; }
    else w.hidden = true;
  } catch (e) {
    showBar("Error contactando con el motor: "
      + (e && e.message ? e.message : e), null);
  }
  try {
    applyOpts(await api().ui_get_options());
  } catch (e) {}
  fillEpSelect(state.pairs);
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
    const s = await api().ui_select_batch(key);
    if (vs !== state.vseq) return;
    if (s && s.error) { alert(s.error); return; }
    state.activeBatch = key;
    state.batches = s.batches || state.batches;
    paintBatches();
    state.cache = {}; state.renderedEp = null; state.selKey = null;
    state.pairs = state.allPairs[key] || s.pairs || [];
    state.begun[key] = !!s.begun;
    fillEpSelect(state.pairs);
    showIdleHint();
    // Pick up episodes already compared in background (Comparar todos).
    if (state.pairs.length) {
      try {
        const b = await api().ui_bulk();
        if (vs !== state.vseq) return;
        for (const idx of (b.ready || [])) {
          try {
            const g = await api().ui_get(idx);
            if (vs !== state.vseq) return;
            if (g.status === "ready") {
              state.cache[idx] = g.ep;
              setEpTitle(idx, titleFor(g.ep));
            }
          } catch (e) {}
        }
      } catch (e) {}
    }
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
  ea.title = a || (isFree() ? "Pista A" : "Pista interna del MKV");
  eb.title = b || (isFree() ? "Pista B" : "Pista externa del MKV");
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
  state.optKey[state.activeBatch] = optsKey(readOpts());
  return beginActive(false);
}
async function ensureFreshOpts() {
  if (!state.begun[state.activeBatch]) return true; // begin covers it
  if (state.optKey[state.activeBatch] === optsKey(readOpts())) return true;
  const msg = isFree()
    ? "Las opciones cambiaron: ¿re-comparar este capítulo?"
    : "Las opciones cambiaron: ¿re-comparar este capítulo? "
      + "(se conservan las marcas)";
  if (!confirm(msg)) return false;
  state.cache = {}; state.renderedEp = null; state.selKey = null;
  return beginActive(true);
}
async function beginActive(resetTitles) {
  let r;
  try { r = await api().ui_begin(readOpts()); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return false; }
  if (r.error) { alert(r.error); return false; }
  state.pairs = r.pairs; state.cache = {}; state.renderedEp = null; state.selKey = null;
  if (state.activeBatch) {
    state.allPairs[state.activeBatch] = r.pairs;
    state.begun[state.activeBatch] = true;
    state.optKey[state.activeBatch] = optsKey(readOpts());
  }
  if (resetTitles) fillEpSelect(state.pairs);
  refreshStale();
  return true;
}
async function compareTab() {
  bump();
  state.scope = "tab";
  const vs = state.vseq;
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
  state.scope = "all";
  const opts = readOpts();
  let r;
  try { r = await api().ui_begin_all(opts); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
  if (r.error) { alert(r.error); return; }
  state.allPairs = r.batches || {};
  state.pairs = state.allPairs[state.activeBatch] || [];
  state.cache = {}; state.renderedEp = null; state.selKey = null;
  for (const k of Object.keys(state.allPairs)) {
    state.begun[k] = true;
    state.optKey[k] = optsKey(readOpts());
  }
  fillEpSelect(state.pairs);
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
    ? "Elige capítulo o pulsa Comparar…"
    : "Sin capítulos en este lote";
  s.appendChild(ph);
  shorts.forEach((short, i) => {
    const o = document.createElement("option");
    o.value = i;
    o.textContent = "○ " + short;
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
function setEpTitle(i, txt) {
  const s = document.getElementById("v-ep");
  if (s.options[i + 1]) s.options[i + 1].textContent = txt;
}
async function ensure(i) {
  if (!state.pairs.length || i < 0 || i >= state.pairs.length) return;
  if (!(await ensureSession())) return;
  if (!(await ensureFreshOpts())) return;
  if (state.ep !== i) state.selKey = null;
  state.ep = i;
  document.getElementById("v-ep").value = String(i);
  if (state.cache[i]) { render(); return; }
  renderLoading();
  try { await api().ui_request(i, false); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); renderIdle(); return; }
  pollEp();
}
function renderIdle() {
  if (state.ep < 0 || !state.pairs.length) { showIdleHint(); return; }
  showBar(`${state.pairs[state.ep]} · pulsa ↻ Recargar para intentarlo`, null);
  document.getElementById("v-info").textContent = "";
  document.getElementById("v-pos").textContent = "";
}
async function pollEp() {
  clearTimeout(state.pollTimer);
  const i = state.ep, vs = state.vseq;
  let r;
  try { r = await api().ui_get(i); }
  catch (e) { if (vs === state.vseq) state.pollTimer = setTimeout(pollEp, 800); return; }
  if (i !== state.ep || vs !== state.vseq) return; // visor cambiado
  if (r.status === "ready") {
    state.cache[i] = r.ep;
    setEpTitle(i, titleFor(r.ep));
    render();
  } else {
    try {
      const p = await api().ui_progress(i);
      if (i === state.ep && vs === state.vseq && p && p.stage) showProgress(p);
    } catch (e) {}
    if (vs === state.vseq) state.pollTimer = setTimeout(pollEp, 500);
  }
}
function showProgress(p) {
  if (state.ep < 0 || !state.pairs.length) return;
  const base = state.pairs[state.ep] ?? "";
  const prefix = base ? `${base} · ` : "";
  if (p.stage === "extract" && Number.isFinite(p.pct) && p.pct >= 0) showBar(`${prefix}extrayendo pista… ${p.pct}%`, p.pct);
  else if (p.stage === "align") showBar(`${prefix}alineando…`, null);
  else if (p.stage === "cache") showBar(`${prefix}comparando…`, null);
  else if (p.stage === "parse") showBar(`${prefix}leyendo subtítulos…`, null);
  else showBar(`${prefix}cargando…`, null);
}
async function reloadEp() {
  if (state.ep < 0 || !state.pairs.length) return;
  if (!(await ensureSession())) return;
  if (!(await ensureFreshOpts())) return;
  const i = state.ep;
  delete state.cache[i];
  setEpTitle(i, "○ " + state.pairs[i]);
  renderLoading();
  try { await api().ui_request(i, true); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); renderIdle(); return; }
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
        if (g.status === "ready") {
          state.cache[idx] = g.ep;
          setEpTitle(idx, titleFor(g.ep));
        }
      } catch (e) {}
    }
  }
  if (b.running) {
    const epLoading = state.ep >= 0 && !state.cache[state.ep];
    if (!epLoading) {
      const pct = b.total > 0 ? (b.done / b.total) * 100 : null;
      showBar(`Comparando batch… ${b.done}/${b.total}` +
        (b.loading ? ` · ${b.loading} en curso` : ""), pct);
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
        if (g.status === "ready") {
          state.cache[idx] = g.ep;
          setEpTitle(idx, titleFor(g.ep));
        }
      } catch (e) {}
    }
  }
  if (b.running) {
    const epLoading = state.ep >= 0 && !state.cache[state.ep];
    if (!epLoading) {
      const pct = b.total > 0 ? (b.done / b.total) * 100 : null;
      showBar(`Comparando todos… ${b.done}/${b.total}` +
        (b.loading ? ` · ${b.loading} en curso` : ""), pct);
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
  showBar(label ? `${label} · cargando…` : "cargando…", null);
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
    d.textContent = "— — — (sin equivalente en este lado) — — —";
    return d;
  }
  d.className = "cue" + (kind !== "equal" ? " k-" + kind : "");
  const h = document.createElement("div");
  h.className = "hdr" + (tdiff ? " tdiff" : "");
  const ns = document.createElement("span");
  ns.className = "hdrnum" + (data.moved ? " moved" : "");
  ns.textContent = "#" + data.num;
  if (data.moved) ns.title = "Fuera de orden en el fichero";
  h.appendChild(ns);
  h.appendChild(document.createTextNode("  " + data.hdr + (tdiff && side === 0 ? "  " + delta : "")));
  d.appendChild(h);
  const t = document.createElement("div");
  for (const [txt, ch] of data.tokens) tokenSpan(t, txt, ch);
  d.appendChild(t);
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
  const t = document.getElementById("v-rows");
  const sameEp = state.renderedEp === state.ep;
  const prevTop = sameEp ? box.scrollTop : 0;
  state.renderedEp = state.ep;
  t.innerHTML = "";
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
    t.appendChild(row);
    syncReplaceUI(ep);
    if (sameEp) box.scrollTop = prevTop;
    document.getElementById("v-pos").textContent = "";
    return;
  }
  info.textContent = `${ep.summary} · ${ep.equalCount} iguales de ${ep.total}` +
    (ep.warn ? ` · Aviso: ${ep.warn}` : "");
  syncReplaceUI(ep);
  for (const p of ep.pairs) {
    if (!visibleKind(p.kind)) continue;
    const l = cueDiv(0, p.a, p.kind, p.tdiff, p.delta);
    const r = cueDiv(1, p.b, p.kind, p.tdiff, p.delta);
    const row = rowDiv(l, r, pairKey(p));
    if (state.selKey && row.dataset.key === state.selKey) row.classList.add("sel");
    t.appendChild(row);
    if (p.kind !== "equal") state.diffEls.push(row);
  }
  if (!t.children.length) {
    const row = document.createElement("div");
    row.className = "vrow";
    const cell = document.createElement("div");
    cell.className = "vrow-full";
    const d = document.createElement("div");
    d.className = "cue cue-empty";
    d.textContent = "Sin diferencias en este filtro";
    cell.appendChild(d);
    row.appendChild(cell);
    t.appendChild(row);
  }
  if (sameEp) box.scrollTop = prevTop;
  updatePos();
}
function updatePos() {
  const n = state.diffEls.length;
  if (n === 0) { document.getElementById("v-pos").textContent = "Sin diferencias en este filtro"; return; }
  document.getElementById("v-pos").textContent = state.diffPos >= 0
    ? `Diferencia ${state.diffPos + 1}/${n}`
    : `Diferencia 0/${n}`;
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
  const can = !ep.error && (ep.diffCount || 0) > 0;
  box.disabled = !can;
  box.checked = can && !!ep.replace;
  updateReplaceCount();
}
function updateReplaceCount() {
  const el = document.getElementById("v-replace-count");
  if (!el) return;
  let n = 0;
  for (const k of Object.keys(state.cache)) {
    if (state.cache[k] && state.cache[k].replace) n++;
  }
  el.textContent = n ? `${n} marcados en este batch` : "";
}
async function toggleReplace(on) {
  if (isFree()) return;
  try {
    const r = await api().ui_set_replace(state.ep, on);
    if (r && r.error) { alert(r.error); return; }
    if (state.cache[state.ep]) {
      state.cache[state.ep].replace = on;
      setEpTitle(state.ep, titleFor(state.cache[state.ep]));
    }
    updateReplaceCount();
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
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
  let data;
  try { data = await api().ui_replace_candidates(); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
  if (!data || !data.batches || !data.batches.length) {
    alert("Sin batches para elegir.");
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
    all.textContent = "Todos del lote";
    all.title = "Marcar los comparados con cambios de este lote";
    all.addEventListener("click", () => setPickerAll(true, b.key));
    head.appendChild(all);
    const none = document.createElement("button");
    none.type = "button";
    none.textContent = "Ninguno del lote";
    none.title = "Desmarcar este lote";
    none.addEventListener("click", () => setPickerAll(false, b.key));
    head.appendChild(none);
    sec.appendChild(head);
    if (!b.items || !b.items.length) {
      const p = document.createElement("div");
      p.className = "pick-item pick-pending";
      p.textContent = "Sin capítulos en este lote";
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
      const txt = document.createElement("span");
      txt.textContent = it.short || ("Capítulo " + (it.idx + 1));
      lab.appendChild(txt);
      if (markable && it.summary) {
        const sum = document.createElement("span");
        sum.className = "pick-sum";
        sum.textContent = it.summary;
        lab.appendChild(sum);
      } else if (it.error) {
        const sum = document.createElement("span");
        sum.className = "pick-sum";
        sum.textContent = "ERROR — " + it.error;
        lab.appendChild(sum);
      } else if (it.pending) {
        const sum = document.createElement("span");
        sum.className = "pick-sum";
        sum.textContent = "sin comparar";
        lab.appendChild(sum);
      } else if (!it.error) {
        const sum = document.createElement("span");
        sum.className = "pick-sum";
        sum.textContent = "sin cambios";
        lab.appendChild(sum);
      }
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
  const active = (r && r.replace && state.activeBatch != null)
    ? r.replace[state.activeBatch] || {}
    : {};
  for (const k of Object.keys(state.cache)) {
    const ep = state.cache[k];
    if (!ep || ep.error) continue;
    ep.replace = !!active[String(k)] && (ep.diffCount || 0) > 0;
    const el = document.getElementById("v-ep");
    if (el && el.options[+k + 1]) {
      const base = el.options[+k + 1].textContent.replace(" [SUSTITUIR]", "");
      el.options[+k + 1].textContent = base + (ep.replace ? " [SUSTITUIR]" : "");
    }
  }
  syncReplaceUI(state.cache[state.ep] || {});
  updateReplaceCount();
  setPickerVisible(false);
  alert(`Selección aplicada: ${r ? r.marked : 0} capítulos marcados en total.`
    + (r && r.warn ? ` Aviso: ${r.warn}.` : ""));
}
async function applyReplace() {
  if (isFree()) return;
  try {
    const info = await api().ui_apply_replace(true);
    if (!info || info.error) { alert((info && info.error) || "No se pudo aplicar"); return; }
    if (!info.count) {
      if (!info.scope) {
        alert("No hay capítulos marcados para sustituir.");
        return;
      }
      if (!confirm("No hay capítulos marcados. ¿Limpiar las sustituciones preparadas y cerrar?")) return;
    } else if (!confirm("¿Escribir result.json con lo marcado en TODOS los batches y cerrar?")) {
      return;
    }
    const r = await api().ui_apply_replace(false, info.count, info.scope);
    if (!r || r.error) { alert((r && r.error) || "No se pudo aplicar"); return; }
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
  if (ep < 0) return compareTab();
  bump();
  const vs = state.vseq;
  if (!(await beginActive(false))) return;
  if (vs !== state.vseq) return;
  state.ep = ep;
  state.pairs.forEach((short, i) => setEpTitle(i, "○ " + short));
  document.getElementById("v-ep").value = String(ep);
  renderLoading();
  try { await api().ui_request(ep, true); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); renderIdle(); return; }
  pollEp();
}
function onOptsChange() {
  refreshStale();
  // Best-effort persist of viewer defaults; failures stay silent by design.
  try { Promise.resolve(api().ui_set_options(readOpts())).catch(() => {}); }
  catch (e) {}
  if (!Object.values(state.begun).some(Boolean)) return;
  clearTimeout(state.optsTimer);
  state.optsTimer = setTimeout(() => {
    if (state.scope === "all") compareAll();
    else if (state.ep >= 0) recompareEp();
    else compareTab();
  }, 400);
}
