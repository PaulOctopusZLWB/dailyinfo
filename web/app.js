const VISIT_TIMEOUT_MS = 30 * 60 * 1000;
const USER_IDLE_TIMEOUT_MS = 60 * 1000;
const HEARTBEAT_INTERVAL_MS = 15 * 1000;
const returningReader = (() => {
  try { return !!localStorage.getItem("info_radar_session_id"); } catch { return false; }
})();
const initialVisit = getOrCreateVisit();

const state = {
  report: null,
  reports: [],
  activeView: "core",
  activeQuery: "",
  activeDirection: "all",
  activeStrength: "all",
  sessionId: getOrCreateSessionId(),
  visitId: initialVisit.visitId,
  lastInteractionAt: initialVisit.lastActivityAt,
  lastVisitPersistedAt: initialVisit.lastActivityAt,
  eventQueue: [],
  visibleItems: new Map(),
  itemObserver: null,
  lastHeartbeatAt: Date.now(),
  searchTimer: 0,
  selectionTimer: 0,
  currentDeepContext: null,
  fx: null,
  entryOpen: false,
  loadSequence: 0,
  returnFocus: null,
  entryReturnFocus: null,
  lastBackgroundView: "core",
  calendarMonth: "",
  calendarFocusDate: "",
};

const nodes = {
  dateSelect: document.querySelector("#dateSelect"),
  dateDeck: document.querySelector(".dateDeck"),
  datePicker: document.querySelector("#datePicker"),
  monthSelect: document.querySelector("#monthSelect"),
  dateCalendar: document.querySelector("#dateCalendar"),
  recentDates: document.querySelector("#recentDates"),
  prevMonth: document.querySelector("#prevMonth"),
  nextMonth: document.querySelector("#nextMonth"),
  prevDate: document.querySelector("#prevDate"),
  nextDate: document.querySelector("#nextDate"),
  morningTitle: document.querySelector("#morningTitle"),
  themeToggle: document.querySelector("#themeToggle"),
  viewTabs: document.querySelector("#viewTabs"),
  statsLine: document.querySelector("#statsLine"),
  categoryTabs: document.querySelector("#categoryTabs"),
  strengthFilters: document.querySelector("#strengthFilters"),
  searchInput: document.querySelector("#searchInput"),
  coreView: document.querySelector("#coreView"),
  deepView: document.querySelector("#deepView"),
  evidenceView: document.querySelector("#evidenceView"),
  archiveView: document.querySelector("#archiveView"),
  coreCount: document.querySelector("#coreCount"),
  deepCount: document.querySelector("#deepCount"),
  evidenceCount: document.querySelector("#evidenceCount"),
  archiveCount: document.querySelector("#archiveCount"),
  coreList: document.querySelector("#coreList"),
  deepList: document.querySelector("#deepList"),
  evidenceList: document.querySelector("#evidenceList"),
  archiveList: document.querySelector("#archiveList"),
  drawerBackdrop: document.querySelector("#drawerBackdrop"),
  deepDrawer: document.querySelector("#deepDrawer"),
  drawerMeta: document.querySelector("#drawerMeta"),
  drawerTitle: document.querySelector("#drawerTitle"),
  drawerBody: document.querySelector("#drawerBody"),
  closeDrawer: document.querySelector("#closeDrawer"),
  entrance: document.querySelector("#entrance"),
  ambientCanvas: document.querySelector("#ambientCanvas"),
  shell: document.querySelector(".appShell"),
  readerMain: document.querySelector("#readerMain"),
  loadStatus: document.querySelector("#loadStatus"),
  loadError: document.querySelector("#loadError"),
  loadErrorText: document.querySelector("#loadErrorText"),
  resultStatus: document.querySelector("#resultStatus"),
};

const DIRECTIONS = [
  { id: "all", code: "ALL", label: "全部", keywords: [] },
  { id: "macro", code: "MA", label: "宏观 AI 前沿", keywords: ["LLM", "模型", "风险", "治理", "OpenAI", "AGI", "agent"] },
  { id: "timeseries", code: "TS", label: "时序前沿", keywords: ["时序", "预测", "TimeGPT", "Moirai", "TSMixer", "forecast"] },
  { id: "industrial", code: "IN", label: "工业控制 × AI", keywords: ["工业", "工控", "流程", "Siemens", "AVEVA", "AspenTech", "Seeq", "优化"] },
  { id: "agent", code: "AG", label: "Agent 方法论", keywords: ["Agent", "agent", "GitHub", "SDK", "工具", "沙盒", "benchmark", "复现"] },
  { id: "twin", code: "TW", label: "数字孪生", keywords: ["数字孪生", "孪生", "个人上下文", "仿真", "上下文系统"] },
  { id: "philosophy", code: "PH", label: "泛哲学", keywords: ["哲学", "自由意志", "责任", "主体", "人机", "意识", "边界"] },
  {
    id: "dynamical_systems",
    code: "DS",
    label: "动力系统重建",
    keywords: [
      "动力系统重建",
      "动力学重建",
      "系统辨识",
      "状态空间重建",
      "隐状态",
      "部分观测",
      "随机动力学",
      "非线性动力学",
      "混沌动力学",
      "吸引子",
      "dynamical system reconstruction",
      "system identification",
      "latent dynamics",
      "state-space reconstruction",
      "neural ode",
      "neural sde",
      "koopman",
      "sindy",
      "reservoir computing",
    ],
  },
];

const STRENGTHS = [
  { id: "all", label: "全部强度" },
  { id: "high", label: "高" },
  { id: "medium", label: "中" },
  { id: "low", label: "低" },
];

const VIEWS = [
  { id: "core", label: "核心阅读" },
  { id: "deep", label: "深度阅读" },
  { id: "evidence", label: "证据回溯" },
  { id: "archive", label: "归档" },
];

init();

function init() {
  initTheme();
  initEntrance();
  initAmbientFx();
  bindEvents();
  loadInitialReport().catch((error) => renderLoadError(error));
}

