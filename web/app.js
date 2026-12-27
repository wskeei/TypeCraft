"use strict";

const $ = id => document.getElementById(id);

const INITIAL_SCHEME_NAME = "初始方案";
const PAPER_SIZES_CM = {
  A4: [21.0, 29.7],
  A3: [29.7, 42.0],
  Letter: [21.59, 27.94]
};

const FONT_SIZE_PRESETS = [
  ["", "自定义"],
  ["9", "小五（9pt）"],
  ["10.5", "五号（10.5pt）"],
  ["12", "小四（12pt）"],
  ["14", "四号（14pt）"],
  ["15", "小三（15pt）"],
  ["16", "三号（16pt）"],
  ["18", "小二（18pt）"],
  ["22", "二号（22pt）"],
  ["24", "小一（24pt）"]
];

const MARGIN_PRESETS = {
  normal: { label: "常规页边距", top: 2.54, bottom: 2.54, left: 3.18, right: 3.18 },
  moderate: { label: "适中页边距", top: 2.54, bottom: 2.54, left: 1.91, right: 1.91 },
  narrow: { label: "窄页边距", top: 1.27, bottom: 1.27, left: 1.27, right: 1.27 },
  wide: { label: "宽页边距", top: 2.54, bottom: 2.54, left: 5.08, right: 5.08 }
};

const DEFAULT_MD_CONFIG = {
  version: "1.0.0",
  page: {
    paper: "A4",
    orientation: "portrait",
    margin_top_cm: 2.54,
    margin_bottom_cm: 2.54,
    margin_left_cm: 3.18,
    margin_right_cm: 3.18
  },
  fonts: {
    chinese: "宋体",
    western: "Times New Roman"
  },
  document: {
    heading_style_map: { "1": 3, "2": 4, "3": 5, "4": 6, "5": 6, "6": 6 },
    heading_font_size: 10.5,
    heading_bold: true,
    heading_space_before: 0,
    heading_space_after: 0,
    heading_first_line_indent: 0,
    heading_line_spacing: "1.5",
    heading_line_spacing_pt: 22,
    body_font_size: 10.5,
    body_first_line_indent_chars: 2,
    body_line_spacing: "exactly",
    body_line_spacing_pt: 22,
    body_space_before: 0,
    body_space_after: 0,
    code_font_size: 10.5,
    code_line_spacing_pt: 22
  },
  table: {
    font_size: 10.5,
    header_bold: true,
    top_padding: 0.8,
    bottom_padding: 0.8,
    left_padding: 2.2,
    right_padding: 2.2,
    minimum_column_width_cm: 1.8,
    column_load_exponent: 0.85
  }
};

const DEFAULT_FIG_SETTINGS = {
  line_spacing: 1.5,
  caption_line_spacing: 1.5,
  caption_font: null,
  caption_font_size_pt: null,
  max_width_cm: null,
  max_height_cm: null,
  caption_space_after_pt: 6,
  recursive_images: true,
  figures: {}
};

const FIG_NUMBER_FIELDS = {
  captionSize: "caption_font_size_pt",
  maxWidth: "max_width_cm",
  maxHeight: "max_height_cm",
  captionAfter: "caption_space_after_pt"
};

const STORAGE_KEYS = {
  mdConfig: "typecraft-md-config-v1",
  mdPresets: "typecraft-md-presets-v1",
  mdActivePreset: "typecraft-md-active-preset-v1",
  figSettings: "typecraft-fig-settings-v1",
  recent: "typecraft-recent-v1"
};

const storage = {
  get(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw === null ? fallback : JSON.parse(raw);
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {}
  }
};

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function mergeDeep(base, overrides) {
  const result = clone(base);
  if (!overrides || typeof overrides !== "object") return result;
  for (const [key, value] of Object.entries(overrides)) {
    if (
      value && typeof value === "object" && !Array.isArray(value) &&
      result[key] && typeof result[key] === "object" && !Array.isArray(result[key])
    ) {
      result[key] = mergeDeep(result[key], value);
    } else {
      result[key] = value;
    }
  }
  return result;
}

const state = {
  view: "md",
  busy: false,
  toastTimer: null,

  mdMode: "files",
  mdFiles: [],
  mdConfig: clone(DEFAULT_MD_CONFIG),
  mdPresets: {},
  mdPresetMeta: {},
  mdActivePreset: INITIAL_SCHEME_NAME,
  mdResult: null,

  figSourceFile: null,
  figSourceMdJob: null,
  figImages: [],
  figFolder: "",
  figSettings: clone(DEFAULT_FIG_SETTINGS),
  figReport: null,
  figSelected: 0,
  figUrls: new Map(),

  recent: []
};

function node(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined) el.textContent = text;
  return el;
}

function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  svg.setAttribute("aria-hidden", "true");
  return svg;
}

function formatSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

function showToast(message) {
  const toast = $("toast");
  toast.textContent = message;
  toast.hidden = false;
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    toast.hidden = true;
  }, 2600);
}

function setStatus(text, detail = "全部文件在本机离线处理 · 快捷键 ⌘/Ctrl + Enter", isError = false) {
  $("statusText").textContent = text;
  $("statusDetail").textContent = detail;
  $("statusDot").className = "status-dot" + (state.busy ? " busy" : isError ? " error" : "");
}

function setBusy(value, text) {
  state.busy = value;
  updateButtons();
  if (text) {
    setStatus(text, value ? "请稍候，文件正在本机处理" : "全部文件在本机离线处理");
  } else {
    $("statusDot").classList.toggle("busy", value);
  }
}

async function apiJson(path, data) {
  let response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data)
    });
  } catch {
    throw new Error("无法连接本地服务，请重新双击启动器。");
  }
  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error("本地服务返回异常，请重启工具。");
  }
  if (!response.ok || !result.ok) {
    throw new Error(result.error || "这一步未能完成，请重试。");
  }
  return result;
}

function updateSteps() {
  const step1Done = !!state.mdResult;
  const step2Done = !!state.figReport && state.figReport.errors.length === 0;
  const step3Done = !!state.figReport?.inserted_count;
  [
    ["stepMd", step1Done],
    ["stepCheck", step2Done],
    ["stepGenerate", step3Done]
  ].forEach(([id, done], index) => {
    const el = $(id);
    el.classList.toggle("done", done);
    el.querySelector(".step-dot").textContent = done ? "✓" : String(index + 1);
  });
}

function hasMdInput() {
  return state.mdMode === "files" ? state.mdFiles.length > 0 : $("mdTextarea").value.trim().length > 0;
}

function hasFigDoc() {
  return !!state.figSourceFile || !!state.figSourceMdJob;
}

function updateButtons() {
  $("convertMdButton").disabled = state.busy || !hasMdInput();
  $("convertMdButton").firstChild.textContent = state.busy && state.view === "md" ? "生成中…" : "生成 Word 文档";

  const figFormatInvalid = !$("figFormatError").hidden;
  $("checkButton").disabled = !hasFigDoc() || !state.figImages.length || state.busy || figFormatInvalid;
  $("generateButton").disabled =
    $("checkButton").disabled ||
    !state.figReport ||
    state.figReport.errors.length > 0 ||
    state.figReport.matched_count === 0 ||
    !!state.figReport.inserted_count;
  $("generateButton").firstChild.textContent =
    state.busy && state.view === "fig" ? "处理中…" : state.figReport?.inserted_count ? "已生成" : "生成插图文档";

  [
    "documentCard", "imagesCard", "resetFigSettings", "importFigSettings",
    ...Object.keys(FIG_NUMBER_FIELDS), "captionFont", "lineSpacing", "captionSpacing", "recursiveImages"
  ].forEach(id => { $(id).disabled = state.busy; });
}

