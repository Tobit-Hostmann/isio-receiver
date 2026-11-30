"""Smart-Plug-Anzeige gegen einen simulierten Home-Assistant-Server."""
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import helpers  # noqa: F401

from tb.ha import PlugMonitor


class FakeHA:
    def __init__(self):
        self.watts = "10.0"
        self.token = "geheim-test-token"
        self.requests = 0
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests += 1
                if self.headers.get("Authorization") != f"Bearer {outer.token}":
                    self.send_response(401)
                    self.end_headers()
                    return
                body = json.dumps({"entity_id": self.path.rsplit("/", 1)[-1], "state": outer.watts}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class PlugTest(unittest.TestCase):
    def setUp(self):
        self.ha = FakeHA()
        self.tmp = tempfile.TemporaryDirectory()
        self.tokfile = os.path.join(self.tmp.name, "ha_token")

    def tearDown(self):
        self.ha.close()
        self.tmp.cleanup()

    def plug(self, **kw):
        return PlugMonitor(self.ha.url, "sensor.x_leistung", self.tokfile, **kw)

    def write_token(self, tok):
        with open(self.tokfile, "w") as f:
            f.write(tok + "\n")

    def test_without_token(self):
        p = self.plug()
        self.assertFalse(p.configured())
        self.assertEqual(p.power()["state"], None)
        self.assertEqual(self.ha.requests, 0, "ohne Token gar nicht erst anfragen")

    def test_on_and_standby_threshold(self):
        self.write_token(self.ha.token)
        for watts, expect in (("10.0", "an"), ("9.0", "an"), ("8.0", "standby"), ("0.5", "standby")):
            with self.subTest(watts=watts):
                self.ha.watts = watts
                p = self.plug(max_age=0)
                r = p.power()
                self.assertEqual((r["state"], r["watts"]), (expect, float(watts)))

    def test_wrong_token_and_bad_value(self):
        self.write_token("falsch")
        r = self.plug(max_age=0).power()
        self.assertIsNone(r["state"])
        self.assertIn("401", r["error"])
        self.write_token(self.ha.token)
        self.ha.watts = "unavailable"
        self.assertIsNone(self.plug(max_age=0).power()["state"])

    def test_cache(self):
        self.write_token(self.ha.token)
        p = self.plug(max_age=60)
        p.power()
        p.power()
        self.assertEqual(self.ha.requests, 1)


if __name__ == "__main__":
    unittest.main()
