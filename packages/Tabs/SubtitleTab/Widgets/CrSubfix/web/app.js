/* Read-only 4-lane ES-ES viewer: compact table (default) and timeline mode. */
const api = () => window.pywebview.api;
const LANES = ["en", "lat", "es", "result"];
const PX_PER_MS = 0.06; // timeline: 60 px per second
const SNAP_MS = 220; // compact table: merge nearby cue boundaries
const MIN_COMPACT_COL_PX = 44;
const MIN_CUE_WIDTH_PX = 104;
const MAX_CUE_WIDTH_PX = 360;
const GROUP_GAP_PX = 12;
const TIMELINE_GAP_THRESHOLD_MS = 1500;
const TIMELINE_GAP_KEEP_MS = 500;
const CONTENT_EXTRA_X = 14; // 12 px padding + 2 px panel border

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
  document.documentElement.lang = I18N.lang;
  document.title = t("ES-ES subtitle fix (4 lanes)");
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
  episodes: [],
  sources: [],
  selection: { en: "", lat: "", es: "", result: "" },
  ep: -1,
  seq: 0,
  selSeq: 0,
  timer: null,
  episode: null,
};

const el = (id) => document.getElementById(id);

function fmtTime(ms) {
  const total = Math.max(0, Math.round(Number(ms) || 0));
  const h = Math.floor(total / 3600000);
  const m = Math.floor((total % 3600000) / 60000);
  const s = Math.floor((total % 60000) / 1000);
  const milli = total % 1000;
  const head = h > 0 ? `${h}:` : "";
  return `${head}${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${String(milli).padStart(3, "0")}`;
}

function fmtCueTime(ms) {
  const total = Math.max(0, Math.round(Number(ms) || 0));
  const h = Math.floor(total / 3600000);
  const m = Math.floor((total % 3600000) / 60000);
  const s = Math.floor((total % 60000) / 1000);
  const centis = Math.floor((total % 1000) / 10);
  const head = h > 0 ? `${h}:` : "";
  return `${head}${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}.${String(centis).padStart(2, "0")}`;
}

function showBar(label, pct) {
  el("loadbar").hidden = false;
  el("loadlabel").textContent = label;
  const fill = el("loadfill");
  fill.classList.toggle("indet", pct === null || pct === undefined || pct < 0);
  fill.style.width = (pct !== null && pct !== undefined && pct >= 0)
    ? Math.min(100, Math.max(0, pct)) + "%" : "";
}

function hideBar() {
  el("loadbar").hidden = true;
}

function showWarnings(warnings) {
  const box = el("warn");
  if (warnings && warnings.length) {
    box.textContent = t("Warnings:") + "\n" + warnings.map(w => `- ${w}`).join("\n");
    box.hidden = false;
  } else {
    box.hidden = true;
    box.textContent = "";
  }
}

function fillSources() {
  for (const lane of LANES) {
    const select = el(`sel-${lane}`);
    select.innerHTML = "";
    const none = document.createElement("option");
    none.value = "";
    none.textContent = lane === "result"
      ? t("Same as ES (no result source)")
      : t("(not selected)");
    select.appendChild(none);
    for (const source of state.sources) {
      const option = document.createElement("option");
      option.value = source.id;
      option.textContent = source.label;
      option.title = `${source.language_code || ""} ${source.codec || ""}`.trim();
      select.appendChild(option);
    }
    const selected = state.selection[lane] || "";
    select.value = selected;
    if (select.value !== selected) select.value = "";
  }
}

function readSelection() {
  const out = {};
  for (const lane of LANES) out[lane] = el(`sel-${lane}`).value || "";
  return out;
}

function fillEpisodes() {
  const select = el("ep");
  select.innerHTML = "";
  state.episodes.forEach(ep => {
    const option = document.createElement("option");
    option.value = String(ep.idx);
    option.textContent = ep.label;
    select.appendChild(option);
  });
}