function bindEvents() {
  document.querySelector("#enterReader").addEventListener("click", enterReader);
  document.querySelector("#showEntrance").addEventListener("click", showEntrance);
  document.querySelector("#retryReport").addEventListener("click", () => loadInitialReport().catch(renderLoadError));
  document.querySelector("#latestReport").addEventListener("click", () => {
    history.replaceState({}, "", "/");
    loadInitialReport().catch(renderLoadError);
  });
  nodes.readerMain.addEventListener("click", event => {
    if (!event.target.closest("[data-reset-filters]")) return;
    state.activeQuery = ""; state.activeDirection = "all"; state.activeStrength = "all";
    nodes.searchInput.value = ""; renderReport(); syncUrl(); nodes.searchInput.focus();
  });
  window.addEventListener("popstate", () => restoreLocation().catch(renderLoadError));
  window.addEventListener("hashchange", () => applyAnchor());
  nodes.dateSelect.addEventListener("click", toggleDatePicker);
  nodes.monthSelect.addEventListener("change", () => {
    state.calendarMonth = nodes.monthSelect.value;
    state.calendarFocusDate = ""; renderCalendar();
  });
  nodes.prevMonth.addEventListener("click", () => shiftCalendarMonth(1));
  nodes.nextMonth.addEventListener("click", () => shiftCalendarMonth(-1));
  document.querySelector("#closeDatePicker").addEventListener("click", () => closeDatePicker(true));
  document.querySelector("#latestDate").addEventListener("click", () => selectCalendarDate(state.reports[0]?.date));
  nodes.datePicker.addEventListener("click", event => {
    const button = event.target.closest("button[data-calendar-date]");
    if (button) selectCalendarDate(button.dataset.calendarDate);
  });
  nodes.dateCalendar.addEventListener("keydown", handleCalendarKey);
  document.addEventListener("pointerdown", event => {
    if (!nodes.dateDeck.contains(event.target)) closeDatePicker();
  });
  nodes.dateDeck.addEventListener("focusout", event => {
    if (event.relatedTarget && !nodes.dateDeck.contains(event.relatedTarget)) closeDatePicker();
  });

  nodes.prevDate.addEventListener("click", () => shiftReportDate(1));
  nodes.nextDate.addEventListener("click", () => shiftReportDate(-1));

  nodes.searchInput.addEventListener("input", (event) => {
    state.activeQuery = event.target.value;
    renderReport();
    syncUrl();
    window.clearTimeout(state.searchTimer);
    state.searchTimer = window.setTimeout(() => {
      if (state.activeQuery.trim()) {
        trackEvent("search", { query: state.activeQuery.trim().slice(0, 80) });
      }
    }, 450);
  });

  nodes.viewTabs.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-view-id]");
    if (!button) return;
    state.activeView = button.dataset.viewId;
    if (state.activeView !== "deep") {
      state.activeStrength = "all";
    }
    renderReport();
    syncUrl(true);
    trackEvent("filter", { filter_type: "view", filter_value: state.activeView });
  });

  nodes.categoryTabs.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-direction-id]");
    if (!button) return;
    state.activeDirection = button.dataset.directionId;
    renderReport();
    syncUrl();
    trackEvent("filter", { filter_type: "direction", filter_value: state.activeDirection });
  });

  nodes.strengthFilters.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-strength-id]");
    if (!button) return;
    state.activeStrength = button.dataset.strengthId;
    renderReport();
    syncUrl();
    trackEvent("filter", { filter_type: "strength", filter_value: state.activeStrength });
  });

  nodes.coreList.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-deep-id]");
    if (button) openDeep(button.dataset.deepId);
  });

  nodes.deepList.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-deep-id]");
    if (button) openDeep(button.dataset.deepId);
  });

  nodes.evidenceList.addEventListener("click", (event) => {
    const link = event.target.closest("a[data-evidence-id]");
    if (!link) return;
    trackSourceOpen(link);
  });

  nodes.drawerBody.addEventListener("click", (event) => {
    const evidenceButton = event.target.closest("button[data-show-evidence]");
    if (evidenceButton) {
      const evidenceId = evidenceButton.dataset.showEvidence;
      closeDrawer(false); state.activeView = "evidence";
      state.activeDirection = "all"; state.activeQuery = ""; state.activeStrength = "all";
      nodes.searchInput.value = "";
      renderReport(); syncUrl(true, evidenceId); applyAnchor(); return;
    }
    const link = event.target.closest("a[data-evidence-id]");
    if (!link) return;
    trackSourceOpen(link);
  });

  nodes.archiveList.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-report-date]");
    if (!button) return;
    loadReportByDate(button.dataset.reportDate).catch((error) => renderLoadError(error));
  });

  nodes.drawerBackdrop.addEventListener("click", (event) => {
    if (event.target === nodes.drawerBackdrop) closeDrawer();
  });
  nodes.closeDrawer.addEventListener("click", closeDrawer);
  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !nodes.datePicker.hidden) {
      event.preventDefault(); closeDatePicker(true); return;
    }
    if (event.key === "Escape") {
      if (state.entryOpen) enterReader(); else closeDrawer();
    }
    const dialog = state.entryOpen ? nodes.entrance : !nodes.drawerBackdrop.hidden ? nodes.deepDrawer : null;
    if (!dialog || event.key !== "Tab") return;
    const focusable = [...dialog.querySelectorAll('button:not([disabled]), a[href], input, select, [tabindex="0"]')].filter(node => !node.hidden && node.getClientRects().length);
    const first = focusable[0]; const last = focusable[focusable.length - 1];
    if (event.shiftKey && (document.activeElement === first || !dialog.contains(document.activeElement))) {
      event.preventDefault(); last?.focus();
    } else if (!event.shiftKey && (document.activeElement === last || !dialog.contains(document.activeElement))) {
      event.preventDefault(); first?.focus();
    }
  });

  document.addEventListener("selectionchange", () => {
    window.clearTimeout(state.selectionTimer);
    state.selectionTimer = window.setTimeout(trackSelection, 550);
  });

  ["pointerdown", "keydown", "scroll", "touchstart"].forEach((eventName) => {
    window.addEventListener(eventName, markUserActivity, { passive: true });
  });

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) {
      state.lastHeartbeatAt = Date.now();
      return;
    }
    flushVisibleItemDurations();
    flushHeartbeat();
    flushAnalyticsEvents(true);
  });

  window.addEventListener("beforeunload", () => {
    flushVisibleItemDurations();
    flushHeartbeat();
    flushAnalyticsEvents(true);
  });

  window.setInterval(flushHeartbeat, HEARTBEAT_INTERVAL_MS);
}

async function loadInitialReport() {
  const sequence = ++state.loadSequence;
  const route = readRoute();
  setLoading(true);
  try {
    const [reports, report] = await Promise.all([fetchJson("/api/reports"), fetchJson(route.date ? `/api/reports/${encodeURIComponent(route.date)}` : "/api/reports/latest")]);
    if (sequence !== state.loadSequence) return;
    state.reports = reports; state.report = report;
    applyRoute(route); setLoading(false); renderDateSelect(); renderReport(); applyAnchor();
    trackEvent("page_view", { report_date: report.date });
  } catch (error) { error.requestSequence = sequence; throw error; }
}

async function loadReportByDate(date, route = null) {
  const sequence = ++state.loadSequence;
  closeDatePicker();
  closeDrawer(false); setLoading(true);
  let report;
  try { report = await fetchJson(`/api/reports/${encodeURIComponent(date)}`); }
  catch (error) { error.requestSequence = sequence; throw error; }
  if (sequence !== state.loadSequence) return;
  state.report = report;
  state.activeView = "core";
  state.activeDirection = "all";
  state.activeStrength = "all";
  state.activeQuery = "";
  nodes.searchInput.value = "";
  if (route) applyRoute(route);
  setLoading(false); renderDateSelect(); renderReport();
  if (!route) syncUrl(true);
  applyAnchor();
  trackEvent("page_view", { report_date: report.date });
}

async function fetchJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(response.status === 404 ? "该日期还没有已发布晨报。请查看最新一期或重新选择日期。" : `暂时无法读取晨报（${response.status}），请重试。`);
  }
  return response.json();
}