function showView(viewName) {
  state.view = viewName;
  $("quickView").hidden = viewName !== "quick";
  $("quickNav").classList.toggle("active", viewName === "quick");
  $("mdView").hidden = viewName !== "md";
  $("figView").hidden = viewName !== "fig";
  $("recentView").hidden = viewName !== "recent";
  $("actionBar").hidden = ["recent", "quick"].includes(viewName);
  $("mdActions").hidden = viewName !== "md";
  $("figActions").hidden = viewName !== "fig";

  $("mdNav").classList.toggle("active", viewName === "md");
  $("figNav").classList.toggle("active", viewName === "fig");
  $("recentNav").classList.toggle("active", viewName === "recent");

  if (viewName === "recent") {
    renderRecent();
  } else if (viewName === "md") {
    setStatus(
      hasMdInput() ? "已准备好 Markdown 内容，可点击右侧按钮生成 Word 文档。" : "导入 .md 文件或粘贴 Markdown，设置版面与方案后即可生成 Word。"
    );
  } else if (viewName === "fig") {
    setStatus(
      hasFigDoc() && state.figImages.length
        ? "文档与图片已就绪，点击“检查匹配”核对编号与尺寸。"
        : hasFigDoc()
          ? "Word 文档已就绪，请选择 PNG 图片文件夹。"
          : "选择已排版的 .docx 文档和 PNG 图片文件夹，开始批量插图。"
    );
  }
  updateButtons();
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function recordRecent(entry) {
  state.recent = [
    entry,
    ...state.recent.filter(item => !(item.job === entry.job && item.kind === entry.kind))
  ].slice(0, 30);
  storage.set(STORAGE_KEYS.recent, state.recent);
}

// ==================== STEP 1: MARKDOWN TO DOCX ====================

function populateSelectOptions() {
  ["headingFontSizePreset", "bodyFontSizePreset", "codeFontSizePreset", "tableFontSizePreset"].forEach(id => {
    const sel = $(id);
    sel.replaceChildren();
    FONT_SIZE_PRESETS.forEach(([val, label]) => {
      const opt = node("option", null, label);
      opt.value = val;
      sel.append(opt);
    });
  });
  for (let level = 1; level <= 6; level += 1) {
    const sel = $(`headingStyle${level}`);
    sel.replaceChildren();
    for (let target = 1; target <= 6; target += 1) {
      const opt = node("option", null, `标题 ${target}`);
      opt.value = String(target);
      sel.append(opt);
    }
  }
}

function syncFontSizePreset(inputId) {
  const preset = $(`${inputId}Preset`);
  const val = String($(inputId).value);
  const matched = [...preset.options].some(opt => opt.value === val);
  preset.value = matched ? val : "";
}

function detectMarginPreset(top, bottom, left, right) {
  const eq = (a, b) => Math.abs(Number(a) - Number(b)) < 0.005;
  for (const [key, m] of Object.entries(MARGIN_PRESETS)) {
    if (eq(top, m.top) && eq(bottom, m.bottom) && eq(left, m.left) && eq(right, m.right)) {
      return key;
    }
  }
  return "custom";
}

function syncMarginTiles(presetKey) {
  document.querySelectorAll("#marginPresetGroup .preset-tile").forEach(tile => {
    tile.classList.toggle("active", tile.dataset.margin === presetKey);
  });
}

function updateSpacingControlStates() {
  $("bodyLineSpacingPt").disabled = $("bodyLineSpacing").value !== "exactly";
  $("headingLineSpacingPt").disabled = $("headingLineSpacing").value !== "exactly";
}

function updatePaperPreview(cfg) {
  const p = cfg.page;
  const d = cfg.document;
  const t = cfg.table;
  const base = PAPER_SIZES_CM[p.paper] || PAPER_SIZES_CM.A4;
  const isLand = p.orientation === "landscape";
  const pageW = isLand ? base[1] : base[0];
  const pageH = isLand ? base[0] : base[1];
  const usableW = Math.max(0, pageW - p.margin_left_cm - p.margin_right_cm);
  const usableH = Math.max(0, pageH - p.margin_top_cm - p.margin_bottom_cm);

  const presetKey = detectMarginPreset(p.margin_top_cm, p.margin_bottom_cm, p.margin_left_cm, p.margin_right_cm);
  const presetLabel = presetKey === "custom" ? "自定义页边距" : MARGIN_PRESETS[presetKey].label;
  $("livePageMeta").textContent =
    `${p.paper} ${isLand ? "横向" : "纵向"} · ${presetLabel} · 版心 ${usableW.toFixed(2)} × ${usableH.toFixed(2)} cm`;

  const sheet = $("paperSheet");
  sheet.classList.toggle("landscape", isLand);

  const clampPct = v => `${Math.max(4, Math.min(38, v)).toFixed(1)}%`;
  const content = $("paperContent");
  content.style.top = clampPct((p.margin_top_cm / pageH) * 100);
  content.style.bottom = clampPct((p.margin_bottom_cm / pageH) * 100);
  content.style.left = clampPct((p.margin_left_cm / pageW) * 100);
  content.style.right = clampPct((p.margin_right_cm / pageW) * 100);
  content.style.fontFamily = `"${cfg.fonts.western}", "${cfg.fonts.chinese}", serif`;

  const pvHeading = $("pvHeading");
  pvHeading.style.fontWeight = d.heading_bold ? "700" : "400";
  pvHeading.style.fontSize = `${Math.max(7.5, Math.min(13, d.heading_font_size * 0.85)).toFixed(1)}px`;

  const pvBody = $("pvBody");
  pvBody.style.fontSize = `${Math.max(6.8, Math.min(11, d.body_font_size * 0.74)).toFixed(1)}px`;
  pvBody.style.textIndent = `${Math.max(0, d.body_first_line_indent_chars)}em`;
  pvBody.style.lineHeight =
    d.body_line_spacing === "single" ? "1.35" : d.body_line_spacing === "1.5" ? "1.75" : `${Math.max(1.2, Math.min(2.3, d.body_line_spacing_pt / 13)).toFixed(2)}`;

  const pvTh = $("pvTable").querySelector(".pv-th");
  if (pvTh) pvTh.style.fontWeight = t.header_bold ? "700" : "400";
}

function renderMdConfig(config) {
  state.mdConfig = mergeDeep(DEFAULT_MD_CONFIG, config);
  const c = state.mdConfig;
  const p = c.page;
  const d = c.document;
  const t = c.table;

  $("pagePaper").value = p.paper;
  $("pageOrientation").value = p.orientation;
  $("marginTop").value = p.margin_top_cm;
  $("marginBottom").value = p.margin_bottom_cm;
  $("marginLeft").value = p.margin_left_cm;
  $("marginRight").value = p.margin_right_cm;
  syncMarginTiles(detectMarginPreset(p.margin_top_cm, p.margin_bottom_cm, p.margin_left_cm, p.margin_right_cm));

  $("chineseFont").value = c.fonts.chinese;
  $("westernFont").value = c.fonts.western;
  $("headingFontSize").value = d.heading_font_size;
  $("bodyFontSize").value = d.body_font_size;
  $("codeFontSize").value = d.code_font_size;
  $("tableFontSize").value = t.font_size;
  ["headingFontSize", "bodyFontSize", "codeFontSize", "tableFontSize"].forEach(syncFontSizePreset);

  $("bodyIndent").value = d.body_first_line_indent_chars;
  $("bodyLineSpacing").value = d.body_line_spacing;
  $("bodyLineSpacingPt").value = d.body_line_spacing_pt;
  $("codeLineSpacingPt").value = d.code_line_spacing_pt;
  $("headingLineSpacing").value = d.heading_line_spacing;
  $("headingLineSpacingPt").value = d.heading_line_spacing_pt;
  $("headingFirstIndent").value = d.heading_first_line_indent;
  $("headingBold").checked = !!d.heading_bold;
  $("headingSpaceBefore").value = d.heading_space_before;
  $("headingSpaceAfter").value = d.heading_space_after;
  $("bodySpaceBefore").value = d.body_space_before;
  $("bodySpaceAfter").value = d.body_space_after;

  for (let level = 1; level <= 6; level += 1) {
    $(`headingStyle${level}`).value = String(d.heading_style_map[String(level)] ?? 6);
  }

  $("tableHeaderBold").checked = !!t.header_bold;
  $("tableMinWidth").value = t.minimum_column_width_cm;
  $("tableWidthExponent").value = t.column_load_exponent;
  $("tableTopPadding").value = t.top_padding;
  $("tableBottomPadding").value = t.bottom_padding;
  $("tableLeftPadding").value = t.left_padding;
  $("tableRightPadding").value = t.right_padding;

  updateSpacingControlStates();
  updatePaperPreview(c);
}

function readNum(id, fallback) {
  const v = Number($(id).value);
  return Number.isFinite(v) ? v : fallback;
}

function readMdConfigFromForm() {
  const c = clone(state.mdConfig);
  c.page = {
    paper: $("pagePaper").value,
    orientation: $("pageOrientation").value,
    margin_top_cm: readNum("marginTop", 2.54),
    margin_bottom_cm: readNum("marginBottom", 2.54),
    margin_left_cm: readNum("marginLeft", 3.18),
    margin_right_cm: readNum("marginRight", 3.18)
  };
  c.fonts = {
    chinese: $("chineseFont").value.trim() || "宋体",
    western: $("westernFont").value.trim() || "Times New Roman"
  };
  const hMap = {};
  for (let level = 1; level <= 6; level += 1) {
    hMap[String(level)] = Number($(`headingStyle${level}`).value) || 6;
  }
  c.document = {
    heading_style_map: hMap,
    heading_font_size: readNum("headingFontSize", 10.5),
    heading_bold: $("headingBold").checked,
    heading_space_before: readNum("headingSpaceBefore", 0),
    heading_space_after: readNum("headingSpaceAfter", 0),
    heading_first_line_indent: readNum("headingFirstIndent", 0),
    heading_line_spacing: $("headingLineSpacing").value,
    heading_line_spacing_pt: readNum("headingLineSpacingPt", 22),
    body_font_size: readNum("bodyFontSize", 10.5),
    body_first_line_indent_chars: readNum("bodyIndent", 2),
    body_line_spacing: $("bodyLineSpacing").value,
    body_line_spacing_pt: readNum("bodyLineSpacingPt", 22),
    body_space_before: readNum("bodySpaceBefore", 0),
    body_space_after: readNum("bodySpaceAfter", 0),
    code_font_size: readNum("codeFontSize", 10.5),
    code_line_spacing_pt: readNum("codeLineSpacingPt", 22)
  };
  c.table = {
    font_size: readNum("tableFontSize", 10.5),
    header_bold: $("tableHeaderBold").checked,
    top_padding: readNum("tableTopPadding", 0.8),
    bottom_padding: readNum("tableBottomPadding", 0.8),
    left_padding: readNum("tableLeftPadding", 2.2),
    right_padding: readNum("tableRightPadding", 2.2),
    minimum_column_width_cm: readNum("tableMinWidth", 1.8),
    column_load_exponent: readNum("tableWidthExponent", 0.85)
  };
  state.mdConfig = c;
  storage.set(STORAGE_KEYS.mdConfig, c);
  updatePaperPreview(c);
  return c;
}

function refreshMdPresets(selectedName) {
  const select = $("mdPresetSelect");
  select.replaceChildren();
  const baseOpt = node("option", null, `方案：${INITIAL_SCHEME_NAME}`);
  baseOpt.value = "";
  select.append(baseOpt);

  const names = Object.keys(state.mdPresets).sort((a, b) => a.localeCompare(b, "zh-CN"));
  names.forEach(name => {
    const meta = state.mdPresetMeta[name];
    const tag = meta?.source === "builtin" ? "（内置）" : "";
    const opt = node("option", null, `方案：${name}${tag}`);
    opt.value = name;
    select.append(opt);
  });

  const active = selectedName && names.includes(selectedName) ? selectedName : "";
  select.value = active;
  $("mdCurrentScheme").textContent = active || INITIAL_SCHEME_NAME;
  const activeMeta = active ? state.mdPresetMeta[active] : null;
  $("mdDeletePresetBtn").hidden = !active || activeMeta?.source === "builtin";
}

async function syncPresetsFromServer() {
  try {
    const resp = await fetch("api/presets");
    if (!resp.ok) return;
    const data = await resp.json();
    if (!data.ok || !Array.isArray(data.presets)) return;
    const preferred = storage.get("quickPreset", data.quick_default);
    $("quickPreset").replaceChildren(...data.presets.map(item =>
      new Option(item.name + " · " + (item.description || "自定义"), item.name)));
    $("quickPreset").value = data.presets.some(p => p.name === preferred) ? preferred : "standard";
    const serverNames = new Set();
    const mergedPresets = {};
    const mergedMeta = {};
    for (const item of data.presets) {
      if (item.name === "default" && item.source === "builtin") continue;
      serverNames.add(item.name);
      mergedPresets[item.name] = item.config;
      mergedMeta[item.name] = { source: item.source, description: item.description || "" };
    }
    // Migrate legacy browser-only presets to disk so CLI can use them too.
    for (const [name, cfg] of Object.entries(state.mdPresets)) {
      if (!serverNames.has(name)) {
        mergedPresets[name] = cfg;
        mergedMeta[name] = { source: "user", description: "从浏览器工作台同步" };
        apiJson("api/presets/save", { name, config: cfg, overwrite: true }).catch(() => {});
      }
    }
    state.mdPresets = mergedPresets;
    state.mdPresetMeta = mergedMeta;
    storage.set(STORAGE_KEYS.mdPresets, state.mdPresets);
    refreshMdPresets(state.mdActivePreset);
  } catch {
    // Offline fallback uses localStorage cache silently.
  }
}

function setInspectorTab(tabKey) {
  document.querySelectorAll(".itab").forEach(btn => {
    const active = btn.dataset.itab === tabKey;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  ["page", "font", "typo", "table"].forEach(key => {
    $(`pane-${key}`).hidden = key !== tabKey;
  });
}

function setMdMode(mode) {
  state.mdMode = mode;
  $("mdTabFiles").classList.toggle("active", mode === "files");
  $("mdTabPaste").classList.toggle("active", mode === "paste");
  $("mdTabFiles").setAttribute("aria-selected", String(mode === "files"));
  $("mdTabPaste").setAttribute("aria-selected", String(mode === "paste"));
  $("mdFilesPane").hidden = mode !== "files";
  $("mdPastePane").hidden = mode !== "paste";
  updateButtons();
}

function renderMdFileList() {
  const wrap = $("mdFileListWrap");
  const list = $("mdFileList");
  list.replaceChildren();
  wrap.hidden = state.mdFiles.length === 0;
  if (!state.mdFiles.length) {
    $("mdDropTitle").textContent = "点击选择或拖入 Markdown 文件";
    $("mdDropHint").textContent = "支持多章节 .md 文件同时拖入，按顺序合并输出为同一份文档";
    updateButtons();
    return;
  }
  const totalBytes = state.mdFiles.reduce((sum, f) => sum + f.size, 0);
  $("mdDropTitle").textContent = `已选择 ${state.mdFiles.length} 个 Markdown 文件`;
  $("mdDropHint").textContent = `总计 ${formatSize(totalBytes)} · 点击或继续拖入可追加章节`;
  $("mdFileSummary").textContent = `合并顺序（共 ${state.mdFiles.length} 个文件）`;

  if (!$("mdOutputName").value.trim()) {
    const firstStem = state.mdFiles[0].name.replace(/\.(md|markdown|txt)$/i, "");
    $("mdOutputName").value = `${firstStem}.docx`;
  }

  state.mdFiles.forEach((file, idx) => {
    const li = node("li", "md-file-item");
    li.append(
      node("span", "md-file-idx", String(idx + 1)),
      node("span", "md-file-name", file.name),
      node("span", "md-file-size", formatSize(file.size))
    );
    const ops = node("div", "md-file-ops");
    const up = node("button", "icon-btn", "↑");
    up.type = "button";
    up.title = "上移";
    up.disabled = idx === 0;
    up.addEventListener("click", () => {
      [state.mdFiles[idx - 1], state.mdFiles[idx]] = [state.mdFiles[idx], state.mdFiles[idx - 1]];
      renderMdFileList();
    });
    const down = node("button", "icon-btn", "↓");
    down.type = "button";
    down.title = "下移";
    down.disabled = idx === state.mdFiles.length - 1;
    down.addEventListener("click", () => {
      [state.mdFiles[idx + 1], state.mdFiles[idx]] = [state.mdFiles[idx], state.mdFiles[idx + 1]];
      renderMdFileList();
    });
    const del = node("button", "icon-btn danger", "×");
    del.type = "button";
    del.title = "移除";
    del.addEventListener("click", () => {
      state.mdFiles.splice(idx, 1);
      renderMdFileList();
    });
    ops.append(up, down, del);
    li.append(ops);
    list.append(li);
  });
  updateButtons();
}

async function addMdFiles(fileList) {
  const accepted = [...fileList].filter(f => /\.(md|markdown|txt)$/i.test(f.name));
  if (!accepted.length) {
    showMdError("请选择 .md / .markdown / .txt 文件。");
    return;
  }
  clearMdError();
  for (const file of accepted) {
    const content = await file.text();
    state.mdFiles.push({ name: file.name, size: file.size, content });
  }
  setMdMode("files");
  renderMdFileList();
  setStatus(`已载入 ${state.mdFiles.length} 个 Markdown 文件，可以点击右侧按钮生成 Word。`);
}

function showMdError(message) {
  $("mdErrorMessage").textContent = message;
  $("mdErrorBox").hidden = false;
  setStatus("排版生成未完成，请查看上方提示。", "修正参数或输入内容后重试", true);
}

function clearMdError() {
  $("mdErrorBox").hidden = true;
}

async function convertMarkdown() {
  if ($("convertMdButton").disabled) return;
  clearMdError();
  const config = readMdConfigFromForm();
  const documents =
    state.mdMode === "files"
      ? state.mdFiles.map(f => ({ name: f.name, content: f.content }))
      : [{ name: $("mdOutputName").value.trim() || "排版文档.md", content: $("mdTextarea").value }];

  setBusy(true, "正在清洗 Markdown 并生成 Word 文档…");
  try {
    const result = await apiJson("api/markdown/convert", {
      documents,
      output_name: $("mdOutputName").value.trim() || undefined,
      config
    });
    state.mdResult = result;
    const s = result.stats;
    $("mdOutputDisplay").textContent = `${result.output_name}（${formatSize(result.size_bytes)}）`;
    $("mdStatsDisplay").textContent =
      `共 ${s.block_count} 个内容块（标题 ${s.heading_count} · 正文 ${s.paragraph_count} · 代码 ${s.code_count} · 表格 ${s.table_count}）` +
      (s.figure_marker_count ? ` · 检测到 ${s.figure_marker_count} 处插图定位符，可直接继续插图` : " · 未检测到插图定位符");
    $("mdDownloadDocx").href = `api/markdown/result/${encodeURIComponent(result.job_id)}/docx`;
    $("mdSuccessBox").hidden = false;

    recordRecent({
      kind: "md",
      name: result.output_name,
      detail: `${s.block_count} 个内容块 · ${s.table_count} 个表格` + (s.figure_marker_count ? ` · ${s.figure_marker_count} 处插图标记` : ""),
      date: Date.now(),
      job: result.job_id,
      session: location.pathname
    });

    showToast("Word 文档已生成");
    setStatus("Word 文档已生成，可直接下载或一键进入“批量插图”。");
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (exc) {
    showMdError(exc.message);
  } finally {
    setBusy(false);
    updateSteps();
  }
}

function sendStep1ToFigures() {
  if (!state.mdResult) return;
  state.figSourceFile = null;
  state.figSourceMdJob = {
    job_id: state.mdResult.job_id,
    name: state.mdResult.output_name,
    size: state.mdResult.size_bytes
  };
  $("documentCard").classList.add("linked");
  $("documentCard").classList.remove("ready");
  $("documentBadge").textContent = "来自第一步";
  $("documentName").textContent = state.mdResult.output_name;
  $("documentName").title = state.mdResult.output_name;
  $("documentHint").textContent = `${formatSize(state.mdResult.size_bytes)} · 已自动带入，点击可更换本地 .docx`;
  invalidateFigures();
  showView("fig");
  showToast("已将刚生成的 Word 送入批量插图");
}

// ==================== STEP 2: BATCH FIGURE INSERTION ====================

function showFigError(message) {
  $("figErrorMessage").textContent = message;
  $("figErrorBox").hidden = false;
  setStatus("请查看提示，修正后重新检查。", "原文档不会被修改", true);
}

function clearFigError() {
  $("figErrorBox").hidden = true;
}

function invalidateFigures() {
  state.figReport = null;
  $("figSuccessBox").hidden = true;
  $("matchPanel").hidden = true;
  $("reportIssues").hidden = true;
  $("counters").hidden = true;
  $("emptyState").hidden = false;
  clearFigError();
  updateSteps();
  updateButtons();
}

function setLocalDocx(file) {
  if (state.busy || !file) return;
  if (!/\.docx$/i.test(file.name)) {
    showFigError("请选择 .docx 文档。");
    return;
  }
  state.figSourceMdJob = null;
  state.figSourceFile = file;
  $("documentCard").classList.remove("linked");
  $("documentCard").classList.add("ready");
  $("documentBadge").textContent = "已选择";
  $("documentName").textContent = file.name;
  $("documentName").title = file.name;
  $("documentHint").textContent = `${formatSize(file.size)} · 原文档保留，点击可更换`;
  invalidateFigures();
  setStatus(
    state.figImages.length ? "文档和图片已就绪，点击“检查匹配”。" : "Word 文档已选定，请继续选择 PNG 图片文件夹。"
  );
}

function setImages(items, folder) {
  if (state.busy) return;
  state.figUrls.forEach(url => URL.revokeObjectURL(url));
  state.figUrls.clear();
  state.figImages = items.filter(item => /\.png$/i.test(item.file.name));
  state.figFolder = folder || "已选图片";
  state.figImages.forEach(item => state.figUrls.set(item.path, URL.createObjectURL(item.file)));
  $("imagesCard").classList.toggle("ready", state.figImages.length > 0);
  $("imagesBadge").textContent = state.figImages.length ? `${state.figImages.length} 张 PNG` : "无 PNG";
  $("imagesName").textContent = state.figFolder;
  $("imagesHint").textContent =
    `${state.figImages.length} 张 PNG · ${formatSize(state.figImages.reduce((s, item) => s + item.file.size, 0))} · 点击可更换`;
  invalidateFigures();
  if (!state.figImages.length) {
    showFigError("这个文件夹没有 PNG 图片，请换一个文件夹。");
  } else if (hasFigDoc()) {
    setStatus("文档和图片已就绪，点击“检查匹配”核对编号与尺寸。");
  }
}

function selectOption(id, value) {
  const select = $(id);
  if (![...select.options].some(option => Number(option.value) === value)) {
    const option = node("option", null, `${value} 倍`);
    option.value = value;
    select.append(option);
  }
  select.value = value;
}

function applyFigSettings(settings) {
  state.figSettings = { ...DEFAULT_FIG_SETTINGS, ...settings };
  selectOption("lineSpacing", state.figSettings.line_spacing);
  selectOption("captionSpacing", state.figSettings.caption_line_spacing);
  $("captionFont").value = state.figSettings.caption_font || "";
  Object.entries(FIG_NUMBER_FIELDS).forEach(([id, key]) => {
    $(id).value = state.figSettings[key] ?? "";
    $(id).classList.remove("invalid");
  });
  $("recursiveImages").checked = state.figSettings.recursive_images;
  const overrideCount = Object.keys(state.figSettings.figures || {}).length;
  $("overrideHint").textContent = overrideCount ? `${overrideCount} 张图片使用单独尺寸` : "";
  $("figFormatError").hidden = true;
  $("figFormatSummary").textContent = `嵌入式 · 居中 · ${state.figSettings.line_spacing} 倍行距 · 等比例缩放`;
  storage.set(STORAGE_KEYS.figSettings, state.figSettings);
  updateButtons();
}

function changedFigSettings() {
  invalidateFigures();
  let invalid = false;
  const settings = {
    ...state.figSettings,
    line_spacing: Number($("lineSpacing").value),
    caption_line_spacing: Number($("captionSpacing").value),
    caption_font: $("captionFont").value.trim() || null,
    recursive_images: $("recursiveImages").checked
  };
  Object.entries(FIG_NUMBER_FIELDS).forEach(([id, key]) => {
    const input = $(id);
    const empty = input.value === "";
    const value = input.valueAsNumber;
    const bad =
      input.validity.badInput ||
      (!empty && (!Number.isFinite(value) || (id === "captionAfter" ? value < 0 : value <= 0))) ||
      (id === "captionAfter" && empty);
    input.classList.toggle("invalid", bad);
    invalid = invalid || bad;
    settings[key] = empty ? null : value;
  });
  $("figFormatError").hidden = !invalid;
  $("figFormatError").textContent = "尺寸和字号请填写正数或留空；图名段后间距请填写 0 或正数。";
  if (!invalid) {
    state.figSettings = settings;
    storage.set(STORAGE_KEYS.figSettings, settings);
    $("figFormatSummary").textContent = `嵌入式 · 居中 · ${settings.line_spacing} 倍行距 · 等比例缩放`;
  }
  updateButtons();
}

function uploadFigureCheck(form) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "api/figures/check");
    xhr.responseType = "json";
    xhr.timeout = 600000;
    xhr.upload.onprogress = event => {
      if (event.lengthComputable) {
        setStatus(`正在读取文件… ${Math.round((event.loaded / event.total) * 100)}%`, "传输仅在本机进行");
      }
    };
    xhr.upload.onload = () => setStatus("正在核对正文定位符与 PNG 图片…", "检查编号、图名、CRC 校验与插入尺寸");
    xhr.onload = () => {
      if (xhr.status === 200 && xhr.response?.ok) resolve(xhr.response);
      else reject(new Error(xhr.response?.error || "文件检查未完成，请重试。"));
    };
    xhr.onerror = () => reject(new Error("本地服务连接中断，请重新双击启动器。"));
    xhr.ontimeout = () => reject(new Error("本次处理时间过长，请减少文件量后重试。"));
    xhr.send(form);
  });
}

