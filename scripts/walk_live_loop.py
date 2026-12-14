"""Walk the real session path: a full model/tool loop, then a paused turn and resume.

This uses the same session store, graph engine, and sqlite checkpoint as `microcode`.
It does not go through pytest.

From the repo root:

    python scripts/walk_live_loop.py --mock
    python scripts/walk_live_loop.py

`--mock` stays offline. Without it, the script loads `.env` and calls the configured model.
The workspace is a temporary directory, printed at the start, so this does not write into
the repository's `.microcode`.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path


def _use_project_venv() -> None:
    """Re-run with the repo virtualenv when `python` is not that interpreter."""

    venv_python = Path(__file__).resolve().parents[1] / ".venv" / "Scripts" / "python.exe"
    if not venv_python.is_file():
        return
    if Path(sys.executable).resolve() == venv_python.resolve():
        return
    os.execv(str(venv_python), [str(venv_python), *sys.argv])


_use_project_venv()

from langgraph.errors import GraphRecursionError  # noqa: E402

from microcode.agent.graph import _resume_input, compile_turn_graph
from microcode.agent.loop import run_agent_turn
from microcode.app.repl import run_user_turn
from microcode.model.config import load_dotenv, load_model_config
from microcode.model.factory import create_model_adapter, model_label
from microcode.model.messages import chat_messages_from_langchain
from microcode.model.mock import MockModelAdapter
from microcode.types import AgentStep, ChatMessage
from microcode.session.graph_store import checkpoint_path, open_graph_saver
from microcode.session.store import SessionStore
from microcode.tools import create_default_tool_registry


def _print_tool_start(name: str, args: dict) -> None:
    print(f"  → {name} {args}")


def _print_tool_result(name: str, output: str, is_error: bool) -> None:
    flag = "error" if is_error else "ok"
    preview = output if len(output) <= 500 else output[:500] + "\n..."
    print(f"  ← {name} [{flag}]\n{preview}\n")


class LoopModel:
    """Offline model that follows only the latest user turn.

    The built-in mock answers from any earlier tool result, so a second turn
    would skip the tool. This one keeps the loop as user -> tool -> answer.
    """

    def next(self, messages: list[ChatMessage], on_text_delta=None) -> AgentStep:
        last_user = max(index for index, message in enumerate(messages) if message.get("role") == "user")
        user_text = str(messages[last_user].get("content", ""))
        for message in reversed(messages[last_user + 1 :]):
            if message.get("role") == "tool_result":
                return AgentStep(type="assistant", content=f"Tool result:\n\n{message.get('content', '')}")
        if user_text.startswith("/read "):
            path = user_text[len("/read ") :].strip()
            return AgentStep(
                type="tool_calls",
                calls=[{"id": "read-1", "toolName": "read_file", "input": {"path": path}}],
            )
        directory = user_text[len("/ls") :].strip() if user_text.startswith("/ls") else ""
        payload = {"path": directory} if directory else {}
        return AgentStep(
            type="tool_calls",
            calls=[{"id": "list-1", "toolName": "list_files", "input": payload}],
        )


def _section(title: str) -> None:
    print(f"\n=== {title} ===")


def _show_transcript(messages: list[dict]) -> None:
    for index, message in enumerate(messages, start=1):
        role = message.get("role")
        if role == "system":
            print(f"{index:02d}. system ({len(str(message.get('content', '')))} chars)")
            continue
        if role == "assistant_tool_call":
            print(f"{index:02d}. call {message.get('toolName')} {message.get('input')}")
            continue
        text = str(message.get("content", "")).replace("\n", " ")
        if len(text) > 160:
            text = text[:160] + "..."
        print(f"{index:02d}. {role}: {text}")


def _show_checkpoint(cwd: str, thread_id: str) -> None:
    with open_graph_saver(cwd) as saver:
        app = compile_turn_graph(
            model=MockModelAdapter(),
            tools=create_default_tool_registry(),
            cwd=cwd,
            checkpointer=saver,
        )
        snapshot = app.get_state({"configurable": {"thread_id": thread_id}})
    values = snapshot.values or {}
    print(
        f"checkpoint next={snapshot.next or ()} "
        f"step={values.get('step')} route={values.get('route')} "
        f"pending={len(values.get('pending') or [])}"
    )


def _pause_after_model(model, tools, messages: list[dict], cwd: str, thread_id: str):
    """Run one production graph step, then stop before the next node."""

    with open_graph_saver(cwd) as saver:
        app = compile_turn_graph(
            model=model,
            tools=tools,
            cwd=cwd,
            checkpointer=saver,
            on_tool_start=_print_tool_start,
            on_tool_result=_print_tool_result,
        )
        config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 1}
        try:
            app.invoke(_resume_input(app, config, messages), config=config)
        except GraphRecursionError:
            pass
        snapshot = app.get_state(config)
        if tuple(snapshot.next or ()):
            print("图在模型节点之后停下（recursion_limit=1），下一步还没跑。")
    values = snapshot.values or {}
    print(
        f"停住: next={snapshot.next or ()} step={values.get('step')} "
        f"route={values.get('route')} pending={values.get('pending')}"
    )
    return snapshot


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Walk one full MicroCode graph loop, then resume a paused turn.")
    parser.add_argument("--mock", action="store_true", help="Use the offline mock model.")
    parser.add_argument("--cwd", default="", help="Workspace directory. Default: a new temp directory.")
    args = parser.parse_args(argv)

    load_dotenv()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    if args.cwd:
        root = Path(args.cwd).resolve()
        root.mkdir(parents=True, exist_ok=True)
    else:
        root = Path(tempfile.mkdtemp(prefix="microcode-live-"))
    cwd = str(root)
    (root / "hello.txt").write_text("hello from the live loop\n", encoding="utf-8")

    tools = create_default_tool_registry()
    if args.mock:
        model = LoopModel()
        first_prompt = "/ls"
        second_prompt = "/read hello.txt"
    else:
        config = load_model_config()
        if not config.is_configured:
            print("没有读到模型配置。在 .env 里填写接口，或改跑: python scripts/walk_live_loop.py --mock", file=sys.stderr)
            return 2
        model = create_model_adapter(config, tools, stream=True)
        first_prompt = "用 list_files 列出当前目录。不要改文件。看到结果后用一句话总结。"
        second_prompt = "用 read_file 读取 hello.txt。不要改文件。看到内容后用一句话说明里面是什么。"

    print(f"workspace: {cwd}")
    print(f"model: {model_label(model)}")
    print(f"sqlite: {checkpoint_path(cwd)}")

    store = SessionStore(cwd)
    messages = [{"role": "system", "content": "You are MicroCode. Use tools, then answer briefly."}]
    session = store.create(cwd, messages)
    session.permission_mode = "yes"
    session.model_name = model_label(model)
    store.save(session)
    print(f"session: {session.id}")

    _section("1. 完整循环：用户 -> 模型 -> 工具 -> 模型")
    messages = run_user_turn(
        model=model,
        tools=tools,
        messages=messages,
        user_text=first_prompt,
        cwd=cwd,
        session=session,
        store=store,
        on_tool_start=_print_tool_start,
        on_tool_result=_print_tool_result,
        on_assistant_message=lambda text: print(text),
    )
    _show_transcript(messages)
    _show_checkpoint(cwd, session.id)

    _section("2. 走到模型节点后停住")
    print(f"user: {second_prompt}")
    paused_messages = [*messages, {"role": "user", "content": second_prompt}]
    snapshot = _pause_after_model(model, tools, paused_messages, cwd, session.id)
    if not tuple(snapshot.next or ()):
        print("这一轮在模型节点就已经结束，没有留下待执行的工具。会话已写回。")
        finished = chat_messages_from_langchain(list((snapshot.values or {}).get("messages") or []))
        session.messages = finished
        store.save(session)
        _show_transcript(finished)
        _show_checkpoint(cwd, session.id)
        print(f"\nsession file: {store.path_for(session.id)}")
        print("工作区留在磁盘上，看完 sqlite 和 session json 后可以自行删除。")
        return 0

    _section("3. 从停住的节点继续，跑完这一轮")
    messages = run_agent_turn(
        model=model,
        tools=tools,
        messages=paused_messages,
        cwd=cwd,
        thread_id=session.id,
        permission_mode="yes",
        on_tool_start=_print_tool_start,
        on_tool_result=_print_tool_result,
        on_assistant_message=lambda text: print(text),
    )
    session.messages = messages
    store.save(session)
    _show_transcript(messages)
    _show_checkpoint(cwd, session.id)
    print(f"\nsession file: {store.path_for(session.id)}")
    print("工作区留在磁盘上，看完 sqlite 和 session json 后可以自行删除。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