function renderDateSelect() {
  if (state.report) {
    nodes.dateSelect.disabled = false;
    nodes.dateSelect.value = state.report.date;
    nodes.dateSelect.innerHTML = `${escapeHtml(state.report.date)} <span aria-hidden="true">⌄</span>`;
    nodes.dateSelect.setAttribute("aria-label", `选择日报日期，当前 ${state.report.date}`);
    const index = currentReportIndex();
    nodes.prevDate.disabled = index < 0 || index >= state.reports.length - 1;
    nodes.nextDate.disabled = index <= 0;
  }
}

function toggleDatePicker() {
  if (!nodes.datePicker.hidden) { closeDatePicker(true); return; }
  if (!state.reports.length) return;
  state.calendarMonth = state.report.date.slice(0, 7);
  state.calendarFocusDate = state.report.date;
  renderCalendar();
  nodes.datePicker.hidden = false;
  nodes.dateSelect.setAttribute("aria-expanded", "true");
  nodes.dateCalendar.querySelector('[tabindex="0"]')?.focus({ preventScroll: true });
}

function closeDatePicker(restoreFocus = false) {
  if (nodes.datePicker.hidden) return;
  nodes.datePicker.hidden = true;
  nodes.dateSelect.setAttribute("aria-expanded", "false");
  if (restoreFocus) nodes.dateSelect.focus({ preventScroll: true });
}

function renderCalendar() {
  const months = window.RadarCalendar.months(state.reports);
  if (!months.includes(state.calendarMonth)) state.calendarMonth = months[0];
  const availableDates = state.reports.map(report => report.date);
  const monthDates = availableDates.filter(date => date.startsWith(state.calendarMonth));
  if (!monthDates.includes(state.calendarFocusDate)) state.calendarFocusDate = monthDates[0];
  nodes.monthSelect.innerHTML = months.map(month => `<option value="${month}">${month.slice(0, 4)}年${Number(month.slice(5))}月</option>`).join("");
  nodes.monthSelect.value = state.calendarMonth;
  const index = months.indexOf(state.calendarMonth);
  nodes.prevMonth.disabled = index === months.length - 1;
  nodes.nextMonth.disabled = index === 0;
  const cells = window.RadarCalendar.monthCells(state.calendarMonth, availableDates);
  const weeks = [];
  for (let offset = 0; offset < cells.length; offset += 7) {
    weeks.push(`<tr>${cells.slice(offset, offset + 7).map(cell => {
      if (!cell) return '<td aria-hidden="true"></td>';
      const selected = cell.date === state.report.date;
      return `<td><button class="calendarDay${selected ? " is-selected" : ""}" type="button" data-calendar-date="${cell.date}" data-latest="${cell.date === state.reports[0].date}" aria-label="${cell.date}${selected ? "，当前日报" : ""}${cell.available ? "" : "，未发布"}" aria-pressed="${selected}" tabindex="${cell.date === state.calendarFocusDate ? "0" : "-1"}" ${cell.available ? "" : "disabled"}>${cell.day}</button></td>`;
    }).join("")}</tr>`);
  }
  nodes.dateCalendar.innerHTML = `<table aria-label="${state.calendarMonth} 日报日历"><thead><tr>${["一", "二", "三", "四", "五", "六", "日"].map(day => `<th scope="col">${day}</th>`).join("")}</tr></thead><tbody>${weeks.join("")}</tbody></table>`;
  nodes.recentDates.innerHTML = state.reports.slice(0, 7).map(report => `<button class="recentDate${report.date === state.report.date ? " is-selected" : ""}" type="button" data-calendar-date="${report.date}" aria-label="选择 ${report.date} 日报"><span>${report.date.slice(5).replace("-", ".")}</span><small>${formatWeekday(report.date)}</small></button>`).join("");
}

function shiftCalendarMonth(offset) {
  const months = window.RadarCalendar.months(state.reports);
  const month = months[months.indexOf(state.calendarMonth) + offset];
  if (!month) return;
  state.calendarMonth = month; state.calendarFocusDate = ""; renderCalendar();
}

function handleCalendarKey(event) {
  const button = event.target.closest("button[data-calendar-date]");
  const delta = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[event.key];
  if (!button || delta === undefined) return;
  event.preventDefault();
  const date = window.RadarCalendar.shiftDate(button.dataset.calendarDate, delta, state.reports.map(report => report.date));
  if (!date) return;
  state.calendarMonth = date.slice(0, 7); state.calendarFocusDate = date;
  renderCalendar();
  nodes.dateCalendar.querySelector('[data-calendar-date="' + date + '"]')?.focus({ preventScroll: true });
}

function selectCalendarDate(date) {
  if (!date) return;
  closeDatePicker();
  if (date === state.report?.date) { nodes.dateSelect.focus({ preventScroll: true }); return; }
  loadReportByDate(date).then(() => nodes.dateSelect.focus({ preventScroll: true })).catch(renderLoadError);
}

function renderReport() {
  if (!state.report) return;
  const report = state.report;
  const counts = getVisibleCounts(report);
  const layerCounts = getLayerCounts(report);
  const focused = document.activeElement;
  const focusKey = ["viewId", "directionId", "strengthId"].find(key => focused?.dataset?.[key]);
  const focusValue = focusKey ? focused.dataset[focusKey] : "";

  document.title = `${report.date} 信息雷达`;
  nodes.morningTitle.textContent = `${formatWeekday(report.date)} · 晨报`;
  nodes.statsLine.textContent = formatStatsLine(report, layerCounts);
  nodes.coreCount.textContent = `${formatNumber(counts.core)} 条`;
  nodes.deepCount.textContent = `${formatNumber(counts.deep)} 张`;
  nodes.evidenceCount.textContent = `${formatNumber(counts.evidence)} 条`;
  nodes.archiveCount.textContent = `${formatNumber(state.reports.length)} 天`;

  renderTabs(layerCounts);
  renderFilters();
  renderViews();
  renderCoreGroups(report);
  renderDeepList(report);
  renderEvidenceList(report);
  renderArchiveList();
  setupItemTracking();
  if (focusKey && !focused.isConnected) {
    const selector = {viewId: "view-id", directionId: "direction-id", strengthId: "strength-id"}[focusKey];
    document.querySelector(`button[data-${selector}="${CSS.escape(focusValue)}"]`)?.focus({ preventScroll: true });
  }
  nodes.resultStatus.textContent = `显示 ${formatNumber(state.activeView === "archive" ? filteredArchives().length : counts[state.activeView])} ${state.activeView === "deep" ? "张" : "条"}`;
  if (state.lastBackgroundView !== state.activeView) {
    state.lastBackgroundView = state.activeView;
    state.fx?.update({ mode: state.entryOpen ? "entrance" : "reading", paused: !state.entryOpen && (!nodes.drawerBackdrop.hidden || state.activeView === "evidence"), intensity: state.entryOpen ? undefined : state.activeView === "core" ? .5 : .32 });
  }
}

