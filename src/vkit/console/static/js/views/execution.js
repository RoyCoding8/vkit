import { apiGet, callTool } from "../api.js";
import {
  $,
  action,
  badge,
  checkState,
  consoleButton,
  date,
  el,
  empty,
  link,
  matches,
  methods,
  note,
  panel,
  row,
  selectControl,
  table,
  toolbar,
} from "../ui.js";
import { formalPanel } from "./overview.js";

function checkRunMessage(response) {
  if (response.is_error)
    return `Check run request failed: ${response.result?.error || "vkit rejected the request."}`;
  const started = response.result?.runs || [];
  return started.length
    ? `Returned ${started.length} run${started.length === 1 ? "" : "s"}. Check their states in Runs.`
    : "No checks needed a run.";
}

export async function runChecks(ctx, arguments_) {
  const { execution, activeWorkspace, csrfToken } = ctx.state;
  if (execution.pending.has("check_run")) return;
  execution.pending.add("check_run");
  execution.checksMessage = "Starting check run…";
  ctx.render();
  try {
    execution.checksMessage = checkRunMessage(
      await callTool("check_run", arguments_, activeWorkspace, csrfToken),
    );
  } catch (error) {
    execution.checksMessage = `Check run request failed: ${error.message}`;
  } finally {
    execution.pending.delete("check_run");
    ctx.render();
    ctx.refresh().catch(ctx.showError);
  }
}

function cancelRunMessage(runId, response) {
  if (response.is_error)
    return `Could not cancel ${runId}: ${response.result?.error || "vkit rejected the request."}`;
  return response.result?.cancelled
    ? `Cancellation requested for ${runId}.`
    : `${runId} is ${response.result?.state || "no longer running"}.`;
}

export async function cancelRun(ctx, runId) {
  const { execution, activeWorkspace, csrfToken } = ctx.state;
  const key = `run_cancel:${runId}`;
  if (execution.pending.has(key)) return;
  execution.pending.add(key);
  execution.runsMessage = `Cancelling ${runId}…`;
  ctx.render();
  try {
    execution.runsMessage = cancelRunMessage(
      runId,
      await callTool("run_cancel", { run_id: runId }, activeWorkspace, csrfToken),
    );
  } catch (error) {
    execution.runsMessage = `Could not cancel ${runId}: ${error.message}`;
  } finally {
    execution.pending.delete(key);
    ctx.render();
    ctx.refresh().catch(ctx.showError);
  }
}

export function checks(ctx) {
  const { report, execution } = ctx.state;
  const fragment = document.createDocumentFragment();
  const grid = table(
    ["CHECK", "STATE", "METHOD", "INPUT SCOPE", "LAST RUN", "ACTION"],
    "checks",
  );
  const runNeeded = consoleButton("Run needed checks");
  runNeeded.disabled =
    execution.pending.has("check_run") || !report.needs_run?.length;
  const feedback = el("p", execution.checksMessage, "action-feedback");
  feedback.setAttribute("role", "status");
  feedback.setAttribute("aria-live", "polite");
  feedback.hidden = !execution.checksMessage;
  const feedbackBody = el("div", null, "panel-body");
  feedbackBody.append(feedback);
  const runPanel = panel(
    "Run needed checks",
    "Start checks with stale or missing evidence. Each run records its own scope.",
    [feedbackBody],
    runNeeded,
  );
  runNeeded.onclick = () => runChecks(ctx, { needed: true, wait_seconds: 0 });
  function update() {
    const shown = report.checks.filter(
      (c) => matches(ctx, c) && (!ctx.state.kind || c.kind === ctx.state.kind),
    );
    grid.body.replaceChildren(
      ...shown.map((c) => {
        const copy = el("div");
        copy.append(link(c.id, () => showCheck(ctx, c.id)), el("p", c.description));
        const last = c.last
          ? link(`${c.last.result} · ${date(c.last.ended_at)}`, () => {
              location.hash = `runs/${encodeURIComponent(c.last.run_id)}`;
            })
          : "Not run";
        const run = consoleButton(c.running.length ? "Running" : "Run", "text");
        run.setAttribute("aria-label", `Run check ${c.id}`);
        run.disabled = c.running.length > 0 || execution.pending.has("check_run");
        run.onclick = () => runChecks(ctx, { check_ids: [c.id], wait_seconds: 0 });
        return row([
          copy,
          badge(checkState(c)),
          methods[c.kind]?.[0] || c.kind,
          c.inputs.scope,
          last,
          run,
        ]);
      }),
    );
    if (!shown.length) {
      const tr = el("tr");
      const td = el("td");
      td.colSpan = 6;
      td.append(
        empty(
          "No matching checks",
          report.checks.length
            ? "Try another search or verification method."
            : "This workspace has no registered checks.",
          "checks",
        ),
      );
      tr.append(td);
      grid.body.append(tr);
    }
  }
  fragment.append(runPanel, toolbar(ctx, "Search checks", update, true), grid.wrap);
  update();
  if (report.formal?.length) fragment.append(formalPanel(report));
  return fragment;
}