async function checkFigures() {
  if ($("checkButton").disabled) return;
  const docSize = state.figSourceFile ? state.figSourceFile.size : (state.figSourceMdJob?.size || 0);
  const total = docSize + state.figImages.reduce((sum, item) => sum + item.file.size, 0);
  if (total > 256 * 1024 * 1024) {
    showFigError("单次文档与 PNG 图片总量不能超过 256 MB，请减少图片数量后重试。");
    return;
  }
  invalidateFigures();
  setBusy(true, "正在读取文档和图片…");
  try {
    const form = new FormData();
    if (state.figSourceFile) {
      form.append("document", state.figSourceFile, state.figSourceFile.name);
    } else if (state.figSourceMdJob) {
      form.append("source_md_job_id", state.figSourceMdJob.job_id);
    }
    form.append("settings", JSON.stringify(state.figSettings));
    form.append("manifest", JSON.stringify(state.figImages.map(item => item.path)));
    state.figImages.forEach((item, i) => form.append(`image_${i}`, item.file, `image_${i}.png`));
    const result = await uploadFigureCheck(form);
    state.figReport = result.report;
    renderFigureReport();
    setStatus(
      state.figReport.errors.length
        ? `发现 ${state.figReport.errors.length} 个问题，请修正后重新检查。`
        : `${state.figReport.matched_count} 处匹配通过，可以生成插图文档。`,
      state.figReport.errors.length ? "缺图或名称不一致时，会整体停止插入" : "点击清单或按 ↑/↓ 键浏览预览与尺寸",
      state.figReport.errors.length > 0
    );
  } catch (exc) {
    showFigError(exc.message);
  } finally {
    setBusy(false);
    updateSteps();
  }
}