function renderTabs(layerCounts) {
  const counts = {
    core: layerCounts.core,
    deep: layerCounts.deep,
    evidence: layerCounts.evidence,
    archive: state.reports.length,
  };
  nodes.viewTabs.innerHTML = VIEWS.map((view) => {
    const active = state.activeView === view.id;
    return `
      <button class="${active ? "is-active" : ""}" type="button" data-view-id="${escapeHtml(view.id)}" aria-pressed="${active ? "true" : "false"}">
        ${escapeHtml(view.label)} <span class="tabCount">${formatNumber(counts[view.id] || 0)}</span>
      </button>
    `;
  }).join("");
}

function renderFilters() {
  const directionCounts = directionCountsForActiveView();
  nodes.categoryTabs.innerHTML = DIRECTIONS.map((direction) => {
    const active = state.activeDirection === direction.id;
    const count = direction.id === "all" ? activeViewItems().length : directionCounts.get(direction.id) || 0;
    const label = direction.id === "all" ? `全部 ${formatNumber(count)}` : `${direction.code} ${direction.label} ${formatNumber(count)}`;
    return `
      <button class="${active ? "is-active" : ""}" type="button" data-direction-id="${escapeHtml(direction.id)}" aria-pressed="${active ? "true" : "false"}" title="${escapeHtml(label)}">
        ${direction.id === "all" ? "" : `<span class="directionCode">${direction.code}</span>`}${escapeHtml(direction.label)}<span class="filterCount">${formatNumber(count)}</span>
      </button>
    `;
  }).join("");

  nodes.strengthFilters.hidden = state.activeView !== "deep";
  nodes.categoryTabs.hidden = state.activeView === "archive";
  nodes.searchInput.placeholder = state.activeView === "archive" ? "搜索归档日期与标题…" : "搜索标题与论述…";
  nodes.searchInput.setAttribute("aria-label", state.activeView === "archive" ? "搜索归档日期与标题" : "搜索标题与论述");
  nodes.strengthFilters.innerHTML = STRENGTHS.map((strength) => {
    const active = state.activeStrength === strength.id;
    return `
      <button class="${active ? "is-active" : ""}" type="button" data-strength-id="${escapeHtml(strength.id)}" aria-pressed="${active ? "true" : "false"}">
        ${escapeHtml(strength.label)}
      </button>
    `;
  }).join("");
}

function shiftReportDate(offset) {
  const index = currentReportIndex();
  if (index < 0) return;
  const next = state.reports[index + offset];
  if (!next) return;
  loadReportByDate(next.date).catch((error) => renderLoadError(error));
}

function currentReportIndex() {
  if (!state.report) return -1;
  return state.reports.findIndex((report) => report.date === state.report.date);
}

function activeViewItems() {
  if (!state.report) return [];
  if (state.activeView === "deep") return state.report.deep_items || [];
  if (state.activeView === "evidence") return state.report.evidence_items || [];
  if (state.activeView === "archive") return state.reports;
  return state.report.core_items || [];
}

function directionCountsForActiveView() {
  const counts = new Map();
  DIRECTIONS.filter((direction) => direction.id !== "all").forEach((direction) => counts.set(direction.id, 0));
  activeViewItems().forEach((item) => {
    if (!item || item.date) return;
    const direction = bestDirectionForItem(item);
    counts.set(direction.id, (counts.get(direction.id) || 0) + 1);
  });
  return counts;
}

function renderViews() {
  const views = {
    core: nodes.coreView,
    deep: nodes.deepView,
    evidence: nodes.evidenceView,
    archive: nodes.archiveView,
  };
  Object.entries(views).forEach(([id, node]) => {
    node.hidden = state.activeView !== id;
  });
}

function renderCoreGroups(report) {
  const items = filterItems(report.core_items || [], ["title", "abstract", "recommendation_reason"]);
  if (!items.length) {
    nodes.coreList.innerHTML = emptyState("当前筛选下无核心判断");
    return;
  }

  const grouped = new Map();
  items.forEach((item) => {
    const direction = bestDirectionForItem(item);
    if (!grouped.has(direction.id)) grouped.set(direction.id, { direction, items: [] });
    grouped.get(direction.id).items.push(item);
  });

  nodes.coreList.innerHTML = DIRECTIONS.filter((direction) => direction.id !== "all" && grouped.has(direction.id))
    .map((direction) => {
      const group = grouped.get(direction.id);
      return `
        <section class="directionGroup">
          <div class="groupHead">
            <span class="code">${escapeHtml(direction.code)}</span>
            <span class="label">${escapeHtml(direction.label)}</span>
            <span class="count">${formatNumber(group.items.length)}</span>
          </div>
          <div class="coreGrid">
            ${group.items.map((item) => renderCoreCard(report, item, direction)).join("")}
          </div>
        </section>
      `;
    })
    .join("");
}

function renderCoreCard(report, item, direction) {
  const links = (item.deep_ids || [])
    .slice(0, 3)
    .map((deepId) => {
      const deep = findDeep(report, deepId);
      if (!deep) return `<div class="deepLinkUnavailable"><span class="deepLinkId">${escapeHtml(deepId)}</span><span>本期未找到关联深读</span></div>`;
      return `
        <button class="deepLink" type="button" data-deep-id="${escapeHtml(deepId)}" aria-label="打开深读 ${escapeHtml(deepId)}：${escapeHtml(deep.title)}" aria-haspopup="dialog" aria-controls="deepDrawer">
          <span class="deepLinkId">${escapeHtml(deepId)}</span>
          <span class="deepLinkTitle">${escapeHtml(deep.title)}</span>
          <span class="deepLinkAction">展开深读 <span aria-hidden="true">→</span></span>
        </button>
      `;
    })
    .join("");
  return `
    <article class="card coreCard" id="${escapeHtml(item.id || "")}">
      <span class="trackTarget" data-track-layer="core" data-track-id="${escapeHtml(item.id || "")}" data-track-direction="${escapeHtml(direction.id)}" data-track-source-category=""></span>
      <div class="cardTitleRow">
        <span class="coreId">${escapeHtml(item.id || `C${item.number || ""}`)}</span>
        <h3>${escapeHtml(item.title || "未命名判断")}</h3>
      </div>
      <p class="abstract">${escapeHtml(item.abstract || "")}</p>
      ${item.recommendation_reason ? `<p class="reason"><span class="sectionLabel">行动</span>${escapeHtml(item.recommendation_reason)}</p>` : ""}
      <div class="deepLinks">
        <span class="sectionLabel">关联深读</span>
        ${links || `<span class="cardMeta">暂无关联深读</span>`}
      </div>
    </article>
  `;
}

function renderDeepList(report) {
  const items = filterItems(report.deep_items || [], [
    "title",
    "body",
    "core_argument",
    "impact",
    "recommendation_reason",
    "risk",
    "source_category",
  ]);
  if (!items.length) {
    nodes.deepList.innerHTML = emptyState("当前筛选下无深读卡");
    return;
  }
  nodes.deepList.innerHTML = items.map((item) => renderDeepCard(report, item)).join("");
}

