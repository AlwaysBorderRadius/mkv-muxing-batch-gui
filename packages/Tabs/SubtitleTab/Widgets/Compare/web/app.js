/* Frontend: pantalla principal + visor. El motor vive en Python (pywebview js_api). */
const api = (...a) => window.pywebview.api;

const state = {
  a: [], b: [], selA: new Set(), selB: new Set(),
  pairs: [], ep: 0, vseq: 0, cache: {}, diffEls: [], diffPos: -1,
  pollTimer: null, bulkTimer: null, renderedEp: null,
  batches: [], activeBatch: null,
};

function showMain() {
  state.vseq++;
  clearTimeout(state.pollTimer); clearTimeout(state.bulkTimer);
  document.getElementById("screen-viewer").hidden = true;
  document.getElementById("screen-main").hidden = false;
}
function showViewer() {
  state.vseq++;
  document.getElementById("screen-main").hidden = true;
  document.getElementById("screen-viewer").hidden = false;
}

/* ---------- paneles ---------- */
async function refresh() {
  try {
    const s = await api().ui_state();
    state.a = s.a; state.b = s.b;
    state.batches = s.batches || [];
    state.activeBatch = s.activeBatch || null;
    paintList("a"); paintList("b"); paintBatches();
    document.getElementById("track-label").textContent = s.trackLabel;
    const w = document.getElementById("tools-warn");
    if (s.toolsWarn) { w.textContent = "AVISO: " + s.toolsWarn; w.hidden = false; }
    else w.hidden = true;
    document.getElementById("status").textContent =
      `Emparejado por orden: ${s.a.length} ↔ ${s.b.length}` +
      (s.a.length || s.b.length ? ` → ${Math.min(s.a.length, s.b.length)} parejas` : "");
  } catch (e) {
    document.getElementById("status").textContent =
      "Error contactando con el motor: " + (e && e.message ? e.message : e);
  }
}
function paintList(side) {
  const el = document.getElementById(side === "a" ? "lista-a" : "lista-b");
  const items = side === "a" ? state.a : state.b;
  const sel = side === "a" ? state.selA : state.selB;
  el.innerHTML = "";
  items.forEach((it, i) => {
    const d = document.createElement("div");
    d.className = "row" + (sel.has(i) ? " sel" : "");
    d.dataset.i = i;
    if (it.mkv) {
      const t = document.createElement("span");
      t.className = "tag"; t.textContent = "[MKV]";
      d.appendChild(t);
    }
    d.appendChild(document.createTextNode(it.name));
    el.appendChild(d);
  });
  document.getElementById(side === "a" ? "count-a" : "count-b").textContent =
    `${items.length} archivos · arrastra aquí`;
}
function paintBatches() {
  const bar = document.getElementById("batch-bar");
  if (!bar) return;
  bar.innerHTML = "";
  if (!state.batches || !state.batches.length) return;
  state.batches.forEach(b => {
    const btn = document.createElement("button");
    btn.textContent = `${b.label} (${b.countA}↔${b.countB})`;
    btn.className = b.key === state.activeBatch ? "active" : "";
    btn.onclick = () => selectBatch(b.key);
    bar.appendChild(btn);
  });
}
async function selectBatch(key) {
  try {
    const s = await api().ui_select_batch(key);
    if (s && s.error) { alert(s.error); return; }
    state.selA.clear(); state.selB.clear();
    state.cache = {}; state.pairs = []; state.ep = 0;
    state.renderedEp = null;
    await refresh();
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
  }
}
function listClick(e, side) {
  const row = e.target.closest(".row");
  const items = side === "a" ? state.a : state.b;
  const sel = side === "a" ? state.selA : state.selB;
  if (!row) { sel.clear(); paintList(side); return; }
  const i = +row.dataset.i;
  if (e.shiftKey && sel.size) {
    const arr = [...sel].sort((x, y) => x - y);
    const [lo, hi] = [Math.min(arr[0], i), Math.max(arr[arr.length - 1], i)];
    sel.clear();
    for (let k = lo; k <= hi; k++) sel.add(k);
  } else if (e.ctrlKey || e.metaKey) {
    sel.has(i) ? sel.delete(i) : sel.add(i);
  } else {
    sel.clear(); sel.add(i);
  }
  paintList(side);
}
async function panelAction(act, side) {
  const sel = side === "a" ? state.selA : state.selB;
  try {
    if (act === "add-files") { openBrowser(side, "files"); return; }
    if (act === "add-folder") { openBrowser(side, "folder"); return; }
    let r;
    if (act === "remove") r = await api().ui_remove(side, [...sel]);
    else if (act === "up") r = await api().ui_move(side, [...sel], -1);
    else if (act === "down") r = await api().ui_move(side, [...sel], 1);
    else if (act === "sort") r = await api().ui_sort(side);
    else if (act === "clear") r = await api().ui_clear(side);
    if (r && r.error) { alert(r.error); return; }
    if (r && r.ignored) alert(`Ignorados ${r.ignored} por filtro de idioma.`);
    sel.clear();
    await refresh();
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
  }
}