function renderFigureReport() {
  const report = state.figReport;
  $("emptyState").hidden = true;
  $("counters").hidden = false;
  $("markerCount").textContent = report.marker_count;
  $("pngCount").textContent = report.png_count;
  $("matchCount").textContent = report.matched_count;

  $("reportIssues").hidden = false;
  $("checkErrors").replaceChildren();
  $("checkErrors").hidden = !report.errors.length;
  if (report.errors.length) {
    $("checkErrors").append(node("h3", null, `${report.errors.length} 个问题需要处理`));
    const list = node("ul");
    report.errors.forEach(text => list.append(node("li", null, text)));
    $("checkErrors").append(list);
  }
  $("warningDetails").hidden = !report.warnings.length;
  $("warningTitle").textContent = `${report.warnings.length} 条提示`;
  $("warningList").replaceChildren();
  report.warnings.forEach(text => $("warningList").append(node("li", null, text)));

  $("figureList").replaceChildren();
  $("matchPanel").hidden = !report.figures.length;
  report.figures.forEach((figure, i) => {
    const button = node("button", "figure-row");
    button.type = "button";
    button.setAttribute("aria-label", `${figure.number} ${figure.title}`);
    const image = node("img", "figure-thumb");
    image.src = state.figUrls.get(figure.image_relative) || "";
    image.alt = "";
    image.loading = "lazy";
    const copy = node("span", "figure-copy");
    const title = `${figure.number}  ${figure.title}`;
    const heading = node("strong", null, title);
    heading.title = title;
    copy.append(heading, node("small", null, `${figure.width_cm.toFixed(2)} × ${figure.height_cm.toFixed(2)} cm`));
    const tick = node("span", "row-check");
    tick.append(icon("check"));
    button.append(image, copy, tick);
    button.addEventListener("click", () => selectFigure(i));
    $("figureList").append(button);
  });
  if (report.figures.length) selectFigure(0);
}