function hideTimeline() {
  el("timeline").hidden = true;
  el("timeline-content").style.width = "";
  for (const lane of LANES) {
    const grid = el(`grid-${lane}`);
    grid.innerHTML = "";
    grid.style.gridTemplateColumns = "";
  }
}

function renderError(message) {
  hideBar();
  hideTimeline();
  el("stats").textContent = "";
  const empty = el("empty");
  empty.hidden = false;
  empty.textContent = message;
}

function showProgress(p) {
  if (!p) {
    showBar(t("Loading…"), null);
    return;
  }
  if (p.stage === "tracks") {
    showBar(t("Reading track list…"), null);
  } else if (p.stage === "extract") {
    const pct = Number.isFinite(p.pct)
      ? Math.max(0, Math.min(100, Math.round(p.pct))) : null;
    showBar(t("Extracting {lane}… {pct}%", {
      lane: String(p.lane || "").toUpperCase(),
      pct: pct === null ? 0 : pct,
    }), pct);
  } else if (p.stage === "group") {
    showBar(t("Aligning lanes…"), null);
  } else {
    showBar(t("Loading…"), null);
  }
}

function cueTitle(cue, changed, reason) {
  const parts = [];
  if (cue.style) parts.push(cue.style);
  if (cue.name) parts.push(cue.name);
  parts.push(`${fmtTime(cue.start_ms)} - ${fmtTime(cue.end_ms)}`);
  let title = parts.join(" | ");
  title += `\n${cue.text || ""}`;
  if (changed) {
    title += `\n${t("Changed from ES")}${reason ? `: ${reason}` : ""}`;
  }
  return title;
}

/* ---------- text measurements for the compact table ---------- */
let _measureCtx = null;
function measureCtx() {
  if (_measureCtx) return _measureCtx;
  try {
    const canvas = document.createElement("canvas");
    _measureCtx = canvas.getContext("2d");
  } catch (e) {
    _measureCtx = null;
  }
  return _measureCtx;
}

function measureMaxLine(text, font) {
  const lines = String(text || "").split("\n");
  const ctx = measureCtx();
  if (ctx) {
    ctx.font = font;
    let max = 0;
    for (const line of lines) {
      max = Math.max(max, ctx.measureText(line).width);
    }
    return max;
  }
  let chars = 0;
  for (const line of lines) chars = Math.max(chars, line.length);
  return chars * 6.2;
}

function compactNeed(cue, showTags) {
  const text = showTags ? (cue.raw || "") : (cue.text || "");
  const timeText = `${fmtCueTime(cue.start_ms)} → ${fmtCueTime(cue.end_ms)}`;
  const wText = measureMaxLine(
    text, '12.5px "Segoe UI Variable", "Segoe UI", system-ui, sans-serif');
  const wTime = measureMaxLine(
    timeText, '10px Consolas, "Cascadia Mono", monospace');
  return Math.max(
    MIN_CUE_WIDTH_PX,
    Math.min(MAX_CUE_WIDTH_PX, Math.max(wText, wTime) + 24),
  );
}

/* ---------- compact table layout ---------- */
function clusterBoundaries(rawTimes, tolerance) {
  const clusters = [];
  for (const t of rawTimes) {
    const last = clusters[clusters.length - 1];
    if (last && t - last.last <= tolerance) {
      last.sum += t;
      last.count += 1;
      last.last = t;
      last.values.push(t);
    } else {
      clusters.push({ sum: t, count: 1, last: t, values: [t] });
    }
  }
  const times = clusters.map(c => c.sum / c.count);
  const map = new Map();
  clusters.forEach((c, idx) => {
    for (const value of c.values) map.set(value, idx);
  });
  return { times, map };
}

