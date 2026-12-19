/* Read-only 4-lane ES-ES viewer: compact table (default) and timeline mode. */
const api = () => window.pywebview.api;
const BASE_LANES = ["en", "lat", "es"];
const REASONING_CHOICES = ["none", "minimal", "low", "medium", "high", "xhigh", "max", "auto"];
const PX_PER_MS = 0.06; // timeline: 60 px per second
const SNAP_MS = 220; // compact table: merge nearby cue boundaries
const MIN_COMPACT_COL_PX = 44;
const MIN_CUE_WIDTH_PX = 104;
const MAX_CUE_WIDTH_PX = 360;
const MAX_CUE_WIDTH_WIDE_PX = 560;
const GROUP_GAP_PX = 12;
const TIMELINE_GAP_THRESHOLD_MS = 1500;
const TIMELINE_GAP_KEEP_MS = 500;
const CONTENT_EXTRA_X = 14; // 12 px padding + 2 px panel border
const HEADER_FIXED_WIDTH = 240;
const TEXT_MIN = 10;
const TEXT_MAX = 22;
const TEXT_DEFAULT = 12.5;
const TIME_MIN = 8;
const TIME_MAX = 16;
const TIME_DEFAULT = 10;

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
  document.querySelectorAll("[data-i18n-placeholder]").forEach(el => {
    el.placeholder = t(el.getAttribute("data-i18n-placeholder"));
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
  textSize: TEXT_DEFAULT,
  timeSize: TIME_DEFAULT,
  heightMode: "max",
  maxLines: 3,
  expandCompact: false,
  provider: {
    model: "",
    models: [],
    hasKey: false,
    hasSavedKey: false,
    keySource: "",
    baseUrl: "",
    allowPaygoFallback: false,
    allowPaygoSource: "settings",
    reasoningEffort: "none",
    favorites: [],
  },
  models: [],
  modelsSource: "idle",
  modelsFetchedAt: 0,
  modelsPartial: false,
  modelsLoading: false,
  modelsError: "",
  modelSearch: "",
  variants: {},
  running: {},
  variantErrors: {},
  mux: { status: "idle", pct: 0, key: "", label: "", out_path: "", report_json: "", report_md: "", error: "" },
  rows: {
    results: [{ id: "r1", primary: true, model: "", reasoning: "none" }],
    refs: [],
  },
  refCells: {},
  panelEls: { results: {}, refs: {} },
  rowSeq: { result: 1, ref: 0 },
  workTimer: null,
  workSeq: 0,
  cancelling: false,
  cancellingKeys: [],
  providerBusy: false,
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

/* ---------- persisted view settings ---------- */
function clamp(value, low, high) {
  return Math.min(high, Math.max(low, value));
}

function defaultSettings() {
  return {
    textSize: TEXT_DEFAULT,
    timeSize: TIME_DEFAULT,
    heightMode: "max",
    maxLines: 3,
    expandCompact: false,
  };
}

function sanitizeSettings(raw) {
  const input = raw && typeof raw === "object" ? raw : {};
  const settings = Object.assign(defaultSettings(), input);
  const text = Number(settings.textSize);
  const time = Number(settings.timeSize);
  settings.textSize = clamp(Number.isFinite(text) ? text : TEXT_DEFAULT, TEXT_MIN, TEXT_MAX);
  settings.timeSize = clamp(Number.isFinite(time) ? time : TIME_DEFAULT, TIME_MIN, TIME_MAX);
  settings.heightMode = settings.heightMode === "fixed" ? "fixed" : "max";
  const lines = parseInt(settings.maxLines, 10);
  settings.maxLines = [0, 2, 3, 4, 5].includes(lines) ? lines : 3;
  if (settings.heightMode === "fixed" && settings.maxLines === 0) {
    settings.maxLines = 3;
  }
  settings.expandCompact = !!settings.expandCompact;
  return settings;
}

function currentSettings() {
  return {
    textSize: state.textSize,
    timeSize: state.timeSize,
    heightMode: state.heightMode,
    maxLines: state.maxLines,
    expandCompact: state.expandCompact,
  };
}

function applySettings(raw) {
  const settings = sanitizeSettings(raw);
  state.textSize = settings.textSize;
  state.timeSize = settings.timeSize;
  state.heightMode = settings.heightMode;
  state.maxLines = settings.maxLines;
  state.expandCompact = settings.expandCompact;
  const root = document.documentElement.style;
  root.setProperty("--cue-text-size", `${state.textSize}px`);
  root.setProperty("--cue-time-size", `${state.timeSize}px`);
  root.setProperty("--cue-lines", String(state.maxLines === 0 ? 3 : state.maxLines));
  el("text-size-label").textContent = String(state.textSize);
  el("time-size-label").textContent = String(state.timeSize);
  el("text-minus").disabled = state.textSize <= TEXT_MIN;
  el("text-plus").disabled = state.textSize >= TEXT_MAX;
  el("time-minus").disabled = state.timeSize <= TIME_MIN;
  el("time-plus").disabled = state.timeSize >= TIME_MAX;
  el("height-mode").value = state.heightMode;
  const linesSelect = el("cue-lines");
  const unlimitedOption = linesSelect.querySelector('option[value="0"]');
  if (unlimitedOption) unlimitedOption.disabled = state.heightMode === "fixed";
  linesSelect.value = String(state.maxLines);
  el("expand-compact").checked = state.expandCompact;
}

async function persistSettings() {
  try {
    await api().ui_save_settings(currentSettings());
  } catch (e) {}
}

function rerenderAfterSetting() {
  applySettings(currentSettings());
  persistSettings();
  if (state.episode) renderEpisode(false);
}

function changeFontSize(kind, delta) {
  if (kind === "text") {
    state.textSize = clamp(state.textSize + delta, TEXT_MIN, TEXT_MAX);
  } else {
    state.timeSize = clamp(state.timeSize + delta, TIME_MIN, TIME_MAX);
  }
  rerenderAfterSetting();
}

function onHeightModeChange() {
  state.heightMode = el("height-mode").value === "fixed" ? "fixed" : "max";
  if (state.heightMode === "fixed" && state.maxLines === 0) state.maxLines = 3;
  rerenderAfterSetting();
}

function onLinesChange() {
  let lines = parseInt(el("cue-lines").value, 10);
  if (![0, 2, 3, 4, 5].includes(lines)) lines = 3;
  if (state.heightMode === "fixed" && lines === 0) lines = 3;
  state.maxLines = lines;
  rerenderAfterSetting();
}

function onExpandCompactChange() {
  state.expandCompact = el("expand-compact").checked;
  rerenderAfterSetting();
}

/* ---------- basic UI helpers ---------- */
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

function showNotice(message) {
  const box = el("notice");
  if (message) {
    box.textContent = message;
    box.hidden = false;
  } else {
    box.hidden = true;
    box.textContent = "";
  }
}

function keySourceLabel(provider) {
  const source = String((provider && provider.keySource) || "");
  if (source === "env") return t("Key: environment");
  if (source === "settings") return t("Key: saved");
  if (source.startsWith("auth:")) return t("Key: OpenCode login");
  if (source === "argument") return t("Key: argument");
  return t("Key: saved");
}

function originLabel(origin) {
  if (origin === "go") return t("Go");
  if (origin === "paygo") return t("Paygo");
  if (origin === "zen") return t("Zen");
  if (origin === "local") return t("Local");
  return String(origin || "");
}

function buildBadges(origins) {
  const wrap = document.createElement("span");
  wrap.className = "model-badges";
  for (const origin of origins || []) {
    const badge = document.createElement("span");
    badge.className = `badge badge-${origin}`;
    badge.textContent = originLabel(origin);
    wrap.appendChild(badge);
  }
  return wrap;
}

function fillProvider() {
  const provider = state.provider || {};
  const paygoEnv = provider.allowPaygoSource === "env";
  const paygoHint = t("Controlled by CRSUBFIX_ALLOW_PAYGO_FALLBACK environment variable.");
  el("allow-paygo").checked = !!provider.allowPaygoFallback;
  el("allow-paygo").title = paygoEnv ? paygoHint : "";
  el("paygo-source").textContent = paygoEnv ? t("(environment)") : "";
  el("paygo-source").title = paygoEnv ? paygoHint : "";
  el("api-key-clear").hidden = !provider.hasSavedKey;
  let keyLabel = "";
  if (provider.hasKey) {
    keyLabel = keySourceLabel(provider);
    if (provider.keySource === "env" && provider.hasSavedKey) {
      keyLabel = t("Key: environment (overrides saved key)");
    }
  }
  el("key-status").textContent = keyLabel;
  el("key-status").title = provider.keySource === "env"
    ? t("Environment variable OPENCODE_API_KEY overrides the saved key.")
    : "";
  const reasoningSelect = el("reasoning-effort");
  if (reasoningSelect) {
    const effort = String(provider.reasoningEffort || "none");
    reasoningSelect.value = effort;
    if (reasoningSelect.value !== effort) reasoningSelect.value = "none";
  }
  const note = el("provider-note");
  if (provider.hasKey) {
    note.hidden = true;
    note.textContent = "";
    note.title = "";
  } else {
    note.hidden = false;
    note.textContent = t("No API key");
    note.title = t("Set OPENCODE_API_KEY or sign in with OpenCode to correct subtitles.");
  }
  renderModelList();
  updateProviderSummary();
}

function updateProviderSummary() {
  const provider = state.provider || {};
  const modelId = provider.model || "";
  const found = (state.models || []).find(model => model.id === modelId);
  const modelName = found ? found.name : modelId;
  let keyText = t("no key");
  if (provider.hasKey) {
    keyText = provider.keySource === "env" ? t("key (environment)") : t("key ok");
  }
  let paygoText = provider.allowPaygoFallback ? t("paygo on") : t("paygo off");
  if (provider.allowPaygoSource === "env") paygoText += " " + t("(environment)");
  const summary = t("{model} · {key} · {paygo}", {
    model: modelName || t("Model and API"),
    key: keyText,
    paygo: paygoText,
  });
  const toggle = el("provider-toggle");
  if (toggle) {
    toggle.textContent = summary + " \u25be";
    toggle.title = summary + " — " + t("Open model and API settings");
  }
}

function modelMatchesSearch(model, search) {
  if (!search) return true;
  const name = String(model.name || "").toLowerCase();
  const id = String(model.id || "").toLowerCase();
  const origins = (model.origins || []).map(originLabel).join(" ").toLowerCase();
  return name.includes(search) || id.includes(search) || origins.includes(search);
}

function sortModelsForDisplay(a, b) {
  return String(a.name || a.id).localeCompare(String(b.name || b.id), undefined, {
    sensitivity: "base",
  }) || String(a.id).localeCompare(String(b.id));
}

function createModelRow(model, favorites) {
  const row = document.createElement("div");
  const selected = model.id === (state.provider.model || "");
  row.className = "model-row" + (selected ? " selected" : "");
  row.dataset.modelId = model.id;
  row.setAttribute("role", "option");
  row.setAttribute("aria-selected", selected ? "true" : "false");
  const isFav = favorites.has(model.id);
  const favBtn = document.createElement("button");
  favBtn.type = "button";
  favBtn.className = "fav-btn" + (isFav ? " active" : "");
  favBtn.textContent = isFav ? "\u2605" : "\u2606";
  favBtn.title = t(isFav ? "Remove from favorites" : "Add to favorites");
  favBtn.setAttribute("aria-label", favBtn.title);
  favBtn.addEventListener("click", event => {
    event.stopPropagation();
    toggleFavorite(model.id);
  });
  const name = document.createElement("span");
  name.className = "model-name";
  name.textContent = model.name || model.id;
  const id = document.createElement("span");
  id.className = "model-id";
  id.textContent = model.id;
  row.appendChild(favBtn);
  row.appendChild(name);
  row.appendChild(id);
  row.appendChild(buildBadges(model.origins));
  row.addEventListener("click", () => selectModel(model.id));
  return row;
}

function appendModelGroup(container, label, models, favorites) {
  if (!models.length) return;
  const title = document.createElement("div");
  title.className = "model-group-label";
  title.textContent = label;
  container.appendChild(title);
  for (const model of models) container.appendChild(createModelRow(model, favorites));
}

function renderModelList() {
  const container = el("model-list");
  if (!container) return;
  container.innerHTML = "";
  const models = Array.isArray(state.models) ? state.models : [];
  const favorites = new Set(
    Array.isArray(state.provider.favorites) ? state.provider.favorites : []);
  const search = String(state.modelSearch || "").trim().toLowerCase();
  const filtered = models.filter(model => modelMatchesSearch(model, search));
  const favList = filtered.filter(model => favorites.has(model.id)).sort(sortModelsForDisplay);
  const rest = filtered.filter(model => !favorites.has(model.id)).sort(sortModelsForDisplay);
  if (!models.length) {
    const empty = document.createElement("div");
    empty.className = "model-empty";
    empty.textContent = t(state.modelsLoading ? "Loading models…" : "No models available.");
    container.appendChild(empty);
  } else if (!filtered.length) {
    const empty = document.createElement("div");
    empty.className = "model-empty";
    empty.textContent = t("No models match the search.");
    container.appendChild(empty);
  } else {
    appendModelGroup(container, t("Favorites"), favList, favorites);
    appendModelGroup(container, t("All models"), rest, favorites);
  }
  renderModelSelected();
  renderModelStatus();
}

function renderModelSelected() {
  const box = el("model-selected");
  if (!box) return;
  box.innerHTML = "";
  const id = state.provider.model || "";
  const model = (state.models || []).find(item => item.id === id);
  const name = document.createElement("span");
  name.className = "model-name";
  name.textContent = model ? model.name : id;
  const idSpan = document.createElement("span");
  idSpan.className = "model-id";
  idSpan.textContent = id;
  box.appendChild(name);
  box.appendChild(idSpan);
  box.appendChild(buildBadges((model && model.origins) || []));
  const origins = (model && model.origins) || [];
  const hasGo = origins.includes("go");
  const hasPaygo = origins.includes("paygo");
  const hasZen = origins.includes("zen");
  let note = "";
  if (!hasGo && hasPaygo) {
    note = state.provider && state.provider.allowPaygoFallback
      ? t("This model is not in the Go catalog. Pay-as-you-go is allowed: it will use the pay-as-you-go endpoint if Go returns HTTP 403.")
      : t('This model is not in the Go catalog. Enable "Allow pay-as-you-go" to use it via the pay-as-you-go endpoint.');
  } else if (!hasGo && !hasPaygo && hasZen) {
    note = t("This free Zen model is intended for OpenCode and may return HTTP 403 with an API key.");
  }
  const noteEl = el("model-note");
  if (note) {
    noteEl.textContent = note;
    noteEl.hidden = false;
  } else {
    noteEl.textContent = "";
    noteEl.hidden = true;
  }
}

function renderModelStatus() {
  const statusEl = el("model-list-status");
  if (!statusEl) return;
  if (state.modelsLoading) {
    statusEl.textContent = t("Loading models…");
    return;
  }
  if (state.modelsError) {
    statusEl.textContent = t("Could not load the model list; using local models.");
    return;
  }
  const count = (state.models || []).length;
  let text = "";
  if (state.modelsSource === "api") {
    text = t("API list · {count} models", { count });
  } else if (state.modelsSource === "cache") {
    text = t("Cached list · {count} models", { count });
  } else if (state.modelsSource === "builtin") {
    text = t("Local list (offline) · {count} models", { count });
  }
  if (state.modelsPartial && text) text += " " + t("(partial)");
  statusEl.textContent = text;
}

function setProviderPanel(open) {
  const panel = el("provider-panel");
  if (!panel) return;
  panel.hidden = !open;
  el("provider-toggle").setAttribute("aria-expanded", String(!!open));
  if (open) {
    renderModelList();
    if (!state.modelsLoading) {
      const searchInput = el("model-search");
      if (searchInput && !searchInput.disabled) searchInput.focus();
    }
  }
}

async function fetchModels(force = false) {
  if (state.modelsLoading) return;
  state.modelsLoading = true;
  renderModelList();
  updateActionButtons();
  try {
    let res;
    try {
      res = await api().ui_list_models(!!force);
    } catch (e) {
      state.modelsError = String(e);
      if (!(state.models || []).length) {
        state.models = (state.provider.models || []).map(id => ({
          id, name: id, origins: ["local"],
        }));
      }
      state.modelsSource = "builtin";
      return;
    }
    if (!res) return;
    state.modelsError = res.error || "";
    if (Array.isArray(res.models) && res.models.length) {
      state.models = res.models;
    } else if (!(state.models || []).length) {
      state.models = (state.provider.models || []).map(id => ({
        id, name: id, origins: ["local"],
      }));
    }
    state.modelsSource = res.source || "builtin";
    state.modelsFetchedAt = res.fetched_at || 0;
    state.modelsPartial = !!res.partial;
    if (Array.isArray(res.favorites)) state.provider.favorites = res.favorites;
  } finally {
    state.modelsLoading = false;
    renderModelList();
    updateProviderSummary();
    if (state.episode) renderEpisode(false);
    updateActionButtons();
  }
}

async function selectModel(modelId) {
  if (!modelId || state.providerBusy) return;
  if (modelId === (state.provider.model || "")) {
    renderModelList();
    return;
  }
  state.providerBusy = true;
  updateActionButtons();
  try {
    let res;
    try {
      res = await api().ui_set_model(modelId);
    } catch (e) {
      showWarnings([String(e)]);
      fillProvider();
      return;
    }
    if (res && res.error) {
      showWarnings([res.error]);
      fillProvider();
      return;
    }
    if (res && res.provider) state.provider = res.provider;
    showWarnings([]);
    fillProvider();
    onProviderChanged();
  } finally {
    state.providerBusy = false;
    updateActionButtons();
  }
}

async function toggleFavorite(modelId) {
  if (!modelId || state.providerBusy) return;
  const favorites = new Set(state.provider.favorites || []);
  const add = !favorites.has(modelId);
  state.providerBusy = true;
  updateActionButtons();
  try {
    let res;
    try {
      res = await api().ui_set_favorite(modelId, add);
    } catch (e) {
      showWarnings([String(e)]);
      fillProvider();
      return;
    }
    if (res && res.error) {
      showWarnings([res.error]);
      fillProvider();
      return;
    }
    if (res && Array.isArray(res.favorites)) state.provider.favorites = res.favorites;
    if (res && res.provider) state.provider = res.provider;
    showWarnings([]);
    renderModelList();
    updateProviderSummary();
  } finally {
    state.providerBusy = false;
    updateActionButtons();
  }
}

function updateActionButtons() {
  const running = Object.keys(state.running || {}).length > 0;
  const muxRunning = !!(state.mux && state.mux.status === "running");
  const hasEpisode = !!state.episode && state.ep >= 0;
  const hasKey = !!(state.provider && state.provider.hasKey);
  const busy = running || muxRunning || state.providerBusy;
  const paygoEnv = !!state.provider && state.provider.allowPaygoSource === "env";
  let pending = false;
  let primaryReady = false;
  let exportReady = false;
  if (hasEpisode) {
    const results = state.rows.results;
    pending = results.some(row => {
      if (row.primary && !(state.provider && state.provider.model)) return false;
      const data = rowVariantData(row);
      return data.status === "pending" || data.status === "error";
    });
    primaryReady = results.length > 0 && rowVariantData(results[0]).status === "ready";
    exportReady = results.some(row => rowVariantData(row).status === "ready");
  }
  el("correct").disabled = !hasEpisode || !hasKey || busy || !pending;
  el("cancel-correct").hidden = !running;
  el("cancel-correct").disabled = !!state.cancelling;
  el("provider-panel").classList.toggle("busy", busy);
  el("model-search").disabled = busy;
  el("models-refresh").disabled = busy || state.modelsLoading;
  el("reasoning-effort").disabled = busy;
  el("allow-paygo").disabled = busy || paygoEnv;
  el("api-key-input").disabled = busy;
  el("api-key-save").disabled = busy;
  el("api-key-clear").disabled = busy;
  el("mux").disabled = !primaryReady || busy;
  el("export-all").disabled = !hasEpisode || !exportReady || busy;
  el("add-row-btn").disabled = !hasEpisode || busy;
  for (const row of state.rows.results || []) {
    const panel = (state.panelEls.results || {})[row.id];
    if (!panel) continue;
    const ready = rowVariantData(row).status === "ready";
    panel.muxBtn.hidden = !ready;
    panel.muxBtn.disabled = busy || !ready;
    panel.exportBtn.hidden = !ready;
    panel.exportBtn.disabled = busy || !ready;
  }
}

async function saveApiKey() {
  const input = el("api-key-input");
  const value = input.value.trim();
  if (!value) {
    showNotice(t("Enter an API key first."));
    return;
  }
  state.providerBusy = true;
  updateActionButtons();
  try {
    let res;
    try {
      res = await api().ui_set_api_key(value);
    } catch (e) {
      showWarnings([String(e)]);
      return;
    }
    if (res && res.error) {
      showWarnings([res.error]);
      return;
    }
    input.value = "";
    if (res && res.provider) state.provider = res.provider;
    showWarnings([]);
    fillProvider();
    if (state.provider.keySource === "env") {
      showNotice(t("Saved API key, but OPENCODE_API_KEY in the environment takes precedence."));
    } else {
      showNotice(t("API key saved."));
    }
  } finally {
    state.providerBusy = false;
    updateActionButtons();
  }
}

async function clearApiKey() {
  state.providerBusy = true;
  updateActionButtons();
  try {
    let res;
    try {
      res = await api().ui_clear_api_key();
    } catch (e) {
      showWarnings([String(e)]);
      fillProvider();
      return;
    }
    if (res && res.error) {
      showWarnings([res.error]);
      fillProvider();
      return;
    }
    if (res && res.provider) state.provider = res.provider;
    showWarnings([]);
    fillProvider();
    showNotice(t("Saved API key removed."));
  } finally {
    state.providerBusy = false;
    updateActionButtons();
  }
}

async function onReasoningChange() {
  const value = el("reasoning-effort").value || "none";
  state.providerBusy = true;
  updateActionButtons();
  try {
    let res;
    try {
      res = await api().ui_set_reasoning_effort(value);
    } catch (e) {
      showWarnings([String(e)]);
      fillProvider();
      return;
    }
    if (res && res.error) {
      showWarnings([res.error]);
      fillProvider();
      return;
    }
    if (res && res.provider) state.provider = res.provider;
    fillProvider();
    onProviderChanged();
  } finally {
    state.providerBusy = false;
    updateActionButtons();
  }
}

async function onPaygoChange() {
  const checked = el("allow-paygo").checked;
  state.providerBusy = true;
  updateActionButtons();
  try {
    let res;
    try {
      res = await api().ui_set_paygo_fallback(checked);
    } catch (e) {
      showWarnings([String(e)]);
      fillProvider();
      return;
    }
    if (res && res.error) {
      showWarnings([res.error]);
      fillProvider();
      return;
    }
    if (res && res.provider) state.provider = res.provider;
    showWarnings([]);
    fillProvider();
  } finally {
    state.providerBusy = false;
    updateActionButtons();
  }
}

function fillSources() {
  for (const lane of BASE_LANES) {
    const select = el(`sel-${lane}`);
    select.innerHTML = "";
    const none = document.createElement("option");
    none.value = "";
    none.textContent = t("(not selected)");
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
  const out = { en: "", lat: "", es: "", result: "" };
  for (const lane of BASE_LANES) out[lane] = el(`sel-${lane}`).value || "";
  return out;
}

/* ---------- rows, variants and reference helpers ---------- */
function baseName(path) {
  const text = String(path || "");
  const parts = text.split(/[\\/]/);
  return parts[parts.length - 1] || text;
}

function rawToPlain(raw) {
  return String(raw || "")
    .replace(/\{[^}]*\}/g, "")
    .replace(/\\[Nn]/g, "\n")
    .replace(/\\h/g, " ")
    .replace(/\u00a0/g, " ");
}

function formatElapsed(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function reasoningLabel(value) {
  const key = String(value || "none");
  if (key === "none") return t("None");
  if (key === "minimal") return t("Minimal");
  if (key === "low") return t("Low");
  if (key === "medium") return t("Medium");
  if (key === "high") return t("High");
  if (key === "xhigh") return t("Extra high");
  if (key === "max") return t("Max");
  if (key === "auto") return t("Model default");
  return key;
}

function modelName(id) {
  const found = (state.models || []).find(model => model.id === id);
  return found ? (found.name || found.id) : String(id || "");
}

function variantKey(model, reasoning) {
  return `${model || ""}|${reasoning || ""}`;
}

function rowConfig(row) {
  if (row.primary) {
    return {
      model: state.provider.model || "",
      reasoning: state.provider.reasoningEffort || "none",
    };
  }
  return {
    model: row.model || state.provider.model || "",
    reasoning: row.reasoning || "none",
  };
}

function comboLabel(cfg) {
  return `${modelName(cfg.model) || cfg.model || "?"} · ${reasoningLabel(cfg.reasoning)}`;
}

function rowVariantData(row) {
  const cfg = rowConfig(row);
  const key = variantKey(cfg.model, cfg.reasoning);
  if (!cfg.model) return { status: "pending", cfg, key, changes: [] };
  const running = (state.running || {})[key];
  if (running) {
    const changes = running.partial && Array.isArray(running.partial.changes)
      ? running.partial.changes : [];
    return { status: "running", cfg, key, running, changes };
  }
  const variant = (state.variants || {})[key];
  if (variant) {
    return { status: "ready", cfg, key, variant, changes: variant.changes || [] };
  }
  const error = (state.variantErrors || {})[key];
  if (error) return { status: "error", cfg, key, error, changes: [] };
  return { status: "pending", cfg, key, changes: [] };
}

function resultLaneId(row) {
  return `result-${row.id}`;
}

function refLaneId(row) {
  return `ref-${row.id}`;
}

function getLaneIds() {
  return [
    ...BASE_LANES,
    ...(state.rows.results || []).map(resultLaneId),
    ...(state.rows.refs || []).map(refLaneId),
  ];
}

function changesMap(changes) {
  const map = new Map();
  for (const change of changes || []) map.set(Number(change.id), change);
  return map;
}

function buildResultCells(esCells, changeMap) {
  return (esCells || []).map(cue => {
    const change = changeMap.get(Number(cue.idx));
    if (!change) return { ...cue };
    const plain = change.fixed_plain !== undefined
      ? change.fixed_plain
      : rawToPlain(change.es);
    return {
      ...cue,
      raw: change.es || "",
      text: plain || "",
      changed: true,
      reason: change.reason || "",
    };
  });
}

function mapRefCellsToRows(rows, cells) {
  const mapped = (rows || []).map(() => []);
  const orphans = [];
  for (const cell of cells || []) {
    const start = Number(cell.start_ms) || 0;
    const end = Number(cell.end_ms) || start;
    let best = -1;
    let bestOverlap = 0;
    for (let i = 0; i < (rows || []).length; i++) {
      const row = rows[i];
      const rowStart = Number(row.start_ms) || 0;
      const rowEnd = Number(row.end_ms) || rowStart;
      const overlap = Math.min(end, rowEnd) - Math.max(start, rowStart);
      if (overlap > bestOverlap) {
        bestOverlap = overlap;
        best = i;
      }
    }
    if (best < 0) {
      let bestDistance = null;
      for (let i = 0; i < (rows || []).length; i++) {
        const row = rows[i];
        const rowStart = Number(row.start_ms) || 0;
        const rowEnd = Number(row.end_ms) || rowStart;
        let distance = 0;
        if (end <= rowStart) distance = rowStart - end;
        else if (start >= rowEnd) distance = start - rowEnd;
        if (distance <= 500 && (bestDistance === null || distance < bestDistance)) {
          bestDistance = distance;
          best = i;
        }
      }
    }
    if (best >= 0) mapped[best].push(cell);
    else orphans.push(cell);
  }
  const sortCells = (a, b) =>
    (Number(a.start_ms) || 0) - (Number(b.start_ms) || 0)
    || (Number(a.end_ms) || 0) - (Number(b.end_ms) || 0)
    || (Number(a.idx) || 0) - (Number(b.idx) || 0);
  for (const list of mapped) list.sort(sortCells);
  orphans.sort(sortCells);
  return { mapped, orphans };
}

function prepareViewRows(episode) {
  const baseRows = episode.rows || [];
  const resultInfos = (state.rows.results || []).map(row => {
    const data = rowVariantData(row);
    return {
      row,
      laneId: resultLaneId(row),
      data,
      map: changesMap(data.changes || []),
    };
  });
  const refInfos = (state.rows.refs || []).map(row => {
    const mapping = mapRefCellsToRows(baseRows, state.refCells[row.id] || []);
    return {
      row,
      laneId: refLaneId(row),
      mapped: mapping.mapped,
      orphans: mapping.orphans,
    };
  });
  const viewRows = baseRows.map((baseRow, rowIndex) => {
    const esCells = (baseRow.cells && baseRow.cells.es) || [];
    const cells = {
      en: (baseRow.cells && baseRow.cells.en) || [],
      lat: (baseRow.cells && baseRow.cells.lat) || [],
      es: esCells,
    };
    const laneChanged = {};
    const laneReason = {};
    for (const info of resultInfos) {
      const active = info.data.status === "ready" || info.data.status === "running";
      const resultCells = active ? buildResultCells(esCells, info.map) : [];
      cells[info.laneId] = resultCells;
      const changed = active
        && compareRowText(resultCells) !== compareRowText(esCells);
      laneChanged[info.laneId] = changed;
      if (changed) {
        const reasons = [];
        for (const cell of resultCells) {
          if (cell.changed && cell.reason && !reasons.includes(cell.reason)) {
            reasons.push(cell.reason);
          }
        }
        if (reasons.length) laneReason[info.laneId] = reasons.join(", ");
      }
    }
    for (const info of refInfos) {
      const refCells = info.mapped[rowIndex] || [];
      cells[info.laneId] = refCells;
      laneChanged[info.laneId] = compareRowText(refCells)
        !== compareRowText(esCells);
    }
    return {
      start_ms: Number(baseRow.start_ms) || 0,
      end_ms: Number(baseRow.end_ms) || Number(baseRow.start_ms) || 0,
      cells,
      laneChanged,
      laneReason,
      changed: resultInfos.some(info => laneChanged[info.laneId]),
    };
  });
  const orphanRows = [];
  for (const info of refInfos) {
    for (const cell of info.orphans || []) {
      const cells = { en: [], lat: [], es: [] };
      const laneChanged = {};
      for (const resInfo of resultInfos) {
        cells[resInfo.laneId] = [];
        laneChanged[resInfo.laneId] = false;
      }
      for (const refInfo of refInfos) {
        const refCells = refInfo.laneId === info.laneId ? [cell] : [];
        cells[refInfo.laneId] = refCells;
        laneChanged[refInfo.laneId] = compareRowText(refCells)
          !== compareRowText(cells.es);
      }
      orphanRows.push({
        start_ms: Number(cell.start_ms) || 0,
        end_ms: Number(cell.end_ms) || Number(cell.start_ms) || 0,
        cells,
        laneChanged,
        laneReason: {},
        changed: false,
      });
    }
  }
  if (orphanRows.length) {
    viewRows.push(...orphanRows);
    viewRows.sort((a, b) => (a.start_ms - b.start_ms) || (a.end_ms - b.end_ms));
  }
  return { rows: viewRows, resultInfos, refInfos };
}

function modelOptionsSignature() {
  return (state.models || []).map(model => `${model.id}|${model.name || ""}`).join(",");
}

function fillModelOptions(select, selected) {
  const signature = modelOptionsSignature();
  if (select.dataset.signature !== signature) {
    select.innerHTML = "";
    const seen = new Set();
    for (const model of state.models || []) {
      if (seen.has(model.id)) continue;
      seen.add(model.id);
      const option = document.createElement("option");
      option.value = model.id;
      option.textContent = model.name || model.id;
      select.appendChild(option);
    }
    if (selected && !seen.has(selected)) {
      const option = document.createElement("option");
      option.value = selected;
      option.textContent = selected;
      select.appendChild(option);
    }
    select.dataset.signature = signature;
  }
  if (selected && !Array.from(select.options).some(option => option.value === selected)) {
    const option = document.createElement("option");
    option.value = selected;
    option.textContent = selected;
    select.appendChild(option);
  }
  select.value = selected || "";
}

function fillEffortOptions(select, selected) {
  if (!select.dataset.filled) {
    select.innerHTML = "";
    for (const value of REASONING_CHOICES) {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = reasoningLabel(value);
      select.appendChild(option);
    }
    select.dataset.filled = "1";
  }
  const value = selected || "none";
  if (!Array.from(select.options).some(option => option.value === value)) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = reasoningLabel(value);
    select.appendChild(option);
  }
  select.value = value;
}

function onRowConfigChanged(row) {
  if (state.episode) renderEpisode(false);
  updateActionButtons();
}

function ensureResultPanel(row) {
  let panel = state.panelEls.results[row.id];
  if (panel) return panel;
  const laneId = resultLaneId(row);
  const section = document.createElement("section");
  section.className = "panel panel-result";
  section.dataset.lane = laneId;
  const head = document.createElement("div");
  head.className = "panel-head";
  const chip = document.createElement("span");
  chip.className = "lane-chip";
  head.appendChild(chip);
  let modelSel = null;
  let effortSel = null;
  let combo = null;
  if (row.primary) {
    combo = document.createElement("span");
    combo.className = "row-combo";
    head.appendChild(combo);
  } else {
    modelSel = document.createElement("select");
    modelSel.className = "row-model-select";
    modelSel.title = t("Model");
    fillModelOptions(modelSel, row.model);
    modelSel.addEventListener("change", () => {
      row.model = modelSel.value || "";
      onRowConfigChanged(row);
    });
    effortSel = document.createElement("select");
    effortSel.className = "row-effort-select";
    effortSel.title = t("Reasoning:");
    fillEffortOptions(effortSel, row.reasoning);
    effortSel.addEventListener("change", () => {
      row.reasoning = effortSel.value || "none";
      onRowConfigChanged(row);
    });
    head.appendChild(modelSel);
    head.appendChild(effortSel);
  }
  const status = document.createElement("span");
  status.className = "row-status";
  head.appendChild(status);
  const actions = document.createElement("span");
  actions.className = "row-actions";
  const muxBtn = document.createElement("button");
  muxBtn.type = "button";
  muxBtn.className = "row-mux-btn";
  muxBtn.textContent = t("Mux…");
  muxBtn.title = t("Append this result to a copy of the MKV with mkvmerge");
  muxBtn.addEventListener("click", event => {
    event.stopPropagation();
    onMuxRow(row);
  });
  actions.appendChild(muxBtn);
  const exportBtn = document.createElement("button");
  exportBtn.type = "button";
  exportBtn.className = "row-export-btn";
  exportBtn.textContent = t("Export .ass…");
  exportBtn.title = t("Export this corrected subtitle");
  exportBtn.addEventListener("click", event => {
    event.stopPropagation();
    onExportRow(row);
  });
  actions.appendChild(exportBtn);
  if (!row.primary) {
    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "row-remove-btn";
    removeBtn.textContent = "×";
    removeBtn.title = t("Remove row");
    removeBtn.setAttribute("aria-label", t("Remove row"));
    removeBtn.addEventListener("click", event => {
      event.stopPropagation();
      removeResultRow(row.id);
    });
    actions.appendChild(removeBtn);
  }
  head.appendChild(actions);
  const grid = document.createElement("div");
  grid.id = `grid-${laneId}`;
  grid.className = "lane-grid";
  section.appendChild(head);
  section.appendChild(grid);
  panel = { rowId: row.id, laneId, section, chip, combo, modelSel, effortSel, status, actions, muxBtn, exportBtn, grid };
  state.panelEls.results[row.id] = panel;
  return panel;
}

function ensureRefPanel(row) {
  let panel = state.panelEls.refs[row.id];
  if (panel) return panel;
  const laneId = refLaneId(row);
  const section = document.createElement("section");
  section.className = "panel panel-ref";
  section.dataset.lane = laneId;
  const head = document.createElement("div");
  head.className = "panel-head";
  const chip = document.createElement("span");
  chip.className = "lane-chip";
  head.appendChild(chip);
  const sourceSel = document.createElement("select");
  sourceSel.className = "ref-source-select";
  sourceSel.title = t("Reference subtitle source");
  sourceSel.addEventListener("change", () => onRefSourceChange(row));
  head.appendChild(sourceSel);
  const badge = document.createElement("span");
  badge.className = "generated-badge";
  badge.textContent = t("Generated");
  badge.hidden = true;
  head.appendChild(badge);
  const status = document.createElement("span");
  status.className = "row-status";
  head.appendChild(status);
  const actions = document.createElement("span");
  actions.className = "row-actions";
  const removeBtn = document.createElement("button");
  removeBtn.type = "button";
  removeBtn.className = "row-remove-btn";
  removeBtn.textContent = "×";
  removeBtn.title = t("Remove row");
  removeBtn.setAttribute("aria-label", t("Remove row"));
  removeBtn.addEventListener("click", event => {
    event.stopPropagation();
    removeRefRow(row.id);
  });
  actions.appendChild(removeBtn);
  head.appendChild(actions);
  const grid = document.createElement("div");
  grid.id = `grid-${laneId}`;
  grid.className = "lane-grid";
  section.appendChild(head);
  section.appendChild(grid);
  panel = { rowId: row.id, laneId, section, chip, sourceSel, badge, status, actions, grid };
  state.panelEls.refs[row.id] = panel;
  return panel;
}

function refreshRefSelect(panel, row) {
  const select = panel.sourceSel;
  const variants = Object.values(state.variants || {}).sort((a, b) => {
    return `${modelName(a.model)}|${a.reasoning}`.localeCompare(
      `${modelName(b.model)}|${b.reasoning}`,
    );
  });
  const parts = [
    modelOptionsSignature(),
    state.sources.map(source => source.id + "|" + source.label).join(","),
    variants.map(v => v.key + "|" + modelName(v.model)).join(","),
    row.source || "",
  ];
  const signature = parts.join(";");
  if (select.dataset.signature !== signature) {
    select.innerHTML = "";
    const addOption = (value, text) => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = text;
      select.appendChild(option);
    };
    addOption("", t("(no reference)"));
    if ((row.source || "").startsWith("file:")) {
      const path = row.source.slice("file:".length);
      addOption(row.source, t("File: {name}", { name: baseName(path) }));
    }
    for (const source of state.sources) {
      addOption(source.id, source.label);
    }
    for (const variant of variants) {
      addOption(
        `variant:${variant.key}`,
        `${t("Generated")} · ${modelName(variant.model)} · ${reasoningLabel(variant.reasoning)}`,
      );
    }
    addOption("__file__", t("Choose file…"));
    select.dataset.signature = signature;
  }
  const selected = row.source || "";
  if (Array.from(select.options).some(option => option.value === selected)) {
    select.value = selected;
  } else {
    select.value = "";
  }
  const generated = !!(row.info && row.info.generated);
  panel.badge.hidden = !generated;
  panel.status.textContent = row.error || (row.loading ? t("Loading…") : "");
  panel.status.classList.toggle("error", !!row.error);
  panel.status.title = row.error || "";
}

function syncLanePanels() {
  const resultsHost = el("result-panels");
  const refsHost = el("ref-panels");
  const slot = el("add-row-slot");
  const activeResultIds = new Set((state.rows.results || []).map(row => row.id));
  const activeRefIds = new Set((state.rows.refs || []).map(row => row.id));
  for (const id of Object.keys(state.panelEls.results)) {
    if (!activeResultIds.has(id)) {
      const panel = state.panelEls.results[id];
      if (panel && panel.section && panel.section.parentNode) {
        panel.section.parentNode.removeChild(panel.section);
      }
      delete state.panelEls.results[id];
    }
  }
  for (const id of Object.keys(state.panelEls.refs)) {
    if (!activeRefIds.has(id)) {
      const panel = state.panelEls.refs[id];
      if (panel && panel.section && panel.section.parentNode) {
        panel.section.parentNode.removeChild(panel.section);
      }
      delete state.panelEls.refs[id];
    }
  }
  for (const row of state.rows.results || []) {
    const panel = ensureResultPanel(row);
    resultsHost.appendChild(panel.section);
  }
  for (const row of state.rows.refs || []) {
    const panel = ensureRefPanel(row);
    refsHost.appendChild(panel.section);
  }
  if (slot) slot.hidden = !state.episode;
}

function updateResultHeaders() {
  const results = state.rows.results || [];
  results.forEach((row, index) => {
    const panel = state.panelEls.results[row.id];
    if (!panel) return;
    panel.chip.textContent = `RESULT ${index + 1}`;
    const data = rowVariantData(row);
    const cfg = rowConfig(row);
    if (panel.combo) {
      panel.combo.textContent = comboLabel(cfg);
      panel.combo.title = comboLabel(cfg);
    }
    if (panel.modelSel) {
      fillModelOptions(panel.modelSel, row.model);
      panel.modelSel.disabled = data.status === "running";
    }
    if (panel.effortSel) {
      fillEffortOptions(panel.effortSel, row.reasoning);
      panel.effortSel.disabled = data.status === "running";
    }
    let statusText = "";
    let title = "";
    if (data.status === "running") {
      const progress = data.running.progress || {};
      const pct = Math.max(0, Math.min(100, Math.round(Number(progress.pct) || 0)));
      const started = Number(data.running.started_at || progress.started_at) || 0;
      const elapsed = started > 0
        ? formatElapsed(Date.now() / 1000 - started) : "0:00";
      statusText = t("Generating… {pct}%", { pct })
        + (progress.message ? ` · ${progress.message}` : "")
        + ` (${elapsed})`;
      title = statusText;
    } else if (data.status === "ready") {
      const variant = data.variant;
      const stats = variant.stats || {};
      const count = stats.changes != null ? stats.changes : (variant.changes || []).length;
      statusText = t("{changes} changes", { changes: count });
      if (variant.elapsed_s !== undefined && variant.elapsed_s !== null) {
        statusText += ` · ${formatElapsed(variant.elapsed_s)}`;
      }
      if (variant.failed_blocks) {
        statusText += ` · ⚠ ${variant.failed_blocks}`;
      }
      title = statusText;
      if (variant.warnings && variant.warnings.length) {
        title += "\n" + variant.warnings.join("\n");
      }
    } else if (data.status === "error") {
      statusText = data.error || t("Error");
      title = statusText;
    } else {
      statusText = t("Pending");
      title = t("Press Correct to generate.");
    }
    panel.status.textContent = statusText;
    panel.status.title = title;
    panel.status.classList.toggle("error", data.status === "error");
    const busy = !!state.providerBusy
      || !!(state.mux && state.mux.status === "running")
      || Object.keys(state.running || {}).length > 0;
    panel.muxBtn.hidden = data.status !== "ready";
    panel.muxBtn.disabled = busy || data.status !== "ready";
    panel.exportBtn.hidden = data.status !== "ready";
    panel.exportBtn.disabled = busy || data.status !== "ready";
  });
}

function updateRefHeaders() {
  const refs = state.rows.refs || [];
  refs.forEach((row, index) => {
    const panel = state.panelEls.refs[row.id];
    if (!panel) return;
    panel.chip.textContent = `REF ${index + 1}`;
    panel.sourceSel.disabled = !!row.loading;
    refreshRefSelect(panel, row);
  });
}

function updateLaneHeaders() {
  updateResultHeaders();
  updateRefHeaders();
}

function closeAddRowModal() {
  const modal = el("add-row-modal");
  if (modal) modal.hidden = true;
}

function openAddRowModal() {
  if (!state.episode) return;
  const modal = el("add-row-modal");
  if (!modal) return;
  modal.hidden = false;
  const first = el("add-result-option");
  if (first) first.focus();
}

function addResultRow() {
  const id = `r${++state.rowSeq.result}`;
  const model = (state.provider && state.provider.model)
    || (state.models && state.models[0] && state.models[0].id) || "";
  const reasoning = (state.provider && state.provider.reasoningEffort) || "none";
  state.rows.results.push({ id, primary: false, model, reasoning });
  closeAddRowModal();
  if (state.episode) renderEpisode(false);
  updateActionButtons();
}

function addRefRow() {
  const id = `f${++state.rowSeq.ref}`;
  state.rows.refs.push({
    id,
    source: "",
    sourcePath: "",
    info: { kind: "", label: "", path: "", source: "", key: "", generated: false, cues: 0, error: "" },
    error: "",
    loading: false,
    reqSeq: 0,
  });
  state.refCells[id] = [];
  closeAddRowModal();
  if (state.episode) renderEpisode(false);
  updateActionButtons();
}

function removeResultRow(id) {
  const row = (state.rows.results || []).find(item => item.id === id);
  if (!row || row.primary) return;
  state.rows.results = state.rows.results.filter(item => item.id !== id);
  const panel = state.panelEls.results[id];
  if (panel && panel.section && panel.section.parentNode) {
    panel.section.parentNode.removeChild(panel.section);
  }
  delete state.panelEls.results[id];
  if (state.episode) renderEpisode(false);
  updateActionButtons();
}

function removeRefRow(id) {
  const row = (state.rows.refs || []).find(item => item.id === id);
  if (!row) return;
  state.rows.refs = state.rows.refs.filter(item => item.id !== id);
  delete state.refCells[id];
  const panel = state.panelEls.refs[id];
  if (panel && panel.section && panel.section.parentNode) {
    panel.section.parentNode.removeChild(panel.section);
  }
  delete state.panelEls.refs[id];
  if (state.episode) renderEpisode(false);
  updateActionButtons();
}

async function onRefSourceChange(row) {
  const panel = state.panelEls.refs[row.id];
  if (!panel) return;
  const value = panel.sourceSel.value || "";
  if (value === "__file__") {
    await chooseRefFile(row);
    return;
  }
  if (value.startsWith("file:")) return;
  await applyRefSource(row, value);
}

async function applyRefSource(row, source) {
  if (state.ep < 0) return;
  const ep = state.ep;
  const seq = state.seq;
  row.reqSeq = (row.reqSeq || 0) + 1;
  const req = row.reqSeq;
  row.loading = true;
  row.error = "";
  updateRefHeaders();
  let res;
  try {
    res = await api().ui_set_reference(ep, source);
  } catch (e) {
    res = { error: String(e) };
  }
  if (state.ep !== ep || state.seq !== seq || row.reqSeq !== req
      || !(state.rows.refs || []).includes(row)) return;
  row.loading = false;
  if (!res || res.error) {
    row.error = (res && res.error) || t("Could not load reference.");
    showWarnings([row.error]);
    updateRefHeaders();
    return;
  }
  row.source = source || "";
  row.sourcePath = "";
  row.info = res.reference || {};
  row.error = "";
  state.refCells[row.id] = res.cues || [];
  if (state.episode) renderEpisode(false);
}

async function chooseRefFile(row) {
  if (state.ep < 0) return;
  const ep = state.ep;
  const seq = state.seq;
  row.reqSeq = (row.reqSeq || 0) + 1;
  const req = row.reqSeq;
  row.loading = true;
  updateRefHeaders();
  let res;
  try {
    res = await api().ui_choose_reference_file(ep);
  } catch (e) {
    res = { error: String(e) };
  }
  if (state.ep !== ep || state.seq !== seq || row.reqSeq !== req
      || !(state.rows.refs || []).includes(row)) return;
  row.loading = false;
  if (!res || res.cancelled) {
    updateRefHeaders();
    return;
  }
  if (res.error) {
    row.error = res.error;
    showWarnings([res.error]);
    updateRefHeaders();
    return;
  }
  const path = (res.reference && res.reference.path) || "";
  row.source = path ? `file:${path}` : "";
  row.sourcePath = path;
  row.info = res.reference || {};
  row.error = "";
  state.refCells[row.id] = res.cues || [];
  if (state.episode) renderEpisode(false);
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
  el("guides").innerHTML = "";
  hideStackPopover();
  guideRegistry = new Map();
  guideGroupBounds = new Map();
  hoverGuideKey = "";
  activeGuideGroups.clear();
  document.querySelectorAll(".lane-grid").forEach(grid => {
    grid.innerHTML = "";
    grid.style.gridTemplateColumns = "";
  });
}

function renderError(message) {
  closeAddRowModal();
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

function cueMetaTitle(cue, changed, reason) {
  const parts = [];
  if (cue.style) parts.push(cue.style);
  if (cue.name) parts.push(cue.name);
  if (changed && reason) parts.push(String(reason));
  return parts.join(" | ");
}

function compareRowText(cells) {
  return String((cells || []).map(cue => cue.text || "").join("\n"))
    .replace(/\s+/g, " ")
    .trim();
}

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
    text,
    `${state.textSize}px "Segoe UI Variable", "Segoe UI", system-ui, sans-serif`);
  const wTime = measureMaxLine(
    timeText, `${state.timeSize}px Consolas, "Cascadia Mono", monospace`);
  const maxWidth = state.expandCompact
    ? MAX_CUE_WIDTH_WIDE_PX : MAX_CUE_WIDTH_PX;
  return Math.max(
    MIN_CUE_WIDTH_PX,
    Math.min(maxWidth, Math.max(wText, wTime) + 24),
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

function buildCompactGroup(row, rowIndex, showOriginal, showTags) {
  const laneIds = getLaneIds();
  const groupLanes = {};
  for (const laneId of laneIds) groupLanes[laneId] = [];
  const timeSet = new Set();
  for (const laneId of laneIds) {
    const sourceLane = laneId.startsWith("result-") && showOriginal ? "es" : laneId;
    const cues = (row.cells && row.cells[sourceLane]) || [];
    for (const cue of cues) {
      const ls = Number(cue.start_ms) || 0;
      let le = Number(cue.end_ms) || ls;
      if (le <= ls) le = ls + 100;
      groupLanes[laneId].push({
        ...cue,
        changed: !(showOriginal && laneId.startsWith("result-"))
          && !!row.laneChanged[laneId],
        reason: (row.laneReason && row.laneReason[laneId]) || null,
        _group: rowIndex,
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
  for (const laneId of laneIds) {
    for (const cue of groupLanes[laneId]) {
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
  for (const laneId of laneIds) {
    for (const cue of groupLanes[laneId]) {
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

function buildCompactLayout(viewRows, showOriginal, onlyChanged, showTags) {
  const laneIds = getLaneIds();
  const lanes = {};
  for (const laneId of laneIds) lanes[laneId] = [];
  const widths = [];
  const rows = viewRows || [];
  for (let rowIndex = 0; rowIndex < rows.length; rowIndex++) {
    const row = rows[rowIndex];
    if (onlyChanged && !row.changed) continue;
    const group = buildCompactGroup(row, rowIndex, showOriginal, showTags);
    if (!group) continue;
    if (widths.length) widths.push(GROUP_GAP_PX);
    const offset = widths.length;
    for (const width of group.widths) widths.push(width);
    for (const laneId of laneIds) {
      for (const cue of group.lanes[laneId]) {
        lanes[laneId].push({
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
function compressTimelineGaps(lanes, laneIds) {
  const intervals = [];
  for (const laneId of laneIds) {
    for (const cue of lanes[laneId] || []) intervals.push([cue._ls, cue._le]);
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
  for (const laneId of laneIds) {
    for (const cue of lanes[laneId] || []) {
      cue._ls = mapTime(cue._ls);
      cue._le = mapTime(cue._le);
    }
  }
}

function buildTimelineLayout(viewRows, showOriginal, onlyChanged, compressGaps) {
  const laneIds = getLaneIds();
  const lanes = {};
  for (const laneId of laneIds) lanes[laneId] = [];
  const rows = viewRows || [];
  for (let rowIndex = 0; rowIndex < rows.length; rowIndex++) {
    const row = rows[rowIndex];
    if (onlyChanged && !row.changed) continue;
    for (const laneId of laneIds) {
      const sourceLane = laneId.startsWith("result-") && showOriginal ? "es" : laneId;
      const cues = (row.cells && row.cells[sourceLane]) || [];
      for (const cue of cues) {
        const start = Number(cue.start_ms) || 0;
        let end = Number(cue.end_ms) || start;
        if (end <= start) end = start + 100;
        lanes[laneId].push({
          ...cue,
          changed: !(showOriginal && laneId.startsWith("result-"))
            && !!row.laneChanged[laneId],
          reason: (row.laneReason && row.laneReason[laneId]) || null,
          _group: rowIndex,
          _ls: start,
          _le: end,
        });
      }
    }
  }
  if (compressGaps) compressTimelineGaps(lanes, laneIds);

  const boundarySet = new Set([0]);
  for (const laneId of laneIds) {
    for (const cue of lanes[laneId]) {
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
  for (const laneId of laneIds) {
    for (const cue of lanes[laneId]) {
      cue._startCol = indexByTime.get(cue._ls) || 0;
      cue._endCol = Math.max(cue._startCol + 1, indexByTime.get(cue._le) || 0);
    }
  }
  const template = widths.map(w => `${w.toFixed(3)}px`).join(" ");
  const totalWidth = widths.reduce((sum, w) => sum + w, 0);
  return { lanes, template, totalWidth };
}

/* ---------- stacked cues + popover ---------- */
function buildLaneStacks(cues) {
  const sorted = cues.slice()
    .sort((a, b) => a._startCol - b._startCol || b._endCol - a._endCol);
  const stacks = [];
  for (const cue of sorted) {
    const last = stacks[stacks.length - 1];
    if (last && cue._startCol < last.endCol) {
      last.cues.push(cue);
      last.endCol = Math.max(last.endCol, cue._endCol);
    } else {
      stacks.push({
        startCol: cue._startCol,
        endCol: cue._endCol,
        cues: [cue],
      });
    }
  }
  return stacks;
}

function showStackPopover(card, extras, showTags) {
  const pop = el("stack-popover");
  pop.innerHTML = "";
  for (const cue of extras) {
    const item = document.createElement("div");
    item.className = "stack-item";
    const text = document.createElement("div");
    text.className = "stack-item-text";
    text.textContent = showTags ? (cue.raw || "") : (cue.text || "");
    const time = document.createElement("div");
    time.className = "stack-item-time";
    time.textContent = `${fmtCueTime(cue.start_ms)} → ${fmtCueTime(cue.end_ms)}`;
    item.appendChild(text);
    item.appendChild(time);
    pop.appendChild(item);
  }
  pop.hidden = false;
  const rect = card.getBoundingClientRect();
  const popRect = pop.getBoundingClientRect();
  let left = Math.max(8, Math.min(rect.left, window.innerWidth - popRect.width - 8));
  let top = rect.bottom + 6;
  if (top + popRect.height > window.innerHeight - 8) {
    top = Math.max(8, rect.top - popRect.height - 6);
  }
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
}

function hideStackPopover() {
  const pop = el("stack-popover");
  if (!pop) return;
  pop.hidden = true;
  pop.innerHTML = "";
}

/* ---------- comparison guides ---------- */
const SVG_NS = "http://www.w3.org/2000/svg";
let guideRegistry = new Map();
let guideGroupBounds = new Map();
let hoverGuideKey = "";
const activeGuideGroups = new Set();

function svgNode(tag, attrs) {
  const node = document.createElementNS(SVG_NS, tag);
  if (attrs) {
    for (const [key, value] of Object.entries(attrs)) {
      node.setAttribute(key, String(value));
    }
  }
  return node;
}

function updateGuideActiveClasses() {
  const svg = el("guides");
  svg.classList.toggle("has-active", activeGuideGroups.size > 0);
  svg.querySelectorAll("[data-group]").forEach(node => {
    const group = Number(node.getAttribute("data-group"));
    node.classList.toggle("active", activeGuideGroups.has(group));
  });
}

function setHoveredGuides(groups) {
  groups.sort((a, b) => a - b);
  const key = groups.join(",");
  if (key === hoverGuideKey) return;
  hoverGuideKey = key;
  activeGuideGroups.clear();
  for (const group of groups) activeGuideGroups.add(group);
  updateGuideActiveClasses();
}

function clearHoveredGuides() {
  if (!hoverGuideKey && !activeGuideGroups.size) return;
  hoverGuideKey = "";
  activeGuideGroups.clear();
  updateGuideActiveClasses();
}

function drawGuides() {
  const svg = el("guides");
  svg.innerHTML = "";
  const mode = el("guide-mode").value;
  if (mode === "none" || !state.episode || el("timeline").hidden) {
    guideGroupBounds = new Map();
    clearHoveredGuides();
    return;
  }

  const defs = svgNode("defs");
  const marker = svgNode("marker", {
    id: "guide-arrowhead",
    markerWidth: 6,
    markerHeight: 6,
    refX: 5,
    refY: 3,
    orient: "auto",
  });
  marker.appendChild(svgNode("path", { d: "M0,0 L6,3 L0,6 z", class: "guide-arrowhead" }));
  defs.appendChild(marker);
  svg.appendChild(defs);

  const contentRect = el("timeline-content").getBoundingClientRect();
  const rectOf = (node) => node.getBoundingClientRect();

  // Horizontal bounds of each comparison block, used for flicker-free hover.
  guideGroupBounds = new Map();
  for (const [group, entry] of guideRegistry.entries()) {
    const nodes = getLaneIds().flatMap(lane => entry[lane] || []);
    if (!nodes.length) continue;
    let minX = Infinity;
    let maxX = -Infinity;
    for (const node of nodes) {
      const r = rectOf(node);
      minX = Math.min(minX, r.left - contentRect.left);
      maxX = Math.max(maxX, r.right - contentRect.left);
    }
    guideGroupBounds.set(group, { left: minX, right: maxX });
  }

  if (mode === "arrows") {
    for (const [group, entry] of guideRegistry.entries()) {
      const present = getLaneIds().filter(lane => (entry[lane] || []).length > 0);
      for (let i = 0; i < present.length - 1; i++) {
        const uppers = entry[present[i]] || [];
        const lowers = entry[present[i + 1]] || [];
        for (const upper of uppers) {
          const ur = rectOf(upper);
          const sx = ur.left + ur.width / 2 - contentRect.left;
          const sy = ur.bottom - contentRect.top + 2;
          for (const lower of lowers) {
            const lr = rectOf(lower);
            const ex = lr.left + lr.width / 2 - contentRect.left;
            const ey = lr.top - contentRect.top - 2;
            if (ey <= sy) continue;
            const midY = (sy + ey) / 2;
            const d = `M ${sx.toFixed(1)} ${sy.toFixed(1)} ` +
              `C ${sx.toFixed(1)} ${midY.toFixed(1)}, ` +
              `${ex.toFixed(1)} ${midY.toFixed(1)}, ` +
              `${ex.toFixed(1)} ${ey.toFixed(1)}`;
            svg.appendChild(svgNode("path", {
              class: "guide-arrow",
              d,
              "data-group": group,
            }));
          }
        }
      }
    }
  } else if (mode === "bars") {
    for (const [group, entry] of guideRegistry.entries()) {
      const nodes = getLaneIds().flatMap(lane => entry[lane] || []);
      if (!nodes.length) continue;
      let minX = Infinity;
      let maxX = -Infinity;
      let minY = Infinity;
      let maxY = -Infinity;
      for (const node of nodes) {
        const r = rectOf(node);
        const x1 = r.left - contentRect.left;
        const x2 = r.right - contentRect.left;
        const y1 = r.top - contentRect.top;
        const y2 = r.bottom - contentRect.top;
        minX = Math.min(minX, x1);
        maxX = Math.max(maxX, x2);
        minY = Math.min(minY, y1);
        maxY = Math.max(maxY, y2);
      }
      svg.appendChild(svgNode("rect", {
        class: "guide-band",
        x: (minX - 2).toFixed(1),
        y: (minY - 1).toFixed(1),
        width: Math.max(4, maxX - minX + 4).toFixed(1),
        height: Math.max(4, maxY - minY + 2).toFixed(1),
        rx: 5,
        "data-group": group,
      }));
    }
  }
  updateGuideActiveClasses();
}

/* ---------- cue text overflow / gradient ---------- */
function updateCueOverflow(textDiv) {
  const wrap = textDiv.parentElement;
  if (!wrap || !wrap.classList.contains("cue-text-wrap")) return;
  const canScroll = textDiv.scrollHeight > textDiv.clientHeight + 1;
  const hasMore = canScroll
    && (textDiv.scrollTop + textDiv.clientHeight < textDiv.scrollHeight - 1);
  wrap.classList.toggle("has-more", hasMore);
}

function refreshAllCueOverflow() {
  document.querySelectorAll(".cue-text").forEach(updateCueOverflow);
}

/* ---------- shared grid renderer ---------- */
function appendCueBox(grid, stack, lane, showTags) {
  const primary = stack.cues[0];
  const extras = stack.cues.slice(1);
  const div = document.createElement("div");
  div.className = "cue";
  const changed = stack.cues.some(cue => cue.changed);
  if (changed) div.classList.add("changed");
  if (extras.length) div.classList.add("cue-stacked");
  div.style.gridColumn = `${stack.startCol + 1} / ${stack.endCol + 1}`;
  div.style.gridRow = "1";
  if (extras.length) {
    const badge = document.createElement("span");
    badge.className = "cue-badge";
    badge.textContent = `+${extras.length}`;
    div.appendChild(badge);
  }
  const textWrap = document.createElement("div");
  textWrap.className = "cue-text-wrap";
  const textDiv = document.createElement("div");
  textDiv.className = "cue-text";
  textDiv.textContent = showTags ? (primary.raw || "") : (primary.text || "");
  textWrap.appendChild(textDiv);
  const timeDiv = document.createElement("div");
  timeDiv.className = "cue-time";
  timeDiv.textContent = `${fmtCueTime(primary.start_ms)} → ${fmtCueTime(primary.end_ms)}`;
  const meta = cueMetaTitle(primary, changed, primary.reason);
  if (meta) timeDiv.title = meta;
  div.appendChild(textWrap);
  div.appendChild(timeDiv);

  textDiv.addEventListener("scroll", () => updateCueOverflow(textDiv));
  textDiv.addEventListener("wheel", event => {
    const maxScroll = textDiv.scrollHeight - textDiv.clientHeight;
    if (maxScroll <= 1) return;
    const delta = event.deltaY;
    if (delta > 0 && textDiv.scrollTop < maxScroll - 1) {
      event.preventDefault();
      event.stopPropagation();
      textDiv.scrollTop += delta;
    } else if (delta < 0 && textDiv.scrollTop > 1) {
      event.preventDefault();
      event.stopPropagation();
      textDiv.scrollTop += delta;
    }
  }, { passive: false });

  const groups = Array.from(new Set(
    stack.cues
      .map(cue => cue._group)
      .filter(group => group !== undefined && group !== null)));
  if (extras.length) {
    div.addEventListener("mouseenter", () => showStackPopover(div, extras, showTags));
    div.addEventListener("mouseleave", hideStackPopover);
  }

  grid.appendChild(div);
  for (const group of groups) {
    if (!guideRegistry.has(group)) guideRegistry.set(group, {});
    const entry = guideRegistry.get(group);
    if (!entry[lane]) entry[lane] = [];
    if (!entry[lane].includes(div)) entry[lane].push(div);
  }
}

function getHeaderMode() {
  return el("header-mode").value || "fixed";
}

function renderGrids(lanes, template, totalWidth, mode, headerMode, laneIds) {
  const content = el("timeline-content");
  content.dataset.mode = mode;
  content.dataset.header = headerMode;
  content.dataset.height = state.heightMode;
  content.dataset.unlimited = state.maxLines === 0 ? "1" : "0";
  const headerExtra = headerMode === "fixed" ? HEADER_FIXED_WIDTH : 0;
  const gridPaddingX = headerMode === "fixed" ? 6 : 12;
  content.style.width = `${Math.max(
    1, totalWidth + CONTENT_EXTRA_X + headerExtra + gridPaddingX)}px`;
  el("guides").innerHTML = "";
  guideRegistry = new Map();
  guideGroupBounds = new Map();
  hoverGuideKey = "";
  activeGuideGroups.clear();
  const showTags = el("show-tags").checked;
  for (const laneId of laneIds) {
    const grid = el(`grid-${laneId}`);
    if (!grid) continue;
    grid.innerHTML = "";
    grid.style.gridTemplateColumns = template;
    const stacks = buildLaneStacks(lanes[laneId] || []);
    if (!stacks.length) {
      const placeholder = document.createElement("div");
      placeholder.className = "lane-empty";
      placeholder.textContent = "—";
      grid.appendChild(placeholder);
      continue;
    }
    for (const stack of stacks) appendCueBox(grid, stack, laneId, showTags);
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
  const view = prepareViewRows(episode);
  syncLanePanels();
  updateLaneHeaders();

  let statsText = t("{rows} rows", { rows: (episode.rows || []).length });
  view.resultInfos.forEach((info, idx) => {
    const data = info.data;
    const n = idx + 1;
    if (data.status === "ready") {
      const stats = data.variant.stats || {};
      const count = stats.changes != null ? stats.changes : data.changes.length;
      statsText += " | " + t("R{n}: {changes} changes", { n, changes: count });
    } else if (data.status === "running") {
      statsText += " | " + t("R{n}: generating…", { n });
    } else if (data.status === "error") {
      statsText += " | " + t("R{n}: error", { n });
    } else {
      statsText += " | " + t("R{n}: pending", { n });
    }
  });
  if (showOriginal) statsText += " | " + t("showing ES original in Result");
  el("stats").textContent = statsText;

  const warnings = [];
  for (const warning of episode.warnings || []) warnings.push(warning);
  view.resultInfos.forEach((info, idx) => {
    const data = info.data;
    const n = idx + 1;
    if (data.status === "ready") {
      for (const warning of data.variant.warnings || []) {
        warnings.push(`${t("R{n}", { n })}: ${warning}`);
      }
    } else if (data.status === "error" && data.error) {
      warnings.push(`${t("R{n}", { n })}: ${data.error}`);
    }
  });
  (state.rows.refs || []).forEach((row, idx) => {
    if (row.error) warnings.push(`${t("REF {n}", { n: idx + 1 })}: ${row.error}`);
  });
  showWarnings(warnings);

  const slot = el("add-row-slot");
  if (slot) slot.hidden = false;

  const layout = mode === "compact"
    ? buildCompactLayout(view.rows, showOriginal, onlyChanged, el("show-tags").checked)
    : buildTimelineLayout(view.rows, showOriginal, onlyChanged, el("compress-gaps").checked);
  const laneIds = getLaneIds();
  const totalCues = layout
    ? laneIds.reduce((sum, laneId) => sum + ((layout.lanes[laneId] || []).length), 0)
    : 0;
  if (!layout || !totalCues) {
    hideTimeline();
    el("empty").hidden = false;
    el("empty").textContent = (episode.rows || []).length
      ? t("No changed rows.") : t("No subtitle rows in this episode.");
    return;
  }
  const scrollEl = el("timeline");
  const prevScroll = scrollEl.scrollLeft;
  renderGrids(
    layout.lanes, layout.template, layout.totalWidth, mode, getHeaderMode(), laneIds);
  el("empty").hidden = true;
  scrollEl.hidden = false;
  if (resetScroll) scrollEl.scrollLeft = 0;
  else scrollEl.scrollLeft = prevScroll;
  refreshAllCueOverflow();
  drawGuides();
  requestAnimationFrame(() => {
    refreshAllCueOverflow();
    drawGuides();
  });
}

function onTimelineMouseMove(event) {
  if (el("guide-mode").value === "none") return;
  if (event.target && event.target.closest
      && event.target.closest(".panel-head")) {
    clearHoveredGuides();
    return;
  }
  const contentRect = el("timeline-content").getBoundingClientRect();
  const x = event.clientX - contentRect.left;
  const groups = [];
  for (const [group, bounds] of guideGroupBounds.entries()) {
    if (x >= bounds.left - 2 && x <= bounds.right + 2) groups.push(group);
  }
  setHoveredGuides(groups);
}

function idleMux() {
  return {
    status: "idle", pct: 0, key: "", label: "",
    out_path: "", report_json: "", report_md: "", error: "",
  };
}

function workRunningCount() {
  return Object.keys(state.running || {}).length;
}

function workBusy() {
  return workRunningCount() > 0
    || !!(state.mux && state.mux.status === "running");
}

function updateWorkBar() {
  const runningList = Object.values(state.running || {});
  if (state.cancelling && runningList.length) {
    showBar(t("Cancelling…"), null);
    return;
  }
  if (runningList.length) {
    const startedValues = runningList
      .map(item => Number(item.started_at) || 0)
      .filter(value => value > 0);
    const started = startedValues.length ? Math.min(...startedValues) : 0;
    const elapsed = started > 0 ? Date.now() / 1000 - started : 0;
    const pct = Math.round(
      runningList.reduce((sum, item) => sum + Number((item.progress || {}).pct || 0), 0)
      / runningList.length,
    );
    showBar(t("Generating {count} corrections… ({time})", {
      count: runningList.length,
      time: formatElapsed(elapsed),
    }), pct);
    return;
  }
  if (state.mux && state.mux.status === "running") {
    const pct = Math.max(0, Math.min(100, Math.round(Number(state.mux.pct) || 0)));
    showBar(t("Muxing… {pct}%", { pct }), pct);
    return;
  }
  hideBar();
}

function workSignature() {
  const variants = Object.entries(state.variants || {})
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, value]) => `${key}:${value.model}:${value.reasoning}:${(value.changes || []).length}:${JSON.stringify(value.stats || {}).length}`);
  const running = Object.entries(state.running || {})
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([key, value]) => `${key}:${(value.partial && value.partial.rev) || 0}:${(value.progress && value.progress.message) || ""}:${(value.progress && value.progress.pct) || 0}`);
  const errors = Object.entries(state.variantErrors || {}).sort(([a], [b]) => a.localeCompare(b));
  const rows = (state.rows.results || []).map(row => JSON.stringify(rowConfig(row)));
  const refs = (state.rows.refs || []).map(row => `${row.source || ""}:${row.error || ""}:${(state.refCells[row.id] || []).length}`);
  return JSON.stringify({ variants, running, errors, rows, refs });
}

function scheduleWorkPoll(idx, seq, workSeq, delay) {
  clearTimeout(state.workTimer);
  state.workTimer = setTimeout(() => pollWork(idx, seq, workSeq), delay);
}

function startWorkPoll() {
  if (state.ep < 0) return;
  const idx = state.ep;
  const seq = state.seq;
  const workSeq = ++state.workSeq;
  scheduleWorkPoll(idx, seq, workSeq, 40);
}

async function pollWork(idx, seq, workSeq) {
  state.workTimer = null;
  if (idx !== state.ep || seq !== state.seq || workSeq !== state.workSeq) return;
  if (!state.episode) return;
  const prevSig = workSignature();
  const prevMuxStatus = state.mux && state.mux.status;
  const prevRunningCount = workRunningCount();
  let r;
  try {
    r = await api().ui_get(idx);
  } catch (e) {
    if (idx === state.ep && seq === state.seq && workSeq === state.workSeq) {
      scheduleWorkPoll(idx, seq, workSeq, 800);
    }
    return;
  }
  if (idx !== state.ep || seq !== state.seq || workSeq !== state.workSeq) return;
  if (!r || r.status !== "ready") {
    hideBar();
    return;
  }
  state.variants = r.variants || {};
  state.running = r.running || {};
  state.variantErrors = r.variant_errors || {};
  state.mux = r.mux || idleMux();
  const newSig = workSignature();
  if (newSig !== prevSig) {
    renderEpisode(false);
  } else {
    updateLaneHeaders();
  }
  if (state.cancelling && workRunningCount() === 0) {
    state.cancelling = false;
    const cancelledKeys = state.cancellingKeys || [];
    state.cancellingKeys = [];
    if (cancelledKeys.length) showNotice(t("Correction cancelled."));
    renderEpisode(false);
  } else if (prevRunningCount > 0 && workRunningCount() === 0 && !state.cancelling) {
    renderEpisode(false);
  }
  if (prevMuxStatus === "running" && state.mux.status === "ready") {
    showNotice(
      t("Muxed: {path}", { path: state.mux.out_path || "" }) + "\n" +
      t("Report: {report}", { report: state.mux.report_md || state.mux.report_json || "" }));
  } else if (prevMuxStatus === "running" && state.mux.status === "error") {
    showWarnings([state.mux.error || t("Mux failed.")]);
  }
  updateWorkBar();
  updateLaneHeaders();
  updateActionButtons();
  if (workBusy()) {
    scheduleWorkPoll(idx, seq, workSeq, 350);
  } else {
    hideBar();
  }
}

async function loadEpisode(idx, force) {
  if (idx < 0 || idx >= state.episodes.length) return;
  const seq = ++state.seq;
  clearTimeout(state.timer);
  clearTimeout(state.workTimer);
  state.workTimer = null;
  state.workSeq++;
  state.ep = idx;
  state.episode = null;
  state.variants = {};
  state.running = {};
  state.variantErrors = {};
  state.mux = idleMux();
  state.cancelling = false;
  state.cancellingKeys = [];
  state.rows.refs = [];
  state.refCells = {};
  for (const panel of Object.values(state.panelEls.refs || {})) {
    if (panel && panel.section && panel.section.parentNode) {
      panel.section.parentNode.removeChild(panel.section);
    }
  }
  state.panelEls.refs = {};
  closeAddRowModal();
  updateActionButtons();
  showNotice("");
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
    state.variants = r.variants || {};
    state.running = r.running || {};
    state.variantErrors = r.variant_errors || {};
    state.mux = r.mux || idleMux();
    state.cancelling = false;
    hideBar();
    syncLanePanels();
    renderEpisode(true);
    updateActionButtons();
    if (workBusy()) {
      startWorkPoll();
    }
  }
}

async function onCorrectClick() {
  if (state.ep < 0 || !state.episode) return;
  const ep = state.ep;
  const seq = state.seq;
  // Refresh variants before building requests so files removed outside the
  // viewer (Clear all in Settings) are regenerated instead of skipped.
  let refreshed = false;
  try {
    const g = await api().ui_get(ep);
    if (state.ep !== ep || state.seq !== seq) return;
    if (g && g.status === "ready") {
      const before = JSON.stringify(state.variants || {});
      state.variants = g.variants || {};
      state.running = g.running || {};
      state.variantErrors = g.variant_errors || {};
      state.mux = g.mux || state.mux;
      refreshed = JSON.stringify(state.variants) !== before;
    }
  } catch (e) { /* keep local state; backend prunes again */ }
  if (state.ep !== ep || state.seq !== seq) return;
  const requests = [];
  const seen = new Set();
  for (const row of state.rows.results || []) {
    const cfg = rowConfig(row);
    if (!cfg.model) continue;
    const key = variantKey(cfg.model, cfg.reasoning);
    if ((state.variants || {})[key] || (state.running || {})[key]) continue;
    if (seen.has(key)) continue;
    seen.add(key);
    requests.push({ model: cfg.model, reasoning: cfg.reasoning });
  }
  if (!requests.length) {
    if (refreshed) renderEpisode(false);
    updateActionButtons();
    return;
  }
  showNotice("");
  let res;
  try {
    res = await api().ui_generate(ep, requests);
  } catch (e) {
    if (state.ep === ep && state.seq === seq) showWarnings([String(e)]);
    return;
  }
  if (state.ep !== ep || state.seq !== seq) return;
  if (res && res.error) {
    showWarnings([res.error]);
    return;
  }
  for (const key of (res && res.started) || []) {
    if (state.variantErrors) delete state.variantErrors[key];
  }
  state.cancelling = false;
  state.cancellingKeys = [];
  updateActionButtons();
  startWorkPoll();
}

async function onCancelCorrect() {
  if (state.ep < 0) return;
  if (state.cancelling) return;
  const ep = state.ep;
  const seq = state.seq;
  try {
    const res = await api().ui_cancel_correct(ep);
    if (state.ep !== ep || state.seq !== seq) return;
    if (res && res.ok) {
      state.cancelling = true;
      state.cancellingKeys = Array.isArray(res.cancelled) ? res.cancelled : [];
      updateWorkBar();
      updateActionButtons();
      startWorkPoll();
    }
  } catch (e) {
    if (state.ep === ep && state.seq === seq) showWarnings([String(e)]);
  }
}

async function onMuxRow(row) {
  if (state.ep < 0 || !state.episode) return;
  const ep = state.ep;
  const seq = state.seq;
  const data = rowVariantData(row);
  if (data.status !== "ready") return;
  const cfg = rowConfig(row);
  const key = variantKey(cfg.model, cfg.reasoning);
  let picked;
  try {
    picked = await api().ui_choose_folder(ep, t("Choose output folder"));
  } catch (e) {
    if (state.ep === ep && state.seq === seq) showWarnings([String(e)]);
    return;
  }
  if (state.ep !== ep || state.seq !== seq) return;
  if (!(state.rows.results || []).includes(row)) return;
  if (picked && picked.error) {
    showWarnings([picked.error]);
    return;
  }
  if (!picked || !picked.path) return;
  let res;
  try {
    res = await api().ui_mux(ep, picked.path, key);
  } catch (e) {
    if (state.ep === ep && state.seq === seq) showWarnings([String(e)]);
    return;
  }
  if (state.ep !== ep || state.seq !== seq) return;
  if (res && res.error) {
    showWarnings([res.error]);
    return;
  }
  showNotice("");
  state.mux = {
    status: "running", pct: 0, key, label: comboLabel(cfg),
    out_path: "", report_json: "", report_md: "", error: "",
  };
  updateWorkBar();
  updateLaneHeaders();
  updateActionButtons();
  startWorkPoll();
}

function onMuxClick() {
  const primary = (state.rows.results || [])[0];
  if (primary) onMuxRow(primary);
}

async function onExportAllClick() {
  if (state.ep < 0 || !state.episode) return;
  const ep = state.ep;
  const seq = state.seq;
  const keys = [];
  for (const row of state.rows.results || []) {
    const data = rowVariantData(row);
    if (data.status === "ready") keys.push(data.key);
  }
  if (!keys.length) return;
  let picked;
  try {
    picked = await api().ui_choose_folder(ep, t("Choose export folder"));
  } catch (e) {
    if (state.ep === ep && state.seq === seq) showWarnings([String(e)]);
    return;
  }
  if (state.ep !== ep || state.seq !== seq) return;
  if (picked && picked.error) {
    showWarnings([picked.error]);
    return;
  }
  if (!picked || !picked.path) return;
  let res;
  try {
    res = await api().ui_export_variants(ep, picked.path, keys);
  } catch (e) {
    if (state.ep === ep && state.seq === seq) showWarnings([String(e)]);
    return;
  }
  if (state.ep !== ep || state.seq !== seq) return;
  if (!res || !res.ok) {
    if (res && res.error) showWarnings([res.error]);
    return;
  }
  showNotice(t("Exported {count} subtitle(s) to {folder}", {
    count: res.count || 0, folder: picked.path,
  }));
}

async function onExportRow(row) {
  if (state.ep < 0 || !state.episode) return;
  const ep = state.ep;
  const seq = state.seq;
  const data = rowVariantData(row);
  if (data.status !== "ready") return;
  const cfg = rowConfig(row);
  const key = variantKey(cfg.model, cfg.reasoning);
  let res;
  try {
    res = await api().ui_export_variant(ep, key);
  } catch (e) {
    if (state.ep === ep && state.seq === seq) showWarnings([String(e)]);
    return;
  }
  if (state.ep !== ep || state.seq !== seq) return;
  if (!(state.rows.results || []).includes(row)) return;
  if (!res || res.cancelled) return;
  if (res.error) {
    showWarnings([res.error]);
    return;
  }
  if (res.path) showNotice(t("Exported: {path}", { path: res.path }));
}

async function onSourceChange() {
  const selection = readSelection();
  const selSeq = ++state.selSeq;
  const seq = state.seq;
  clearTimeout(state.timer);
  clearTimeout(state.workTimer);
  state.workTimer = null;
  state.workSeq++;
  let res;
  try {
    res = await api().ui_set_selection(selection, selSeq);
  } catch (e) {
    if (selSeq === state.selSeq) renderError(String(e));
    return;
  }
  if (selSeq !== state.selSeq || seq !== state.seq) return;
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

function onProviderChanged() {
  if (state.episode) renderEpisode(false);
  updateActionButtons();
}

async function boot() {
  await initI18n();
  applySettings(defaultSettings());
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
  state.provider = Object.assign(
    {
      model: "",
      models: [],
      hasKey: false,
      hasSavedKey: false,
      keySource: "",
      baseUrl: "",
      allowPaygoFallback: false,
      allowPaygoSource: "settings",
      reasoningEffort: "none",
      favorites: [],
    },
    (st && st.provider) || {});
  state.models = (state.provider.models || []).map(id => ({
    id, name: id, origins: ["local"],
  }));
  state.modelsSource = "builtin";
  applySettings((st && st.settings) || defaultSettings());
  fillProvider();
  fillSources();
  fillEpisodes();
  updateActionButtons();
  fetchModels(false);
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

  for (const lane of BASE_LANES) {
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
  el("correct").addEventListener("click", onCorrectClick);
  el("cancel-correct").addEventListener("click", onCancelCorrect);
  el("mux").addEventListener("click", onMuxClick);
  el("export-all").addEventListener("click", onExportAllClick);
  el("add-row-btn").addEventListener("click", openAddRowModal);
  el("add-row-close").addEventListener("click", closeAddRowModal);
  el("add-result-option").addEventListener("click", addResultRow);
  el("add-ref-option").addEventListener("click", addRefRow);
  el("add-row-modal").addEventListener("mousedown", event => {
    if (event.target === el("add-row-modal")) closeAddRowModal();
  });
  el("provider-toggle").addEventListener("click", () => {
    setProviderPanel(el("provider-panel").hidden);
  });
  el("provider-close").addEventListener("click", () => setProviderPanel(false));
  el("model-search").addEventListener("input", event => {
    state.modelSearch = event.target.value || "";
    renderModelList();
  });
  el("models-refresh").addEventListener("click", () => {
    if (!state.modelsLoading) fetchModels(true);
  });
  document.addEventListener("mousedown", event => {
    const panel = el("provider-panel");
    if (!panel || panel.hidden) return;
    if (panel.contains(event.target) || el("provider-toggle").contains(event.target)) return;
    setProviderPanel(false);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      if (!el("add-row-modal").hidden) {
        closeAddRowModal();
        return;
      }
      if (!el("provider-panel").hidden) setProviderPanel(false);
    }
  });
  el("allow-paygo").addEventListener("change", onPaygoChange);
  el("reasoning-effort").addEventListener("change", onReasoningChange);
  el("api-key-save").addEventListener("click", saveApiKey);
  el("api-key-clear").addEventListener("click", clearApiKey);
  el("api-key-input").addEventListener("keydown", e => {
    if (e.key === "Enter") {
      e.preventDefault();
      saveApiKey();
    }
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
  el("guide-mode").addEventListener("change", () => {
    clearHoveredGuides();
    if (state.episode) drawGuides();
  });
  el("header-mode").addEventListener("change", () => {
    if (state.episode) renderEpisode(false);
  });
  el("height-mode").addEventListener("change", onHeightModeChange);
  el("cue-lines").addEventListener("change", onLinesChange);
  el("expand-compact").addEventListener("change", onExpandCompactChange);
  el("text-minus").addEventListener("click", () => changeFontSize("text", -1));
  el("text-plus").addEventListener("click", () => changeFontSize("text", 1));
  el("time-minus").addEventListener("click", () => changeFontSize("time", -1));
  el("time-plus").addEventListener("click", () => changeFontSize("time", 1));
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
  timeline.addEventListener("scroll", () => {
    hideStackPopover();
    clearHoveredGuides();
  }, { passive: true });
  timeline.addEventListener("mousemove", onTimelineMouseMove);
  timeline.addEventListener("mouseleave", clearHoveredGuides);
  window.addEventListener("resize", () => {
    hideStackPopover();
    refreshAllCueOverflow();
    drawGuides();
  });
});
