import {
  action,
  badge,
  checkState,
  command,
  date,
  el,
  empty,
  icon,
  isManifestMissing,
  labels,
  link,
  matches,
  methods,
  note,
  panel,
  toolbar,
  workspaceAnchor,
  workspaceLabel,
} from "../ui.js";

export function checkRow(ctx, check) {
  const box = el("div", null, "check-row");
  const symbol = el("div", null, "kind-icon");
  const copy = el("div", null, "row-copy");
  symbol.append(icon(methods[check.kind]?.[1] || "checks"));
  copy.append(
    link(check.id, () => ctx.showCheck(check.id)),
    el("p", `${methods[check.kind]?.[0] || check.kind} · ${check.inputs.scope}`),
  );
  box.append(symbol, copy, badge(checkState(check)));
  return box;
}

export function activityRow(run) {
  const box = el("div", null, "activity-row");
  const copy = el("div", null, "row-copy");
  copy.append(
    link(run.subject?.id || run.check_id, () => {
      location.hash = `runs/${encodeURIComponent(run.run_id)}`;
    }),
    el("p", date(run.ended_at || run.started_at)),
  );
  box.append(copy, badge(run.result || run.state));
  return box;
}

export function formalPanel(report) {
  return panel(
    "Formal components",
    "Required API contracts checked by Verus under the recorded trusted engine. Each pass covers its declared component.",
    report.formal.map((component) => {
      const box = el("div", null, "check-row");
      const copy = el("div", null, "row-copy");
      copy.append(el("strong", component.id), el("p", component.detail || component.description));
      if (component.last)
        copy.append(action("Inspect last run", `runs/${encodeURIComponent(component.last.run_id)}`));
      box.append(copy, badge(checkState(component)));
      return box;
    }),
  );
}

export function projectOverview(ctx) {
  const { report, runs } = ctx.state;
  const fragment = document.createDocumentFragment();
  const banner = el("section", null, "verdict-banner");
  banner.dataset.verdict = report.gate.verdict;
  const symbol = el("div", null, "verdict-icon");
  symbol.append(
    icon(
      report.gate.verdict === "READY" || report.gate.verdict === "READY_SCOPED"
        ? "check"
        : report.gate.verdict === "REJECTED"
          ? "error"
          : "schedule",
    ),
  );
  const copy = el("div", null, "verdict-copy");
  const titles = {
    READY: "Current evidence is ready",
    READY_SCOPED: "Scoped evidence is ready",
    REJECTED: "A current check failed",
    BLOCKED: isManifestMissing(report.manifest_error) ? "Not set up" : "Evidence is incomplete",
  };
  copy.append(
    el("h2", titles[report.gate.verdict] || "Evidence status"),
    el("p", report.manifest_error || report.gate.reason),
  );
  banner.append(
    symbol,
    copy,
    isManifestMissing(report.manifest_error)
      ? action("Set up workspace", "setup", "md-filled-tonal-button")
      : action("Inspect checks", "checks", "md-filled-tonal-button"),
  );
  fragment.append(banner);
  const metrics = el("div", null, "metrics");
  const passed = report.checks.filter((c) => c.state === "fresh_pass").length;
  const running = new Set(report.checks.flatMap((c) => c.running)).size;
  for (const [value, label, description] of [
    [report.checks.length, "Registered checks", "Defined for this workspace"],
    [passed, "Current passes", "Against the current inputs"],
    [running, "Active runs", "Visible in recent history"],
    [
      report.features.filter((f) => f.verified).length,
      "Verified features",
      `${report.features.length} mapped features`,
    ],
  ]) {
    const metric = el("div", null, "metric");
    metric.append(
      el("span", value, "metric-value"),
      el("span", label, "metric-label"),
      el("span", description, "metric-note"),
    );
    metrics.append(metric);
  }
  fragment.append(metrics);
  if (report.formal?.length) fragment.append(formalPanel(report));
  const grid = el("div", null, "overview-grid");
  const left = el("div", null, "stack");
  const right = el("div", null, "stack");
  const attention = report.checks.filter((c) => c.state !== "fresh_pass");
  left.append(
    panel(
      "Evidence to review",
      `${attention.length} of ${report.checks.length} checks lack a current pass`,
      attention.length
        ? attention.slice(0, 6).map((c) => checkRow(ctx, c))
        : [
            empty(
              report.checks.length
                ? "Every check has current evidence"
                : "No checks registered",
              report.checks.length
                ? "Inspect individual checks to see what each pass establishes."
                : "Register reusable checks in verification/manifest.json.",
              "check",
            ),
          ],
      action("All checks", "checks"),
    ),
  );
  left.append(
    panel(
      "Recent activity",
      "Latest recorded executions",
      runs.length
        ? runs.slice(0, 4).map(activityRow)
        : [
            empty(
              "No recorded runs",
              "Run history will show outcomes, observations, and logs once a check executes.",
              "history",
            ),
          ],
      action("Run history", "runs"),
    ),
  );
  const body = el("div", null, "panel-body");
  const steps = el("ol", null, "steps");
  [
    ["Define", "A check names its inputs, procedure, and required observations."],
    ["Execute", "Vkit handles the registered procedure and reads its report."],
    ["Record", "Results retain their inputs, scope, measurements, and logs."],
    ["Check freshness", "Relevant file changes make earlier evidence stale."],
  ].forEach(([title, text], i) => {
    const step = el("li");
    const textBox = el("div");
    textBox.append(el("h3", title), el("p", text));
    step.append(el("span", i + 1, "step-number"), textBox);
    steps.append(step);
  });
  body.append(
    steps,
    note(
      "What “ready” means",
      "Every registered check passed against its current inputs. Features without checks and behavior outside those requirements remain unverified.",
    ),
  );
  right.append(
    panel("How verification works", "Reusable procedures. Recorded evidence.", [body]),
  );
  const methodsBody = el("div", null, "panel-body");
  methodsBody.append(
    el(
      "p",
      `${new Set(report.checks.map((c) => c.kind)).size} of ${Object.keys(methods).length} verification methods are configured in this workspace.`,
      "small quiet",
    ),
    action("Explore capabilities", "capabilities"),
  );
  right.append(
    panel("Verification methods", "From application scenarios to formal statements", [methodsBody]),
  );
  grid.append(left, right);
  fragment.append(grid);
  return fragment;
}