function renderDeepCard(report, item) {
  const direction = bestDirectionForItem(item);
  const sourceCategory = item.source_category || sourceCategoryForDeepItem(report, item);
  const strength = normalizeStrength(item.evidence_strength);
  return `
    <article class="card deepCard" id="${escapeHtml(item.id || "")}">
      <span class="trackTarget" data-track-layer="deep" data-track-id="${escapeHtml(item.id || "")}" data-track-direction="${escapeHtml(direction.id)}" data-track-source-category="${escapeHtml(sourceCategory)}"></span>
      <div class="deepTop">
        <span class="deepId">${escapeHtml(item.id || "")}</span>
        <span class="strengthBadge ${escapeHtml(strength.className)}">${escapeHtml(strength.label)}</span>
        <span class="sourceCategory">${escapeHtml(sourceCategory)}</span>
        <span class="cardMeta">${escapeHtml(direction.code)}</span>
      </div>
      <h3><button class="deepOpen" type="button" data-deep-id="${escapeHtml(item.id || "")}" aria-haspopup="dialog" aria-controls="deepDrawer">${escapeHtml(item.title || "未命名深读卡")}</button></h3>
      <p>${escapeHtml(item.core_argument || item.body || "")}</p>
      <div class="deepCardFoot"><span>关联 ${escapeHtml(item.evidence_id || "未标注证据")}</span><button class="deepCardAction" type="button" data-deep-id="${escapeHtml(item.id || "")}" aria-label="打开深读 ${escapeHtml(item.id || "")}" aria-haspopup="dialog" aria-controls="deepDrawer">展开深读 →</button></div>
    </article>
  `;
}

function renderEvidenceList(report) {
  const items = visibleEvidenceItems(report);
  if (!items.length) {
    nodes.evidenceList.innerHTML = emptyState("当前筛选下无证据条目");
    return;
  }
  nodes.evidenceList.innerHTML = items
    .map((item) => {
      const direction = bestDirectionForItem(item);
      const meta = [item.source_label || sourceLabelFromUrl(item.url), item.source_category || item.source_type, direction.code]
        .filter(Boolean)
        .join(" / ");
      const risk = item.ad_risk ? ` · ${item.ad_risk}` : "";
      return `
        <a class="evidenceRow" id="${escapeHtml(item.id || "")}" href="${escapeAttribute(item.url || "#")}" target="_blank" rel="noopener" data-evidence-id="${escapeHtml(item.id || "")}" data-direction-id="${escapeHtml(direction.id)}" data-source-category="${escapeHtml(item.source_category || "")}">
          <span class="evId">${escapeHtml(item.id || "")}</span>
          <span>
            <span class="evTitle">${escapeHtml(item.title || item.url || "未命名来源")}</span>
            <span class="evMeta">${escapeHtml(meta)}<span class="riskText">${escapeHtml(risk)}</span></span>
          </span>
          <span class="evDate">${escapeHtml(formatShortDate(item.published_at))}</span>
        </a>
      `;
    })
    .join("");
}

function filteredArchives() {
  const query = state.activeQuery.trim().toLowerCase();
  return state.reports.filter(report => !query || `${report.date} ${report.title}`.toLowerCase().includes(query));
}

function renderArchiveList() {
  const reports = filteredArchives();
  if (!reports.length) {
    nodes.archiveList.innerHTML = emptyState(state.reports.length ? "没有匹配的归档" : "暂无归档");
    return;
  }
  nodes.archiveList.innerHTML = reports
    .map(
      (report) => `
        <button class="archiveRow" type="button" data-report-date="${escapeHtml(report.date)}">
          <span class="archiveDate">${escapeHtml(report.date)}</span>
          <span class="archiveTitle">${escapeHtml(report.title || `${report.date} 信息雷达晨报`)}</span>
          <span class="archiveMeta">${formatNumber(report.core_count || 0)} / ${formatNumber(report.deep_count || 0)} / ${formatNumber(report.evidence_count || 0)}</span>
          <span class="archiveAction">阅读 -></span>
        </button>
      `,
    )
    .join("");
}

function openDeep(deepId, fromLocation = false) {
  const report = state.report;
  const item = findDeep(report, deepId);
  if (!item) return;
  const evidence = findEvidence(report, item.evidence_id);
  const direction = bestDirectionForItem(item);
  const sourceCategory = item.source_category || sourceCategoryForDeepItem(report, item);
  const strength = normalizeStrength(item.evidence_strength);

  nodes.drawerMeta.textContent = `${item.id || "DEEP"} · ${direction.code} · ${strength.label} · ${sourceCategory}`;
  nodes.drawerTitle.textContent = item.title || "未命名深读卡";
  nodes.drawerBody.innerHTML = `
    <section class="drawerBlock primary">
      <h3>核心论述</h3>
      <p>${escapeHtml(item.core_argument || item.body || "")}</p>
    </section>
    <section class="drawerBlock">
      <h3>对我们的影响</h3>
      <p>${escapeHtml(item.impact || "")}</p>
    </section>
    <section class="drawerBlock">
      <h3>推荐理由</h3>
      <p>${escapeHtml(item.recommendation_reason || "")}</p>
    </section>
    <section class="drawerBlock warn">
      <h3>风险提示</h3>
      <p>${escapeHtml(item.risk || "未标注风险")}</p>
    </section>
    ${renderEvidenceBox(evidence, item.id, direction.id)}
  `;

  nodes.drawerBackdrop.hidden = false;
  nodes.deepDrawer.setAttribute("aria-hidden", "false");
  const trigger = document.activeElement?.closest?.('button[data-deep-id]');
  const triggers = nodes.shell.querySelectorAll('button[data-deep-id="' + CSS.escape(deepId) + '"]');
  state.returnFocus = trigger || [...triggers].find(button => button.getClientRects().length) || nodes.viewTabs.querySelector('.is-active');
  nodes.shell.inert = true;
  document.body.dataset.focus = "true";
  state.fx?.update({ paused: true });
  nodes.deepDrawer.scrollTop = 0;
  nodes.closeDrawer.focus({ preventScroll: true });
  if (!fromLocation) syncUrl(true, deepId);
  state.currentDeepContext = {
    item_layer: "deep",
    item_id: item.id,
    direction_id: direction.id,
    source_category: sourceCategory,
  };
  trackEvent("deep_open", {
    item_layer: "deep",
    item_id: item.id,
    direction_id: direction.id,
    source_category: sourceCategory,
  });
}