function buildCompactGroup(row, showOriginal, showTags) {
  const groupLanes = { en: [], lat: [], es: [], result: [] };
  const timeSet = new Set();
  for (const lane of LANES) {
    const sourceLane = lane === "result" && showOriginal ? "es" : lane;
    const cues = (row.cells && row.cells[sourceLane]) || [];
    for (const cue of cues) {
      const ls = Number(cue.start_ms) || 0;
      let le = Number(cue.end_ms) || ls;
      if (le <= ls) le = ls + 100;
      groupLanes[lane].push({
        ...cue,
        changed: !!row.changed,
        reason: row.reason || null,
        _ls: ls,
        _le: le,
      });
      timeSet.add(ls);
      timeSet.add(le);
    }
  }
  if (!timeSet.size) return null;
  const rawTimes = Array.from(timeSet).sort((a, b) => a - b);
  let snapped = clusterBoundaries(rawTimes, SNAP_MS);
  let collapsed = false;
  for (const lane of LANES) {
    for (const cue of groupLanes[lane]) {
      if (snapped.map.get(cue._ls) === snapped.map.get(cue._le)) {
        collapsed = true;
        break;
      }
    }
    if (collapsed) break;
  }
  if (collapsed) snapped = clusterBoundaries(rawTimes, 0);

  const columns = Math.max(1, snapped.times.length - 1);
  const allCues = [];
  for (const lane of LANES) {
    for (const cue of groupLanes[lane]) {
      let startCol = snapped.map.get(cue._ls);
      let endCol = snapped.map.get(cue._le);
      if (startCol === undefined) startCol = 0;
      if (endCol === undefined) endCol = columns;
      if (endCol <= startCol) endCol = Math.min(columns, startCol + 1);
      cue._localStart = startCol;
      cue._localEnd = endCol;
      cue._need = compactNeed(cue, showTags);
      allCues.push(cue);
    }
  }

  const widths = new Array(columns).fill(MIN_COMPACT_COL_PX);
  // Interval covering greedy: process spans by right edge and dump the
  // deficit into their rightmost column. Shared right edges then satisfy
  // other spans without over-widening earlier columns.
  const ordered = allCues.slice().sort(
    (a, b) => a._localEnd - b._localEnd || b._need - a._need);
  for (const cue of ordered) {
    let current = 0;
    for (let k = cue._localStart; k < cue._localEnd; k++) {
      current += widths[k] || 0;
    }
    if (current + 0.5 < cue._need) {
      const target = Math.min(columns - 1, cue._localEnd - 1);
      widths[target] = (widths[target] || 0) + (cue._need - current);
    }
  }
  return { widths, lanes: groupLanes };
}

function buildCompactLayout(episode, showOriginal, onlyChanged, showTags) {
  const lanes = { en: [], lat: [], es: [], result: [] };
  const widths = [];
  const rows = episode.rows || [];
  for (const row of rows) {
    if (onlyChanged && !row.changed) continue;
    const group = buildCompactGroup(row, showOriginal, showTags);
    if (!group) continue;
    if (widths.length) widths.push(GROUP_GAP_PX);
    const offset = widths.length;
    for (const width of group.widths) widths.push(width);
    for (const lane of LANES) {
      for (const cue of group.lanes[lane]) {
        lanes[lane].push({
          ...cue,
          _startCol: offset + cue._localStart,
          _endCol: offset + cue._localEnd,
        });
      }
    }
  }
  if (!widths.length) return null;
  const template = widths.map(w => `${w.toFixed(3)}px`).join(" ");
  const totalWidth = widths.reduce((sum, w) => sum + w, 0);
  return { lanes, template, totalWidth };
}