/* ---------- explorador integrado ---------- */
const brow = { side: "a", mode: "files", path: "", sel: new Set() };

async function openBrowser(side, mode) {
  brow.side = side; brow.mode = mode; brow.sel.clear();
  document.getElementById("browser-title").textContent =
    mode === "files" ? `Añadir archivos → Panel ${side.toUpperCase()} (puedes marcar varios)`
                     : `Añadir carpeta → Panel ${side.toUpperCase()}`;
  document.getElementById("browser-use-folder").style.display =
    mode === "folder" ? "" : "none";
  document.getElementById("browser-add").style.display =
    mode === "files" ? "" : "none";
  const d = await api().ui_drives().catch(e => ({ error: String(e && e.message || e) }));
  const box = document.getElementById("browser-drives");
  box.innerHTML = "";
  if (!d.error) {
    for (const drv of d.drives) {
      const b = document.createElement("button");
      b.textContent = drv;
      b.onclick = () => navBrowser(drv);
      box.appendChild(b);
    }
    const h = document.createElement("button");
    h.textContent = "Carpeta personal";
    h.onclick = () => navBrowser(d.home);
    box.appendChild(h);
  }
  document.getElementById("modal-browser").hidden = false;
  await navBrowser(brow.path || (d.home || ""));
}

async function navBrowser(path) {
  const r = await api().ui_browse(path).catch(e => ({ error: String(e && e.message || e) }));
  if (r.error) { alert(r.error); return; }
  brow.path = r.path; brow.sel.clear();
  document.getElementById("browser-path").value = r.path;
  const list = document.getElementById("browser-list");
  list.innerHTML = "";
  if (r.parent) {
    const up = document.createElement("div");
    up.className = "row dir";
    up.textContent = "↩ .. (subir)";
    up.onclick = () => navBrowser(r.parent);
    list.appendChild(up);
  }
  for (const name of r.dirs) {
    const d = document.createElement("div");
    d.className = "row dir";
    d.textContent = "📁 " + name;
    d.ondblclick = () => navBrowser(r.path + "/" + name);
    d.onclick = () => navBrowser(r.path + "/" + name);
    list.appendChild(d);
  }
  for (const name of r.files) {
    const d = document.createElement("div");
    d.className = "row";
    const cb = document.createElement("input");
    cb.type = "checkbox"; cb.style.marginRight = "8px";
    cb.checked = brow.sel.has(name);
    cb.onchange = () => {
      cb.checked ? brow.sel.add(name) : brow.sel.delete(name);
      updateBrowCount();
    };
    d.appendChild(cb);
    d.appendChild(document.createTextNode(name));
    d.onclick = e => { if (e.target !== cb) { cb.checked = !cb.checked; cb.onchange(); } };
    list.appendChild(d);
  }
  updateBrowCount();
}

function updateBrowCount() {
  document.getElementById("browser-count").textContent =
    brow.mode === "files" ? `${brow.sel.size} seleccionados`
                          : `Se añadirá el contenido de la carpeta actual`;
}