function proposalCard(proposal, workspace) {
  const entry = el("article", null, "proposal");
  const changes = el("div", null, "check-chips");
  const targets = workspace.workspaces || [workspace];
  const primary = targets[0];
  entry.append(
    el("code", (proposal.digest || "").slice(0, 12), "quiet"),
    el("h3", proposal.rationale || "Suggested project changes"),
    el(
      "p",
      targets.length > 1
        ? `Pending in ${targets.length} worktrees for this repository. Choose where to review it.`
        : `${workspaceLabel(primary)} · ${primary?.path || ""}`,
      "small quiet",
    ),
  );
  for (const [label, values] of [
    ["Checks", proposal.checks || []],
    ["Features", proposal.features || []],
    ["New files", proposal.files || []],
  ])
    if (values.length)
      changes.append(el("span", `${label}: ${values.join(", ")}`, "small quiet"));
  entry.append(changes);
  const links = el("div", null, "workspace-proposal-links");
  for (const target of targets)
    links.append(workspaceAnchor(`Open in ${workspaceLabel(target)}`, target.id, "proposals", "workspace-open-link"));
  entry.append(links);
  return entry;
}

export function allProposalItems(workspaceSummary) {
  const items = new Map();
  for (const workspace of workspaceSummary) {
    for (const proposal of workspace.pending_proposals || []) {
      const key = `${workspace.repository_id || workspace.id}:${proposal.digest}`;
      const item = items.get(key) || { proposal, workspace, workspaces: [] };
      item.workspaces.push(workspace);
      items.set(key, item);
    }
  }
  return [...items.values()];
}

export function allProposalList(ctx, items = allProposalItems(ctx.state.workspaceSummary), className = "panel") {
  const list = el("section", null, className);
  if (!items.length) {
    list.append(empty(
      "No pending proposals",
      "Proposals appear here after an agent submits changes for a remembered workspace.",
      "proposals",
    ));
    return list;
  }
  for (const item of items) list.append(proposalCard(item.proposal, item));
  return list;
}

