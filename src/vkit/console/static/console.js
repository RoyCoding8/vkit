import "/assets/material.js";
import { apiGet, apiPost, connectEvents } from "./js/api.js";
import { $, el, empty, icon, pages, workspaceRequired } from "./js/ui.js";
import { checks, refreshRun, runHistory, showCheck } from "./js/views/execution.js";
import { allProposalItems, capabilities, featureMap, overview, proposals } from "./js/views/overview.js";
import {
  applySettings,
  mergeSettingsDraft,
  saveSettingsDraft,
  setup,
  syncSettingsForm,
  updatePreference,
} from "./js/views/settings.js";

const state = {
  report: null,
  runs: [],
  configuration: null,
  doctorReport: null,
  doctorLoading: false,
  workspaceRegistry: null,
  workspaceSummary: [],
  workspaceSummaryReady: false,
  activeWorkspace: "",
  workspaceVisited: false,
  csrfToken: "",
  workspaceSaving: false,
  signature: "",
  refreshing: null,
  selectedRun: null,
  stream: "stdout",
  search: "",
  kind: "",
  activePage: "",
  settingsVersion: 0,
  settingsDraft: null,
  settingsMessage: "",
  settingsSaving: false,
  launcherDraft: null,
  launcherMessage: "",
  launcherSaving: false,
  execution: {
    pending: new Set(),
    checksMessage: "",
    runsMessage: "",
  },
};

let eventSource = null;
let eventWorkspace = "";

const systemTheme = matchMedia("(prefers-color-scheme: dark)");
let themePreference = "system";

function applyTheme(preference) {
  themePreference = preference;
  const mode = preference === "system" ? (systemTheme.matches ? "dark" : "light") : preference;
  document.documentElement.dataset.theme = mode;
  const next = mode === "dark" ? "light" : "dark";
  $("theme-icon").setAttribute("href", `/assets/icons.svg#${next}`);
  $("theme-toggle").setAttribute("aria-label", `Switch to ${next} theme`);
  $("theme-toggle").title = `Switch to ${next} theme`;
}

function collapse(collapsed) {
  document.body.classList.toggle("nav-collapsed", collapsed);
  $("collapse-nav").setAttribute("aria-expanded", String(!collapsed));
  $("collapse-nav").setAttribute(
    "aria-label",
    collapsed ? "Expand sidebar" : "Collapse sidebar",
  );
}

function showError(error) {
  $("connection-error").hidden = false;
  $("connection-error").textContent =
    `Unable to refresh: ${error.message}. Showing the last received evidence.`;
  document.body.classList.add("disconnected");
}

function showWorkspaceUnavailable(message) {
  $("page-eyebrow").textContent = "WORKSPACE";
  $("page-title").textContent = "Workspace unavailable";
  $("page-description").textContent = "Choose a remembered workspace or add its current repository path in the left panel.";
  $("view").replaceChildren(empty("Select another workspace", message));
}

async function loadDoctor() {
  if (state.doctorLoading || !state.activeWorkspace || state.activeWorkspace === "all") return;
  const workspace = state.activeWorkspace;
  state.doctorLoading = true;
  try {
    const result = await apiGet("/api/doctor", workspace);
    if (workspace === state.activeWorkspace) {
      state.doctorReport = result;
      if (state.activePage === "setup") render();
    }
  } finally {
    state.doctorLoading = false;
  }
}

const ctx = {
  state,
  render,
  refresh,
  showError,
  applyTheme,
  collapse,
  loadDoctor,
  showCheck: (id) => showCheck(ctx, id),
};