function renderEvidenceBox(evidence, contextItemId = "", directionId = "") {
  if (!evidence) {
    return `
      <section class="evidenceBox">
        <div class="evidenceBoxTop">
          <span class="evId">E?</span>
          <span class="sectionLabel">证据回溯</span>
        </div>
        <div class="evidenceBoxTitle">未找到关联证据</div>
      </section>
    `;
  }
  const sourceLine = [evidence.source_label || sourceLabelFromUrl(evidence.url), evidence.source_category || evidence.source_type]
    .filter(Boolean)
    .join(" / ");
  return `
    <section class="evidenceBox">
      <div class="evidenceBoxTop">
        <span class="evId">${escapeHtml(evidence.id || "")}</span>
        <span class="sectionLabel">证据回溯</span>
      </div>
      <div class="evidenceBoxTitle">${escapeHtml(evidence.title || evidence.url || "未命名来源")}</div>
      <div class="evidenceBoxMeta">${escapeHtml(sourceLine)} · ${escapeHtml(formatShortDate(evidence.published_at))}</div>
      ${evidence.original_title ? `<p class="abstract"><span class="sectionLabel">原文标题</span>${escapeHtml(evidence.original_title)}</p>` : ""}
      <p class="abstract">${escapeHtml(evidence.usage || "")}</p>
      <p class="abstract riskText">${escapeHtml(evidence.ad_risk || "")}</p>
      <a class="sourceButton" href="${escapeAttribute(evidence.url || "#")}" target="_blank" rel="noopener" data-evidence-id="${escapeHtml(evidence.id || "")}" data-context-item-id="${escapeHtml(contextItemId)}" data-direction-id="${escapeHtml(directionId)}" data-source-category="${escapeHtml(evidence.source_category || "")}">打开原文 ↗</a>
      <button class="evidenceJump" type="button" data-show-evidence="${escapeHtml(evidence.id || "")}">在证据列表查看 ${escapeHtml(evidence.id || "")} →</button>
    </section>
  `;
}

function closeDrawer(updateLocation = true) {
  if (nodes.drawerBackdrop.hidden) return;
  nodes.drawerBackdrop.hidden = true;
  nodes.deepDrawer.setAttribute("aria-hidden", "true");
  nodes.shell.inert = state.entryOpen;
  document.body.dataset.focus = "false";
  state.fx?.update({ paused: state.activeView === "evidence" });
  if (updateLocation) syncUrl(false);
  if (state.returnFocus?.isConnected && !state.entryOpen && state.returnFocus.getClientRects().length) state.returnFocus.focus({ preventScroll: true });
  else if (!state.entryOpen) nodes.viewTabs.querySelector('.is-active')?.focus({ preventScroll: true });
  state.currentDeepContext = null;
}

function renderLoadError(error) {
  if (error.requestSequence && error.requestSequence !== state.loadSequence) return;
  setLoading(false);
  nodes.loadErrorText.textContent = error.message?.includes("晨报") ? error.message : "晨报加载失败，请检查连接后重试。";
  nodes.loadError.hidden = false;
  document.querySelectorAll('.viewSection').forEach(section => section.hidden = true);
  nodes.dateSelect.disabled = false;
  nodes.resultStatus.textContent = "晨报读取失败";
}

function setLoading(loading) {
  nodes.readerMain.setAttribute("aria-busy", String(loading));
  nodes.loadStatus.hidden = !loading; nodes.loadError.hidden = true;
  nodes.dateSelect.disabled = loading;
  if (loading) {
    nodes.prevDate.disabled = true; nodes.nextDate.disabled = true;
    document.querySelectorAll('.viewSection').forEach(section => section.hidden = true);
  }
}

function emptyState(title) {
  return `<div class="emptyState"><strong>${escapeHtml(title)}</strong><p>试试其他关键词，或清除方向与强度筛选。</p><button class="lineButton" type="button" data-reset-filters>清除筛选</button></div>`;
}

function filterItems(items, fields) {
  const query = state.activeQuery.trim().toLowerCase();
  return items.filter((item) => {
    const matchesQuery = !query || fields.some((field) => String(item[field] || "").toLowerCase().includes(query));
    const matchesDirection = state.activeDirection === "all" || itemMatchesDirection(item, state.activeDirection);
    const matchesStrength =
      state.activeStrength === "all" ||
      !Object.prototype.hasOwnProperty.call(item, "evidence_strength") ||
      normalizeStrength(item.evidence_strength).id === state.activeStrength;
    return matchesQuery && matchesDirection && matchesStrength;
  });
}

function trackSourceOpen(link) {
  trackEvent("source_open", {
    item_layer: "evidence",
    item_id: link.dataset.evidenceId,
    context_item_id: link.dataset.contextItemId || "",
    direction_id: link.dataset.directionId || "",
    source_category: link.dataset.sourceCategory || "",
  });
}

function visibleEvidenceItems(report) {
  const query = state.activeQuery.trim().toLowerCase();
  return (report.evidence_items || []).filter((item) => {
    const matchesQuery =
      !query ||
      ["title", "source_label", "source_type", "source_category", "usage", "url", "ad_risk"].some((field) =>
        String(item[field] || "").toLowerCase().includes(query),
      );
    const matchesDirection = state.activeDirection === "all" || itemMatchesDirection(item, state.activeDirection);
    return matchesQuery && matchesDirection;
  });
}

function getVisibleCounts(report) {
  return {
    core: filterItems(report.core_items || [], ["title", "abstract", "recommendation_reason"]).length,
    deep: filterItems(report.deep_items || [], ["title", "body", "core_argument", "impact", "recommendation_reason", "risk", "source_category"]).length,
    evidence: visibleEvidenceItems(report).length,
  };
}

function getLayerCounts(report) {
  const stats = report.run_stats || {};
  const core = statNumber(stats.final_core_items) ?? (report.core_items || []).length;
  const deep = statNumber(stats.final_deep_items) ?? (report.deep_items || []).length;
  const evidence = statNumber(stats.final_evidence_items) ?? (report.evidence_items || []).length;
  return { core, deep, evidence, total: core + deep + evidence };
}

function formatStatsLine(report, counts) {
  const stats = report.run_stats || {};
  const totalSources = statNumber(stats.total_sources) ?? statNumber(stats.enabled_sources);
  const fetched = statNumber(stats.fetched_items);
  const deduped = statNumber(stats.deduped_items);
  const failed = statNumber(stats.failed_sources);
  return [
    totalSources === null ? "" : `${formatNumber(totalSources)} 源`,
    fetched === null ? "" : `${formatNumber(fetched)} 抓取`,
    deduped === null ? "" : `${formatNumber(deduped)} 去重`,
    `${formatNumber(counts.core)} 核心`,
    failed === null ? "" : `${formatNumber(failed)} 失败`,
  ]
    .filter(Boolean)
    .join(" / ");
}

function findDeep(report, deepId) {
  return (report.deep_items || []).find((item) => item.id === deepId);
}

function findEvidence(report, evidenceId) {
  return (report.evidence_items || []).find((item) => item.id === evidenceId);
}

function bestDirectionForItem(item) {
  return bestDirectionsForItem(item)[0] || DIRECTIONS[1];
}

function bestDirectionsForItem(item) {
  if (item.direction_id) {
    const direction = directionById(item.direction_id);
    if (direction) return [direction];
  }
  if (item.direction_label) {
    const direction = directionByLabel(item.direction_label);
    if (direction) return [direction];
  }
  const text = itemText(item).toLowerCase();
  const matches = DIRECTIONS.filter((direction) => direction.id !== "all")
    .map((direction) => ({
      direction,
      score: direction.keywords.filter((keyword) => text.includes(keyword.toLowerCase())).length,
    }))
    .filter((entry) => entry.score > 0)
    .sort((a, b) => b.score - a.score)
    .map((entry) => entry.direction);
  return matches.length ? matches : [DIRECTIONS[1]];
}

function directionById(directionId) {
  return DIRECTIONS.find((direction) => direction.id === directionId);
}

