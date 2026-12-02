import { apiPost } from "../api.js";
import {
  $,
  command,
  consoleButton,
  el,
  icon,
  isManifestMissing,
  note,
  panel,
  selectControl,
  textField,
  workspaceRequired,
} from "../ui.js";

export function mergeSettingsDraft(draft, next, previous) {
  return Object.fromEntries(Object.keys(next).map((key) => [
    key,
    !draft || JSON.stringify(draft[key]) === JSON.stringify(previous?.[key])
      ? next[key]
      : draft[key],
  ]));
}

function setPreferenceFeedback(message) {
  const status = $("preference-feedback");
  status.hidden = !message;
  status.textContent = message;
}

function toolAvailable(settingsDraft, tool) {
  return !settingsDraft.disabled_tools.includes(tool.name) &&
    !settingsDraft.disabled_categories.includes(tool.category);
}

function enabledToolsSummary(configuration, settingsDraft) {
  const tools = configuration.managed_tools;
  const enabled = tools.filter((tool) => toolAvailable(settingsDraft, tool)).length;
  return `${enabled} of ${tools.length} tools enabled. Help and compact invocation remain available.`;
}

export function syncSettingsForm(ctx) {
  const { configuration, settingsDraft, settingsMessage, settingsSaving } = ctx.state;
  for (const id of ["settings-message", "tools-message"]) {
    const status = $(id);
    if (!status) continue;
    status.textContent = settingsMessage;
    status.dataset.state = settingsMessage.startsWith("Could not") ? "error" : "";
  }
  const summary = $("settings-tools-summary");
  if (summary && configuration && settingsDraft)
    summary.textContent = enabledToolsSummary(configuration, settingsDraft);
  if (settingsDraft && configuration) {
    for (const checkbox of document.querySelectorAll("#tools-body [data-tool]")) {
      checkbox.checked = !settingsDraft.disabled_tools.includes(checkbox.dataset.tool);
      checkbox.disabled = settingsSaving || settingsDraft.disabled_categories.includes(checkbox.dataset.category);
    }
    for (const checkbox of document.querySelectorAll("#tools-body [data-category-toggle]")) {
      checkbox.checked = !settingsDraft.disabled_categories.includes(checkbox.dataset.categoryToggle);
      checkbox.disabled = settingsSaving;
    }
    for (const checkbox of document.querySelectorAll("#tools-body [data-scope]")) {
      checkbox.checked = settingsDraft.mcp_categories === null || settingsDraft.mcp_categories.includes(checkbox.dataset.scope);
      checkbox.disabled = settingsSaving || settingsDraft.mcp_categories === null;
    }
    for (const count of document.querySelectorAll("#tools-body [data-category-count]")) {
      const tools = configuration.managed_tools.filter((tool) => tool.category === count.dataset.categoryCount);
      count.textContent = `${tools.filter((tool) => toolAvailable(settingsDraft, tool)).length} of ${tools.length} tools available`;
    }
    const allScope = $("all-agent-categories");
    if (allScope) {
      allScope.checked = settingsDraft.mcp_categories === null;
      allScope.disabled = settingsSaving;
    }
  }
  $("save-tools-settings").disabled = settingsSaving;
  const save = $("settings-save");
  const reset = $("settings-reset");
  if (save) save.disabled = settingsSaving;
  if (reset) reset.disabled = settingsSaving;
  if ($("theme-toggle")) $("theme-toggle").disabled = !configuration || settingsSaving;
  if ($("collapse-nav")) $("collapse-nav").disabled = !configuration || settingsSaving;
}

export function applySettings(ctx, settings) {
  if (!settings) return;
  ctx.applyTheme(settings.theme);
  ctx.collapse(settings.sidebar_collapsed);
}

export function validateSettingsDraft(settingsDraft) {
  if (!settingsDraft || !["system", "light", "dark"].includes(settingsDraft.theme))
    return "Choose system, light, or dark theme.";
  for (const [key, label, minimum, maximum] of [
    ["refresh_seconds", "Refresh interval", 1, 60],
    ["history_limit", "Run history limit", 1, 200],
  ]) {
    const value = settingsDraft[key];
    if (!Number.isInteger(value) || value < minimum || value > maximum)
      return `${label} must be between ${minimum} and ${maximum}.`;
  }
  return "";
}

