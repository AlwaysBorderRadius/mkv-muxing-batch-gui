/* Read-only 4-lane ES-ES viewer: compact table (default) and timeline mode. */
const api = () => window.pywebview.api;
const CORE_LANES = ["en", "lat", "es", "result"];
const LANES = [...CORE_LANES, "ref"];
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
  correction: { status: "idle", progress: {} },
  mux: { status: "idle", pct: 0 },
  reference: { kind: "", label: "", path: "", source: "", cues: 0, error: "" },
  showRef: false,
  refCompare: "result",
  corrPartialRev: 0,
  baseEpisode: null,
  refSeq: 0,
  corrSeq: 0,
  muxSeq: 0,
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
    if (state.episode && state.episode.corrected) {
      showNotice(t("Model changed. Press Correct to re-run with {model} using the new model.", {
        model: modelId,
      }));
    }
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
  const corr = state.correction || { status: "idle" };
  const mux = state.mux || { status: "idle" };
  const runningCorr = corr.status === "running";
  const runningMux = mux.status === "running";
  const ready = corr.status === "ready";
  const hasEpisode = !!state.episode && state.ep >= 0;
  const hasKey = !!(state.provider && state.provider.hasKey);
  const busy = runningCorr || runningMux || state.providerBusy;
  const paygoEnv = !!state.provider && state.provider.allowPaygoSource === "env";
  el("correct").disabled = !hasEpisode || !hasKey || busy;
  el("cancel-correct").hidden = !runningCorr;
  el("provider-panel").classList.toggle("busy", busy);
  el("model-search").disabled = busy;
  el("models-refresh").disabled = busy || state.modelsLoading;
  el("reasoning-effort").disabled = busy;
  el("allow-paygo").disabled = busy || paygoEnv;
  el("api-key-input").disabled = busy;
  el("api-key-save").disabled = busy;
  el("api-key-clear").disabled = busy;
  el("mux").disabled = !hasEpisode || !ready || busy;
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
    if (state.episode && state.episode.corrected) {
      showNotice(t("Reasoning setting changed. Press Correct to re-run with the new setting."));
    }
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

function setCorrectionState(correction) {
  state.correction = correction || { status: "idle", progress: {} };
  updateActionButtons();
}

function fillSources() {
  for (const lane of CORE_LANES) {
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
  fillReferenceSelect();
}

function readSelection() {
  const out = {};
  for (const lane of CORE_LANES) out[lane] = el(`sel-${lane}`).value || "";
  return out;
}

/* ---------- optional reference lane ---------- */
function baseName(path) {
  const text = String(path || "");
  const parts = text.split(/[\\/]/);
  return parts[parts.length - 1] || text;
}

function applyReferencePanelVisibility() {
  const panel = el("panel-ref");
  if (panel) panel.hidden = !state.showRef;
  const toggle = el("show-ref");
  if (toggle) toggle.checked = !!state.showRef;
}

function fillReferenceSelect() {
  const select = el("sel-ref");
  if (!select) return;
  select.innerHTML = "";
  const addOption = (value, text, title) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = text;
    if (title) option.title = title;
    select.appendChild(option);
  };
  addOption("", t("(no reference)"));
  const ref = state.reference || {};
  if (ref.kind === "file" && ref.path) {
    addOption("file:" + ref.path, t("File: {name}", { name: baseName(ref.path) }));
  }
  for (const source of state.sources) {
    addOption(
      source.id,
      source.label,
      `${source.language_code || ""} ${source.codec || ""}`.trim(),
    );
  }
  addOption("__file__", t("Choose file…"));
  let selected = "";
  if (ref.kind === "file" && ref.path) selected = "file:" + ref.path;
  else if (ref.kind === "embedded" && ref.source) selected = ref.source;
  select.value = selected;
  if (select.value !== selected) select.value = "";
  const compare = el("ref-compare");
  if (compare) compare.value = state.refCompare || "result";
}