async function browserAdd() {
  try {
    let r;
    if (brow.mode === "folder") {
      // añadir todo el contenido compatible de la carpeta actual
      const cur = await api().ui_browse(brow.path);
      if (cur.error) { alert(cur.error); return; }
      const paths = cur.files.map(f => cur.path + "/" + f);
      if (!paths.length) { alert("Esa carpeta no tiene .mkv/.ass/.srt."); return; }
      r = await api().ui_browse_add(brow.side, paths);
    } else {
      const paths = [...brow.sel].map(n => brow.path + "/" + n);
      if (!paths.length) { alert("Marca al menos un archivo."); return; }
      r = await api().ui_browse_add(brow.side, paths);
    }
    document.getElementById("modal-browser").hidden = true;
    if (r && r.error) { alert(r.error); return; }
    if (r && r.ignored) alert(`Ignorados ${r.ignored} por filtro de idioma.`);
    await refresh();
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
  }
}

/* ---------- pista ---------- */
let trackSel = null;
let trackResolve = null;
function chooseTrack() {
  // Devuelve promesa: se resuelve (true/false) al Aceptar/Cancelar.
  // doCompare la espera, asi no hay bucle de popups.
  return (async () => {
    let r;
    try {
      r = await api().ui_tracks();
    } catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return false; }
    if (r.error) { alert(r.error); return false; }
    document.getElementById("modal-title").textContent = "Pista de subtítulos (vale para todo el batch)\n" + r.mkv;
    const box = document.getElementById("modal-list");
    box.innerHTML = "";
    trackSel = r.current;
    r.tracks.forEach(t => {
      const d = document.createElement("div");
      d.className = "row" + (t.id === r.current ? " sel" : "");
      d.textContent = t.label;
      d.onclick = () => {
        trackSel = t.id;
        box.querySelectorAll(".row").forEach(x => x.classList.remove("sel"));
        d.classList.add("sel");
      };
      box.appendChild(d);
    });
    setCompareEnabled(false);
    document.getElementById("modal").hidden = false;
    return new Promise(resolve => { trackResolve = resolve; });
  })();
}
function closeTrackModal(accepted) {
  document.getElementById("modal").hidden = true;
  setCompareEnabled(true);
  if (trackResolve) { trackResolve(accepted); trackResolve = null; }
}
function setCompareEnabled(on) {
  document.getElementById("btn-compare").disabled = !on;
  document.getElementById("btn-track").disabled = !on;
}

