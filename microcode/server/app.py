"""HTTP surface for the local web UI."""

from __future__ import annotations

import asyncio
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from microcode.app.readiness import build_readiness_report
from microcode.memory.store import ProjectMemory
from microcode.server import lineage
from microcode.server.sessions import open_session, public_session
from microcode.server.turns import iter_turn_events, start_turn, unknown_slash_command
from microcode.session.checkpoint import PROTECTED_NAMES, changed_files, group_changes
from microcode.session.graph_store import delete_graph_thread
from microcode.session.jobs import JobStore
from microcode.session.permissions import PermissionStore
from microcode.session.store import SessionStore
from microcode.session.resume import resume_session
from microcode.workspace.instructions import load_instructions
from microcode.session.todos import TodoStore
from microcode.commands import default_registry
from microcode.workspace.mcp import connect_mcp, load_mcp_servers


TREE_SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".mypy_cache", ".microcode"}
TREE_ENTRY_LIMIT = 500


def _workspace_file(root: str, raw_path: str) -> Path | None:
    """Resolve a relative workspace path. None when it would leave the root."""

    if not isinstance(raw_path, str) or not raw_path.strip():
        return None
    target = Path(raw_path)
    if target.is_absolute():
        return None
    try:
        resolved = (Path(root) / target).resolve()
        resolved.relative_to(Path(root))
    except (OSError, ValueError):
        return None
    return resolved


def _protected_write(target: Path) -> bool:
    """Refuse writes to secret files such as `.env`."""

    return target.name in PROTECTED_NAMES


def _worktree_write(root: str, target: Path) -> bool:
    """Refuse writes into teammate worktrees through the main workspace routes."""

    try:
        relative = target.resolve().relative_to(Path(root).resolve())
    except (OSError, ValueError):
        return True
    parts = relative.parts
    return len(parts) >= 2 and parts[0] == ".microcode" and parts[1] == "worktrees"


def _lineage_response(error: lineage.LineageError) -> JSONResponse:
    return JSONResponse(status_code=error.status_code, content={"error": str(error)})


def _tree_directory(root: str, raw_path: str) -> Path | JSONResponse:
    """One workspace directory. '.' is the root. A file or an escape is an error."""

    text = raw_path.strip() if isinstance(raw_path, str) else ""
    if text in {"", "."}:
        return Path(root)
    target = _workspace_file(root, text)
    if target is None:
        return JSONResponse(status_code=400, content={"error": f"Path escapes workspace: {raw_path}"})
    if not target.exists():
        return JSONResponse(status_code=404, content={"error": f"Path not found: {raw_path}"})
    if not target.is_dir():
        return JSONResponse(status_code=400, content={"error": f"Path is a file: {raw_path}"})
    return target