export function runHistory(ctx) {
  const { runs, execution, selectedRun } = ctx.state;
  const fragment = document.createDocumentFragment();
  const grid = table(
    ["CHECK / RUN", "RESULT", "STARTED", "WORKTREE", "ACTION"],
    "runs",
  );
  const feedback = el("p", execution.runsMessage, "action-feedback run-feedback");
  feedback.setAttribute("role", "status");
  feedback.setAttribute("aria-live", "polite");
  feedback.hidden = !execution.runsMessage;
  function update() {
    const shown = runs.filter((item) => matches(ctx, item));
    grid.body.replaceChildren(
      ...shown.map((r) => {
        const copy = el("div");
        copy.append(
          link(r.subject?.id || r.check_id, () => {
            location.hash = `runs/${encodeURIComponent(r.run_id)}`;
          }),
          el("p", r.run_id),
        );
        const cancel = consoleButton(
          execution.pending.has(`run_cancel:${r.run_id}`) ? "Cancelling…" : "Cancel",
          "text",
        );
        cancel.setAttribute("aria-label", `Cancel run ${r.run_id}`);
        cancel.disabled =
          (r.state !== "running" && r.state !== "queued") ||
          execution.pending.has(`run_cancel:${r.run_id}`);
        cancel.onclick = () => cancelRun(ctx, r.run_id);
        return row([
          copy,
          badge(r.result || r.state),
          date(r.started_at),
          r.worktree,
          cancel,
        ]);
      }),
    );
    if (!shown.length) {
      const tr = el("tr");
      const td = el("td");
      td.colSpan = 5;
      td.append(
        empty(
          "No matching runs",
          runs.length
            ? "Try another search."
            : "Completed and active runs appear here when checks execute.",
          "history",
        ),
      );
      tr.append(td);
      grid.body.append(tr);
    }
  }
  const detail = el("section", null, "panel run-selected");
  detail.id = "run-detail";
  detail.hidden = !selectedRun;
  fragment.append(feedback, toolbar(ctx, "Search recent runs", update), grid.wrap, detail);
  update();
  return fragment;
}

export function showCheck(ctx, id) {
  const { report, configuration } = ctx.state;
  const check = report.checks.find((c) => c.id === id);
  if (!check) return;
  $("detail-title").textContent = id;
  $("detail-label").textContent = methods[check.kind]?.[0].toUpperCase() || "CHECK";
  const body = $("detail-body");
  body.replaceChildren(
    badge(checkState(check)),
    el("p", check.description || "No description provided.", "dialog-description"),
  );
  for (const [title, text] of [
    ["Establishes", check.establishes],
    ["Does not establish", check.does_not_establish],
    ["Inputs", check.inputs.declared.join(", ") || "Whole eligible repository tree"],
  ]) {
    const section = el("section", null, "dialog-section");
    section.append(el("h3", title), el("p", text));
    body.append(section);
  }
  if (check.inputs.unmatched.length)
    body.append(note("Missing declared inputs", check.inputs.unmatched.join(", ")));
  if (check.last)
    body.append(
      action("Inspect last run", `runs/${encodeURIComponent(check.last.run_id)}`, "md-outlined-button"),
    );
  const definition = configuration?.definitions?.[id];
  if (definition) {
    const section = el("section", null, "dialog-section");
    section.append(
      el("h3", "Registered definition"),
      el("pre", JSON.stringify(definition, null, 2)),
    );
    body.append(section);
  }
  if (!$("detail-dialog").open) $("detail-dialog").show();
}

