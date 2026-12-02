export const $ = (id) => document.getElementById(id);

export const pages = {
  overview: [
    "Overview",
    "dashboard",
    "YOUR WORKSPACE",
    "Verification at a glance",
    "What is known about your code, and where evidence is still needed.",
  ],
  checks: [
    "Checks",
    "checks",
    "REGISTERED VERIFICATION",
    "Checks",
    "Inspect each check, its inputs, and the scope of its evidence.",
  ],
  runs: [
    "Runs",
    "history",
    "EXECUTION HISTORY",
    "Runs",
    "Recorded outcomes, observations, measurements, and logs.",
  ],
  capabilities: [
    "Capabilities",
    "extension",
    "THE TOOL",
    "What vkit can verify",
    "Reusable verification methods, with explicit evidence and limits.",
  ],
  features: [
    "Feature map",
    "features",
    "APPLICATION COVERAGE",
    "Feature map",
    "What the application does, how to reach it, and which checks cover it.",
  ],
  proposals: [
    "Proposals",
    "proposals",
    "PENDING REVIEW",
    "Proposals",
    "Suggested checks, feature entries, and new files. Nothing is applied here.",
  ],
  setup: [
    "Setup & tools",
    "settings",
    "PROJECT CONFIGURATION",
    "Setup & tools",
    "Project configuration, tool availability, and connection details.",
  ],
};

export const methods = {
  scenario: [
    "Scenarios",
    "checks",
    "Run a reusable driver against named behaviors and collect its observations and measurements.",
    "Evidence covers the cases actually run. Performance budgets apply when declared.",
  ],
  pytest: [
    "Python tests",
    "code",
    "Execute the required pytest tests and record each test’s outcome.",
    "Required tests must run. Missing or skipped tests cannot establish a pass.",
  ],
  node_test: [
    "Node tests",
    "code",
    "Execute named Node tests and interpret the runner’s structured report.",
    "Evidence is limited to the required tests and inputs exercised.",
  ],
  property: [
    "Property tests",
    "science",
    "Search generated cases with Hypothesis for disagreement with an expected property or reference model.",
    "Sampling can find counterexamples; it does not prove the property for every input.",
  ],
  static: [
    "Static analysis",
    "rule",
    "Read analyzer findings and compare them with an accepted baseline.",
    "A pass means no new reported findings, not an absence of all possible defects.",
  ],
  lean: [
    "Lean proofs",
    "security",
    "Check formal statements with Lean and audit axioms. Agent-written proofs use comparator against frozen statements.",
    "The result applies to the formal statements. It needs a separate connection to application behavior.",
  ],
  tlc: [
    "Finite model checking",
    "features",
    "Explore a finite TLA+ model with TLC and check the declared properties.",
    "The result applies to that model and its recorded bounds. It does not verify the implementation.",
  ],
  verus: [
    "Verus proofs",
    "security",
    "Verify Rust specifications and required API contracts with Verus under a pinned toolchain.",
    "Source verification covers the declared contract. It is not a source-to-binary theorem.",
  ],
  kani: [
    "Kani model checking",
    "security",
    "Verify Rust harnesses with Kani bounded model checking under a pinned toolchain.",
    "Bounded checks apply to the declared harnesses and unwind limits.",
  ],
  external: [
    "External command",
    "code",
    "Run a registered external command and interpret its declared exit status or report.",
    "Evaluator content is external to the manifest; review command inputs and scope carefully.",
  ],
  model_compare: [
    "Model comparison",
    "features",
    "Compare two explicit finite transition models on named states, guards, and observations.",
    "Applies to explicit finite models only. It does not prove source code equivalence.",
  ],
  change_certify: [
    "Change certification",
    "rule",
    "Run shadow change analysis against a trusted target commit and accepted intent.",
    "Shadow analysis reports behavioral deltas without granting code approval.",
  ],
};

export const labels = {
  fresh_pass: ["Passed", "success"],
  fresh_fail: ["Failed", "error"],
  fresh_blocked: ["Blocked", "warning"],
  stale: ["Stale", "warning"],
  missing: ["Not run", ""],
  not_approved: ["Not accepted", "warning"],
  queued: ["Queued", "info"],
  running: ["Running", "info"],
  starting: ["Starting", "info"],
  done: ["Finished", ""],
  interrupted: ["Interrupted", "warning"],
  PASS: ["Pass", "success"],
  FAIL: ["Fail", "error"],
  BLOCKED: ["Blocked", "warning"],
  READY: ["Ready", "success"],
  READY_SCOPED: ["Ready (scoped)", "success"],
  REJECTED: ["Rejected", "error"],
  verified: ["Verified", "success"],
  unverified: ["Unverified", "warning"],
  UNKNOWN: ["Unknown", "warning"],
  UNAVAILABLE: ["Unavailable", "warning"],
  UNSUPPORTED: ["Unsupported", "warning"],
  COUNTEREXAMPLE: ["Counterexample", "warning"],
  BREAKING: ["Breaking", "warning"],
  INFEASIBLE: ["Infeasible", "warning"],
};

export function el(tag, text, cls) {
  const node = document.createElement(tag);
  if (text != null) node.textContent = text;
  if (cls) node.className = cls;
  return node;
}

export function icon(name, cls = "icon") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", cls);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("viewBox", "0 0 24 24");
  const use = document.createElementNS(svg.namespaceURI, "use");
  use.setAttribute("href", `/assets/icons.svg#${name}`);
  svg.append(use);
  return svg;
}

