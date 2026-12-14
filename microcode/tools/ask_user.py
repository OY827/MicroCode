from __future__ import annotations

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from microcode.tools.registry import ToolResult, call_tool

NO_USER_MESSAGE = (
    "No user available to answer. Do not guess; state assumptions or stop."
)


def _validate(input_data: dict) -> dict:
    question = input_data.get("question")
    if not isinstance(question, str) or not question.strip():
        raise ValueError("question is required")
    return {"question": question.strip()}


def _run(input_data: dict, context) -> ToolResult:
    answer = context.ask(input_data["question"])
    if answer is None:
        return ToolResult(ok=False, output=NO_USER_MESSAGE)
    text = str(answer).strip()
    if not text:
        return ToolResult(ok=False, output="User did not answer.")
    return ToolResult(ok=True, output=text)


@tool
def ask_user(question: str, runtime: ToolRuntime) -> str:
    """Ask the human a clarifying question and wait for one line. Use this when a key choice is unspecified and guessing would change the code. Do not use it for write/command approval."""

    return call_tool("ask_user", {"question": question}, _validate, _run, runtime.context)


ask_user_tool = ask_user