export async function refreshRun(ctx) {
  if (!ctx.state.selectedRun || ctx.state.activePage !== "runs") return;
  const id = ctx.state.selectedRun;
  const requestedStream = ctx.state.stream;
  let detail;
  try {
    detail = await apiGet(
      `/api/run?id=${encodeURIComponent(id)}&log=${requestedStream}&offset=-16000`,
      ctx.state.activeWorkspace,
    );
  } catch (error) {
    if (error.status === 404) {
      if (id !== ctx.state.selectedRun || ctx.state.activePage !== "runs") return;
      const box = $("run-detail");
      if (!box) return;
      box.dataset.signature = `missing:${id}`;
      box.hidden = false;
      box.replaceChildren(
        empty(
          "Run not found",
          `Run ${id} is no longer available in this workspace.`,
          "history",
        ),
      );
      return;
    }
    throw error;
  }
  if (id !== ctx.state.selectedRun || requestedStream !== ctx.state.stream || ctx.state.activePage !== "runs")
    return;
  const box = $("run-detail");
  if (!box) return;
  const detailSignature = JSON.stringify(detail);
  if (box.dataset.signature === detailSignature) return;
  const logWasFocused = document.activeElement?.id === "run-log";
  box.dataset.signature = detailSignature;
  box.hidden = false;
  box.replaceChildren();
  const header = el("div", null, "panel-header");
  const title = el("div");
  title.append(el("h2", detail.subject?.id || detail.check_id), el("p", id));
  header.append(title, badge(detail.outcome?.result || detail.state));
  box.append(header);
  const body = el("div", null, "panel-body");
  const meta = el("div", null, "run-meta");
  meta.append(
    el("span", `Started ${date(detail.started_at)}`),
    el("span", `Finished ${date(detail.ended_at)}`),
    el("span", `${detail.inputs?.scope || ""}`),
  );
  body.append(meta);
  if (detail.outcome?.detail)
    body.append(
      note(detail.outcome.reason?.replaceAll("_", " ") || "Outcome", detail.outcome.detail),
    );
  for (const scenario of detail.outcome?.scenarios || []) {
    const entry = el("div", null, "result-row");
    const copy = el("div", null, "row-copy");
    copy.append(el("h3", scenario.id), el("p", scenario.observation));
    entry.append(badge(scenario.result), copy);
    body.append(entry);
  }
  if (detail.measurements?.length) {
    const measurements = el("div", null, "measurement-grid");
    for (const m of detail.measurements) {
      const item = el("div");
      item.append(
        el("span", m.name, "small quiet"),
        el("strong", `${m.value} ${m.unit}`),
        el("small", `${m.better} is better${m.baseline != null ? ` · baseline ${m.baseline}` : ""}`),
      );
      measurements.append(item);
    }
    body.append(measurements);
  }
  for (const finding of detail.findings || [])
    body.append(
      note(`${finding.rule} · ${finding.path}${finding.line ? ":" + finding.line : ""}`, finding.message),
    );
  for (const text of detail.unchecked_budgets || [])
    body.append(note("Budget not checked", text));
  if (detail.obligations) {
    const obligations = el("section", null, "dialog-section");
    obligations.append(el("h3", "Formal obligations"), el("pre", JSON.stringify(detail.obligations, null, 2)));
    body.append(obligations);
  }
  const provenance = el("details", null, "dialog-section");
  provenance.append(el("summary", "Recorded inputs and execution"));
  provenance.append(
    el(
      "pre",
      JSON.stringify(
        {
          category: detail.category,
          worktree: detail.worktree,
          check_digest: detail.check_digest,
          evidence_key: detail.key,
          inputs: detail.inputs,
          command: detail.argv,
          exit_code: detail.exit_code,
          environment: detail.environment,
        },
        null,
        2,
      ),
    ),
  );
  body.append(provenance);
  const logHeader = el("div", null, "log-header");
  const select = selectControl("Log stream", [["stdout", "stdout"], ["stderr", "stderr"]], ctx.state.stream);
  select.id = "run-log";
  select.onchange = () => {
    ctx.state.stream = select.value;
    refreshRun(ctx).catch(ctx.showError);
  };
  logHeader.append(el("h3", "Execution log"), select);
  const log = el("pre", detail.log?.text || "No output in this stream.");
  log.id = "run-text";
  body.append(logHeader, log);
  if (detail.log?.size > 16000)
    body.append(el("p", "Showing the last 16,000 bytes.", "small quiet"));
  box.append(body);
  if (logWasFocused) select.focus();
}