/* ---------- comparar → visor ---------- */
function readOpts() {
  return {
    fmt: document.getElementById("opt-fmt").checked,
    ws: document.getElementById("opt-ws").checked,
    num: document.getElementById("opt-num").checked,
    tol: Math.max(0, parseInt(document.getElementById("opt-tol").value || "500", 10)),
    fast: document.getElementById("opt-fast").checked,
    showCodes: document.getElementById("opt-codes").checked,
  };
}
async function doCompare() {
  try {
    const opts = readOpts();
    let v = await api().ui_validate(opts);
    if (v.error) {
      if (v.needTrack) {
        if (!confirm(v.error + "\n¿Elegirla ahora?")) return;
        const chosen = await chooseTrack();  // espera al modal
        if (!chosen) return;                 // cancelado: parar, sin bucle
        v = await api().ui_validate(opts);   // revalidar UNA vez
        if (v.error) { alert(v.error); return; }
      } else { alert(v.error); return; }
    }
  if (v.confirm && !confirm(v.confirm)) return;
  const r = await api().ui_begin(opts);
  if (r.error) { alert(r.error); return; }
  state.pairs = r.pairs; state.ep = 0; state.cache = {};
  state.renderedEp = null;
  fillEpSelect();
  showViewer();
  ensure(0);
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
  }
}
function fillEpSelect() {
  const s = document.getElementById("v-ep");
  s.innerHTML = "";
  state.pairs.forEach((short, i) => {
    const o = document.createElement("option");
    o.value = i;
    o.textContent = short + " — pendiente";
    s.appendChild(o);
  });
  s.value = "0";
}
function setEpTitle(i, txt) {
  const s = document.getElementById("v-ep");
  if (s.options[i]) s.options[i].textContent = txt;
}
async function ensure(i) {
  state.ep = i;
  document.getElementById("v-ep").value = String(i);
  if (state.cache[i]) { render(); return; }
  renderLoading();
  try { await api().ui_request(i, false); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); renderIdle(); return; }
  pollEp();
}
function renderIdle() {
  document.getElementById("v-info").textContent =
    `${state.pairs[state.ep]} · pulsa ↻ Recargar para intentarlo`;
  document.getElementById("v-pos").textContent = "";
}
async function pollEp() {
  clearTimeout(state.pollTimer);
  const i = state.ep, vs = state.vseq;
  let r;
  try { r = await api().ui_get(i); }
  catch (e) { if (vs === state.vseq) state.pollTimer = setTimeout(pollEp, 800); return; }
  if (i !== state.ep || vs !== state.vseq) return; // visor cambiado/cerrado
  if (r.status === "ready") {
    state.cache[i] = r.ep;
    setEpTitle(i, r.ep.error ? r.ep.short + " — ERROR"
      : `${r.ep.short} — ${r.ep.summary}`);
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
  const base = `${state.pairs[state.ep]} · `;
  let txt = base + "cargando…";
  if (p.stage === "extract" && p.pct >= 0) txt = base + `extrayendo pista… ${p.pct}%`;
  else if (p.stage === "align") txt = base + "alineando…";
  else if (p.stage === "parse" || p.stage === "cache") txt = base + "leyendo subtítulos…";
  document.getElementById("v-info").textContent = txt;
}
async function reloadEp() {
  const i = state.ep;
  delete state.cache[i];
  setEpTitle(i, state.pairs[i] + " — pendiente");
  renderLoading();
  try { await api().ui_request(i, true); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); renderIdle(); return; }
  pollEp();
}
async function compareAll() {
  let r;
  try { r = await api().ui_all(); }
  catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
  if (r.error || !r.started) { if (r && r.error) alert(r.error); return; }
  document.getElementById("v-all").disabled = true;
  pollBulk();
}
async function pollBulk() {
  const vs = state.vseq;
  let b;
  try { b = await api().ui_bulk(); }
  catch (e) { if (vs === state.vseq) state.bulkTimer = setTimeout(pollBulk, 800); return; }
  if (vs !== state.vseq) return;
  for (const idx of (b.ready || [])) {
    if (!state.cache[idx]) {
      try {
        const g = await api().ui_get(idx);
        if (g.status === "ready") {
          state.cache[idx] = g.ep;
          setEpTitle(idx, g.ep.error ? g.ep.short + " — ERROR"
            : `${g.ep.short} — ${g.ep.summary}`);
        }
      } catch (e) {}
    }
  }
  document.getElementById("v-progress").textContent =
    b.running ? `Comparando todo… ${b.done}/${b.total}` : "";
  if (b.running) { if (vs === state.vseq) state.bulkTimer = setTimeout(pollBulk, 500); }
  else {
    document.getElementById("v-all").disabled = false;
    if (state.cache[state.ep]) render();
  }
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
  const info = document.getElementById("v-info");
  info.textContent = `${state.pairs[state.ep]} · extrayendo y comparando…`;
  const t = document.getElementById("v-rows");
  t.innerHTML = "";
  const row = document.createElement("div");
  row.className = "vrow";
  const cell = document.createElement("div");
  cell.className = "vrow-full";
  const d = document.createElement("div");
  d.className = "cue";
  d.textContent = "Cargando…\nExtrayendo subtítulos y comparando este capítulo.";
  cell.appendChild(d);
  row.appendChild(cell);
  t.appendChild(row);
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
  // data: {num, hdr, tokens} o null (hueco)
  const d = document.createElement("div");
  if (!data) {
    d.className = "cue gap";
    d.textContent = "— — — (sin equivalente en este lado) — — —";
    return d;
  }
  d.className = "cue" + (kind !== "equal" ? " k-" + kind : "");
  const h = document.createElement("div");
  h.className = "hdr" + (tdiff ? " tdiff" : "");
  h.textContent = data.hdr + (tdiff && side === 0 ? "  " + delta : "");
  d.appendChild(h);
  const t = document.createElement("div");
  for (const [txt, ch] of data.tokens) tokenSpan(t, txt, ch);
  d.appendChild(t);
  return d;
}
function rowDiv(l, r) {
  const row = document.createElement("div");
  row.className = "vrow";
  const cl = document.createElement("div");
  cl.className = "vcell";
  cl.appendChild(l);
  const cr = document.createElement("div");
  cr.className = "vcell";
  cr.appendChild(r);
  row.appendChild(cl); row.appendChild(cr);
  return row;
}
function render() {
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
    updatePos();
    return;
  }
  info.textContent = `${ep.short} · ${ep.summary} · ${ep.equalCount} iguales de ${ep.total}` +
    (ep.warn ? ` · Aviso: ${ep.warn}` : "");
  syncReplaceUI(ep);
  for (const p of ep.pairs) {
    if (!visibleKind(p.kind)) continue;
    const l = cueDiv(0, p.a, p.kind, p.tdiff, p.delta);
    const r = cueDiv(1, p.b, p.kind, p.tdiff, p.delta);
    const row = rowDiv(l, r);
    t.appendChild(row);
    if (p.kind !== "equal") state.diffEls.push(row);
  }
  if (sameEp) box.scrollTop = prevTop;
  updatePos();
  if (!sameEp && state.diffEls.length) gotoDiff(0);
}
function updatePos() {
  const n = state.diffEls.length;
  document.getElementById("v-pos").textContent = n === 0 ? "Sin diferencias en este filtro"
    : `Diferencia ${state.diffPos >= 0 ? state.diffPos + 1 : "—"}/${n}`;
}
function gotoDiff(i) {
  const n = state.diffEls.length;
  if (!n) return;
  state.diffPos = ((i % n) + n) % n;
  for (const el of document.querySelectorAll(".vrow.current")) {
    el.classList.remove("current");
  }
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
  el.textContent = n ? `${n} marcados para sustituir` : "";
}
async function toggleReplace(on) {
  try {
    const r = await api().ui_set_replace(state.ep, on);
    if (r && r.error) { alert(r.error); return; }
    if (state.cache[state.ep]) state.cache[state.ep].replace = on;
    updateReplaceCount();
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
  }
}
async function replaceAll(on) {
  try {
    const r = await api().ui_replace_all(on);
    if (r && r.error) { alert(r.error); return; }
    for (const k of Object.keys(state.cache)) {
      const ep = state.cache[k];
      if (!ep || ep.error) continue;
      ep.replace = on && (ep.diffCount || 0) > 0;
      const sel = document.getElementById("v-ep");
      if (sel && sel.options[k]) {
        const base = sel.options[k].textContent.replace(" [SUSTITUIR]", "");
        sel.options[k].textContent = base + (ep.replace ? " [SUSTITUIR]" : "");
      }
    }
    syncReplaceUI(state.cache[state.ep] || {});
    if (r && on) {
      const extra = r.pending ? ` (${r.pending} sin comparar: pulsa Comparar todo)` : "";
      alert(`Marcados ${r.marked} capítulos con cambios${extra}.`);
    }
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
  }
}
async function applyReplace() {
  if (!confirm("¿Escribir result.json con los capítulos marcados y cerrar?")) return;
  try {
    const r = await api().ui_apply_replace();
    if (!r || r.error) { alert((r && r.error) || "No se pudo aplicar"); return; }
    alert(`Sustitución preparada: ${r.count} capítulos.\nVuelve a la GUI principal.`);
  } catch (e) {
    alert("Error: " + (e && e.message ? e.message : e));
  }
}