/* ---------- timeline layout ---------- */
function compressTimelineGaps(lanes) {
  const intervals = [];
  for (const lane of LANES) {
    for (const cue of lanes[lane]) intervals.push([cue._ls, cue._le]);
  }
  if (!intervals.length) return;
  intervals.sort((a, b) => a[0] - b[0]);
  const merged = [];
  for (const [start, end] of intervals) {
    const last = merged[merged.length - 1];
    if (!last || start > last[1]) merged.push([start, end]);
    else last[1] = Math.max(last[1], end);
  }
  const gaps = [];
  if (merged.length && merged[0][0] > TIMELINE_GAP_THRESHOLD_MS) {
    gaps.push([0, merged[0][0]]);
  }
  for (let i = 1; i < merged.length; i++) {
    const gs = merged[i - 1][1];
    const ge = merged[i][0];
    if (ge - gs > TIMELINE_GAP_THRESHOLD_MS) gaps.push([gs, ge]);
  }
  if (!gaps.length) return;
  const mapTime = (time) => {
    let shift = 0;
    for (const [gs, ge] of gaps) {
      if (time <= gs) break;
      if (time >= ge) shift += (ge - gs - TIMELINE_GAP_KEEP_MS);
      else shift += (time - gs) - TIMELINE_GAP_KEEP_MS * ((time - gs) / (ge - gs));
    }
    return time - shift;
  };
  for (const lane of LANES) {
    for (const cue of lanes[lane]) {
      cue._ls = mapTime(cue._ls);
      cue._le = mapTime(cue._le);
    }
  }
}

function buildTimelineLayout(episode, showOriginal, onlyChanged, compressGaps) {
  const lanes = { en: [], lat: [], es: [], result: [] };
  const rows = episode.rows || [];
  for (const row of rows) {
    if (onlyChanged && !row.changed) continue;
    for (const lane of LANES) {
      const sourceLane = lane === "result" && showOriginal ? "es" : lane;
      const cues = (row.cells && row.cells[sourceLane]) || [];
      for (const cue of cues) {
        const start = Number(cue.start_ms) || 0;
        let end = Number(cue.end_ms) || start;
        if (end <= start) end = start + 100;
        lanes[lane].push({
          ...cue,
          changed: !!row.changed,
          reason: row.reason || null,
          _ls: start,
          _le: end,
        });
      }
    }
  }
  if (compressGaps) compressTimelineGaps(lanes);

  const boundarySet = new Set([0]);
  for (const lane of LANES) {
    for (const cue of lanes[lane]) {
      boundarySet.add(cue._ls);
      boundarySet.add(cue._le);
    }
  }
  const times = Array.from(boundarySet).sort((a, b) => a - b);
  const widths = [];
  for (let i = 0; i < times.length - 1; i++) {
    widths.push(Math.max(0.01, (times[i + 1] - times[i]) * PX_PER_MS));
  }
  if (!widths.length) return null;
  const indexByTime = new Map();
  times.forEach((ms, idx) => indexByTime.set(ms, idx));
  for (const lane of LANES) {
    for (const cue of lanes[lane]) {
      cue._startCol = indexByTime.get(cue._ls) || 0;
      cue._endCol = Math.max(cue._startCol + 1, indexByTime.get(cue._le) || 0);
    }
  }
  const template = widths.map(w => `${w.toFixed(3)}px`).join(" ");
  const totalWidth = widths.reduce((sum, w) => sum + w, 0);
  return { lanes, template, totalWidth };
}

/* ---------- shared grid renderer ---------- */
function appendCueBox(grid, cue, lane, showTags) {
  const div = document.createElement("div");
  div.className = "cue";
  const changed = lane === "result" && !!cue.changed;
  if (changed) div.classList.add("changed");
  div.style.gridColumn = `${cue._startCol + 1} / ${cue._endCol + 1}`;
  div.style.gridRow = String((cue._row || 0) + 1);
  div.title = cueTitle(cue, changed, cue.reason);
  const textDiv = document.createElement("div");
  textDiv.className = "cue-text";
  textDiv.textContent = showTags ? (cue.raw || "") : (cue.text || "");
  const timeDiv = document.createElement("div");
  timeDiv.className = "cue-time";
  timeDiv.textContent = `${fmtCueTime(cue.start_ms)} → ${fmtCueTime(cue.end_ms)}`;
  div.appendChild(textDiv);
  div.appendChild(timeDiv);
  grid.appendChild(div);
}

