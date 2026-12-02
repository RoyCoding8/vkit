export function workspaceUrl(url, workspace) {
  const target = new URL(url, window.location.origin);
  if (workspace) target.searchParams.set("workspace", workspace);
  else target.searchParams.delete("workspace");
  return `${target.pathname}${target.search}${target.hash}`;
}

export async function apiGet(url, workspace) {
  const response = await fetch(workspaceUrl(url, workspace));
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(body.error || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return body;
}

export async function apiPost(url, value, workspace, csrfToken) {
  if (workspace === "all" && url !== "/api/workspaces")
    throw new Error("Select one workspace before changing project settings or running a tool.");
  const response = await fetch(workspaceUrl(url, workspace), {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Vkit-Token": csrfToken,
    },
    body: JSON.stringify(value),
  });
  const body = await response.json();
  if (!response.ok) {
    const error = new Error(body.error || `Request failed (${response.status})`);
    error.status = response.status;
    throw error;
  }
  return body;
}

export function callTool(name, arguments_, workspace, csrfToken) {
  return apiPost("/api/call", { name, arguments: arguments_ }, workspace, csrfToken);
}

export function connectEvents(workspace, onToken) {
  if (!workspace || workspace === "all" || typeof EventSource === "undefined")
    return null;
  let lastToken = null;
  const source = new EventSource(workspaceUrl("/api/events", workspace));
  source.addEventListener("state", (event) => {
    try {
      const payload = JSON.parse(event.data);
      if (lastToken !== null && payload.token !== lastToken) {
        onToken(payload.token);
      }
      lastToken = payload.token;
    } catch {}
  });
  return source;
}