export async function persistSettings(ctx, candidate, source = "form") {
  const { state } = ctx;
  if (state.settingsSaving) return;
  const previous = { ...state.configuration.settings };
  const draftAtRequest = { ...state.settingsDraft };
  const snapshot = { ...candidate };
  state.settingsSaving = true;
  state.settingsMessage = source === "reset" ? "Resetting defaults…" : "Saving settings…";
  if (source === "preference") setPreferenceFeedback(state.settingsMessage);
  syncSettingsForm(ctx);
  try {
    const response = await apiPost("/api/settings", snapshot, state.activeWorkspace, state.csrfToken);
    state.configuration.settings = response.settings;
    state.configuration.settings_path = response.settings_path;
    state.settingsVersion += 1;
    state.settingsDraft = Object.fromEntries(
      Object.keys(state.configuration.settings_defaults).map((key) => [
        key,
        JSON.stringify(state.settingsDraft[key]) !== JSON.stringify(draftAtRequest[key])
          ? state.settingsDraft[key]
          : source === "preference" && JSON.stringify(draftAtRequest[key]) !== JSON.stringify(previous[key])
            ? draftAtRequest[key]
            : response.settings[key],
      ]),
    );
    applySettings(ctx, state.settingsDraft);
    const hasUnsavedChanges = Object.keys(response.settings).some(
      (key) => JSON.stringify(state.settingsDraft[key]) !== JSON.stringify(response.settings[key]),
    );
    state.settingsMessage = hasUnsavedChanges
      ? "Settings saved. Unsaved changes remain."
      : source === "reset"
        ? "Defaults saved."
        : "Settings saved.";
    if (source === "preference") setPreferenceFeedback(state.settingsMessage);
  } catch (error) {
    state.settingsMessage = `Could not save settings: ${error.message}`;
    if (source === "preference") setPreferenceFeedback(state.settingsMessage);
  } finally {
    state.settingsSaving = false;
    syncSettingsForm(ctx);
    ctx.refresh().catch(ctx.showError);
  }
}

export function saveSettingsDraft(ctx) {
  const error = validateSettingsDraft(ctx.state.settingsDraft);
  if (error) {
    ctx.state.settingsMessage = `Could not save settings: ${error}`;
    syncSettingsForm(ctx);
    return;
  }
  persistSettings(ctx, ctx.state.settingsDraft);
}

export function resetSettings(ctx) {
  ctx.state.settingsDraft = { ...ctx.state.configuration.settings_defaults };
  ctx.state.settingsMessage = "Resetting defaults…";
  applySettings(ctx, ctx.state.settingsDraft);
  ctx.render();
  persistSettings(ctx, ctx.state.settingsDraft, "reset");
}

export function updatePreference(ctx, key, value) {
  if (!ctx.state.configuration || ctx.state.settingsSaving) return;
  ctx.state.settingsDraft = { ...ctx.state.settingsDraft, [key]: value };
  applySettings(ctx, ctx.state.settingsDraft);
  persistSettings(ctx, { ...ctx.state.configuration.settings, [key]: value }, "preference");
}

