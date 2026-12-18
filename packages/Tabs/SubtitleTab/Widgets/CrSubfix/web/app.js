/* Read-only 4-lane ES-ES timeline viewer. Sources and videos come from session.json. */
const api = () => window.pywebview.api;
const LANES = ["en", "lat", "es", "result"];
const LANE_LABELS = { en: "EN", lat: "LAT", es: "ES", result: "RESULT" };
const PX_PER_MS = 0.06; // 60 px per second
const COMPRESS_GAP_MS = 800;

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

function cueTitle(cue, rowChanged, reason) {
  const parts = [];
  if (cue.style) parts.push(cue.style);
  if (cue.name) parts.push(cue.name);
  parts.push(`${fmtTime(cue.start_ms)} - ${fmtTime(cue.end_ms)}`);
  let title = parts.join(" | ");
  if (rowChanged) {
    title += `\n${t("Changed from ES")}${reason ? `: ${reason}` : ""}`;
  }
  return title;
}

/* Flatten grouped rows into 4 lane cue lists with timeline coordinates.
 * onlyChanged compresses consecutive changed groups so there are no huge gaps.
 */
function buildLaneCues(episode, onlyChanged, showOriginal) {
  const lanes = { en: [], lat: [], es: [], result: [] };
  const rows = episode.rows || [];
  for (const row of rows) {
    if (onlyChanged && !row.changed) continue;
    for (const lane of LANES) {
      const sourceLane = lane === "result" && showOriginal ? "es" : lane;
      const cues = (row.cells && row.cells[sourceLane]) || [];
      for (const cue of cues) {
        lanes[lane].push({
          ...cue,
          changed: !!row.changed,
          reason: row.reason || null,
        });
      }
    }
  }
  if (!onlyChanged) {
    for (const lane of LANES) {
      for (const cue of lanes[lane]) {
        const start = Number(cue.start_ms) || 0;
        let end = Number(cue.end_ms) || start;
        if (end <= start) end = start + 100;
        cue._ls = start;
        cue._le = end;
      }
    }
    return lanes;
  }

  // Compressed mode: place each changed row right after the previous one,
  // preserving relative timing between cues inside the row.
  for (const lane of LANES) lanes[lane].length = 0;
  let offset = 0;
  for (const row of rows) {
    if (!row.changed) continue;
    const rowStart = Number(row.start_ms) || 0;
    const rowEnd = Number(row.end_ms) || rowStart;
    const duration = Math.max(0, rowEnd - rowStart);
    const shift = offset - rowStart;
    for (const lane of LANES) {
      const sourceLane = lane === "result" && showOriginal ? "es" : lane;
      const cues = (row.cells && row.cells[sourceLane]) || [];
      for (const cue of cues) {
        const start = Number(cue.start_ms) || rowStart;
        let end = Number(cue.end_ms) || start;
        if (end <= start) end = start + 100;
        const ls = Math.max(offset, start + shift);
        const le = Math.max(ls, end + shift);
        lanes[lane].push({
          ...cue,
          changed: true,
          reason: row.reason || null,
          _ls: ls,
          _le: le,
        });
      }
    }
    offset += duration + COMPRESS_GAP_MS;
  }
  return lanes;
}

function renderTimeline(lanes) {
  const boundaries = new Set([0]);
  for (const lane of LANES) {
    for (const cue of lanes[lane]) {
      boundaries.add(cue._ls);
      boundaries.add(cue._le);
    }
  }
  const times = Array.from(boundaries).sort((a, b) => a - b);
  const colWidths = [];
  for (let i = 0; i < times.length - 1; i++) {
    colWidths.push(Math.max(0.01, (times[i + 1] - times[i]) * PX_PER_MS));
  }
  const template = colWidths.map(w => `${w.toFixed(3)}px`).join(" ");
  const totalWidth = colWidths.reduce((sum, w) => sum + w, 0);
  const indexByTime = new Map();
  times.forEach((ms, idx) => indexByTime.set(ms, idx + 1));
  el("timeline-content").style.width = `${Math.max(1, totalWidth)}px`;

  for (const lane of LANES) {
    const grid = el(`grid-${lane}`);
    grid.innerHTML = "";
    grid.style.gridTemplateColumns = template;
    const cues = lanes[lane].slice().sort((a, b) => a._ls - b._ls || b._le - a._le);
    const rowEnds = [];
    for (const cue of cues) {
      let row = rowEnds.findIndex(end => cue._ls >= end);
      if (row < 0) {
        row = rowEnds.length;
        rowEnds.push(cue._le);
      } else {
        rowEnds[row] = cue._le;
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
    for (const cue of cues) {
      const startCol = indexByTime.get(cue._ls);
      const endCol = indexByTime.get(cue._le);
      const div = document.createElement("div");
      div.className = "cue";
      const changed = lane === "result" && cue.changed;
      if (changed) div.classList.add("changed");
      div.style.gridColumn = `${startCol} / ${endCol}`;
      div.style.gridRow = String((cue._row || 0) + 1);
      div.title = cueTitle(cue, changed, cue.reason);
      const textDiv = document.createElement("div");
      textDiv.className = "cue-text";
      textDiv.textContent = el("show-tags").checked
        ? (cue.raw || "") : (cue.text || "");
      const timeDiv = document.createElement("div");
      timeDiv.className = "cue-time";
      timeDiv.textContent = `${fmtCueTime(cue.start_ms)} → ${fmtCueTime(cue.end_ms)}`;
      div.appendChild(textDiv);
      div.appendChild(timeDiv);
      grid.appendChild(div);
    }
  }
}

function renderEpisode(resetScroll) {
  const episode = state.episode;
  if (!episode) return;
  const showOriginal = el("res-original").checked;
  const onlyChanged = el("only-changed").checked;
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

  const lanes = buildLaneCues(episode, onlyChanged, showOriginal);
  const totalCues = LANES.reduce((sum, lane) => sum + lanes[lane].length, 0);
  if (!totalCues) {
    hideTimeline();
    el("empty").hidden = false;
    el("empty").textContent = (episode.rows || []).length
      ? t("No changed rows.") : t("No subtitle rows in this episode.");
    return;
  }
  const scrollEl = el("timeline");
  const prevScroll = scrollEl.scrollLeft;
  renderTimeline(lanes);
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
  el("only-changed").addEventListener("change", () => {
    if (state.episode) renderEpisode(true);
  });
  el("show-tags").addEventListener("change", () => {
    if (state.episode) renderEpisode(false);
  });
  el("res-original").addEventListener("change", () => {
    if (state.episode) renderEpisode(false);
  });

  // With no vertical overflow, translate the wheel to horizontal scrolling.
  const timeline = el("timeline");
  timeline.addEventListener("wheel", e => {
    if (timeline.scrollHeight <= timeline.clientHeight + 1
        && Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
      timeline.scrollLeft += e.deltaY;
      e.preventDefault();
    }
  }, { passive: false });
});