function selectFigure(index) {
  if (!state.figReport?.figures?.length) return;
  const clamped = Math.max(0, Math.min(state.figReport.figures.length - 1, index));
  state.figSelected = clamped;
  const figure = state.figReport.figures[clamped];
  [...$("figureList").children].forEach((el, i) => {
    const active = i === clamped;
    el.classList.toggle("selected", active);
    el.setAttribute("aria-pressed", active ? "true" : "false");
    if (active) el.scrollIntoView({ block: "nearest" });
  });
  $("previewImage").src = state.figUrls.get(figure.image_relative) || "";
  $("previewTitle").textContent = `${figure.number} ${figure.title}`;
  $("previewSize").textContent = `插入尺寸 ${figure.width_cm.toFixed(2)} × ${figure.height_cm.toFixed(2)} cm · 等比例缩放不压缩`;
}

async function generateFigures() {
  if ($("generateButton").disabled) return;
  clearFigError();
  setBusy(true, "正在定点嵌入图片并校验原文档字节…");
  try {
    const result = await apiJson("api/figures/generate", { job_id: state.figReport.job_id });
    state.figReport = result.report;
    $("figOutputName").textContent = state.figReport.output_name;
    $("figVerificationText").textContent =
      `已插入 ${state.figReport.inserted_count} 处图片 · ${state.figReport.verification.non_target_paragraphs_byte_identical} 个非插图段落逐字节一致`;
    $("downloadFigDocx").href = `api/figures/result/${encodeURIComponent(state.figReport.job_id)}/docx`;
    $("downloadFigZip").href = `api/figures/result/${encodeURIComponent(state.figReport.job_id)}/zip`;
    $("figSuccessBox").hidden = false;
    showToast("成品插图文档已生成");
    setStatus("插图文档已生成，请下载并用 WPS / Word 检查。", "图片嵌入后分页会顺延，请更新目录");

    recordRecent({
      kind: "fig",
      name: state.figReport.output_name,
      detail: `已插入 ${state.figReport.inserted_count} 处图片`,
      date: Date.now(),
      job: state.figReport.job_id,
      session: location.pathname
    });
    $("figSuccessBox").scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (exc) {
    showFigError(exc.message);
  } finally {
    setBusy(false);
    updateSteps();
  }
}

// ==================== RECENT VIEW ====================

function renderRecent() {
  const list = $("recentList");
  list.replaceChildren();
  if (!state.recent.length) {
    const empty = node("div", "empty-state");
    empty.append(
      node("h3", null, "生成第一份文档后，它会出现在这里。"),
      node("p", null, "下载的文件保存在浏览器的下载目录中。")
    );
    list.append(empty);
    return;
  }
  state.recent.forEach(item => {
    const card = node("article", "recent-card");
    const copy = node("div");
    const heading = node("strong");
    heading.append(
      node("span", "kind-pill", item.kind === "md" ? "Markdown 排版" : "批量插图"),
      document.createTextNode(item.name)
    );
    copy.append(
      heading,
      node("p", null, `${new Date(item.date).toLocaleString("zh-CN", { dateStyle: "medium", timeStyle: "short" })} · ${item.detail}`)
    );
    card.append(icon(item.kind === "md" ? "markdown" : "document"), copy);
    if (item.session === location.pathname) {
      const link = node("a", "button secondary", "重新下载");
      link.href =
        item.kind === "md"
          ? `api/markdown/result/${encodeURIComponent(item.job)}/docx`
          : `api/figures/result/${encodeURIComponent(item.job)}/docx`;
      card.append(link);
    } else {
      card.append(node("span", "expired", "请查看下载目录"));
    }
    list.append(card);
  });
}

// ==================== DRAG & DROP HELPERS ====================

async function readEntries(entry, prefix = "") {
  if (entry.isFile) {
    const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
    return [{ file, path: prefix + file.name }];
  }
  if (entry.isDirectory) {
    const reader = entry.createReader();
    const files = [];
    while (true) {
      const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
      if (!batch.length) break;
      for (const child of batch) {
        files.push(...await readEntries(child, prefix + entry.name + "/"));
      }
    }
    return files;
  }
  return [];
}

function bindDropHighlight(el) {
  ["dragenter", "dragover"].forEach(type => {
    el.addEventListener(type, event => {
      event.preventDefault();
      if (!state.busy) el.classList.add("targeted");
    });
  });
  el.addEventListener("dragleave", () => el.classList.remove("targeted"));
}

// ==================== INIT & EVENT BINDING ====================

async function confirmSavePreset() {
  const name = $("mdPresetName").value.trim();
  if (!name) {
    showToast("请先输入方案名称");
    $("mdPresetName").focus();
    return;
  }
  const cfg = readMdConfigFromForm();
  try {
    const saved = await apiJson("api/presets/save", { name, config: cfg, overwrite: true });
    state.mdPresets[name] = clone(saved.config || cfg);
    state.mdPresetMeta[name] = { source: "user", description: "" };
  } catch (exc) {
    showMdError(exc.message);
    return;
  }
  state.mdActivePreset = name;
  storage.set(STORAGE_KEYS.mdPresets, state.mdPresets);
  storage.set(STORAGE_KEYS.mdActivePreset, name);
  $("mdPresetName").value = "";
  $("savePresetDialog").close();
  refreshMdPresets(name);
  showToast(`已保存方案“${name}”（Web 与 CLI 共用）`);
}

function bindEvents() {
  // Navigation
  $("mdNav").addEventListener("click", () => showView("md"));
  $("figNav").addEventListener("click", () => showView("fig"));
  $("recentNav").addEventListener("click", () => showView("recent"));
  $("helpButton").addEventListener("click", () => $("helpDialog").showModal());
  document.querySelectorAll("[data-close]").forEach(btn =>
    btn.addEventListener("click", () => $(btn.dataset.close).close())
  );
  $("zoomButton").addEventListener("click", () => {
    $("zoomTitle").textContent = $("previewTitle").textContent;
    $("zoomImage").src = $("previewImage").src;
    $("zoomDialog").showModal();
  });

  // Inspector tabs
  document.querySelectorAll(".itab").forEach(btn => {
    btn.addEventListener("click", () => setInspectorTab(btn.dataset.itab));
  });

  // Step 1: Source input
  $("mdTabFiles").addEventListener("click", () => setMdMode("files"));
  $("mdTabPaste").addEventListener("click", () => setMdMode("paste"));
  $("mdDropZone").addEventListener("click", () => $("mdFilesInput").click());
  $("mdAddMoreBtn").addEventListener("click", () => $("mdFilesInput").click());
  $("mdFilesInput").addEventListener("change", event => {
    addMdFiles(event.target.files);
    event.target.value = "";
  });
  bindDropHighlight($("mdDropZone"));
  $("mdDropZone").addEventListener("drop", async event => {
    event.preventDefault();
    $("mdDropZone").classList.remove("targeted");
    if (state.busy) return;
    await addMdFiles(event.dataTransfer.files);
  });
  $("mdSortNameBtn").addEventListener("click", () => {
    state.mdFiles.sort((a, b) => a.name.localeCompare(b.name, "zh-CN", { numeric: true }));
    renderMdFileList();
    showToast("已按文件名排序");
  });
  $("mdClearFilesBtn").addEventListener("click", () => {
    state.mdFiles = [];
    renderMdFileList();
  });

  $("mdTextarea").addEventListener("input", () => {
    const val = $("mdTextarea").value;
    const lines = val ? val.split(/\r?\n/).length : 0;
    $("mdTextCounter").textContent = `${val.length} 字 · ${lines} 行`;
    updateButtons();
  });
  $("mdClearTextBtn").addEventListener("click", () => {
    $("mdTextarea").value = "";
    $("mdTextCounter").textContent = "0 字 · 0 行";
    updateButtons();
  });

  // Margin preset tiles & numeric inputs
  document.querySelectorAll("#marginPresetGroup .preset-tile").forEach(tile => {
    tile.addEventListener("click", () => {
      const preset = MARGIN_PRESETS[tile.dataset.margin];
      if (!preset) return;
      $("marginTop").value = preset.top;
      $("marginBottom").value = preset.bottom;
      $("marginLeft").value = preset.left;
      $("marginRight").value = preset.right;
      syncMarginTiles(tile.dataset.margin);
      readMdConfigFromForm();
    });
  });
  ["marginTop", "marginBottom", "marginLeft", "marginRight"].forEach(id => {
    $(id).addEventListener("input", () => {
      syncMarginTiles(
        detectMarginPreset($("marginTop").value, $("marginBottom").value, $("marginLeft").value, $("marginRight").value)
      );
      readMdConfigFromForm();
    });
  });

  // Font size presets
  ["headingFontSize", "bodyFontSize", "codeFontSize", "tableFontSize"].forEach(id => {
    $(`${id}Preset`).addEventListener("change", () => {
      const val = $(`${id}Preset`).value;
      if (val !== "") {
        $(id).value = val;
        readMdConfigFromForm();
      }
    });
    $(id).addEventListener("input", () => {
      syncFontSizePreset(id);
      readMdConfigFromForm();
    });
  });

  // Line spacing mode disables fixed pt
  ["bodyLineSpacing", "headingLineSpacing"].forEach(id => {
    $(id).addEventListener("change", () => {
      updateSpacingControlStates();
      readMdConfigFromForm();
    });
  });

  // General config inputs
  [
    "pagePaper", "pageOrientation", "chineseFont", "westernFont",
    "bodyIndent", "bodyLineSpacingPt", "codeLineSpacingPt", "headingLineSpacingPt",
    "headingFirstIndent", "headingBold", "headingSpaceBefore", "headingSpaceAfter",
    "bodySpaceBefore", "bodySpaceAfter",
    "headingStyle1", "headingStyle2", "headingStyle3", "headingStyle4", "headingStyle5", "headingStyle6",
    "tableHeaderBold", "tableMinWidth", "tableWidthExponent",
    "tableTopPadding", "tableBottomPadding", "tableLeftPadding", "tableRightPadding"
  ].forEach(id => {
    $(id).addEventListener("input", readMdConfigFromForm);
    $(id).addEventListener("change", readMdConfigFromForm);
  });

  // Scheme switcher & modal
  $("mdPresetSelect").addEventListener("change", () => {
    const name = $("mdPresetSelect").value;
    if (!name) {
      state.mdActivePreset = INITIAL_SCHEME_NAME;
      storage.set(STORAGE_KEYS.mdActivePreset, INITIAL_SCHEME_NAME);
      renderMdConfig(DEFAULT_MD_CONFIG);
      storage.set(STORAGE_KEYS.mdConfig, state.mdConfig);
      refreshMdPresets("");
      showToast("已切换至初始方案");
      return;
    }
    if (state.mdPresets[name]) {
      state.mdActivePreset = name;
      storage.set(STORAGE_KEYS.mdActivePreset, name);
      renderMdConfig(state.mdPresets[name]);
      storage.set(STORAGE_KEYS.mdConfig, state.mdConfig);
      refreshMdPresets(name);
      showToast(`已载入方案“${name}”`);
    }
  });
  $("mdSaveConfigBtn").addEventListener("click", async () => {
    const cfg = readMdConfigFromForm();
    const active = $("mdPresetSelect").value;
    if (active && state.mdPresets[active]) {
      try {
        const saved = await apiJson("api/presets/save", { name: active, config: cfg, overwrite: true });
        state.mdPresets[active] = clone(saved.config || cfg);
        state.mdPresetMeta[active] = { source: "user", description: "" };
        storage.set(STORAGE_KEYS.mdPresets, state.mdPresets);
        refreshMdPresets(active);
        showToast(`已更新方案“${active}”（Web 与 CLI 已同步）`);
      } catch (exc) {
        showMdError(exc.message);
      }
    } else {
      showToast("已保存当前排版设置");
    }
  });
  $("mdOpenSavePresetBtn").addEventListener("click", () => {
    $("mdPresetName").value = "";
    $("savePresetDialog").showModal();
    $("mdPresetName").focus();
  });
  $("confirmSavePresetBtn").addEventListener("click", confirmSavePreset);
  $("mdPresetName").addEventListener("keydown", event => {
    if (event.key === "Enter") {
      event.preventDefault();
      confirmSavePreset();
    }
  });
  $("mdDeletePresetBtn").addEventListener("click", async () => {
    const name = $("mdPresetSelect").value;
    if (!name || !state.mdPresets[name]) return;
    try {
      await apiJson("api/presets/delete", { name });
    } catch (exc) {
      showMdError(exc.message);
      return;
    }
    delete state.mdPresets[name];
    delete state.mdPresetMeta[name];
    storage.set(STORAGE_KEYS.mdPresets, state.mdPresets);
    state.mdActivePreset = INITIAL_SCHEME_NAME;
    storage.set(STORAGE_KEYS.mdActivePreset, INITIAL_SCHEME_NAME);
    await syncPresetsFromServer();
    refreshMdPresets("");
    showToast(`已删除方案“${name}”`);
  });
  $("mdResetConfigBtn").addEventListener("click", () => {
    clearMdError();
    state.mdActivePreset = INITIAL_SCHEME_NAME;
    storage.set(STORAGE_KEYS.mdActivePreset, INITIAL_SCHEME_NAME);
    renderMdConfig(DEFAULT_MD_CONFIG);
    storage.set(STORAGE_KEYS.mdConfig, state.mdConfig);
    refreshMdPresets("");
    showToast("已恢复默认排版设置");
  });
  $("mdImportConfigBtn").addEventListener("click", () => $("mdConfigFileInput").click());
  $("mdConfigFileInput").addEventListener("change", async event => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    try {
      const parsed = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
      const result = await apiJson("api/markdown/config", parsed);
      clearMdError();
      renderMdConfig(result.config);
      storage.set(STORAGE_KEYS.mdConfig, state.mdConfig);
      showToast("排版方案 JSON 已导入");
    } catch (exc) {
      showMdError(exc instanceof SyntaxError ? "配置文件不是有效的 JSON。" : exc.message);
    }
  });
  $("mdExportConfigBtn").addEventListener("click", () => {
    const cfg = readMdConfigFromForm();
    const blob = new Blob([JSON.stringify(cfg, null, 2)], { type: "application/json;charset=utf-8" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${state.mdActivePreset || "排版方案"}.json`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    showToast("已导出排版方案 JSON");
  });

  $("convertMdButton").addEventListener("click", convertMarkdown);
  $("sendToFiguresBtn").addEventListener("click", sendStep1ToFigures);

  // Step 2: Document & Images
  $("documentCard").addEventListener("click", () => $("documentInput").click());
  $("imagesCard").addEventListener("click", () => $("imagesInput").click());
  $("documentInput").addEventListener("change", event => {
    setLocalDocx(event.target.files[0]);
    event.target.value = "";
  });
  $("imagesInput").addEventListener("change", event => {
    const files = [...event.target.files];
    if (!files.length) return;
    const folder = files[0].webkitRelativePath.split("/")[0];
    setImages(
      files.map(file => ({
        file,
        path: file.webkitRelativePath.split("/").slice(1).join("/") || file.name
      })),
      folder
    );
    event.target.value = "";
  });

  bindDropHighlight($("documentCard"));
  $("documentCard").addEventListener("drop", event => {
    event.preventDefault();
    $("documentCard").classList.remove("targeted");
    if (state.busy) return;
    const files = [...event.dataTransfer.files];
    if (files.length !== 1) {
      showFigError("请一次拖入一份 .docx 文档。");
      return;
    }
    setLocalDocx(files[0]);
  });

  bindDropHighlight($("imagesCard"));
  $("imagesCard").addEventListener("drop", async event => {
    event.preventDefault();
    $("imagesCard").classList.remove("targeted");
    if (state.busy) return;
    try {
      const entries = [...event.dataTransfer.items]
        .filter(item => item.kind === "file")
        .map(item => item.webkitGetAsEntry?.())
        .filter(Boolean);
      if (entries.length) {
        const items = [];
        for (const entry of entries) items.push(...await readEntries(entry));
        const folder = entries.length === 1 && entries[0].isDirectory ? entries[0].name : "已选图片";
        setImages(
          items.map(item => ({
            ...item,
            path: folder !== "已选图片" ? item.path.slice(folder.length + 1) : item.path
          })),
          folder
        );
      } else {
        setImages([...event.dataTransfer.files].map(file => ({ file, path: file.name })), "已选图片");
      }
    } catch {
      showFigError("无法读取拖入的文件夹，请点击“选择图片文件夹”。");
    }
  });

  [...Object.keys(FIG_NUMBER_FIELDS), "captionFont", "lineSpacing", "captionSpacing", "recursiveImages"].forEach(id => {
    $(id).addEventListener("input", changedFigSettings);
    $(id).addEventListener("change", changedFigSettings);
  });
  $("resetFigSettings").addEventListener("click", () => {
    applyFigSettings({ ...DEFAULT_FIG_SETTINGS, figures: {} });
    invalidateFigures();
    showToast("已恢复默认插图格式");
  });
  $("importFigSettings").addEventListener("click", () => $("figConfigInput").click());
  $("figConfigInput").addEventListener("change", async event => {
    const file = event.target.files[0];
    event.target.value = "";
    if (!file) return;
    try {
      const values = JSON.parse((await file.text()).replace(/^\uFEFF/, ""));
      const result = await apiJson("api/figures/config", values);
      applyFigSettings(result.settings);
      invalidateFigures();
      showToast("插图配置已导入");
      setStatus("插图配置已导入，请重新检查匹配。");
    } catch (exc) {
      showFigError(exc instanceof SyntaxError ? "配置文件不是有效的 JSON。" : exc.message);
    }
  });

  $("checkButton").addEventListener("click", checkFigures);
  $("generateButton").addEventListener("click", generateFigures);

  // Keyboard shortcuts
  document.addEventListener("keydown", event => {
    if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      if (state.view === "quick") $("quickGo").click();
      else if (state.view === "md") convertMarkdown();
      else if (state.view === "fig") checkFigures();
    } else if (state.view === "fig" && !$("matchPanel").hidden && !document.querySelector("dialog[open]")) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        selectFigure(state.figSelected + 1);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        selectFigure(state.figSelected - 1);
      }
    }
  });
}

function init() {
  populateSelectOptions();
  state.mdPresets = storage.get(STORAGE_KEYS.mdPresets, {});
  if (!state.mdPresets || typeof state.mdPresets !== "object" || Array.isArray(state.mdPresets)) {
    state.mdPresets = {};
  }
  state.mdActivePreset = storage.get(STORAGE_KEYS.mdActivePreset, INITIAL_SCHEME_NAME) || INITIAL_SCHEME_NAME;
  const savedMdConfig = storage.get(STORAGE_KEYS.mdConfig, DEFAULT_MD_CONFIG);
  renderMdConfig(savedMdConfig);
  refreshMdPresets(state.mdActivePreset);

  const savedFig = storage.get(STORAGE_KEYS.figSettings, DEFAULT_FIG_SETTINGS);
  applyFigSettings(savedFig && typeof savedFig === "object" ? savedFig : DEFAULT_FIG_SETTINGS);

  const savedRecent = storage.get(STORAGE_KEYS.recent, []);
  state.recent = Array.isArray(savedRecent) ? savedRecent : [];

  bindEvents();
  bindQuick();
  updateSteps();
  updateButtons();
  syncPresetsFromServer();
  setInterval(() => fetch("api/health").catch(() => {}), 60000);
}

init();

function bindQuick() {
  const input = $("quickText"), status = $("quickStatus"), go = $("quickGo");
  let files = [];
  function selectFiles(list) {
    if (list.some(file => !/\.(txt|md|markdown)$/i.test(file.name))) {
      status.textContent = "请选择 TXT 或 Markdown 文件。";
      return;
    }
    files = list;
    input.hidden = !!files.length;
    $("quickNames").hidden = !files.length;
    $("quickNames").textContent = files.map(f => f.name).join("、");
    go.textContent = files.length > 1 ? "生成并下载 ZIP" : "生成 Word";
    status.textContent = files.length ? "已选择 " + files.length + " 份文档" : "";
  }
  $("quickNav").onclick = () => { showView("quick"); syncPresetsFromServer(); };
  $("quickPick").onclick = () => $("quickFiles").click();
  $("quickFiles").onchange = e => {
    selectFiles([...e.target.files]);
    e.target.value = "";
  };
  $("quickClear").onclick = () => { selectFiles([]); input.value = ""; };
  $("quickCard").ondragover = e => { if (e.dataTransfer.types.includes("Files")) e.preventDefault(); };
  $("quickCard").ondrop = e => {
    if (!e.dataTransfer.files.length) return;
    e.preventDefault();
    selectFiles([...e.dataTransfer.files]);
  };
  $("quickPaste").onclick = async () => {
    try {
      const text = await navigator.clipboard.readText();
      selectFiles([]);
      input.value = text;
      go.click();
    } catch {
      status.textContent = "无法读取剪贴板，请直接粘贴到文本框。";
    }
  };
  go.onclick = async () => {
    go.disabled = true;
    status.textContent = "正在排版…";
    try {
      const preset = $("quickPreset").value;
      const mode = $("quickMode").value;
      const docs = files.length ? await Promise.all(files.map(async f =>
        ({name: f.name, text: await f.text()}))) : [{text: input.value}];
      const response = await fetch("api/quick", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({files: docs, preset, mode})
      });
      if (!response.ok) throw new Error((await response.json()).error);
      const link = document.createElement("a");
      link.download = decodeURIComponent(response.headers.get("Content-Disposition").split("''")[1]);
      link.href = URL.createObjectURL(await response.blob());
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      storage.set("quickPreset", preset);
      status.textContent = "已生成 " + link.download;
    } catch (error) {
      status.textContent = error.message;
    } finally {
      go.disabled = false;
    }
  };
}
