/* Read-only 4-lane ES-ES viewer. Sources and videos are preloaded by the muxer. */
const api = () => window.pywebview.api;
const LANES = ["en", "lat", "es", "result"];
const LANE_LABELS = { en: "EN", lat: "LAT", es: "ES", result: "RESULT" };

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

function renderError(message) {
  hideBar();
  el("list").hidden = true;
  el("list").innerHTML = "";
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

function cueTitle(cue) {
  const parts = [];
  if (cue.style) parts.push(cue.style);
  if (cue.name) parts.push(cue.name);
  parts.push(`${fmtTime(cue.start_ms)} - ${fmtTime(cue.end_ms)}`);
  return parts.join(" | ");
}

function appendCue(cell, cue) {
  const div = document.createElement("div");
  div.className = "cue";
  const text = el("show-tags").checked ? (cue.raw || "") : (cue.text || "");
  div.textContent = text;
  div.title = cueTitle(cue);
  cell.appendChild(div);
}

function renderEpisode() {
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

  let rows = episode.rows || [];
  if (onlyChanged) rows = rows.filter(row => row.changed);
  const list = el("list");
  list.innerHTML = "";
  if (!rows.length) {
    list.hidden = true;
    el("empty").hidden = false;
    el("empty").textContent = (episode.rows || []).length
      ? t("No changed rows.") : t("No subtitle rows in this episode.");
    return;
  }
  const frag = document.createDocumentFragment();
  for (const row of rows) {
    const seg = document.createElement("div");
    seg.className = "segment";

    const timebox = document.createElement("div");
    timebox.className = "timebox";
    const start = document.createElement("div");
    start.className = "tstart";
    start.textContent = fmtTime(row.start_ms);
    const end = document.createElement("div");
    end.textContent = "-> " + fmtTime(row.end_ms);
    timebox.appendChild(start);
    timebox.appendChild(end);
    seg.appendChild(timebox);

    const lanes = document.createElement("div");
    lanes.className = "lanes";
    for (const lane of LANES) {
      const laneDiv = document.createElement("div");
      laneDiv.className = `lane lane-${lane}`;
      const changed = lane === "result" && row.changed;
      if (changed) laneDiv.classList.add("changed");
      if (changed) {
        laneDiv.title = row.reason
          ? `${t("Changed from ES")}: ${row.reason}`
          : t("Changed from ES");
      }
      const label = document.createElement("div");
      label.className = "lanelabel";
      label.textContent = LANE_LABELS[lane];
      const cell = document.createElement("div");
      cell.className = "cell";
      let cues = row.cells[lane] || [];
      if (lane === "result" && showOriginal) cues = row.cells.es || [];
      if (!cues.length) {
        const none = document.createElement("span");
        none.className = "nocue";
        none.textContent = "—";
        cell.appendChild(none);
      } else {
        for (const cue of cues) appendCue(cell, cue);
      }
      laneDiv.appendChild(label);
      laneDiv.appendChild(cell);
      lanes.appendChild(laneDiv);
    }
    seg.appendChild(lanes);
    frag.appendChild(seg);
  }
  list.appendChild(frag);
  el("empty").hidden = true;
  list.hidden = false;
  list.scrollTop = 0;
}

async function loadEpisode(idx, force) {
  if (idx < 0 || idx >= state.episodes.length) return;
  const seq = ++state.seq;
  clearTimeout(state.timer);
  state.ep = idx;
  state.episode = null;
  el("ep").value = String(idx);
  el("list").hidden = true;
  el("list").innerHTML = "";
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
    renderEpisode();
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
    if (state.episode) renderEpisode();
  });
  el("show-tags").addEventListener("change", () => {
    if (state.episode) renderEpisode();
  });
  el("res-original").addEventListener("change", () => {
    if (state.episode) renderEpisode();
  });
});