function render() {
  const focused = document.activeElement;
  const focusId = focused?.id;
  const start = focused?.selectionStart;
  const end = focused?.selectionEnd;
  const openedFeatures = [...$("view").querySelectorAll("details[open]")].map(
    (d) => d.dataset.feature,
  );
  let [, , eyebrow, title, description] = pages[state.activePage];
  if (state.activeWorkspace === "all" && state.activePage === "overview") {
    eyebrow = "ALL WORKSPACES";
    title = "Workspace overview";
  } else if (state.activeWorkspace === "all" && state.activePage === "proposals") {
    eyebrow = "ALL WORKSPACES";
    title = "Pending proposal inbox";
    description = "Review suggestions across remembered workspaces, then open each one in its owning project.";
  }
  $("breadcrumb").textContent = pages[state.activePage][0];
  $("page-eyebrow").textContent = eyebrow;
  $("page-title").textContent = title;
  $("page-description").textContent = state.activeWorkspace === "all" && state.activePage === "overview"
    ? "Review remembered workspaces and pending proposals, then open a workspace for its evidence and actions."
    : description;
  for (const nav of $("navigation").querySelectorAll("a")) {
    if (nav.dataset.page === state.activePage) nav.setAttribute("aria-current", "page");
    else nav.removeAttribute("aria-current");
  }
  const counts = state.activeWorkspace === "all"
    ? {
        checks: state.workspaceSummary.reduce((n, workspace) => n + (workspace.checks?.length || 0), 0),
        proposals: allProposalItems(state.workspaceSummary).length,
      }
    : {
        checks: state.report?.checks.length || 0,
        runs: state.runs.length,
        features: state.report?.features.length || 0,
        proposals: state.report?.proposals.length || 0,
      };
  for (const node of $("navigation").querySelectorAll(".nav-count"))
    node.textContent = counts[node.dataset.page] || "";
  const projectPages = new Set(["checks", "runs", "features", "setup"]);
  for (const nav of $("navigation").querySelectorAll("a[data-page]"))
    nav.hidden = state.activeWorkspace === "all" && projectPages.has(nav.dataset.page);
  const pageViews = {
    overview: () => overview(ctx),
    checks: () => checks(ctx),
    runs: () => runHistory(ctx),
    capabilities: () => capabilities(ctx),
    features: () => featureMap(ctx),
    proposals: () => proposals(ctx),
    setup: () => setup(ctx),
  };
  $("view").replaceChildren(
    state.activeWorkspace === "all" && projectPages.has(state.activePage)
      ? workspaceRequired(pages[state.activePage][0])
      : pageViews[state.activePage](),
  );
  for (const details of $("view").querySelectorAll("details")) {
    if (details.dataset.feature)
      details.open = openedFeatures.includes(details.dataset.feature);
  }
  if (focusId) {
    const next = $(focusId);
    const restore = () => {
      if (!next?.isConnected || document.activeElement !== document.body) return;
      next.focus();
      if (start != null && end != null) {
        try {
          next.setSelectionRange(start, end);
        } catch {}
      }
    };
    if (next?.updateComplete) next.updateComplete.then(restore);
    else restore();
  }
}

function closeNavigation() {
  document.body.classList.remove("nav-open");
  document.querySelector(".workspace-main").inert = false;
  $("scrim").hidden = true;
  $("mobile-nav").setAttribute("aria-expanded", "false");
}

function route() {
  const [requested, runId] = location.hash.slice(1).split("/");
  const next = Object.hasOwn(pages, requested) ? requested : "overview";
  if (next !== state.activePage) {
    state.search = "";
    state.kind = "";
  }
  state.activePage = next;
  state.selectedRun = state.activeWorkspace !== "all" && next === "runs" && runId
    ? decodeURIComponent(runId)
    : null;
  $("detail-dialog").close();
  $("tools-dialog").close();
  closeNavigation();
  if (state.report || (state.activeWorkspace === "all" && state.workspaceSummaryReady)) {
    render();
    if (state.activeWorkspace !== "all") refreshRun(ctx).catch(showError);
  }
}

function syncWorkspacePicker() {
  if (!state.workspaceRegistry) return;
  const select = $("workspace-select");
  const selected = state.activeWorkspace;
  const rows = state.workspaceRegistry.workspaces || [];
  select.replaceChildren(new Option("All workspaces", "all"));
  for (const workspace of rows) {
    const summary = state.workspaceSummary.find((item) => item.id === workspace.id);
    const locationText = workspace.path ? ` · ${workspace.path}` : "";
    const label = `${workspace.name || workspace.path}${locationText}${summary?.available === false ? " · unavailable" : ""}`;
    const option = new Option(label, workspace.id);
    option.title = workspace.path || workspace.name || "";
    select.append(option);
  }
  if (selected && selected !== "all" && !rows.some((workspace) => workspace.id === selected))
    select.append(new Option("Unknown workspace", selected));
  select.value = selected || "all";
  select.disabled = false;
  $("workspace-help").textContent = selected === "all"
    ? "Combined overview and proposal inbox. Select a workspace for project actions."
    : rows.find((workspace) => workspace.id === selected)?.path || "This workspace is no longer in the registry.";
  $("project-path").textContent = selected === "all"
    ? `${rows.length} remembered workspace${rows.length === 1 ? "" : "s"}`
    : rows.find((workspace) => workspace.id === selected)?.path || "Workspace unavailable";
  $("version").textContent = `v${state.workspaceRegistry.version || ""}`;
}