export function showTools(ctx) {
  const { configuration, settingsMessage } = ctx.state;
  const tools = configuration.managed_tools;
  const title = "Tools available to agents";
  const search = textField("Search tools", "", "search");
  const list = el("div", null, "tools-list");
  const count = el("p", null, "small quiet");
  const status = el("p", settingsMessage, "settings-message");
  const category = selectControl("Category", [
    ["", "All categories"],
    ...configuration.categories
      .filter((group) => tools.some((tool) => tool.category === group.id))
      .map((group) => [group.id, group.label]),
  ], "");
  search.id = "tools-search";
  search.setAttribute("autofocus", "");
  count.setAttribute("role", "status");
  status.id = "tools-message";
  status.setAttribute("role", "status");
  const filter = () => {
    const query = search.value.trim().toLowerCase();
    const matched = tools.filter((tool) =>
      (!category.value || tool.category === category.value) &&
      `${tool.name} ${tool.description}`.toLowerCase().includes(query),
    );
    list.replaceChildren();
    for (const group of configuration.categories) {
      const members = matched.filter((tool) => tool.category === group.id);
      if (!members.length) continue;
      const section = el("section", null, "tool-category");
      section.append(el("h3", group.label));
      const available = el("p", null, "field-help");
      available.dataset.categoryCount = group.id;
      for (const [key, text] of [["categoryToggle", "Enable category"], ["scope", "Include in agent scope"]]) {
        const checkbox = el("md-checkbox");
        const label = el("label", null, "form-checkbox");
        checkbox.dataset[key] = group.id;
        checkbox.setAttribute("aria-label", `${text}: ${group.label}`);
        label.append(checkbox, el("span", text));
        section.append(label);
      }
      section.append(available);
      for (const tool of members) {
        const checkbox = el("md-checkbox");
        const label = el("span");
        const item = el("label", null, "form-checkbox tool-option");
        checkbox.dataset.tool = tool.name;
        checkbox.dataset.category = tool.category;
        checkbox.setAttribute("aria-label", tool.name);
        label.append(el("span", tool.name), el("span", tool.description, "field-help"));
        item.append(checkbox, label);
        section.append(item);
      }
      list.append(section);
    }
    if (!matched.length) list.append(el("p", "No tools match your search.", "field-help"));
    count.textContent = `${matched.length} of ${tools.length} tools shown`;
    syncSettingsForm(ctx);
  };
  search.addEventListener("input", filter);
  category.addEventListener("input", filter);
  const change = (event) => {
    if (ctx.state.settingsSaving) return;
    const data = event.target.dataset;
    if (event.target.id === "all-agent-categories") {
      ctx.state.settingsDraft.mcp_categories = event.target.checked ? null : [];
    } else {
      const key = data.tool ? "disabled_tools" : data.categoryToggle ? "disabled_categories" : "mcp_categories";
      const name = data.tool || data.categoryToggle || data.scope;
      if (!name) return;
      const values = new Set(ctx.state.settingsDraft[key]);
      const include = key === "mcp_categories" ? event.target.checked : !event.target.checked;
      if (include) values.add(name);
      else values.delete(name);
      ctx.state.settingsDraft[key] = [...values].sort();
    }
    ctx.state.settingsMessage = "Unsaved settings.";
    syncSettingsForm(ctx);
  };
  list.addEventListener("input", change);
  const scope = el("label", null, "form-checkbox");
  const allScope = el("md-checkbox");
  allScope.id = "all-agent-categories";
  allScope.setAttribute("aria-label", "Include all enabled categories in agent scope");
  allScope.addEventListener("input", change);
  scope.append(allScope, el("span", "Include all enabled categories in agent scope"));
  $("tools-title").textContent = title;
  $("tools-dialog").setAttribute("aria-label", title);
  $("save-tools-settings").hidden = false;
  status.hidden = false;
  $("tools-body").replaceChildren(
    el("p", "Category switches preserve individual tool choices. Agent scope only narrows enabled tools. Save changes; reconnect agents after changing exposure or scope.", "field-help"),
    search, category, scope, count, list, status,
  );
  filter();
  $("tools-dialog").show();
}

