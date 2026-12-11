"""
v6.0.4 — the report's Delete button did nothing (from 4.11.1 to 6.0.3).

``confirm_delete`` in poc_nicegui/app.py is a coroutine. The report dialog's Delete
handler called it without awaiting it, so the confirmation never opened and nothing
was deleted. The desktop UI cannot be driven from a unit test, so this reads the
source: every call to an ``async def`` dialog helper must be awaited (or handed to
NiceGUI as the handler itself, which awaits it).
"""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "poc_nicegui" / "app.py"


def _unawaited_calls(name: str) -> list:
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    awaited = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Await)}
    return [n.lineno for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == name
            and id(n) not in awaited]


def test_confirm_delete_is_a_coroutine():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    assert any(isinstance(n, ast.AsyncFunctionDef) and n.name == "confirm_delete"
               for n in ast.walk(tree))


def test_every_call_to_confirm_delete_is_awaited():
    assert _unawaited_calls("confirm_delete") == []