function setInitialWorkspace(registry) {
  const url = new URL(window.location.href);
  if (!url.searchParams.has("workspace")) {
    const first = registry.default_workspace || registry.workspaces?.[0]?.id || "all";
    url.searchParams.set("workspace", first);
    window.history.replaceState(null, "", `${url.pathname}${url.search}${url.hash}`);
  }
  state.activeWorkspace = new URL(window.location.href).searchParams.get("workspace") || "all";
}

function ensureEventsStream() {
  if (state.activeWorkspace === eventWorkspace) return;
  if (eventSource) {
    eventSource.close();
    eventSource = null;
  }
  eventWorkspace = state.activeWorkspace;
  eventSource = connectEvents(state.activeWorkspace, () => {
    refresh().catch(showError);
  });
}

function workspacePickerChanged(event) {
  const next = event.target.value;
  const projectSettingsChanged = state.configuration && state.settingsDraft &&
    JSON.stringify(state.settingsDraft) !== JSON.stringify(state.configuration.settings);
  const launcherSettingsChanged = state.configuration && state.launcherDraft &&
    JSON.stringify(state.launcherDraft) !== JSON.stringify(state.configuration.launcher_settings);
  if ((projectSettingsChanged || launcherSettingsChanged) &&
    !window.confirm("Discard unsaved settings and switch workspaces?")) {
    event.target.value = state.activeWorkspace;
    return;
  }
  const url = new URL(window.location.href);
  url.searchParams.set("workspace", next);
  window.location.assign(`${url.pathname}${url.search}${url.hash}`);
}

function addWorkspace(event) {
  event.preventDefault();
  if (state.workspaceSaving) return;
  const input = $("workspace-path");
  const status = $("workspace-add-status");
  const submit = event.currentTarget.querySelector("button");
  const path = input.value.trim();
  if (!path) {
    status.textContent = "Enter a repository path.";
    return;
  }
  state.workspaceSaving = true;
  submit.disabled = true;
  status.dataset.state = "";
  status.textContent = "Remembering workspace…";
  apiPost("/api/workspaces", { path }, null, state.csrfToken)
    .then((response) => {
      const workspace = response.workspace || response;
      if (!workspace.id) throw new Error("The server did not return a workspace ID.");
      const url = new URL(window.location.href);
      url.searchParams.set("workspace", workspace.id);
      window.location.assign(`${url.pathname}${url.search}${url.hash}`);
    })
    .catch((error) => {
      status.dataset.state = "error";
      status.textContent = `Could not add workspace: ${error.message}`;
      state.workspaceSaving = false;
      submit.disabled = false;
    });
}

