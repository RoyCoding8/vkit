"""The local web console for remembered repository workspaces."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from socketserver import TCPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from vkit import __version__
from vkit.console.settings import (
    DEFAULT_SETTINGS,
    SETTINGS_SCHEMA,
    SettingsFileError,
    launcher_settings_path,
    load_launcher_settings,
    load_settings,
    parse_launcher_settings,
    parse_settings,
    save_launcher_settings,
    save_settings,
    settings_path,
)
from vkit.console.workspaces import known_workspaces, registry_path, remember, resolve_workspace
from vkit.core import query
from vkit.core.categories import CATEGORIES
from vkit.runtime.paths import Project, ProjectError, open_project

_MAX_BODY_BYTES = 1_048_576
_INVALID_BODY = object()
_SSE_POLL_SECONDS = 0.5
_SSE_KEEPALIVE_SECONDS = 15.0


_ASSETS = {
    "/": ("static/console.html", "text/html; charset=utf-8"),
    "/console.css": ("static/console.css", "text/css; charset=utf-8"),
    "/console.js": ("static/console.js", "text/javascript; charset=utf-8"),
    "/js/api.js": ("static/js/api.js", "text/javascript; charset=utf-8"),
    "/js/ui.js": ("static/js/ui.js", "text/javascript; charset=utf-8"),
    "/js/views/overview.js": ("static/js/views/overview.js", "text/javascript; charset=utf-8"),
    "/js/views/execution.js": ("static/js/views/execution.js", "text/javascript; charset=utf-8"),
    "/js/views/settings.js": ("static/js/views/settings.js", "text/javascript; charset=utf-8"),
    "/assets/material.js": ("static/assets/material.js", "text/javascript; charset=utf-8"),
    "/assets/theme.css": ("static/assets/theme.css", "text/css; charset=utf-8"),
    "/assets/icons.svg": ("static/assets/icons.svg", "image/svg+xml"),
    "/assets/logo.svg": ("static/assets/logo.svg", "image/svg+xml"),
    "/assets/roboto.woff2": ("static/assets/roboto.woff2", "font/woff2"),
}


def _store_token(project: Project) -> str:
    root = project.git_common_dir / "vkit"
    candidates = (
        root,
        root / "approved.json",
        root / "config.json",
        root / "runs",
        root / "latest",
        root / "proposals",
        project.manifest_path,
        project.root / "verification" / "features.json",
        launcher_settings_path(),
    )
    parts: list[str] = []
    for path in candidates:
        try:
            st = path.stat()
            parts.append(f"{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append("0:0")
    runs_dir = root / "runs"
    if runs_dir.is_dir():
        try:
            entries = sorted(os.scandir(runs_dir), key=lambda entry: entry.name)[-5:]
            for entry in entries:
                try:
                    st = (Path(entry.path) / "record.json").stat()
                    parts.append(f"{entry.name}:{st.st_mtime_ns}:{st.st_size}")
                except OSError:
                    parts.append(f"{entry.name}:0:0")
        except OSError:
            pass
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:16]


def _catalog() -> dict[str, Any]:
    from vkit.mcp import BY_NAME

    return {"version": __version__, "settings_defaults": DEFAULT_SETTINGS.as_json(),
            "categories": [{"id": key, "label": label} for key, label in CATEGORIES.items()],
            "managed_tools": [{"name": tool.name, "description": tool.description,
                               "category": tool.category}
                              for tool in BY_NAME.values() if tool.name != "help"]}


def _workspace_summary() -> dict[str, Any]:
    rows = []
    for workspace in known_workspaces():
        row = {**workspace.as_json(), "available": False, "pending_proposals": []}
        try:
            target = resolve_workspace(workspace.id)
            report = query.status(query.open_context(target.root))
            row.update(available=True, gate=report["gate"], checks=report["checks"],
                       manifest_error=report["manifest_error"], pending_proposals=report["proposals"])
        except (OSError, ValueError, ProjectError, KeyError, TypeError) as exc:
            row["error"] = f"Cannot read workspace metadata: {exc}"
        rows.append(row)
    return {"workspaces": rows, "registry_path": str(registry_path())}


def _handler(default_workspace: str, allowed_hosts: set[str]) -> type[BaseHTTPRequestHandler]:
    allowed_hosts = frozenset(allowed_hosts)
    csrf_token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                        "script-src 'self'; object-src 'none'; base-uri 'none'; "
                                                        "frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, value: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
            self._send(status, json.dumps(value).encode("utf-8"), "application/json")

        def _project(self, params: dict[str, list[str]]) -> Project:
            selection = params.get("workspace")
            if selection is not None:
                if len(selection) != 1 or not selection[0] or selection[0] == "all":
                    raise ValueError("select one workspace for this action")
                return resolve_workspace(selection[0])
            return resolve_workspace(default_workspace)

        def _host_allowed(self) -> bool:
            return self.headers.get("Host", "").lower() in allowed_hosts

        def _post_authorized(self) -> bool:
            host = self.headers.get("Host", "").lower()
            origin = self.headers.get("Origin", "").lower()
            token = self.headers.get("X-Vkit-Token", "")
            return (host in allowed_hosts and origin == f"http://{host}" and
                    secrets.compare_digest(token.encode("utf-8"), csrf_token.encode("ascii")))

        def _discard_request_body(self) -> bool:
            if self.headers.get("Transfer-Encoding"):
                return False
            raw_length = self.headers.get("Content-Length")
            if raw_length is None:
                return True
            try:
                remaining = int(raw_length)
            except ValueError:
                return False
            if remaining < 0 or remaining > _MAX_BODY_BYTES:
                return False
            timeout = self.connection.gettimeout()
            try:
                self.connection.settimeout(1.0)
                while remaining:
                    chunk = self.rfile.read(min(remaining, 64 * 1024))
                    if not chunk:
                        return False
                    remaining -= len(chunk)
                return True
            except (TimeoutError, OSError):
                return False
            finally:
                self.connection.settimeout(timeout)

        def _reject_post(self, error: str, status: HTTPStatus) -> None:
            if not self._discard_request_body():
                self.close_connection = True
            self._json({"error": error}, status)

        def _post_json(self) -> Any:
            if self.headers.get_content_type() != "application/json":
                self._reject_post("Content-Type must be application/json", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
                return _INVALID_BODY
            if self.headers.get("Transfer-Encoding"):
                self._reject_post("Transfer-Encoding is not supported", HTTPStatus.BAD_REQUEST)
                return _INVALID_BODY
            lengths = self.headers.get_all("Content-Length") or []
            if not lengths:
                self._reject_post("Content-Length is required", HTTPStatus.LENGTH_REQUIRED)
                return _INVALID_BODY
            if len(lengths) != 1:
                self._reject_post("invalid Content-Length", HTTPStatus.BAD_REQUEST)
                return _INVALID_BODY
            content_length = lengths[0]
            try:
                size = int(content_length)
            except ValueError:
                self._reject_post("invalid Content-Length", HTTPStatus.BAD_REQUEST)
                return _INVALID_BODY
            if size < 0:
                self._reject_post("invalid Content-Length", HTTPStatus.BAD_REQUEST)
                return _INVALID_BODY
            if size > _MAX_BODY_BYTES:
                self._reject_post("request body is too large", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                return _INVALID_BODY
            if size == 0:
                self._reject_post("request body is required", HTTPStatus.BAD_REQUEST)
                return _INVALID_BODY
            timeout = self.connection.gettimeout()
            try:
                self.connection.settimeout(5.0)
                raw = self.rfile.read(size)
            except (TimeoutError, OSError):
                self.close_connection = True
                self._json({"error": "request body read timed out"}, HTTPStatus.REQUEST_TIMEOUT)
                return _INVALID_BODY
            finally:
                self.connection.settimeout(timeout)
            if len(raw) != size:
                self._json({"error": "incomplete request body"}, HTTPStatus.BAD_REQUEST)
                return _INVALID_BODY
            try:
                return json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._json({"error": f"invalid JSON body: {exc}"}, HTTPStatus.BAD_REQUEST)
                return _INVALID_BODY

        def _stream_events(self, target: Project) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.close_connection = True
            shutdown_event = getattr(self.server, "_shutdown_event", None)
            last_token = _store_token(target)
            last_write = time.monotonic()
            try:
                self.wfile.write(f"event: state\ndata: {json.dumps({'token': last_token})}\n\n".encode("utf-8"))
                self.wfile.flush()
                while not (shutdown_event and shutdown_event.is_set()):
                    if shutdown_event:
                        if shutdown_event.wait(_SSE_POLL_SECONDS):
                            break
                    else:
                        time.sleep(_SSE_POLL_SECONDS)
                    token = _store_token(target)
                    now_ts = time.monotonic()
                    if token != last_token:
                        last_token = token
                        last_write = now_ts
                        self.wfile.write(f"event: state\ndata: {json.dumps({'token': token})}\n\n".encode("utf-8"))
                        self.wfile.flush()
                    elif now_ts - last_write >= _SSE_KEEPALIVE_SECONDS:
                        last_write = now_ts
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        def do_GET(self) -> None:
            if not self._host_allowed():
                self._json({"error": "unexpected Host header"}, HTTPStatus.FORBIDDEN)
                return
            url = urlparse(self.path)
            selections = parse_qs(url.query, keep_blank_values=True)
            params = {k: v[0] for k, v in selections.items()}
            try:
                if url.path in _ASSETS:
                    name, content_type = _ASSETS[url.path]
                    self._send(HTTPStatus.OK, resources.files("vkit.console").joinpath(name).read_bytes(), content_type)
                elif url.path == "/api/workspaces":
                    workspaces = known_workspaces()
                    self._json({**_catalog(), "workspaces": [item.as_json() for item in workspaces],
                                "default_workspace": default_workspace,
                                "registry_path": str(registry_path()), "csrf_token": csrf_token})
                elif url.path == "/api/workspaces/summary":
                    self._json(_workspace_summary())
                elif url.path == "/api/status":
                    self._json(query.status(query.open_context(self._project(selections).root)))
                elif url.path == "/api/runs":
                    self._json(query.runs(query.open_context(self._project(selections).root), int(params.get("limit", 30))))
                elif url.path == "/api/run":
                    view = query.run_view_full(query.open_context(self._project(selections).root), params.get("id", ""),
                                               log=params.get("log", "stdout"), offset=int(params.get("offset", 0)))
                    self._json(view if view is not None else {"error": "no such run"},
                               HTTPStatus.OK if view is not None else HTTPStatus.NOT_FOUND)
                elif url.path == "/api/doctor":
                    target = self._project(selections)
                    self._json(query.doctor(query.open_context(target.root)))
                elif url.path == "/api/events":
                    target = self._project(selections)
                    self._stream_events(target)
                elif url.path == "/api/config":
                    target = self._project(selections)
                    ctx = query.open_context(target.root)
                    settings = load_settings(target)
                    payload: dict[str, Any] = {
                        **_catalog(),
                        "state_root": str(ctx.store.root),
                        "description": ctx.manifest.description if ctx.manifest else "",
                        "definitions": ctx.manifest.entries if ctx.manifest else {},
                        "settings": settings.as_json(), "settings_path": str(settings_path(target)),
                        "settings_schema": SETTINGS_SCHEMA, "csrf_token": csrf_token,
                        "launcher_settings": load_launcher_settings().as_json(),
                        "launcher_settings_path": str(launcher_settings_path()),
                        "mcp_config": {"mcpServers": {"vkit": {
                            "command": sys.executable,
                            "args": ["-m", "vkit.cli", "mcp", "serve", "--project", str(target.root),
                                     "--exposure", settings.mcp_exposure, "--categories",
                                     *(["all"] if settings.mcp_categories is None else settings.mcp_categories)],
                        }}},
                    }
                    if params.get("include_doctor") != "0":
                        payload["doctor"] = query.doctor(ctx)
                    self._json(payload)
                else:
                    self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            except SettingsFileError as exc:
                self._json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)
            except (ValueError, ProjectError) as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except (OSError, sqlite3.Error) as exc:
                self._json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_POST(self) -> None:
            if not self._host_allowed():
                self._reject_post("unexpected Host header", HTTPStatus.FORBIDDEN)
                return
            if not self._post_authorized():
                self._reject_post("same-origin request with a valid console token required",
                                  HTTPStatus.FORBIDDEN)
                return
            url = urlparse(self.path)
            path = url.path
            if path not in ("/api/settings", "/api/launcher-settings", "/api/call",
                            "/api/workspaces", "/api/workspaces/visit"):
                self._reject_post("not found", HTTPStatus.NOT_FOUND)
                return
            payload = self._post_json()
            if payload is _INVALID_BODY:
                return
            try:
                if path == "/api/workspaces/visit":
                    if not isinstance(payload, dict) or set(payload) != {"id"} or not isinstance(payload["id"], str):
                        raise ValueError("request must contain a workspace id")
                    workspace = remember(resolve_workspace(payload["id"]), "console")
                    self._json(workspace.as_json())
                    return
                if path == "/api/workspaces":
                    if (not isinstance(payload, dict) or set(payload) != {"path"}
                            or not isinstance(payload["path"], str) or not payload["path"].strip()):
                        raise ValueError("request must contain a repository path")
                    workspace = remember(open_project(payload["path"]), "console")
                    self._json(workspace.as_json())
                    return
                if path == "/api/launcher-settings":
                    settings = parse_launcher_settings(payload)
                    save_launcher_settings(settings)
                    self._json({"settings": settings.as_json(),
                                "settings_path": str(launcher_settings_path())})
                    return
                target = self._project(parse_qs(url.query, keep_blank_values=True))
                if path == "/api/settings":
                    settings = parse_settings(payload)
                    save_settings(target, settings)
                    self._json({"settings": settings.as_json(),
                                "settings_path": str(settings_path(target))})
                    return
                if not isinstance(payload, dict) or set(payload) != {"name", "arguments"}:
                    self._json({"error": "request must contain exactly name and arguments"}, HTTPStatus.BAD_REQUEST)
                    return
                from vkit.mcp import BY_NAME, Server

                name, arguments = payload["name"], payload["arguments"]
                if not isinstance(name, str) or name not in BY_NAME:
                    self._json({"error": "unknown console tool"}, HTTPStatus.BAD_REQUEST)
                    return
                if not isinstance(arguments, dict):
                    self._json({"error": "arguments must be an object"}, HTTPStatus.BAD_REQUEST)
                    return
                result, is_error = Server(target.root).call(name, arguments)
                self._json({"result": result, "is_error": is_error})
            except (ValueError, ProjectError) as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except (OSError, sqlite3.Error) as exc:
                self._json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    return Handler


class _LoopbackServer(ThreadingHTTPServer):
    def __init__(self, server_address: tuple[str, int], RequestHandlerClass: type[BaseHTTPRequestHandler]) -> None:
        self._shutdown_event = threading.Event()
        super().__init__(server_address, RequestHandlerClass)

    def server_bind(self) -> None:
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def shutdown(self) -> None:
        self._shutdown_event.set()
        super().shutdown()


def bind(project: Project, port: int) -> ThreadingHTTPServer:
    workspace = remember(project, "console")
    server = _LoopbackServer(("127.0.0.1", port), BaseHTTPRequestHandler)
    bound = server.server_address[1]
    server.RequestHandlerClass = _handler(workspace.id, {f"127.0.0.1:{bound}", f"localhost:{bound}"})
    return server


def serve(project: Project, *, port: int, open_browser: bool) -> int:
    server = bind(project, port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(url, flush=True)
    if open_browser:
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("console stopped", file=sys.stderr)
    finally:
        server.server_close()
    return 0
