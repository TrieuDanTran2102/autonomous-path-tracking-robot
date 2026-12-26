"""docs/PI_CLIENT_ENDPOINTS.md must list exactly the routes PiHttpClient calls, and the Pi must know them."""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLIENT_SOURCE = ROOT / "pc_software" / "src" / "autonomous_robot_pc" / "communication" / "http_client.py"
DOC = ROOT / "pc_software" / "docs" / "PI_CLIENT_ENDPOINTS.md"
PI_DOC = ROOT / "RaspberryPi" / "Workspace" / "docs" / "ENDPOINTS.md"


def _constants(tree: ast.Module) -> dict[str, str]:
    found = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            found[node.targets[0].id] = node.value.value
    return found


def _route(node: ast.expr, constants: dict[str, str]) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if isinstance(node, ast.JoinedStr):            # f"{COMMANDS_ROUTE}/{command_id}" -> "/v1/commands/"
        parts = []
        for part in node.values:
            if isinstance(part, ast.Constant):
                parts.append(part.value)
            elif isinstance(part, ast.FormattedValue) and isinstance(part.value, ast.Name):
                parts.append(constants.get(part.value.id, ""))
        return "".join(parts)
    return None


def client_calls() -> dict[tuple[str, str], set[str]]:
    """(METHOD, route) -> names of the PiHttpClient methods that issue it through `_call`."""
    tree = ast.parse(CLIENT_SOURCE.read_text(encoding="utf-8"))
    constants = _constants(tree)
    client = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PiHttpClient")
    calls: dict[tuple[str, str], set[str]] = {}
    for function in client.body:
        if not isinstance(function, ast.FunctionDef):
            continue
        for node in ast.walk(function):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "_call"
                    and len(node.args) >= 2 and isinstance(node.args[0], ast.Constant)):
                route = _route(node.args[1], constants)
                if route and route.startswith("/v1/"):
                    calls.setdefault((node.args[0].value, route), set()).add(function.name)
    return calls


def documented() -> dict[tuple[str, str], set[str]]:
    """Rows: | `function` | METHOD | `route` | caller | ... |  (several functions may share a row, comma separated)."""
    rows = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 4 or cells[1] not in ("GET", "POST"):
            continue
        route = re.sub(r"<[^>]+>", "", cells[2].strip("`"))
        rows[(cells[1], route)] = {name.strip("` ") for name in cells[0].split(",")}
    return rows


def test_the_doc_lists_exactly_the_routes_and_functions_the_client_uses():
    assert documented() == client_calls()


def test_every_route_the_pc_calls_is_in_the_pi_endpoint_table():
    pi_rows = set()
    for line in PI_DOC.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) >= 5 and cells[0] in ("GET", "POST"):
            pi_rows.add((cells[0], re.sub(r"<[^>]+>", "", cells[1].strip("`"))))
    assert set(client_calls()) <= pi_rows