export function settingsForm(ctx) {
  const { configuration, settingsDraft, settingsMessage } = ctx.state;
  const form = el("form", null, "settings-form");
  const fields = el("div", null, "form-grid");
  form.id = "settings-form";
  const themeField = el("div", null, "form-field");
  const theme = selectControl("Color theme", [
    ["system", "Use system setting"],
    ["light", "Light"],
    ["dark", "Dark"],
  ], settingsDraft.theme);
  theme.id = "settings-theme";
  theme.dataset.setting = "theme";
  theme.supportingText = "Follow the device theme or choose one.";
  themeField.append(theme);
  fields.append(themeField);
  const exposure = selectControl("MCP exposure", [
    ["compact", "Compact: help and invoke"],
    ["named", "Named: individual tools"],
  ], settingsDraft.mcp_exposure);
  exposure.dataset.setting = "mcp_exposure";
  exposure.supportingText = "Compact loads schemas on request. Named preserves individual tool approval controls. Applies on reconnect.";
  fields.append(exposure);

  const refreshField = el("div", null, "form-field");
  const refreshInput = textField(
    "Refresh interval in seconds",
    settingsDraft.refresh_seconds,
    "number",
    "Refresh workspace status and runs every 1 to 60 seconds.",
  );
  refreshInput.id = "settings-refresh-seconds";
  refreshInput.dataset.setting = "refresh_seconds";
  refreshInput.min = "1";
  refreshInput.max = "60";
  refreshInput.step = "1";
  refreshField.append(refreshInput);
  fields.append(refreshField);

  const historyField = el("div", null, "form-field");
  const historyInput = textField(
    "Recent runs to load",
    settingsDraft.history_limit,
    "number",
    "Load between 1 and 200 recent runs.",
  );
  historyInput.id = "settings-history-limit";
  historyInput.dataset.setting = "history_limit";
  historyInput.min = "1";
  historyInput.max = "200";
  historyInput.step = "1";
  historyField.append(historyInput);
  fields.append(historyField);

  const sidebar = el("md-switch");
  sidebar.id = "settings-sidebar-collapsed";
  sidebar.dataset.setting = "sidebar_collapsed";
  sidebar.selected = settingsDraft.sidebar_collapsed;
  sidebar.setAttribute("aria-label", "Keep the sidebar collapsed");
  const toggle = el("label", null, "form-checkbox");
  toggle.append(sidebar, el("span", "Keep the sidebar collapsed"));
  fields.append(toggle);
  form.append(fields);

  const tools = el("div");
  const show = consoleButton("Show tools", "outlined");
  const summary = el("p", null, "field-help");
  show.setAttribute("aria-haspopup", "dialog");
  show.onclick = () => showTools(ctx);
  summary.id = "settings-tools-summary";
  summary.textContent = enabledToolsSummary(configuration, settingsDraft);
  tools.append(show, summary);
  form.append(tools);

  const status = el("p", settingsMessage, "settings-message");
  status.id = "settings-message";
  status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite");
  const actions = el("div", null, "form-actions");
  const save = el("md-filled-button", "Save settings");
  save.type = "submit";
  save.id = "settings-save";
  const reset = consoleButton("Reset defaults", "text");
  reset.id = "settings-reset";
  reset.onclick = () => resetSettings(ctx);
  actions.append(save, reset);
  form.append(status, actions);
  const change = (event) => {
    const key = event.target.dataset.setting;
    if (!key) return;
    if (key === "sidebar_collapsed") ctx.state.settingsDraft[key] = event.target.selected;
    else if (key === "refresh_seconds" || key === "history_limit")
      ctx.state.settingsDraft[key] = event.target.value === "" ? "" : Number(event.target.value);
    else ctx.state.settingsDraft[key] = event.target.value;
    ctx.state.settingsMessage = "Unsaved settings.";
    applySettings(ctx, ctx.state.settingsDraft);
    syncSettingsForm(ctx);
  };
  form.addEventListener("input", change);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    saveSettingsDraft(ctx);
  });
  return form;
}

export function launcherSettingsForm(ctx) {
  const { configuration, launcherDraft, launcherMessage, launcherSaving } = ctx.state;
  const form = el("form", null, "settings-form");
  const fields = el("div", null, "form-grid");
  form.id = "launcher-settings-form";
  form.append(el("p", configuration.launcher_settings_path, "small quiet"));
  for (const [name, labelText, type] of [
    ["project", "Default repository", "text"],
    ["port", "Web console port", "number"],
    ["open_browser", "Open browser with vkit console", "checkbox"],
  ]) {
    const field = el(
      type === "checkbox" ? "label" : "div",
      null,
      type === "checkbox" ? "form-checkbox" : "form-field",
    );
    const input = type === "checkbox"
      ? el("md-switch")
      : textField(labelText, launcherDraft[name], type === "number" ? "number" : "text");
    const label = el("span", labelText);
    input.id = `launcher-${name}`;
    input.disabled = launcherSaving;
    if (type === "checkbox") {
      input.selected = launcherDraft[name];
      input.setAttribute("aria-label", labelText);
    }
    if (name === "port") {
      input.min = "0";
      input.max = "65535";
      input.step = "1";
      input.required = true;
    }
    if (type !== "checkbox")
      input.supportingText = name === "project"
        ? "Use an absolute path. Blank uses the current directory."
        : "Use 0 to choose a free port. Applies when the server next starts.";
    input.addEventListener("input", () => {
      ctx.state.launcherDraft[name] = type === "checkbox"
        ? input.selected
        : type === "number"
          ? (input.value === "" ? "" : Number(input.value))
          : input.value.trim() || null;
    });
    if (type === "checkbox") field.append(input, label);
    else field.append(input);
    fields.append(field);
  }
  const status = el("p", launcherMessage, "settings-message");
  const save = el("md-filled-button", "Save launch defaults");
  status.setAttribute("role", "status");
  save.type = "submit";
  save.disabled = launcherSaving;
  form.append(fields, status, save);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (ctx.state.launcherSaving) return;
    const portValue = ctx.state.launcherDraft.port;
    if (portValue === "" || !Number.isInteger(portValue) || portValue < 0 || portValue > 65535) {
      ctx.state.launcherMessage = "Could not save launch defaults: Web console port must be a whole number between 0 and 65535.";
      ctx.render();
      return;
    }
    const candidate = { ...ctx.state.launcherDraft };
    ctx.state.launcherSaving = true;
    ctx.state.launcherMessage = "Saving launch defaults...";
    ctx.render();
    try {
      const response = await apiPost("/api/launcher-settings", candidate, ctx.state.activeWorkspace, ctx.state.csrfToken);
      ctx.state.launcherDraft = mergeSettingsDraft(ctx.state.launcherDraft, response.settings, candidate);
      ctx.state.configuration.launcher_settings = response.settings;
      ctx.state.settingsVersion += 1;
      ctx.state.launcherMessage = "Launch defaults saved. They apply to the next command or launch.";
    } catch (error) {
      ctx.state.launcherMessage = `Could not save launch defaults: ${error.message}`;
    } finally {
      ctx.state.launcherSaving = false;
      ctx.render();
      ctx.refresh().catch(ctx.showError);
    }
  });
  return form;
}