function refresh() {
  if (state.refreshing) return state.refreshing;
  state.refreshing = (async () => {
    const requestedSettingsVersion = state.settingsVersion;
    try {
      const nextRegistry = await apiGet("/api/workspaces", null);
      state.csrfToken = nextRegistry.csrf_token || "";
      state.workspaceRegistry = nextRegistry;
      setInitialWorkspace(nextRegistry);
      syncWorkspacePicker();
      if (state.activeWorkspace === "all") {
        ensureEventsStream();
        const summary = await apiGet("/api/workspaces/summary", null);
        state.workspaceSummary = summary.workspaces || [];
        state.workspaceSummaryReady = true;
        syncWorkspacePicker();
        state.report = null;
        state.runs = [];
        state.configuration = null;
        state.doctorReport = null;
        state.settingsDraft = null;
        state.launcherDraft = null;
        const nextSignature = JSON.stringify([state.workspaceRegistry, state.workspaceSummary]);
        if (state.signature !== nextSignature) {
          state.signature = nextSignature;
          render();
        }
        $("updated").textContent = `Updated ${new Date().toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`;
        $("connection-error").hidden = true;
        document.body.classList.remove("disconnected");
        return;
      }
      if (!(nextRegistry.workspaces || []).some((workspace) => workspace.id === state.activeWorkspace)) {
        state.workspaceSummary = [];
        state.report = null;
        state.runs = [];
        state.configuration = null;
        state.doctorReport = null;
        showWorkspaceUnavailable("This workspace ID is not in the registry. Choose another workspace or add its current path.");
        return;
      }
      if (!state.workspaceVisited) {
        await apiPost("/api/workspaces/visit", { id: state.activeWorkspace }, null, state.csrfToken);
        state.workspaceVisited = true;
      }
      ensureEventsStream();
      const nextConfig = await apiGet("/api/config?include_doctor=0", state.activeWorkspace);
      const [nextReport, nextRuns] = await Promise.all([
        apiGet("/api/status", state.activeWorkspace),
        apiGet(`/api/runs?limit=${nextConfig.settings.history_limit}`, state.activeWorkspace),
      ]);
      if (requestedSettingsVersion !== state.settingsVersion && state.configuration) {
        nextConfig.settings = state.configuration.settings;
        nextConfig.settings_path = state.configuration.settings_path;
        nextConfig.launcher_settings = state.configuration.launcher_settings;
      }
      const previousSettings = state.configuration?.settings;
      state.settingsDraft = mergeSettingsDraft(state.settingsDraft, nextConfig.settings, previousSettings);
      state.launcherDraft = mergeSettingsDraft(state.launcherDraft, nextConfig.launcher_settings, state.configuration?.launcher_settings);
      state.report = nextReport;
      state.runs = nextRuns;
      state.configuration = nextConfig;
      applySettings(ctx, state.settingsDraft);
      syncSettingsForm(ctx);
      const nextSignature = JSON.stringify([state.report, state.runs, state.configuration]);
      syncWorkspacePicker();
      $("version").textContent = `v${state.configuration.version}`;
      $("updated").textContent = `Updated ${new Date().toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}`;
      if (state.signature !== nextSignature) {
        state.signature = nextSignature;
        render();
      }
      await refreshRun(ctx);
      $("connection-error").hidden = true;
      document.body.classList.remove("disconnected");
    } catch (error) {
      showError(error);
      if (!state.report) showWorkspaceUnavailable(error.message);
    } finally {
      $("content").setAttribute("aria-busy", "false");
      state.refreshing = null;
    }
  })();
  return state.refreshing;
}

applyTheme("system");
systemTheme.addEventListener("change", () => {
  if (themePreference === "system") applyTheme("system");
});
$("theme-toggle").onclick = () => {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  updatePreference(ctx, "theme", next);
};
$("mobile-nav").onclick = () => {
  document.body.classList.add("nav-open");
  document.querySelector(".workspace-main").inert = true;
  $("scrim").hidden = false;
  $("mobile-nav").setAttribute("aria-expanded", "true");
  $("navigation").querySelector("a").focus();
};
$("scrim").onclick = () => {
  closeNavigation();
  $("mobile-nav").focus();
};
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.body.classList.contains("nav-open")) {
    closeNavigation();
    $("mobile-nav").focus();
  }
});
collapse(false);
$("collapse-nav").onclick = () => {
  const collapsed = !document.body.classList.contains("nav-collapsed");
  updatePreference(ctx, "sidebar_collapsed", collapsed);
};
$("close-detail").onclick = () => $("detail-dialog").close();
$("close-tools").onclick = () => $("tools-dialog").close();
$("save-tools-settings").onclick = () => saveSettingsDraft(ctx);
$("refresh").onclick = () => refresh();
$("workspace-select").addEventListener("change", workspacePickerChanged);
$("workspace-add-form").addEventListener("submit", addWorkspace);
for (const [id, [name, symbol]] of Object.entries(pages)) {
  if (id === "capabilities" || id === "setup")
    $("navigation").append(el("div", null, "nav-divider"));
  const entry = el("a", null, "nav-item");
  entry.href = `#${id}`;
  entry.dataset.page = id;
  entry.title = name;
  entry.setAttribute("aria-label", name);
  entry.append(icon(symbol), el("span", name, "nav-label"));
  const count = el("span", "", "nav-count");
  count.dataset.page = id;
  entry.append(count);
  $("navigation").append(entry);
}
window.addEventListener("hashchange", route);
route();
async function poll() {
  await refresh();
  setTimeout(
    poll,
    (state.configuration?.settings.refresh_seconds || state.workspaceRegistry?.settings_defaults?.refresh_seconds || 5) * 1000,
  );
}
poll();