export function allOverview(ctx) {
  const { workspaceSummary } = ctx.state;
  const fragment = document.createDocumentFragment();
  const total = workspaceSummary.length;
  const available = workspaceSummary.filter((workspace) => workspace.available);
  const ready = available.filter((workspace) => workspace.gate?.verdict === "READY").length;
  const pending = allProposalItems(workspaceSummary);
  const checks = workspaceSummary.reduce((count, workspace) => count + (workspace.checks?.length || 0), 0);
  const metrics = el("div", null, "metrics");
  for (const [value, label, description] of [
    [total, "Remembered workspaces", `${available.length} available`],
    [ready, "Ready workspaces", "Current required evidence passes"],
    [checks, "Registered checks", "Across remembered workspaces"],
    [pending.length, "Pending proposals", "Waiting for project review"],
  ]) {
    const metric = el("div", null, "metric");
    metric.append(el("span", value, "metric-value"), el("span", label, "metric-label"), el("span", description, "metric-note"));
    metrics.append(metric);
  }
  fragment.append(metrics);
  const workspaceList = el("div", null, "workspace-list");
  for (const workspace of workspaceSummary) {
    const item = el("article", null, "workspace-summary-row");
    const copy = el("div", null, "row-copy");
    const gate = workspace.available ? workspace.gate?.verdict || "BLOCKED" : "UNAVAILABLE";
    const seen = workspace.last_seen
      ? ` · Last seen ${date(workspace.last_seen)} via ${workspace.source || "VKit"}`
      : "";
    copy.append(el("h3", workspaceLabel(workspace)), el("p", `${workspace.path || ""}${seen}`, "small quiet"));
    if (!workspace.available)
      copy.append(el("p", workspace.error || "This path is unavailable. Add the workspace again after moving it.", "small quiet"));
    else if (isManifestMissing(workspace.manifest_error))
      copy.append(el("p", "Not set up. Add verification/manifest.json to register checks.", "small quiet"));
    else if (workspace.manifest_error)
      copy.append(el("p", `Manifest needs attention: ${workspace.manifest_error}`, "small quiet"));
    else
      copy.append(el("p", `${workspace.checks?.filter((check) => check.state === "fresh_pass").length || 0} of ${workspace.checks?.length || 0} checks have current passing evidence.`, "small quiet"));
    item.append(copy, badge(gate), workspaceAnchor("Open", workspace.id, "overview", "workspace-open-link"));
    workspaceList.append(item);
  }
  if (!total)
    workspaceList.append(empty("No workspaces remembered", "Add a repository path in the left panel. VKit remembers only paths you open or add; it does not scan folders.", "folder"));
  fragment.append(panel("Workspaces", "Each workspace keeps its own checks, evidence, settings, and proposals.", [workspaceList]));
  fragment.append(panel("Pending proposal inbox", "Review each proposal in the workspace that owns it.", [
    allProposalList(ctx, pending.slice(0, 5), "proposal-list"),
    ...(pending.length > 5 ? [workspaceAnchor("View all proposals", "all", "proposals", "workspace-open-link")] : []),
  ]));
  return fragment;
}

export function overview(ctx) {
  return ctx.state.activeWorkspace === "all" ? allOverview(ctx) : projectOverview(ctx);
}

export function capabilities(ctx) {
  const { activeWorkspace, workspaceSummary, workspaceRegistry, report, configuration } = ctx.state;
  const fragment = document.createDocumentFragment();
  const list = el("section", null, "panel");
  for (const [key, [title, symbol, text, limit]] of Object.entries(methods)) {
    const entry = el("div", null, "capability");
    const visual = el("div", null, "kind-icon");
    const copy = el("div");
    visual.append(icon(symbol));
    copy.append(el("h3", title), el("p", text), el("p", limit, "limit"));
    const count = activeWorkspace === "all"
      ? workspaceSummary.filter((workspace) => (workspace.checks || []).some((check) => check.kind === key)).length
      : report.checks.filter((c) => c.kind === key).length;
    entry.append(
      visual,
      copy,
      el(
        "span",
        count
          ? activeWorkspace === "all"
            ? `${count} workspace${count === 1 ? "" : "s"}`
            : `${count} check${count === 1 ? "" : "s"} registered`
          : "No checks registered",
        "capability-count",
      ),
    );
    list.append(entry);
  }
  fragment.append(list, el("h2", "Functions available to agents", "section-label"));
  const tools = el("div", null, "tool-grid");
  const managedTools = activeWorkspace === "all"
    ? workspaceRegistry?.managed_tools || []
    : configuration?.managed_tools || [];
  for (const { name, description, category } of managedTools) {
    const item = el("div", null, "tool-item");
    item.append(el("code", name), el("p", description), el("p", category || "", "small quiet"));
    tools.append(item);
  }
  if (!managedTools.length)
    tools.append(el("p", "The workspace registry has no function catalog yet.", "small quiet"));
  fragment.append(
    panel(
      `${managedTools.length} functions in this installation`,
      activeWorkspace === "all"
        ? "Functions come from this VKit installation. Project settings and agent exposure can change which ones are available in a workspace."
        : "These functions come from this console's VKit installation. Workspace settings can limit which functions agents can use.",
      [tools],
    ),
  );
  return fragment;
}