function renderGrids(lanes, template, totalWidth, mode) {
  const content = el("timeline-content");
  content.dataset.mode = mode;
  content.style.width = `${Math.max(1, totalWidth + CONTENT_EXTRA_X)}px`;
  const showTags = el("show-tags").checked;
  for (const lane of LANES) {
    const grid = el(`grid-${lane}`);
    grid.innerHTML = "";
    grid.style.gridTemplateColumns = template;
    const cues = lanes[lane].slice()
      .sort((a, b) => a._startCol - b._startCol || b._endCol - a._endCol);
    const rowEnds = [];
    for (const cue of cues) {
      let row = rowEnds.findIndex(end => cue._startCol >= end);
      if (row < 0) {
        row = rowEnds.length;
        rowEnds.push(cue._endCol);
      } else {
        rowEnds[row] = cue._endCol;
      }
      cue._row = row;
    }
    if (!cues.length) {
      const placeholder = document.createElement("div");
      placeholder.className = "lane-empty";
      placeholder.textContent = "—";
      grid.appendChild(placeholder);
      continue;
    }
    for (const cue of cues) appendCueBox(grid, cue, lane, showTags);
  }
}

function getViewMode() {
  return el("view-mode").value || "compact";
}

function updateModeControls() {
  el("compress-wrap").hidden = getViewMode() !== "timeline";
}

function renderEpisode(resetScroll) {
  const episode = state.episode;
  if (!episode) return;
  const showOriginal = el("res-original").checked;
  const onlyChanged = el("only-changed").checked;
  const mode = getViewMode();
  const stats = episode.stats || { rows: 0, changed: 0 };
  let statsText = t("{changed} changed of {total} rows", {
    changed: stats.changed || 0,
    total: stats.rows || 0,
  });
  if (episode.result_fallback) {
    if (episode.result_fallback_reason === "error") {
      statsText += " | " + t("Result source failed; showing ES original");
    } else {
      statsText += " | " + t("Result = ES original (no result source selected)");
    }
  }
  if (showOriginal) statsText += " | " + t("showing ES original in Result");
  el("stats").textContent = statsText;
  showWarnings(episode.warnings || []);

  const layout = mode === "compact"
    ? buildCompactLayout(episode, showOriginal, onlyChanged, el("show-tags").checked)
    : buildTimelineLayout(
      episode, showOriginal, onlyChanged, el("compress-gaps").checked);
  const totalCues = layout
    ? LANES.reduce((sum, lane) => sum + layout.lanes[lane].length, 0) : 0;
  if (!layout || !totalCues) {
    hideTimeline();
    el("empty").hidden = false;
    el("empty").textContent = (episode.rows || []).length
      ? t("No changed rows.") : t("No subtitle rows in this episode.");
    return;
  }
  const scrollEl = el("timeline");
  const prevScroll = scrollEl.scrollLeft;
  renderGrids(layout.lanes, layout.template, layout.totalWidth, mode);
  el("empty").hidden = true;
  scrollEl.hidden = false;
  if (resetScroll) scrollEl.scrollLeft = 0;
  else scrollEl.scrollLeft = prevScroll;
}

async function loadEpisode(idx, force) {
  if (idx < 0 || idx >= state.episodes.length) return;
  const seq = ++state.seq;
  clearTimeout(state.timer);
  state.ep = idx;
  state.episode = null;
  el("ep").value = String(idx);
  hideTimeline();
  el("empty").hidden = false;
  el("empty").textContent = t("Loading…");
  el("stats").textContent = "";
  showWarnings([]);
  showBar(t("Loading…"), null);
  let req;
  try {
    req = await api().ui_request(idx, !!force);
  } catch (e) {
    if (seq === state.seq) renderError(String(e));
    return;
  }
  if (seq !== state.seq) return;
  if (req && req.error) { renderError(req.error); return; }
  pollEpisode(idx, seq);
}

