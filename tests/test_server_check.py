"""NEXUSWAVE-TOOLS - tests of the diagnosis of a server, against a stand-in on the loopback address.

Copyright (C) 2026 JuanenRac (Electro Hobby 3D) <electrohobby3d@gmail.com>. GPL-3.0-or-later.
"""

import contextlib
import io
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from nexuswave_tools.cli import main
from nexuswave_tools.server_check import check_server

TOKEN = "read-token-of-the-test"


class Handler(BaseHTTPRequestHandler):
    online = True

    def do_GET(self):
        if self.path == "/moved/healthz":
            self.send_response(302)
            self.send_header("Location", "/healthz")
            self.end_headers()
            return
        if self.path != "/healthz" and self.headers.get("Authorization") != f"Bearer {TOKEN}":
            self.send_response(401)
            self.end_headers()
            return
        body = {
            "/healthz": {"status": "ok"},
            "/api/v1/info": {"name": "nexuswave-server", "version": "1.2.3"},
            "/api/v1/nodes": {"nodes": [{"node_id": "rds-1", "online": type(self).online, "last_message": "health"}]},
        }.get(self.path)
        data = json.dumps(body).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


class ServerCheckTest(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        Handler.online = True

    def test_the_state_is_read_and_the_token_is_not_printed(self):
        lines, code = check_server(self.url, TOKEN)
        self.assertEqual(code, 0, lines)
        self.assertIn("nexuswave-server 1.2.3", "\n".join(lines))
        self.assertNotIn(TOKEN, "\n".join(lines))

    def test_an_offline_node_gives_1_and_a_missing_token_2(self):
        Handler.online = False
        self.assertEqual(check_server(self.url, TOKEN)[1], 1)
        lines, code = check_server(self.url)
        self.assertEqual(code, 2)
        self.assertIn("NEXUSWAVE_READ_TOKEN", lines[0])

    def test_redirects_bad_addresses_and_closed_ports_are_failures(self):
        self.assertIn("302", check_server(self.url + "/moved", TOKEN)[0][0])
        self.assertEqual(check_server("file:///etc/passwd")[1], 2)
        self.assertEqual(check_server("http://127.0.0.1:1", timeout=1)[1], 2)

    def test_the_command(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["server", "http://127.0.0.1:1", "--timeout", "1"]), 2)


if __name__ == "__main__":
    unittest.main()
