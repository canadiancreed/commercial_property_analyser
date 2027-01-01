"""
v6.4.0 — a click on a portfolio row opens the edit screen, and the detailed report opens
straight to the details, drawn by the app itself. The desktop UI cannot be driven from a unit test, so the app
side reads the source (as in test_desktop_delete_button.py).
"""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "poc_nicegui" / "app.py"


def _calls_in(func: str) -> set:
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    node = next(n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == func)
    return {n.func.id for n in ast.walk(node)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}


def test_row_click_loads_the_edit_screen_and_the_report_link_opens_the_report():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    on_click = next(n for n in ast.walk(tree)
                    if isinstance(n, ast.AsyncFunctionDef) and n.name == "on_click")
    branch = next(n for n in ast.walk(on_click)
                  if isinstance(n, ast.If) and "colId" in ast.unparse(n.test))
    assert "== 'report'" in ast.unparse(branch.test)
    assert ast.unparse(branch.body[0]) == "await open_report(idx)"
    assert "load_for_edit(idx)" in ast.unparse(branch.orelse[0])


def test_edit_screen_link_opens_the_report():
    assert "open_report" in _calls_in("_open_edited_report")


def test_report_is_drawn_by_the_app_not_embedded_html():
    source = APP.read_text(encoding="utf-8")
    assert "report_ui.draw_property" in source
    assert "iframe" not in source and "add_static_files" not in source