function directionByLabel(label) {
  const aliases = {
    "宏观ai前沿论点": "macro",
    "时序智能": "timeseries",
    "时序模型时序算法时序认知时序应用前沿": "timeseries",
    "工业软件ai": "industrial",
    "工业控制软件ai结合前沿": "industrial",
    "aiagent生态": "agent",
    "最佳使用aiagent的github库方法论认知讨论重要观点": "agent",
    "数字孪生": "twin",
    "面向人类的数字孪生": "twin",
    "ai时代的泛哲学讨论": "philosophy",
    "泛哲学讨论": "philosophy",
    "数据驱动的动力系统重建与系统辨识": "dynamical_systems",
    "动力系统重建与系统辨识": "dynamical_systems",
    "动力系统重建": "dynamical_systems",
  };
  return directionById(aliases[normalizeDirectionLabel(label)]);
}

function normalizeDirectionLabel(label) {
  return String(label || "")
    .toLowerCase()
    .replace(/[\s+＋、，,·/／\-—_×]/g, "");
}

function itemMatchesDirection(item, directionId) {
  return bestDirectionsForItem(item).some((direction) => direction.id === directionId);
}

function itemText(item) {
  return [
    item.title,
    item.abstract,
    item.body,
    item.core_argument,
    item.impact,
    item.recommendation_reason,
    item.risk,
    item.evidence_strength,
    item.direction_id,
    item.direction_label,
    item.source_category,
    item.source_label,
    item.source_type,
    item.usage,
    item.url,
  ]
    .filter(Boolean)
    .join(" ");
}

function sourceCategoryForDeepItem(report, deepItem) {
  const evidence = findEvidence(report, deepItem.evidence_id);
  if (!evidence) return deepItem.source_category || "未分类来源";
  return evidence.source_category || evidence.source_type || "未分类来源";
}

function sourceLabelFromUrl(url) {
  try {
    const host = new URL(url).hostname.replace(/^www\./, "");
    if (host.includes("arxiv.org")) return "arXiv";
    if (host.includes("github.com")) return "GitHub";
    if (host.includes("cisa.gov")) return "CISA ICS";
    if (host.includes("seeq.com")) return "Seeq";
    return host;
  } catch {
    return "";
  }
}

function normalizeStrength(value) {
  const raw = String(value || "").trim().toLowerCase();
  if (["高", "high", "strong"].includes(raw)) return { id: "high", label: "高", className: "high" };
  if (["中", "medium", "mid"].includes(raw)) return { id: "medium", label: "中", className: "medium" };
  if (["低", "low", "weak"].includes(raw)) return { id: "low", label: "低", className: "low" };
  return { id: "low", label: "低", className: "low" };
}

function statNumber(value) {
  if (value === null || value === undefined || value === "") return null;
  const numeric = Number(value);
  return Number.isFinite(numeric) ? numeric : null;
}

function formatNumber(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "—";
  return numeric.toLocaleString("zh-CN");
}

function formatShortDate(value) {
  if (!value || value === "未知") return "—";
  const date = new Date(value);
  if (!Number.isNaN(date.getTime())) {
    return `${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  }
  const match = String(value).match(/\d{4}-(\d{2})-(\d{2})/);
  return match ? `${match[1]}-${match[2]}` : "—";
}

function formatWeekday(value) {
  const match = String(value || "").match(/^(\d{4})-(\d{2})-(\d{2})$/);
  if (!match) return "晨报";
  const date = new Date(`${match[1]}-${match[2]}-${match[3]}T00:00:00+08:00`);
  if (Number.isNaN(date.getTime())) return "晨报";
  return `周${["日", "一", "二", "三", "四", "五", "六"][date.getDay()]}`;
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function escapeAttribute(value) {
  return escapeHtml(value).replace(/`/g, "&#96;");
}

function initTheme() {
  window.RadarAppearance.sync();
}

function readRoute() {
  const params = new URLSearchParams(location.search);
  const date = params.get("date") || "";
  return {
    date: /^\d{4}-\d{2}-\d{2}$/.test(date) ? date : "",
    view: VIEWS.some(view => view.id === params.get("view")) ? params.get("view") : "core",
    direction: DIRECTIONS.some(direction => direction.id === params.get("direction")) ? params.get("direction") : "all",
    strength: STRENGTHS.some(strength => strength.id === params.get("strength")) ? params.get("strength") : "all",
    query: params.get("q") || "",
  };
}

function applyRoute(route) {
  state.activeView = route.view; state.activeDirection = route.direction;
  state.activeStrength = route.view === "deep" ? route.strength : "all";
  state.activeQuery = route.query; nodes.searchInput.value = route.query;
}

function syncUrl(push = false, anchor = "") {
  if (!state.report) return;
  const url = new URL(location.href);
  url.searchParams.set("date", state.report.date);
  url.searchParams.set("view", state.activeView);
  for (const [key, value, fallback] of [["direction", state.activeDirection, "all"], ["strength", state.activeStrength, "all"], ["q", state.activeQuery.trim(), ""]]) {
    if (value !== fallback) url.searchParams.set(key, value); else url.searchParams.delete(key);
  }
  url.hash = anchor;
  if (url.href !== location.href) history[push ? "pushState" : "replaceState"]({}, "", url);
}

async function restoreLocation() {
  const route = readRoute();
  if (state.entryOpen) enterReader();
  closeDrawer(false);
  const targetDate = route.date || state.reports[0]?.date;
  if (targetDate && targetDate !== state.report?.date) return loadReportByDate(targetDate, route);
  applyRoute(route); renderReport(); applyAnchor();
}

function applyAnchor() {
  if (!state.report) return;
  const id = location.hash.slice(1);
  if (!/^[CDE]\d+$/.test(id)) return;
  if (id.startsWith("D")) { openDeep(id, true); return; }
  if (id.startsWith("E") || id.startsWith("C")) {
    state.activeView = id.startsWith("E") ? "evidence" : "core"; state.activeDirection = "all"; state.activeQuery = ""; state.activeStrength = "all";
    nodes.searchInput.value = ""; renderReport(); syncUrl(false, id);
  }
  const target = document.getElementById(id);
  if (target && !target.closest('[hidden]')) {
    target.scrollIntoView({ block: "center", behavior: "instant" });
    target.setAttribute("tabindex", "-1"); target.focus({ preventScroll: true });
  }
}

function initEntrance() {
  let seen = false;
  try { seen = localStorage.getItem("inforadar-entered") === "1" || returningReader; } catch { /* Optional storage. */ }
  if (!seen && !location.search && !location.hash) showEntrance();
  else document.body.dataset.stage = "reading";
}

function showEntrance() {
  closeDrawer(false);
  state.entryReturnFocus = document.activeElement;
  state.entryOpen = true; nodes.entrance.hidden = false;
  document.querySelector("#enterReader").innerHTML = `${state.report ? "继续阅读本期晨报" : "进入今日晨报"} <span aria-hidden="true">↗</span>`;
  nodes.shell.inert = true; document.body.dataset.stage = "entry";
  state.fx?.update({ mode: "entrance", intensity: undefined, paused: false });
  document.querySelector("#enterReader").focus({ preventScroll: true });
}

