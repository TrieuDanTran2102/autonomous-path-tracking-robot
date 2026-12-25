"""docs/ENDPOINTS.md must list exactly the routes http_server.py declares, with the right token rule."""

import ast
import http.client
import re
import threading
import unittest
from pathlib import Path

from robot_pi.api.http_server import PiHttpServer

WORKSPACE = Path(__file__).resolve().parents[1]
SERVER_SOURCE = WORKSPACE / "robot_pi" / "api" / "http_server.py"
DOC = WORKSPACE / "docs" / "ENDPOINTS.md"
STATUSES = {"in use", "provisional", "debug"}


def declared_routes() -> set[tuple[str, str]]:
    """(METHOD, route) for every `/v1/...` string the handler's do_GET/do_POST can match."""
    tree = ast.parse(SERVER_SOURCE.read_text(encoding="utf-8"))
    constants = {}
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            constants[node.targets[0].id] = node.value.value
    routes = set()
    handler = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Handler")
    for function in handler.body:
        if not (isinstance(function, ast.FunctionDef) and function.name in ("do_GET", "do_POST")):
            continue
        method = function.name.removeprefix("do_")
        for node in ast.walk(function):
            value = None
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                value = node.value
            elif isinstance(node, ast.Name) and node.id in constants:
                value = constants[node.id]
            if value and value.startswith("/v1/"):
                routes.add((method, value))
    return routes


def documented_routes() -> dict[tuple[str, str], dict]:
    """Rows of the endpoint table: | METHOD | `route` | token | errors | status | notes |."""
    rows = {}
    for line in DOC.read_text(encoding="utf-8").splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 5 or cells[0] not in ("GET", "POST"):
            continue
        route = re.sub(r"<[^>]+>", "", cells[1].strip("`"))   # `/v1/commands/<id>` -> prefix
        rows[(cells[0], route)] = {"token": cells[2].lower(), "status": cells[4].lower()}
    return rows


class EndpointsDocTest(unittest.TestCase):
    def test_every_route_in_the_server_is_documented_and_nothing_else(self):
        self.assertEqual(set(documented_routes()), declared_routes())

    def test_every_row_has_a_known_status(self):
        for key, row in documented_routes().items():
            with self.subTest(key):
                self.assertIn(row["status"], STATUSES)

    def test_the_token_column_matches_what_the_server_does(self):
        server = PiHttpServer(("127.0.0.1", 0), "secret")
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02},
                                  daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=2)))
        for (method, route), row in documented_routes().items():
            with self.subTest(method=method, route=route):
                connection = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=2)
                try:
                    connection.request(method, route + ("x" if route.endswith("/") else ""),
                                       body=b"{}" if method == "POST" else None)
                    status = connection.getresponse().status
                finally:
                    connection.close()
                if row["token"] == "no":
                    self.assertNotEqual(status, 401)
                else:
                    self.assertEqual(row["token"], "yes")
                    self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main()