/* ---------- eventos ---------- */
document.addEventListener("DOMContentLoaded", () => {
  // El puente window.pywebview aun no existe en DOMContentLoaded: el primer
  // refresh y el aviso a Python esperan a pywebviewready (si no, el estado
  // inicial muestra "Error contactando con el motor").
  const boot = () => {
    try { pywebview.api.ui_ready().catch(() => {}); } catch (e) {}
    refresh();
  };
  if (window.pywebview) boot();
  else window.addEventListener("pywebviewready", boot, { once: true });
  document.getElementById("lista-a").addEventListener("click", e => listClick(e, "a"));
  document.getElementById("lista-b").addEventListener("click", e => listClick(e, "b"));
  document.querySelectorAll("[data-act]").forEach(b =>
    b.addEventListener("click", () => panelAction(b.dataset.act, b.dataset.side)));
  for (const id of ["lang-a", "lang-b"]) {
    document.getElementById(id).addEventListener("change", async e => {
      try {
        await api().ui_set_lang(id === "lang-a" ? "a" : "b", e.target.value);
      } catch (err) { alert("Error: " + (err && err.message ? err.message : err)); }
    });
  }
  document.getElementById("btn-track").addEventListener("click", chooseTrack);
  // explorador integrado
  document.getElementById("browser-cancel").addEventListener("click",
    () => document.getElementById("modal-browser").hidden = true);
  document.getElementById("browser-add").addEventListener("click", browserAdd);
  document.getElementById("browser-use-folder").addEventListener("click", browserAdd);
  document.getElementById("browser-up").addEventListener("click", async () => {
    const p = document.getElementById("browser-path").value;
    let r;
    try { r = await api().ui_browse(p); }
    catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
    if (r.error) { alert(r.error); return; }
    if (r.parent) navBrowser(r.parent);
  });
  document.getElementById("browser-go").addEventListener("click", () =>
    navBrowser(document.getElementById("browser-path").value));
  document.getElementById("browser-path").addEventListener("keydown", e => {
    if (e.key === "Enter") navBrowser(e.target.value);
  });
  document.getElementById("modal-cancel").addEventListener("click",
    () => closeTrackModal(false));
  document.getElementById("modal-ok").addEventListener("click", async () => {
    try {
      if (trackSel !== null && trackSel !== undefined) await api().ui_set_track(trackSel);
    } catch (e) { alert("Error: " + (e && e.message ? e.message : e)); return; }
    await refresh();
    closeTrackModal(true);
  });
  document.getElementById("btn-compare").addEventListener("click", doCompare);
  document.getElementById("btn-cache").addEventListener("click", async () => {
    try {
      const info = await api().ui_cache_info();
      const label = `${info.files} extracciones (${info.mb} MB, se borran solas a los 7 días)`;
      if (!info.files) { alert("Caché vacía."); return; }
      if (confirm(`Caché: ${label}.\n¿Borrarla? (se volverá a extraer bajo demanda)`)) {
        const r = await api().ui_cache_clear();
        alert(`Borradas ${r.cleared} extracciones (${r.mb} MB).`);
      }
    } catch (e) { alert("Error: " + (e && e.message ? e.message : e)); }
  });
  const vReplace = document.getElementById("v-replace");
  if (vReplace) vReplace.addEventListener("change", e => toggleReplace(e.target.checked));
  const vReplaceAll = document.getElementById("v-replace-all");
  if (vReplaceAll) vReplaceAll.addEventListener("click", () => replaceAll(true));
  const vReplaceClear = document.getElementById("v-replace-clear");
  if (vReplaceClear) vReplaceClear.addEventListener("click", () => replaceAll(false));
  const vApply = document.getElementById("v-apply");
  if (vApply) vApply.addEventListener("click", applyReplace);

  // visor
  document.getElementById("v-ep").addEventListener("change", e => ensure(+e.target.value));
  document.getElementById("v-prev-ep").addEventListener("click", () =>
    { if (state.ep > 0) ensure(state.ep - 1); });
  document.getElementById("v-next-ep").addEventListener("click", () =>
    { if (state.ep < state.pairs.length - 1) ensure(state.ep + 1); });
  document.getElementById("v-reload").addEventListener("click", reloadEp);
  document.getElementById("v-all").addEventListener("click", compareAll);
  document.getElementById("v-back").addEventListener("click", () => showMain());
  document.querySelectorAll('input[name="vf"]').forEach(r =>
    r.addEventListener("change", render));
  document.getElementById("v-prev-diff").addEventListener("click", () => gotoDiff(state.diffPos - 1));
  document.getElementById("v-next-diff").addEventListener("click", () => gotoDiff(state.diffPos + 1));
  document.addEventListener("keydown", e => {
    if (document.getElementById("screen-viewer").hidden) return;
    if (e.key === "F8") { e.preventDefault(); e.shiftKey ? gotoDiff(state.diffPos - 1) : gotoDiff(state.diffPos + 1); }
  });
  // dragover visual (la ingesta real la hace Python con rutas completas)
  window.__dropSide = "a";
  document.querySelectorAll(".dropzone").forEach(z => {
    z.addEventListener("dragover", e => { e.preventDefault(); z.classList.add("dragover"); });
    z.addEventListener("dragenter", () => { window.__dropSide = z.dataset.side; });
    z.addEventListener("dragleave", () => z.classList.remove("dragover"));
    z.addEventListener("drop", e => { e.preventDefault(); z.classList.remove("dragover"); });
  });

  // NOTA: el primer refresh() lo hace boot() tras pywebviewready (arriba).
});