async function pollEpisode(idx, seq) {
  if (seq !== state.seq) return;
  let r;
  try {
    r = await api().ui_get(idx);
  } catch (e) {
    state.timer = setTimeout(() => pollEpisode(idx, seq), 800);
    return;
  }
  if (seq !== state.seq) return;
  if (!r || r.status === "none" || r.status === "idle") {
    renderError(t("Could not load this episode. Press Reload to retry."));
    return;
  }
  if (r.status === "pending") {
    showProgress(r.progress);
    state.timer = setTimeout(() => pollEpisode(idx, seq), 400);
    return;
  }
  if (r.status === "error") {
    renderError(r.error || t("Could not load this episode."));
    return;
  }
  if (r.status === "ready") {
    state.episode = r.episode;
    hideBar();
    renderEpisode(true);
  }
}

async function onSourceChange() {
  const selection = readSelection();
  const selSeq = ++state.selSeq;
  clearTimeout(state.timer);
  let res;
  try {
    res = await api().ui_set_selection(selection, selSeq);
  } catch (e) {
    if (selSeq === state.selSeq) renderError(String(e));
    return;
  }
  if (selSeq !== state.selSeq) return;
  if (res && res.error) {
    renderError(res.error);
    return;
  }
  if (res && res.stale) return;
  state.selection = (res && res.selection) || selection;
  if (state.ep >= 0) {
    loadEpisode(state.ep, false);
  } else if (state.episodes.length) {
    loadEpisode(0, false);
  }
}

async function boot() {
  await initI18n();
  updateModeControls();
  let st;
  try {
    st = await api().ui_state();
  } catch (e) {
    renderError(t("Error contacting the engine: ") + (e && e.message ? e.message : e));
    return;
  }
  state.episodes = (st && st.episodes) || [];
  state.sources = (st && st.sources) || [];
  state.selection = Object.assign(
    { en: "", lat: "", es: "", result: "" }, (st && st.selection) || {});
  fillSources();
  fillEpisodes();
  if (!state.episodes.length) {
    renderError(t("No episodes loaded."));
    return;
  }
  loadEpisode(0, false);
}

document.addEventListener("DOMContentLoaded", () => {
  const bootFn = () => boot();
  if (window.pywebview) bootFn();
  else window.addEventListener("pywebviewready", bootFn, { once: true });

  for (const lane of LANES) {
    el(`sel-${lane}`).addEventListener("change", onSourceChange);
  }
  el("prev-ep").addEventListener("click", () => {
    if (state.ep > 0) loadEpisode(state.ep - 1, false);
  });
  el("next-ep").addEventListener("click", () => {
    if (state.ep >= 0 && state.ep < state.episodes.length - 1) {
      loadEpisode(state.ep + 1, false);
    }
  });
  el("reload").addEventListener("click", () => {
    if (state.ep >= 0) loadEpisode(state.ep, true);
  });
  el("ep").addEventListener("change", e => {
    const idx = Number(e.target.value);
    if (Number.isFinite(idx)) loadEpisode(idx, false);
  });
  el("view-mode").addEventListener("change", () => {
    updateModeControls();
    if (state.episode) renderEpisode(true);
  });
  el("compress-gaps").addEventListener("change", () => {
    if (state.episode) renderEpisode(true);
  });
  el("only-changed").addEventListener("change", () => {
    if (state.episode) renderEpisode(true);
  });
  el("show-tags").addEventListener("change", () => {
    if (state.episode) renderEpisode(false);
  });
  el("res-original").addEventListener("change", () => {
    if (state.episode) renderEpisode(false);
  });

  const timeline = el("timeline");
  timeline.addEventListener("wheel", e => {
    const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY;
    if (delta !== 0) {
      timeline.scrollLeft += delta;
      e.preventDefault();
    }
  }, { passive: false });
});