export function setup(ctx) {
  const { activeWorkspace, report, configuration, doctorReport } = ctx.state;
  if (activeWorkspace === "all")
    return workspaceRequired("Project setup and tool settings");
  const doctor = doctorReport || configuration.doctor || null;
  if (!doctor && !ctx.state.doctorLoading) {
    ctx.loadDoctor().catch(ctx.showError);
  }
  const isSetup = isManifestMissing(report.manifest_error);
  const hasManifestError = Boolean(report.manifest_error);
  const fragment = document.createDocumentFragment();
  const grid = el("div", null, "overview-grid");
  const project = el("div", null, "panel-body");
  const definitions = el("dl", null, "definition-list");
  for (const [name, value] of [
    ["Repository", report.project],
    ["Evidence storage", doctor?.state_root || configuration.state_root || "Loading…"],
    ["Console settings", configuration.settings_path],
    ["Check definitions", "verification/manifest.json"],
    ["Feature map", "verification/features.json"],
    ["Version", configuration.version],
  ]) {
    const pair = el("div");
    pair.append(el("dt", name), el("dd", value));
    definitions.append(pair);
  }
  project.append(
    definitions,
    note(
      "Input identity",
      "Evidence depends on check definitions, input contents, and any pinned baseline. Undeclared dependencies can leave evidence apparently fresh.",
    ),
  );
  const prerequisites = el("div", null, "panel-body");
  if (!doctor) {
    prerequisites.append(el("p", "Checking required tools…", "small quiet"));
  } else {
    const tools = new Map();
    for (const f of doctor.findings) {
      const key = f.prerequisite || f.check;
      if (!tools.has(key)) tools.set(key, { ...f, checks: [] });
      tools.get(key).checks.push(f.check);
    }
    for (const [name, item] of tools) {
      const status = el("div", null, "tool-status");
      const copy = el("div", null, "row-copy");
      copy.append(el("h3", name), el("p", item.detail));
      status.append(
        icon(item.ok ? "check" : "error"),
        copy,
        el("span", item.ok ? "Available" : "Missing", `status-badge ${item.ok ? "success" : "warning"}`),
      );
      prerequisites.append(status);
    }
    if (!tools.size)
      prerequisites.append(
        el("p", "No prerequisites are declared by the registered checks.", "small quiet"),
      );
  }
  grid.append(
    panel(
      isSetup ? "Not set up" : "Project",
      isSetup
        ? "Ask your agent to define checks in verification/manifest.json and map application behavior in verification/features.json. Review the definitions with vkit accept --project <repository>, then open Checks to run them and Runs to inspect results."
        : hasManifestError
          ? `VKit could not load verification/manifest.json: ${report.manifest_error}`
          : configuration.description,
      [project],
    ),
    panel("Required tools", "Availability in the console server’s environment", [prerequisites]),
  );
  const connection = el("div", null, "panel-body");
  connection.append(
    command(JSON.stringify(configuration.mcp_config, null, 2), "MCP configuration"),
    note(
      "Selected repository",
      "This configuration uses the current repository and Python environment. Paste it into your agent application's MCP settings, reconnect, and ask the agent to call help. The agent starts its own server; this web console can be closed.",
    ),
  );
  fragment.append(
    grid,
    panel(
      "Launch defaults",
      "Saved for this user, outside repositories. Explicit CLI options override these values.",
      [launcherSettingsForm(ctx)],
    ),
    panel(
      "Project settings",
      "Preferences and tool availability are saved for this project.",
      [settingsForm(ctx)],
    ),
    el("h2", "Connect an agent", "section-label"),
    panel(
      "MCP over stdio",
      "Copy this JSON into your agent application's MCP configuration.",
      [connection],
    ),
  );
  return fragment;
}