def _tree_entries(root: str, directory: Path) -> dict:
    """One level of names. Heavy tool and VCS directories stay out of the browser tree."""

    root_path = Path(root)
    entries = []
    truncated = False
    children = sorted(directory.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
    for child in children:
        if child.is_dir() and child.name in TREE_SKIP_DIRS:
            continue
        try:
            child.resolve().relative_to(root_path)
        except (OSError, ValueError):
            continue
        if len(entries) >= TREE_ENTRY_LIMIT:
            truncated = True
            break
        entries.append(
            {
                "name": child.name,
                "path": child.relative_to(root_path).as_posix(),
                "type": "dir" if child.is_dir() else "file",
            }
        )
    return {"entries": entries, "truncated": truncated}


def _mcp_status(cwd: str) -> str:
    """Fallback status before the web process connects MCP."""

    try:
        servers = load_mcp_servers(cwd)
    except Exception as error:  # noqa: BLE001
        return str(error)
    if not servers:
        return "No MCP servers. Add .microcode/mcp.json"
    return "MCP servers configured."


def create_app(cwd: str, *, mock: bool = False) -> FastAPI:
    """App bound to one workspace. A turn calls the model only after POST /turns."""

    root = str(Path(cwd).resolve())
    from microcode.commands.catalog import bind_commands

    bind_commands(root)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.loop = asyncio.get_running_loop()
        # Startup order: instruction cache -> memory indexes -> background cleanup.
        app.state.instructions = load_instructions(root)
        memory = app.state.memory
        app.state.memory_index = memory.index_text() if memory is not None else ""
        SessionStore(root).start_background_cleanup()
        bundle = connect_mcp(root)
        app.state.mcp = bundle
        app.state.mcp_status = bundle.format_status()
        from microcode.hooks.runtime import shutdown_hooks, start_process_hooks

        start_process_hooks(root)
        from microcode.worktree.cleanup import cleanup_stale_worktrees

        cleanup_stale_worktrees(root)
        try:
            yield
        finally:
            shutdown_hooks(root)
            bundle.close()

    app = FastAPI(title="microcode-web", lifespan=lifespan)
    app.state.cwd = root
    app.state.loop = None
    app.state.mock = mock
    app.state.turns = {}
    app.state.active_turns = {}
    app.state.turn_lock = threading.Lock()
    # /model <name> switches are kept here, keyed by session id.
    app.state.model_overrides = {}
    # Shared with the CLI process shape: permissions persist on disk,
    # todos/jobs/memory live for the life of this server process.
    app.state.permissions = PermissionStore.load(root)
    app.state.todos = TodoStore()
    app.state.jobs = JobStore()
    app.state.instructions = ""
    app.state.memory_index = ""
    app.state.memory = ProjectMemory(root)
    app.state.mcp = None
    app.state.mcp_status = _mcp_status(root)
    # ToolSearch discoveries persist for the life of this server process, not
    # just one turn, while still resetting on restart.
    app.state.discovered_tools = set()

    @app.get("/api/health")
    def health() -> dict:
        return {"service": "microcode-web", "pid": os.getpid(), "cwd": root}

    @app.get("/api/readiness")
    def readiness() -> dict:
        return build_readiness_report().to_dict()

    @app.get("/api/tree", response_model=None)
    async def workspace_tree(path: str = ".") -> dict | JSONResponse:
        directory = await asyncio.to_thread(_tree_directory, root, path)
        if isinstance(directory, JSONResponse):
            return directory
        try:
            listed = await asyncio.to_thread(_tree_entries, root, directory)
        except OSError as error:
            return JSONResponse(status_code=400, content={"error": str(error)})
        return {"path": "." if path.strip() in {"", "."} else path, **listed}

    @app.get("/api/file", response_model=None)
    async def read_file(path: str) -> dict | JSONResponse:
        target = _workspace_file(root, path)
        if target is None:
            return JSONResponse(status_code=400, content={"error": f"Path escapes workspace: {path}"})
        exists = await asyncio.to_thread(target.is_file)
        if not exists:
            return JSONResponse(status_code=404, content={"error": f"File not found: {path}"})
        content = await asyncio.to_thread(target.read_text, encoding="utf-8", errors="replace")
        return {"path": path, "content": content}

    @app.put("/api/file", response_model=None)
    async def write_file(payload: dict) -> dict | JSONResponse:
        if not isinstance(payload, dict) or not isinstance(payload.get("content"), str):
            return JSONResponse(status_code=400, content={"error": "content is required"})
        path = str(payload.get("path", ""))
        target = _workspace_file(root, path)
        if target is None:
            return JSONResponse(status_code=400, content={"error": f"Path escapes workspace: {path}"})
        if _protected_write(target):
            return JSONResponse(status_code=400, content={"error": f"Refusing to write protected file: {path}"})
        if _worktree_write(root, target):
            return JSONResponse(status_code=400, content={"error": f"Refusing to write worktree file: {path}"})

        def _write() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(payload["content"], encoding="utf-8")

        await asyncio.to_thread(_write)
        return {"path": path, "saved": True}

    @app.get("/api/commands")
    def commands() -> dict:
        """The browser fetches this instead of shipping its own command table."""

        from microcode.commands.catalog import ensure_commands

        registry = ensure_commands(root)
        return {
            "commands": [
                {
                    "name": command.slash_name,
                    "hint": command.description,
                    "usage": command.usage,
                    "aliases": [f"/{alias}" for alias in command.aliases],
                }
                for command in registry.list_commands()
            ]
        }

    @app.post("/api/sessions", status_code=201)
    def create_session() -> dict:
        store = SessionStore(root)
        session = store.create(root)
        store.save(session)
        from microcode.hooks.runtime import start_session_hooks

        start_session_hooks(session)
        return public_session(session, include_messages=True)

    def active_turn_for(session_id: str):
        with app.state.turn_lock:
            turn_id = app.state.active_turns.get(session_id)
            return app.state.turns.get(turn_id) if turn_id else None

    @app.get("/api/sessions")
    def list_sessions() -> dict:
        store = SessionStore(root)
        summaries = []
        for session in store.list_sessions():
            turn = active_turn_for(session.id)
            runtime = turn.public_status() if turn is not None else None
            summaries.append(
                public_session(session, include_messages=False, runtime=runtime)
            )
        return {"sessions": summaries}

    @app.get("/api/sessions/{session_id}", response_model=None)
    def read_session(session_id: str) -> dict | JSONResponse:
        store = SessionStore(root)
        session = open_session(store, session_id)
        if session is None:
            return JSONResponse(
                status_code=404,
                content={"error": f"Session not found: {session_id}"},
            )
        # A browser that reloaded mid-turn uses this to re-attach to the wait.
        # Do not run restore side effects while a turn is still writing rows.
        turn = active_turn_for(session.id)
        if turn is None:
            # Restoring uses SQLite as the source of truth, then precompacts/pauses.
            try:
                resumed = resume_session(store, session, cwd=root)
                session = resumed.session
            except Exception:  # noqa: BLE001 - keep the plain SQLite view readable
                pass
            turn = active_turn_for(session.id)
        runtime = turn.public_status() if turn is not None else None
        payload = public_session(session, include_messages=True, runtime=runtime)
        if turn is not None:
            payload["active_turn"] = turn.public()
        return payload

    @app.post("/api/sessions/{session_id}/plan", response_model=None)
    def post_plan(session_id: str, payload: dict) -> dict | JSONResponse:
        from microcode.session.plan import apply_plan_action

        action = payload.get("action") if isinstance(payload, dict) else None
        if action not in {"show", "on", "off", "approve", "reject"}:
            return JSONResponse(
                status_code=400,
                content={"error": "action must be show, on, off, approve, or reject"},
            )
        store = SessionStore(root)
        session = open_session(store, session_id)
        if session is None:
            return JSONResponse(
                status_code=404,
                content={"error": f"Session not found: {session_id}"},
            )
        with app.state.turn_lock:
            if session_id in app.state.active_turns:
                return JSONResponse(
                    status_code=409,
                    content={"error": f"Turn already running for {session_id}"},
                )
        message = apply_plan_action(session, action)
        store.save(session)
        body = public_session(session, include_messages=False)
        body["message"] = message
        return body

    @app.post("/api/sessions/{session_id}/mode", response_model=None)
    def post_mode(session_id: str, payload: dict) -> dict | JSONResponse:
        from microcode.session.permissions import (
            PERMISSION_MODES,
            format_permission_mode,
            normalize_permission_mode,
        )

        mode = payload.get("mode") if isinstance(payload, dict) else None
        if not isinstance(mode, str) or mode.strip().lower() not in PERMISSION_MODES:
            return JSONResponse(
                status_code=400,
                content={"error": "mode must be ask, yes, or read"},
            )
        store = SessionStore(root)
        session = open_session(store, session_id)
        if session is None:
            return JSONResponse(
                status_code=404,
                content={"error": f"Session not found: {session_id}"},
            )
        with app.state.turn_lock:
            if session_id in app.state.active_turns:
                return JSONResponse(
                    status_code=409,
                    content={"error": f"Turn already running for {session_id}"},
                )
        session.permission_mode = normalize_permission_mode(mode)
        store.save(session)
        body = public_session(session, include_messages=False)
        body["message"] = format_permission_mode(session.permission_mode)
        return body

    @app.delete("/api/sessions/{session_id}", response_model=None)
    def delete_session(session_id: str) -> dict | JSONResponse:
        store = SessionStore(root)
        existing = open_session(store, session_id)
        if existing is None:
            return JSONResponse(
                status_code=404,
                content={"error": f"Session not found: {session_id}"},
            )
        with app.state.turn_lock:
            if session_id in app.state.active_turns:
                return JSONResponse(
                    status_code=409,
                    content={"error": f"Turn already running for {session_id}"},
                )
            from microcode.hooks.runtime import end_session_hooks

            end_session_hooks(existing)
            if not store.delete(session_id):
                return JSONResponse(
                    status_code=404,
                    content={"error": f"Session not found: {session_id}"},
                )
            app.state.model_overrides.pop(session_id, None)
        delete_graph_thread(root, session_id)
        return {"deleted": session_id}

    @app.post("/api/sessions/{session_id}/turns", status_code=202, response_model=None)
    async def post_turn(session_id: str, payload: dict) -> dict | JSONResponse:
        app.state.loop = asyncio.get_running_loop()
        text = payload.get("text") if isinstance(payload, dict) else None
        if not isinstance(text, str) or not text.strip():
            return JSONResponse(status_code=400, content={"error": "text is required"})
        unknown = unknown_slash_command(text)
        if unknown is not None:
            return JSONResponse(
                status_code=400,
                content={"error": f"Unknown command: {unknown}. Type /help."},
            )
        session = await asyncio.to_thread(open_session, SessionStore(root), session_id)
        if session is None:
            return JSONResponse(
                status_code=404,
                content={"error": f"Session not found: {session_id}"},
            )
        turn = start_turn(app, session, text.strip())
        if turn is None:
            return JSONResponse(
                status_code=409,
                content={"error": f"Turn already running for {session_id}"},
            )
        return {"session_id": session_id, "turn_id": turn.id}

    @app.get("/api/sessions/{session_id}/turns/{turn_id}/events", response_model=None)
    async def turn_events(session_id: str, turn_id: str) -> StreamingResponse | JSONResponse:
        turn = app.state.turns.get(turn_id)
        if turn is None or turn.session_id != session_id:
            return JSONResponse(
                status_code=404,
                content={"error": f"Turn not found: {turn_id}"},
            )
        return StreamingResponse(iter_turn_events(turn), media_type="text/event-stream")

    @app.post("/api/sessions/{session_id}/turns/{turn_id}/decision", response_model=None)
    def post_decision(session_id: str, turn_id: str, payload: dict) -> dict | JSONResponse:
        turn = app.state.turns.get(turn_id)
        if turn is None or turn.session_id != session_id:
            return JSONResponse(
                status_code=404,
                content={"error": f"Turn not found: {turn_id}"},
            )
        if not isinstance(payload, dict):
            return JSONResponse(status_code=400, content={"error": "decision is required"})
        pending = turn.pending
        if pending is None:
            if turn.path_error is not None:
                return JSONResponse(
                    status_code=400,
                    content={"error": turn.path_error},
                )
            return JSONResponse(
                status_code=409,
                content={"error": f"Turn {turn_id} is not waiting for a decision"},
            )
        if pending.get("kind") == "write":
            action = str(payload.get("decision", "")).strip().lower()
            if action == "edit" and not isinstance(payload.get("content"), str):
                return JSONResponse(status_code=400, content={"error": "content is required"})
            if action in {"y", "yes", "a", "always", "edit"} and pending.get("path"):
                path = str(pending.get("path", ""))
                try:
                    target = Path(path)
                    resolved = target if target.is_absolute() else Path(root) / target
                    resolved.resolve().relative_to(Path(root))
                except (OSError, ValueError):
                    return JSONResponse(
                        status_code=400,
                        content={"error": f"Path escapes workspace: {path}"},
                    )
        if not turn.deliver(payload):
            return JSONResponse(
                status_code=409,
                content={"error": f"Turn {turn_id} is not waiting for a decision"},
            )
        return {"status": "delivered", "turn_id": turn_id}

    @app.post("/api/sessions/{session_id}/turns/{turn_id}/cancel", response_model=None)
    def cancel_turn(session_id: str, turn_id: str) -> dict | JSONResponse:
        turn = app.state.turns.get(turn_id)
        if turn is None or turn.session_id != session_id:
            return JSONResponse(
                status_code=404,
                content={"error": f"Turn not found: {turn_id}"},
            )
        if not turn.cancel():
            return JSONResponse(
                status_code=409,
                content={"error": f"Turn {turn_id} is not running"},
            )
        return {"status": "cancelled", "turn_id": turn_id}

    @app.post("/api/sessions/{session_id}/turns/{turn_id}/background", response_model=None)
    def background_turn(session_id: str, turn_id: str) -> dict | JSONResponse:
        turn = app.state.turns.get(turn_id)
        if turn is None or turn.session_id != session_id:
            return JSONResponse(
                status_code=404,
                content={"error": f"Turn not found: {turn_id}"},
            )
        from microcode.agents.tasks import get_task_manager

        if not get_task_manager(root).request_background():
            return JSONResponse(
                status_code=409,
                content={"error": "No foreground sub-agent is running"},
            )
        return {"status": "background", "turn_id": turn_id}

    @app.get("/api/sessions/{session_id}/changes", response_model=None)
    def session_changes(session_id: str) -> dict | JSONResponse:
        session = open_session(SessionStore(root), session_id)
        if session is None:
            return JSONResponse(
                status_code=404,
                content={"error": f"Session not found: {session_id}"},
            )
        files = changed_files(session, root)
        return {"files": files, "groups": group_changes(files)}

    @app.get("/api/sessions/{session_id}/file", response_model=None)
    async def read_workspace_file(session_id: str, path: str) -> dict | JSONResponse:
        if await asyncio.to_thread(open_session, SessionStore(root), session_id) is None:
            return JSONResponse(
                status_code=404,
                content={"error": f"Session not found: {session_id}"},
            )
        target = _workspace_file(root, path)
        if target is None:
            return JSONResponse(status_code=400, content={"error": f"Path escapes workspace: {path}"})
        exists = await asyncio.to_thread(target.is_file)
        if not exists:
            return JSONResponse(status_code=404, content={"error": f"File not found: {path}"})
        content = await asyncio.to_thread(target.read_text, encoding="utf-8", errors="replace")
        return {"path": path, "content": content}

    @app.put("/api/sessions/{session_id}/file", response_model=None)
    async def write_workspace_file(session_id: str, payload: dict) -> dict | JSONResponse:
        if await asyncio.to_thread(open_session, SessionStore(root), session_id) is None:
            return JSONResponse(
                status_code=404,
                content={"error": f"Session not found: {session_id}"},
            )
        if not isinstance(payload, dict) or not isinstance(payload.get("content"), str):
            return JSONResponse(status_code=400, content={"error": "content is required"})
        path = str(payload.get("path", ""))
        target = _workspace_file(root, path)
        if target is None:
            return JSONResponse(status_code=400, content={"error": f"Path escapes workspace: {path}"})
        if _protected_write(target):
            return JSONResponse(status_code=400, content={"error": f"Refusing to write protected file: {path}"})
        if _worktree_write(root, target):
            return JSONResponse(status_code=400, content={"error": f"Refusing to write worktree file: {path}"})

        def _write() -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(payload["content"], encoding="utf-8")

        await asyncio.to_thread(_write)
        return {"path": path, "saved": True}

    @app.get("/api/sessions/{session_id}/agents", response_model=None)
    def session_agents(session_id: str) -> dict | JSONResponse:
        if open_session(SessionStore(root), session_id) is None:
            return JSONResponse(status_code=404, content={"error": f"Session not found: {session_id}"})
        return lineage.agents_payload(root, session_id)

    @app.get("/api/sessions/{session_id}/agents/{task_id}", response_model=None)
    def session_agent(session_id: str, task_id: str) -> dict | JSONResponse:
        if open_session(SessionStore(root), session_id) is None:
            return JSONResponse(status_code=404, content={"error": f"Session not found: {session_id}"})
        detail = lineage.subagent_for_session(root, session_id, task_id)
        if detail is None:
            return JSONResponse(status_code=404, content={"error": f"Sub-agent not found: {task_id}"})
        return detail

    @app.get("/api/sessions/{session_id}/teams/{agent_id}/transcript", response_model=None)
    def session_teammate_transcript(session_id: str, agent_id: str) -> dict | JSONResponse:
        if open_session(SessionStore(root), session_id) is None:
            return JSONResponse(status_code=404, content={"error": f"Session not found: {session_id}"})
        try:
            return lineage.teammate_transcript(root, session_id, agent_id)
        except lineage.LineageError as error:
            return _lineage_response(error)

    @app.get("/api/sessions/{session_id}/teams/{agent_id}/worktree/files", response_model=None)
    def session_teammate_files(session_id: str, agent_id: str, path: str = ".") -> dict | JSONResponse:
        if open_session(SessionStore(root), session_id) is None:
            return JSONResponse(status_code=404, content={"error": f"Session not found: {session_id}"})
        try:
            return lineage.list_worktree(root, session_id, agent_id, path)
        except lineage.LineageError as error:
            return _lineage_response(error)

    @app.get("/api/sessions/{session_id}/teams/{agent_id}/worktree/file", response_model=None)
    def session_teammate_file(session_id: str, agent_id: str, path: str = "") -> dict | JSONResponse:
        if open_session(SessionStore(root), session_id) is None:
            return JSONResponse(status_code=404, content={"error": f"Session not found: {session_id}"})
        try:
            return lineage.read_worktree_file(root, session_id, agent_id, path)
        except lineage.LineageError as error:
            return _lineage_response(error)

    @app.get("/api/sessions/{session_id}/teams/{agent_id}/worktree/diff", response_model=None)
    def session_teammate_diff(session_id: str, agent_id: str) -> dict | JSONResponse:
        if open_session(SessionStore(root), session_id) is None:
            return JSONResponse(status_code=404, content={"error": f"Session not found: {session_id}"})
        try:
            return lineage.worktree_diff(root, session_id, agent_id)
        except lineage.LineageError as error:
            return _lineage_response(error)

    dist = Path(__file__).resolve().parent.parent.parent / "web" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="web")

    return app