function isStaleRefRequest(ctx) {
  return state.ep !== ctx.ep || state.seq !== ctx.seq || state.refSeq !== ctx.refSeq;
}

function syncReferenceToBase() {
  if (!state.baseEpisode || !state.episode) return;
  const baseRows = state.baseEpisode.rows || [];
  const rows = state.episode.rows || [];
  if (baseRows.length !== rows.length) return;
  rows.forEach((row, index) => {
    baseRows[index].cells = baseRows[index].cells || {};
    baseRows[index].cells.ref = ((row.cells && row.cells.ref) || []).map(
      cue => ({ ...cue }),
    );
  });
}

function applyReferenceResponse(res) {
  if (!res) return;
  if (res.error) {
    showWarnings([res.error]);
    fillReferenceSelect();
    return;
  }
  if (res.reference) state.reference = res.reference;
  if (res.episode && state.episode) {
    const running = state.correction && state.correction.status === "running";
    if (!running || state.corrPartialRev === 0) {
      state.episode = res.episode;
    } else if ((res.episode.rows || []).length === (state.episode.rows || []).length) {
      res.episode.rows.forEach((row, index) => {
        state.episode.rows[index].cells = state.episode.rows[index].cells || {};
        state.episode.rows[index].cells.ref = ((row.cells && row.cells.ref) || []).map(
          cue => ({ ...cue }),
        );
      });
    }
  } else if (res.episode && !state.episode) {
    state.episode = res.episode;
  }
  state.showRef = !!(state.reference && state.reference.kind);
  syncReferenceToBase();
  fillReferenceSelect();
  applyReferencePanelVisibility();
  if (state.episode) renderEpisode(false);
}

async function onReferenceSourceChange() {
  if (state.ep < 0) return;
  const select = el("sel-ref");
  if (!select) return;
  const value = select.value || "";
  if (value === "__file__") {
    await chooseReferenceFile();
    return;
  }
  if (value.startsWith("file:")) return;
  const ctx = { ep: state.ep, seq: state.seq, refSeq: ++state.refSeq };
  let res;
  try {
    res = await api().ui_set_reference(state.ep, value);
  } catch (e) {
    if (!isStaleRefRequest(ctx)) {
      showWarnings([String(e)]);
      fillReferenceSelect();
    }
    return;
  }
  if (isStaleRefRequest(ctx)) return;
  if (!res || res.error) {
    showWarnings([(res && res.error) || t("Could not load reference.")]);
    fillReferenceSelect();
    return;
  }
  applyReferenceResponse(res);
}

async function chooseReferenceFile() {
  if (state.ep < 0) return;
  const ctx = { ep: state.ep, seq: state.seq, refSeq: ++state.refSeq };
  let res;
  try {
    res = await api().ui_choose_reference_file(ctx.ep);
  } catch (e) {
    if (!isStaleRefRequest(ctx)) {
      showWarnings([String(e)]);
      fillReferenceSelect();
    }
    return;
  }
  if (isStaleRefRequest(ctx)) return;
  if (!res || res.cancelled) {
    fillReferenceSelect();
    return;
  }
  if (res.error) {
    showWarnings([res.error]);
    fillReferenceSelect();
    return;
  }
  applyReferenceResponse(res);
}

function onRefCompareChange() {
  state.refCompare = el("ref-compare").value === "es" ? "es" : "result";
  if (state.episode) renderEpisode(false);
}