export function featureMap(ctx) {
  const { report } = ctx.state;
  const fragment = document.createDocumentFragment();
  const list = el("section", null, "panel");
  function update() {
    const opened = new Set(
      [...list.querySelectorAll("details[open]")].map((d) => d.dataset.feature),
    );
    const shown = report.features.filter((item) => matches(ctx, item));
    list.replaceChildren(
      ...shown.map((f) => {
        const entry = el("details", null, "feature-row");
        entry.dataset.feature = f.id;
        entry.open = opened.has(f.id);
        const summary = el("summary");
        const copy = el("div", null, "row-copy");
        copy.append(el("h3", f.id), el("p", f.behavior));
        summary.append(copy, badge(f.verified ? "verified" : "unverified"), icon("expand"));
        const content = el("div", null, "feature-content");
        const grid = el("div", null, "detail-grid");
        for (const [title, lines] of [
          ["How to reach it", f.how_to_reach],
          ["Entry points", f.entry_points],
        ]) {
          const section = el("div", null, "detail-section");
          const ul = el("ul");
          for (const text of lines) ul.append(el("li", text));
          section.append(
            el("h3", title),
            lines.length ? ul : el("p", "Not documented", "small quiet"),
          );
          grid.append(section);
        }
        content.append(grid);
        const coverage = el("div", null, "dialog-section");
        const chips = el("div", null, "check-chips");
        for (const c of f.checks) {
          chips.append(link(
            `${c.id} · ${labels[c.state]?.[0] || c.state}`,
            () => ctx.showCheck(c.id),
          ));
        }
        coverage.append(
          el("h3", "Covering checks"),
          f.checks.length ? chips : el("p", "No check covers this feature.", "small quiet"),
        );
        content.append(coverage);
        if (f.gaps.length || f.problems.length)
          content.append(note("Known gaps", [...f.gaps, ...f.problems].join(" · ")));
        entry.append(summary, content);
        return entry;
      }),
    );
    if (!shown.length)
      list.append(
        empty(
          "No matching features",
          report.feature_error ||
            (report.features.length
              ? "Try another search."
              : "The feature map is authored in verification/features.json. Add user-visible behavior, how to reach it, entry points, and the checks that cover it."),
          "features",
        ),
      );
  }
  fragment.append(toolbar(ctx, "Search features", update), list);
  update();
  return fragment;
}

function projectProposals(ctx) {
  const { report } = ctx.state;
  const list = el("section", null, "panel");
  for (const p of report.proposals) {
    const entry = el("article", null, "proposal");
    entry.append(el("code", p.digest.slice(0, 12), "quiet"), el("h3", p.rationale));
    const changes = el("div", null, "check-chips");
    for (const [label, values] of [
      ["Checks", p.checks],
      ["Features", p.features],
      ["New files", p.files],
    ])
      if (values.length)
        changes.append(el("span", `${label}: ${values.join(", ")}`, "small quiet"));
    entry.append(changes, command(p.accept));
    list.append(entry);
  }
  if (!report.proposals.length)
    list.append(
      empty(
        "No proposals waiting for review",
        "Agents can suggest reusable checks and verification rules. Suggested changes appear here before they are accepted.",
        "proposals",
      ),
    );
  return list;
}

export function proposals(ctx) {
  return ctx.state.activeWorkspace === "all" ? allProposalList(ctx) : projectProposals(ctx);
}