export function badge(state) {
  const [label, tone] = labels[state] || [state || "No result", ""];
  return el("span", label, `status-badge ${tone}`);
}

export function link(text, actionFn) {
  const button = el("md-text-button", text, "text-link");
  button.type = "button";
  button.onclick = actionFn;
  return button;
}

export function action(text, page, type = "md-text-button") {
  const button = el(type, text);
  button.onclick = () => {
    location.hash = page;
  };
  return button;
}

export function consoleButton(text, tone = "tonal") {
  const types = {
    primary: "md-filled-button",
    tonal: "md-filled-tonal-button",
    text: "md-text-button",
    outlined: "md-outlined-button",
  };
  const button = el(types[tone] || types.tonal, text);
  button.type = "button";
  return button;
}

export function selectOption(value, headline, selected = false) {
  const option = el("md-select-option");
  const text = el("span", headline);
  option.value = value;
  if (selected) option.setAttribute("selected", "");
  text.slot = "headline";
  option.append(text);
  return option;
}

export function selectControl(label, values, selected) {
  const control = el("md-outlined-select");
  control.label = label;
  control.menuPositioning = "fixed";
  for (const [value, headline] of values)
    control.append(selectOption(value, headline, value === selected));
  control.value = selected;
  return control;
}

export function textField(label, value, type = "text", supportingText = "") {
  const control = el("md-outlined-text-field");
  control.label = label;
  control.type = type;
  control.value = value ?? "";
  control.supportingText = supportingText;
  return control;
}

export function panel(title, description, children, button) {
  const box = el("section", null, "panel");
  const header = el("div", null, "panel-header");
  const copy = el("div");
  copy.append(el("h2", title));
  if (description) copy.append(el("p", description));
  header.append(copy);
  if (button) header.append(button);
  box.append(header, ...children);
  return box;
}

export function empty(title, description, symbol = "info") {
  const box = el("div", null, "empty-state");
  box.append(icon(symbol), el("h3", title), el("p", description));
  return box;
}

export function note(title, text) {
  const box = el("div", null, "scope-note");
  box.append(el("strong", title), el("p", text));
  return box;
}

export function date(value) {
  return value
    ? new Date(value).toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "Not recorded";
}

export function row(cells) {
  const tr = el("tr");
  for (const value of cells) {
    const td = el("td");
    td.append(
      value instanceof Node ? value : document.createTextNode(value ?? ""),
    );
    tr.append(td);
  }
  return tr;
}

export function table(headers, name) {
  const wrap = el("div", null, "panel table-scroll");
  const grid = el("table");
  const head = el("thead");
  const hr = el("tr");
  const body = el("tbody");
  grid.setAttribute("aria-label", name);
  for (const heading of headers) {
    const th = el("th", heading);
    th.scope = "col";
    hr.append(th);
  }
  head.append(hr);
  grid.append(head, body);
  wrap.append(grid);
  return { wrap, body };
}

export function toolbar(ctx, placeholder, update, withKind = false) {
  const bar = el("div", null, "toolbar");
  const input = textField(placeholder, ctx.state.search, "search");
  input.className = "view-search";
  input.id = "view-search";
  input.oninput = () => {
    ctx.state.search = input.value;
    update();
  };
  input.append(icon("search", "icon"));
  input.lastChild.slot = "leading-icon";
  bar.append(input);
  if (withKind) {
    const select = selectControl(
      "Verification method",
      [["", "All methods"], ...Object.entries(methods).map(([key, value]) => [key, value[0]])],
      ctx.state.kind,
    );
    select.onchange = () => {
      ctx.state.kind = select.value;
      update();
    };
    bar.append(select);
  }
  return bar;
}

export function matches(ctx, value) {
  return JSON.stringify(value).toLowerCase().includes(ctx.state.search.toLowerCase());
}

export function checkState(check) {
  return check.running.length ? "running" : check.state;
}

export function isManifestMissing(error) {
  return typeof error === "string" && error.startsWith("no manifest at ");
}

export function workspaceHref(id, page) {
  const target = new URL(window.location.href);
  target.searchParams.set("workspace", id);
  target.hash = page;
  return `${target.pathname}${target.search}${target.hash}`;
}

export function workspaceAnchor(text, id, page, cls = "") {
  const anchor = el("a", text, cls);
  anchor.href = workspaceHref(id, page);
  return anchor;
}

export function workspaceLabel(workspace) {
  return workspace?.name || workspace?.path || "Unknown workspace";
}

export function workspaceRequired(title) {
  return panel(title, "Select a workspace from the left panel to view its project-specific data and actions.", [
    el("p", "VKit keeps evidence, runs, feature coverage, and settings bound to one selected worktree.", "small quiet"),
  ]);
}

export function command(text, label = "command") {
  const box = el("div", null, "command-line");
  const button = el("md-icon-button");
  button.setAttribute("aria-label", "Copy " + label);
  button.title = "Copy " + label;
  button.append(icon("copy"));
  button.onclick = async () => {
    try {
      await navigator.clipboard.writeText(text);
      button.setAttribute("aria-label", "Copied");
      button.replaceChildren(icon("check"));
    } catch {
      button.setAttribute(
        "aria-label",
        "Copy unavailable; select the " + label + " text",
      );
      button.title = "Select and copy the " + label + " text";
    }
  };
  box.append(el("code", text), button);
  return box;
}