function onShowRefChange() {
  state.showRef = el("show-ref").checked;
  applyReferencePanelVisibility();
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

function rowRefChanged(row) {
  const cells = (row && row.cells) || {};
  const refCells = cells.ref || [];
  let compareLane = state.refCompare === "es" ? "es" : "result";
  const showOriginal = el("res-original") && el("res-original").checked;
  if (compareLane === "result" && showOriginal) compareLane = "es";
  const otherCells = cells[compareLane] || [];
  return compareRowText(refCells) !== compareRowText(otherCells);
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
  const groupLanes = { en: [], lat: [], es: [], result: [], ref: [] };
  const rowRefDiff = rowRefChanged(row);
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
        refChanged: rowRefDiff,
        reason: row.reason || null,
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
  const lanes = { en: [], lat: [], es: [], result: [], ref: [] };
  const widths = [];
  const rows = episode.rows || [];
  for (let rowIndex = 0; rowIndex < rows.length; rowIndex++) {
    const row = rows[rowIndex];
    if (onlyChanged && !row.changed) continue;
    const group = buildCompactGroup(row, rowIndex, showOriginal, showTags);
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
  const lanes = { en: [], lat: [], es: [], result: [], ref: [] };
  const rows = episode.rows || [];
  for (let rowIndex = 0; rowIndex < rows.length; rowIndex++) {
    const row = rows[rowIndex];
    if (onlyChanged && !row.changed) continue;
    const rowRefDiff = rowRefChanged(row);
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
          refChanged: rowRefDiff,
          reason: row.reason || null,
          _group: rowIndex,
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
    const nodes = LANES.flatMap(lane => entry[lane] || []);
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
      const present = LANES.filter(lane => (entry[lane] || []).length > 0);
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
      const nodes = LANES.flatMap(lane => entry[lane] || []);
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
  const changed = lane === "result"
    ? stack.cues.some(cue => cue.changed)
    : lane === "ref" && stack.cues.some(cue => cue.refChanged);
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
    if (!guideRegistry.has(group)) {
      guideRegistry.set(group, { en: [], lat: [], es: [], result: [], ref: [] });
    }
    const entry = guideRegistry.get(group);
    if (!entry[lane].includes(div)) entry[lane].push(div);
  }
}

function getHeaderMode() {
  return el("header-mode").value || "fixed";
}

function renderGrids(lanes, template, totalWidth, mode, headerMode) {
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
  for (const lane of LANES) {
    const grid = el(`grid-${lane}`);
    grid.innerHTML = "";
    grid.style.gridTemplateColumns = template;
    const stacks = buildLaneStacks(lanes[lane]);
    if (!stacks.length) {
      const placeholder = document.createElement("div");
      placeholder.className = "lane-empty";
      placeholder.textContent = "—";
      grid.appendChild(placeholder);
      continue;
    }
    for (const stack of stacks) appendCueBox(grid, stack, lane, showTags);
  }
}

function getViewMode() {
  return el("view-mode").value || "compact";
}

function updateModeControls() {
  el("compress-wrap").hidden = getViewMode() !== "timeline";
}

function rawToPlain(raw) {
  return String(raw || "")
    .replace(/\{[^}]*\}/g, "")
    .replace(/\\[Nn]/g, "\n")
    .replace(/\\h/g, " ")
    .replace(/\u00a0/g, " ");
}

function applyCorrectionPartial(partial) {
  if (!state.episode || !partial || !Array.isArray(partial.changes)) return;
  const changes = new Map();
  for (const change of partial.changes) {
    changes.set(Number(change.id), change);
  }
  const rows = state.episode.rows || [];
  for (const row of rows) {
    row.cells = row.cells || {};
    const esCells = row.cells.es || [];
    const resultCells = esCells.map(cue => {
      const change = changes.get(Number(cue.idx));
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
    row.cells.result = resultCells;
    const esText = compareRowText(esCells);
    const resultText = compareRowText(resultCells);
    row.changed = esText !== resultText;
    const reasons = [];
    for (const cell of resultCells) {
      if (cell.changed && cell.reason && !reasons.includes(cell.reason)) {
        reasons.push(cell.reason);
      }
    }
    row.reason = reasons.length ? reasons.join(", ") : null;
  }
  const stats = state.episode.stats || {};
  stats.rows = rows.length;
  stats.changed = rows.filter(row => row.changed).length;
  stats.unchanged = rows.length - stats.changed;
  state.episode.stats = stats;
  state.episode.corrected = false;
  state.episode.partial_changes = changes.size;
}

function formatElapsed(seconds) {
  const total = Math.max(0, Math.floor(Number(seconds) || 0));
  const mins = Math.floor(total / 60);
  const secs = total % 60;
  return `${mins}:${String(secs).padStart(2, "0")}`;
}

function correctionProgressLabel(progress) {
  const p = progress || {};
  const pct = Math.max(0, Math.min(100, Math.round(Number(p.pct) || 0)));
  let text = t("Correcting… {pct}%", { pct });
  if (p.message) text += " · " + p.message;
  const started = Number(p.started_at) || 0;
  if (started > 0) {
    const elapsed = Date.now() / 1000 - started;
    text += ` (${formatElapsed(elapsed)})`;
  }
  return text;
}

function showCorrectionProgress(progress) {
  const pct = Math.max(0, Math.min(100, Math.round(Number((progress || {}).pct) || 0)));
  showBar(correctionProgressLabel(progress), pct);
}

function cloneEpisode(episode) {
  if (!episode) return null;
  try {
    return JSON.parse(JSON.stringify(episode));
  } catch (e) {
    return null;
  }
}

function renderEpisode(resetScroll) {
  const episode = state.episode;
  if (!episode) return;
  const showOriginal = el("res-original").checked;
  const onlyChanged = el("only-changed").checked;
  const mode = getViewMode();
  const stats = episode.stats || { rows: 0, changed: 0 };
  const correctionRunning = !!(state.correction && state.correction.status === "running");
  let statsText = t("{changed} changed of {total} rows", {
    changed: stats.changed || 0,
    total: stats.rows || 0,
  });
  if (episode.result_fallback && !correctionRunning) {
    if (episode.result_fallback_reason === "error") {
      statsText += " | " + t("Result source failed; showing ES original");
    } else {
      statsText += " | " + t("Result = ES original (no result source selected)");
    }
  }
  if (correctionRunning && episode.partial_changes) {
    statsText += " | " + t("Partial result: {changes} changes…", {
      changes: episode.partial_changes,
    });
  }
  if (episode.corrected && episode.correction_stats) {
    const cs = episode.correction_stats;
    const parts = [t("Corrected ({changes} changes)", { changes: cs.changes || 0 })];
    const reasons = Object.entries(cs.reasons || {});
    if (reasons.length) {
      parts.push(reasons.map(([key, value]) => `${key}: ${value}`).join(", "));
    }
    const models = (cs.models && cs.models.length ? cs.models : [cs.model])
      .filter(Boolean);
    if (models.length) parts.push(t("model: {model}", { model: models.join(", ") }));
    statsText += " | " + parts.join(" · ");
    statsText += " | " + t("Result = ES-ES Fixed (corrected)");
  }
  if (showOriginal) statsText += " | " + t("showing ES original in Result");
  el("stats").textContent = statsText;
  showWarnings(episode.warnings || []);
  applyReferencePanelVisibility();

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
  renderGrids(
    layout.lanes, layout.template, layout.totalWidth, mode, getHeaderMode());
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

async function loadEpisode(idx, force) {
  if (idx < 0 || idx >= state.episodes.length) return;
  const seq = ++state.seq;
  clearTimeout(state.timer);
  state.ep = idx;
  state.episode = null;
  state.corrSeq++;
  state.muxSeq++;
  state.correction = { status: "idle", progress: {} };
  state.mux = { status: "idle", pct: 0 };
  state.reference = { kind: "", label: "", path: "", source: "", cues: 0, error: "" };
  state.showRef = false;
  state.corrPartialRev = 0;
  state.baseEpisode = null;
  state.refSeq++;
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
    state.correction = r.correction || { status: "idle", progress: {} };
    state.mux = r.mux || { status: "idle", pct: 0 };
    state.reference = r.reference || { kind: "", label: "", path: "", source: "", cues: 0, error: "" };
    state.showRef = !!(state.reference && state.reference.kind);
    state.corrPartialRev = 0;
    fillReferenceSelect();
    applyReferencePanelVisibility();
    hideBar();
    renderEpisode(true);
    updateActionButtons();
    if (state.correction.status === "running") {
      const seq = ++state.corrSeq;
      if (!state.baseEpisode) state.baseEpisode = cloneEpisode(state.episode);
      state.corrPartialRev = 0;
      showCorrectionProgress(state.correction.progress || {});
      if (state.correction.partial && state.correction.partial.rev !== state.corrPartialRev) {
        state.corrPartialRev = state.correction.partial.rev;
        applyCorrectionPartial(state.correction.partial);
        renderEpisode(false);
      }
      pollCorrection(idx, seq);
    } else if (state.mux.status === "running") {
      const seq = ++state.muxSeq;
      const pct = Math.max(0, Math.min(100, Math.round(Number(state.mux.pct) || 0)));
      showBar(t("Muxing… {pct}%", { pct }), pct);
      pollMux(idx, seq);
    }
  }
}

async function pollCorrection(idx, seq) {
  if (seq !== state.corrSeq || idx !== state.ep) return;
  let r;
  try {
    r = await api().ui_get(idx);
  } catch (e) {
    state.timer = setTimeout(() => pollCorrection(idx, seq), 800);
    return;
  }
  if (seq !== state.corrSeq || idx !== state.ep) return;
  if (!r || (r.status !== "ready" && r.status !== "pending")) {
    hideBar();
    state.correction = { status: "idle", progress: {} };
    updateActionButtons();
    showWarnings([(r && r.error) || t("Could not correct this episode.")]);
    return;
  }
  if (r.status === "pending") {
    state.timer = setTimeout(() => pollCorrection(idx, seq), 400);
    return;
  }
  const correction = r.correction || { status: "idle", progress: {} };
  state.correction = correction;
  if (correction.status === "running") {
    showCorrectionProgress(correction.progress || {});
    if (correction.partial && correction.partial.rev !== state.corrPartialRev) {
      state.corrPartialRev = correction.partial.rev;
      applyCorrectionPartial(correction.partial);
      renderEpisode(false);
    }
    updateActionButtons();
    state.timer = setTimeout(() => pollCorrection(idx, seq), 350);
    return;
  }
  hideBar();
  if (correction.status === "ready") {
    state.episode = r.episode || state.episode;
    if (r.mux) state.mux = r.mux;
    if (r.reference) state.reference = r.reference;
    state.showRef = !!(state.reference && state.reference.kind) || state.showRef;
    fillReferenceSelect();
    applyReferencePanelVisibility();
    state.correction = correction;
    state.baseEpisode = null;
    state.corrPartialRev = 0;
    renderEpisode(false);
    updateActionButtons();
    return;
  }
  const restoreBase = () => {
    if (state.baseEpisode) {
      state.episode = state.baseEpisode;
      state.baseEpisode = null;
      state.corrPartialRev = 0;
      renderEpisode(false);
    }
  };
  if (correction.status === "error") {
    restoreBase();
    updateActionButtons();
    showWarnings([correction.error || t("Correction failed.")]);
    return;
  }
  if (correction.status === "cancelled") {
    restoreBase();
    updateActionButtons();
    showNotice(t("Correction cancelled."));
    return;
  }
  updateActionButtons();
}

async function onCorrectClick() {
  if (state.ep < 0 || !state.episode) return;
  const idx = state.ep;
  const seq = ++state.corrSeq;
  showNotice("");
  el("correct").disabled = true;
  let res;
  try {
    res = await api().ui_correct(idx);
  } catch (e) {
    updateActionButtons();
    showWarnings([String(e)]);
    return;
  }
  if (seq !== state.corrSeq || idx !== state.ep) return;
  if (res && res.error) {
    updateActionButtons();
    showWarnings([res.error]);
    return;
  }
  if (res && res.status === "ready") {
    if (res.correction) setCorrectionState(res.correction);
    return;
  }
  showWarnings([]);
  state.baseEpisode = cloneEpisode(state.episode);
  state.corrPartialRev = 0;
  if (state.episode) state.episode.partial_changes = 0;
  const startedAt = Date.now() / 1000;
  state.correction = {
    status: "running",
    progress: { pct: 0, message: t("Preparing blocks…"), started_at: startedAt },
  };
  updateActionButtons();
  showCorrectionProgress(state.correction.progress);
  pollCorrection(idx, seq);
}

async function onCancelCorrect() {
  if (state.ep < 0) return;
  try {
    await api().ui_cancel_correct(state.ep);
  } catch (e) {
    showWarnings([String(e)]);
  }
}

async function pollMux(idx, seq) {
  if (seq !== state.muxSeq || idx !== state.ep) return;
  let r;
  try {
    r = await api().ui_get(idx);
  } catch (e) {
    state.timer = setTimeout(() => pollMux(idx, seq), 800);
    return;
  }
  if (seq !== state.muxSeq || idx !== state.ep) return;
  if (!r || r.status !== "ready") {
    hideBar();
    state.mux = { status: "idle", pct: 0 };
    updateActionButtons();
    return;
  }
  const mux = r.mux || { status: "idle", pct: 0 };
  state.mux = mux;
  if (mux.status === "running") {
    const pct = Math.max(0, Math.min(100, Math.round(Number(mux.pct) || 0)));
    showBar(t("Muxing… {pct}%", { pct }), pct);
    updateActionButtons();
    state.timer = setTimeout(() => pollMux(idx, seq), 350);
    return;
  }
  hideBar();
  updateActionButtons();
  if (mux.status === "ready") {
    showNotice(
      t("Muxed: {path}", { path: mux.out_path || "" }) + "\n" +
      t("Report: {report}", { report: mux.report_md || mux.report_json || "" }));
    return;
  }
  if (mux.status === "error") {
    showWarnings([mux.error || t("Mux failed.")]);
  }
}

async function onMuxClick() {
  if (state.ep < 0 || !state.episode) return;
  if (!state.correction || state.correction.status !== "ready") return;
  const idx = state.ep;
  showNotice("");
  let picked;
  try {
    picked = await api().ui_choose_folder(idx, t("Choose output folder"));
  } catch (e) {
    showWarnings([String(e)]);
    return;
  }
  if (idx !== state.ep) return;
  if (picked && picked.error) {
    showWarnings([picked.error]);
    return;
  }
  if (!picked || !picked.path) return;
  const seq = ++state.muxSeq;
  let res;
  try {
    res = await api().ui_mux(idx, picked.path);
  } catch (e) {
    showWarnings([String(e)]);
    return;
  }
  if (seq !== state.muxSeq || idx !== state.ep) return;
  if (res && res.error) {
    showWarnings([res.error]);
    return;
  }
  showWarnings([]);
  state.mux = { status: "running", pct: 0 };
  updateActionButtons();
  showBar(t("Muxing… {pct}%", { pct: 0 }), 0);
  pollMux(idx, seq);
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
  applyReferencePanelVisibility();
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

  for (const lane of CORE_LANES) {
    el(`sel-${lane}`).addEventListener("change", onSourceChange);
  }
  el("sel-ref").addEventListener("change", onReferenceSourceChange);
  el("ref-compare").addEventListener("change", onRefCompareChange);
  el("show-ref").addEventListener("change", onShowRefChange);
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
    if (event.key === "Escape" && !el("provider-panel").hidden) {
      setProviderPanel(false);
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