function enterReader() {
  state.entryOpen = false; nodes.entrance.hidden = true;
  nodes.shell.inert = false; document.body.dataset.stage = "reading";
  try { localStorage.setItem("inforadar-entered", "1"); } catch { /* Optional storage. */ }
  state.fx?.update({ mode: "reading", intensity: .5, paused: state.activeView === "evidence" });
  if (state.entryReturnFocus?.isConnected && state.entryReturnFocus !== document.body) state.entryReturnFocus.focus({ preventScroll: true });
  else nodes.readerMain.focus({ preventScroll: true });
}

function trackSelection() {
  const selection = window.getSelection ? window.getSelection() : null;
  const selected = String(selection || "").trim();
  if (!selected || selected.length < 8) return;
  const anchorElement = selection?.anchorNode?.nodeType === 1 ? selection.anchorNode : selection?.anchorNode?.parentElement;
  const cardTarget = anchorElement?.closest?.(".card")?.querySelector?.(".trackTarget");
  const itemContext = cardTarget
    ? {
        item_layer: cardTarget.dataset.trackLayer || "",
        item_id: cardTarget.dataset.trackId || "",
        direction_id: cardTarget.dataset.trackDirection || "",
        source_category: cardTarget.dataset.trackSourceCategory || "",
      }
    : state.currentDeepContext || {};
  trackEvent("text_select", {
    ...itemContext,
    selected_text_excerpt: selected.slice(0, 120),
    selected_text_length: selected.length,
  });
}

function getOrCreateSessionId() {
  const key = "info_radar_session_id";
  try {
    const existing = window.localStorage.getItem(key);
    if (existing) return existing;
    const created = `s_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
    window.localStorage.setItem(key, created);
    return created;
  } catch {
    return `s_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
  }
}

function createAnonymousId(prefix) {
  return `${prefix}_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 10)}`;
}

function getOrCreateVisit() {
  const key = "info_radar_visit";
  const now = Date.now();
  try {
    const stored = JSON.parse(window.localStorage.getItem(key) || "null");
    if (stored?.visitId && now - Number(stored.lastActivityAt || 0) < VISIT_TIMEOUT_MS) {
      return { visitId: stored.visitId, lastActivityAt: now };
    }
  } catch {
    // Fall through to a fresh anonymous visit.
  }
  const visit = { visitId: createAnonymousId("v"), lastActivityAt: now };
  persistVisit(visit);
  return visit;
}

function persistVisit(visit) {
  try {
    window.localStorage.setItem("info_radar_visit", JSON.stringify(visit));
  } catch {
    // Analytics remains best-effort when localStorage is unavailable.
  }
}

function markUserActivity() {
  const now = Date.now();
  if (now - state.lastInteractionAt >= VISIT_TIMEOUT_MS) {
    state.visitId = createAnonymousId("v");
  }
  state.lastInteractionAt = now;
  if (now - state.lastVisitPersistedAt >= 5000) {
    state.lastVisitPersistedAt = now;
    persistVisit({ visitId: state.visitId, lastActivityAt: now });
  }
}

function trackEvent(eventType, payload = {}) {
  if (!state.report) return;
  const event = {
    event_type: eventType,
    event_id: createAnonymousId("e"),
    session_id: state.sessionId,
    visit_id: state.visitId,
    report_date: state.report.date,
    created_at: new Date().toISOString(),
    scroll_depth: currentScrollDepth(),
    ...payload,
  };
  state.eventQueue.push(event);
  if (state.eventQueue.length >= 8) flushAnalyticsEvents();
}

function flushAnalyticsEvents(useBeacon = false) {
  if (!state.eventQueue.length) return;
  const events = state.eventQueue.splice(0, state.eventQueue.length);
  const body = JSON.stringify({ events });
  if (useBeacon && navigator.sendBeacon) {
    navigator.sendBeacon("/api/analytics/events", new Blob([body], { type: "application/json" }));
    return;
  }
  fetch("/api/analytics/events", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
    keepalive: true,
  }).catch(() => {
    state.eventQueue.unshift(...events.slice(-20));
  });
}

function flushHeartbeat() {
  const now = Date.now();
  const duration = now - state.lastHeartbeatAt;
  state.lastHeartbeatAt = now;
  if (document.hidden || now - state.lastInteractionAt > USER_IDLE_TIMEOUT_MS || duration < 1000) return;
  trackEvent("page_heartbeat", { duration_ms: Math.min(duration, HEARTBEAT_INTERVAL_MS) });
}

function setupItemTracking() {
  if (state.itemObserver) {
    state.itemObserver.disconnect();
    state.itemObserver = null;
  }
  flushVisibleItemDurations();
  if (!("IntersectionObserver" in window)) return;
  state.itemObserver = new IntersectionObserver(handleItemIntersections, { threshold: [0, 0.35, 0.7] });
  document.querySelectorAll(".trackTarget").forEach((target) => {
    const card = target.closest(".card");
    if (card) state.itemObserver.observe(card);
  });
}

function handleItemIntersections(entries) {
  const now = Date.now();
  entries.forEach((entry) => {
    const target = entry.target.querySelector(".trackTarget");
    if (!target) return;
    const itemKey = `${target.dataset.trackLayer}:${target.dataset.trackId}`;
    if (entry.isIntersecting && entry.intersectionRatio >= 0.35) {
      if (!state.visibleItems.has(itemKey)) {
        state.visibleItems.set(itemKey, {
          startedAt: now,
          item_layer: target.dataset.trackLayer,
          item_id: target.dataset.trackId,
          direction_id: target.dataset.trackDirection,
          source_category: target.dataset.trackSourceCategory,
        });
      }
      return;
    }
    flushVisibleItemDuration(itemKey, now);
  });
}

function flushVisibleItemDurations() {
  const now = Date.now();
  Array.from(state.visibleItems.keys()).forEach((itemKey) => flushVisibleItemDuration(itemKey, now));
}

function flushVisibleItemDuration(itemKey, now = Date.now()) {
  const visible = state.visibleItems.get(itemKey);
  if (!visible) return;
  state.visibleItems.delete(itemKey);
  const duration = now - visible.startedAt;
  if (duration < 900) return;
  trackEvent("item_view", {
    item_layer: visible.item_layer,
    item_id: visible.item_id,
    direction_id: visible.direction_id,
    source_category: visible.source_category,
    duration_ms: duration,
  });
}

function currentScrollDepth() {
  const scrollable = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
  return Math.round(Math.min(100, Math.max(0, window.scrollY / scrollable) * 100));
}

function initAmbientFx() {
  // Controls are ready before the shader is fetched and progressively revealed.
  requestAnimationFrame(() => {
    state.fx = new window.BlackholeBackground(document.querySelector("#blackholeBackground"), {
      mode: state.entryOpen ? "entrance" : "reading",
      intensity: state.entryOpen ? undefined : state.activeView === "core" ? .5 : .32,
      paused: !nodes.drawerBackdrop.hidden || state.activeView === "evidence",
    });
  });
}
