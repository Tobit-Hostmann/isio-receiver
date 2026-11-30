"""Prueft die JSON-API und die Auslieferung der Oberflaeche ueber einen echten HTTP-Server."""
import http.client
import json
import os
import tempfile
import unittest

from helpers import sample_xmltv

from tb import config, protocol
from tb.epg import EPG
from tb.hub import Hub
from tb.store import Store
from tb.web import App, serve


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.hub = Hub()
        self.epg = EPG()
        data, self.base = sample_xmltv()
        self.epg.load_bytes(data, "test")
        path = os.path.join(self.tmp.name, f"{self.id()}.json")
        self.store = Store(path, ["ZDF.de"])
        self.refreshed = []
        self.app = App(self.hub, self.epg, self.store, config.STATIC_DIR, "00a1b2c3d4e5f607",
                       epg_refresher=lambda: self.refreshed.append(1))
        self.httpd = serve(self.app, "127.0.0.1", 0)
        self.port = self.httpd.server_address[1]

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def call(self, method, path, body=None, raw=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        if body is not None:
            raw = json.dumps(body).encode()
        if raw is not None:
            headers["Content-Type"] = "application/json"
        c.request(method, path, body=raw, headers=headers)
        r = c.getresponse()
        data = r.read()
        ctype = r.getheader("Content-Type", "")
        c.close()
        if ctype.startswith("application/json"):
            return r.status, json.loads(data)
        return r.status, data

    # --- Oberflaeche ------------------------------------------------------
    def test_index_and_assets(self):
        code, html = self.call("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn(b"<title>Receiver</title>", html)
        self.assertIn(b"manifest.webmanifest", html)
        self.assertNotIn(b"protoBanner", html, "orangener Hinweis ist entfernt")
        for asset in (b"/static/app.js", b"/static/app.css"):
            self.assertIn(asset, html)
            code, _ = self.call("GET", asset.decode())
            self.assertEqual(code, 200)

    def test_static_traversal_blocked(self):
        for p in ("/static/../tb/config.py", "/static/%2e%2e/tb_key.pem", "/static/../../CLAUDE.md"):
            code, _ = self.call("GET", p)
            self.assertEqual(code, 404, p)

    # --- Status / EPG -----------------------------------------------------
    def test_status(self):
        code, st = self.call("GET", "/api/status")
        self.assertEqual(code, 200)
        self.assertEqual(st["devices"], [])
        self.assertEqual(st["primary"], "00a1b2c3d4e5f607")
        self.assertFalse(st["protocol_known"])
        self.assertEqual(st["epg"]["channels"], 2)

    def test_channels_marks_favorites(self):
        _, ch = self.call("GET", "/api/channels")
        self.assertEqual([(c["id"], c["fav"]) for c in ch], [("Das.Erste.de", False), ("ZDF.de", True)])

    def test_epg_range_and_validation(self):
        code, d = self.call("GET", f"/api/epg?from={self.base}&to={self.base + 7200}&ch=ZDF.de")
        self.assertEqual(code, 200)
        self.assertEqual(list(d), ["ZDF.de"])
        self.assertEqual(len(d["ZDF.de"]), 2)
        self.assertEqual(self.call("GET", f"/api/epg?from={self.base}&to={self.base}")[0], 400)
        self.assertEqual(self.call("GET", f"/api/epg?from={self.base}&to={self.base + 40 * 3600}")[0], 400)
        self.assertEqual(self.call("GET", "/api/epg?from=abc")[0], 400)

    def test_programme_and_search(self):
        code, p = self.call("GET", f"/api/programme?ch=Das.Erste.de&start={self.base + 3600}")
        self.assertEqual((code, p["title"]), (200, "Tagesschau"))
        self.assertIn("desc", p)
        self.assertEqual(self.call("GET", "/api/programme?ch=Das.Erste.de&start=1")[0], 404)
        self.assertEqual(self.call("GET", "/api/programme?ch=x&start=abc")[0], 400)
        _, hits = self.call("GET", "/api/search?q=Tages")
        self.assertEqual([h["title"] for h in hits], ["Tagesschau"])

    # --- Aufnahmen --------------------------------------------------------
    def test_record_from_programme(self):
        code, t = self.call("POST", "/api/timers",
                            {"programme": {"ch": "Das.Erste.de", "start": self.base + 3600}, "pre": 0, "post": 10})
        self.assertEqual(code, 201, t)
        self.assertEqual(t["title"], "Tagesschau – Folge 1")
        self.assertEqual((t["channel_name"], t["source"], t["state"]), ("Das Erste", "epg", "lokal"))
        # Protokoll unbekannt -> Receiver bekommt NICHTS
        self.assertEqual(self.hub.queued("00a1b2c3d4e5f607"), 0)
        _, lst = self.call("GET", "/api/timers")
        self.assertEqual([x["id"] for x in lst], [t["id"]])
        self.assertEqual(lst[0]["phase"], "geplant")
        # doppelt -> 400
        code, err = self.call("POST", "/api/timers", {"programme": {"ch": "Das.Erste.de", "start": self.base + 3600}})
        self.assertEqual(code, 400)
        self.assertIn("schon geplant", err["error"])

    def test_record_manual_and_delete(self):
        code, t = self.call("POST", "/api/timers", {"channel_id": "ZDF.de", "start": self.base + 7200,
                                                    "stop": self.base + 9000, "title": "Eigener Zeitraum"})
        self.assertEqual(code, 201, t)
        self.assertEqual((t["title"], t["source"]), ("Eigener Zeitraum", "manuell"))
        self.assertEqual(self.call("DELETE", f"/api/timers/{t['id']}")[0], 200)
        self.assertEqual(self.call("DELETE", f"/api/timers/{t['id']}")[0], 404)
        self.assertEqual(self.call("GET", "/api/timers")[1], [])

    def test_record_bad_input(self):
        cases = [
            {"programme": {"ch": "Das.Erste.de", "start": 1}},
            {"programme": "kaputt"},
            {"programme": {"ch": "Das.Erste.de", "start": "abc"}},
            {"channel_id": "gibtsnicht", "start": self.base + 3600, "stop": self.base + 7200},
            {"channel_id": "ZDF.de", "start": self.base + 7200, "stop": self.base + 3600},
            {"channel_id": "ZDF.de", "start": "x", "stop": "y"},
        ]
        for body in cases:
            with self.subTest(body=body):
                code, err = self.call("POST", "/api/timers", body)
                self.assertEqual(code, 400, err)
                self.assertIn("error", err)
        self.assertEqual(self.call("POST", "/api/timers", raw=b"{kaputt")[0], 400)
        self.assertEqual(self.call("POST", "/api/timers", raw=b"[1,2]")[0], 400)

    def test_when_protocol_known_command_is_queued(self):
        orig = (protocol.KNOWN, protocol.build_record_command)
        protocol.KNOWN = True
        protocol.build_record_command = lambda t, receiver_channel=None: (b"<rec/>", "text/xml")
        try:
            code, t = self.call("POST", "/api/timers", {"programme": {"ch": "ZDF.de", "start": self.base + 3600}})
        finally:
            protocol.KNOWN, protocol.build_record_command = orig
        self.assertEqual(code, 201)
        self.assertEqual(t["state"], "gesendet")
        self.assertEqual(self.hub.wait_command("00a1b2c3d4e5f607", 0.1)[0], b"<rec/>")

    # --- Programmplaetze / Fernbedienung ----------------------------------
    def test_slots(self):
        code, r = self.call("PUT", "/api/slots", {"channel_id": "ZDF.de", "number": "2"})
        self.assertEqual((code, r["slots"]), (200, {"ZDF.de": 2}))
        _, ch = self.call("GET", "/api/channels")
        self.assertEqual({c["id"]: c["slot"] for c in ch}, {"Das.Erste.de": None, "ZDF.de": 2})
        self.assertEqual(self.call("PUT", "/api/slots", {"channel_id": "ZDF.de", "number": "x"})[0], 400)
        self.assertEqual(self.call("PUT", "/api/slots", {"channel_id": "ZDF.de", "number": None})[1]["slots"], {})

    def test_rcu_endpoints(self):
        from test_rcu import FakeRcu
        self.app.rcu = FakeRcu()
        self.app.rcu.info = lambda: '<deviceInformationResponse name="Digit ISIO S2"/>'
        code, r = self.call("GET", "/api/rcu")
        self.assertTrue(r["configured"])
        self.assertIn("REC", [k["key"] for k in r["keys"]])
        self.assertEqual(self.call("POST", "/api/rcu/press", {"key": "INFO"})[0], 200)
        self.assertEqual(self.call("POST", "/api/rcu/channel", {"number": 5})[0], 200)
        self.assertEqual(self.app.rcu.calls, [("press", "INFO"), ("channel", 5)])
        self.app.rcu.calls.clear()
        self.app.rcu_macro("HBBTV_AUS", wait=0)
        self.assertEqual(self.app.rcu.calls, [("press", k) for k in ("OPT", "OPT", "OPT", "UP", "OK")])
        self.assertEqual(self.call("POST", "/api/rcu/macro", {"name": "GIBTSNICHT"})[0], 400)
        self.app.rcu.calls.clear()
        # Sofortaufnahme ohne Programmplatz -> 400, mit -> umschalten + REC
        self.assertEqual(self.call("POST", "/api/rcu/record-now", {"channel_id": "ZDF.de"})[0], 400)

    def test_rcu_error_is_502(self):
        from test_rcu import FakeRcu
        self.app.rcu = FakeRcu(fail=True)
        code, r = self.call("POST", "/api/rcu/channel", {"number": 5})
        self.assertEqual(code, 502)
        self.assertIn("antwortet nicht", r["error"])

    def test_status_reports_rcu_online_cached(self):
        from test_rcu import FakeRcu
        n = {"calls": 0}
        rc = FakeRcu()
        def info():
            n["calls"] += 1
            return "<deviceInformationResponse/>"
        rc.info = info
        self.app.rcu = rc
        self.assertTrue(self.call("GET", "/api/status")[1]["rcu_online"])
        self.call("GET", "/api/status")
        self.assertEqual(n["calls"], 1, "Statusabfrage darf den Receiver nicht bei jedem Aufruf fragen")

    def test_rcu_missing(self):
        self.assertEqual(self.call("POST", "/api/rcu/press", {"key": "OK"})[0], 400)

    # --- Favoriten / Receiver / Sonstiges ---------------------------------
    def test_favorites(self):
        code, r = self.call("PUT", "/api/favorites", {"ids": ["Das.Erste.de"]})
        self.assertEqual((code, r["favorites"]), (200, ["Das.Erste.de"]))
        self.assertEqual(self.call("PUT", "/api/favorites", {"ids": "x"})[0], 400)

    def test_raw_send_goes_to_primary_device(self):
        self.hub.seen("abc123", "Anderer", "10.0.0.1")
        code, r = self.call("POST", "/api/receiver/send", {"payload": "<x/>"})
        self.assertEqual((code, r["dev_id"], r["queued"]), (202, "abc123", 1))
        self.assertEqual(self.hub.wait_command("abc123", 0.1), (b"<x/>", "text/xml", "Experiment aus der Oberflaeche"))
        self.assertEqual(self.call("POST", "/api/receiver/send", {"payload": "  "})[0], 400)
        self.assertEqual(self.call("POST", "/api/receiver/send", {"payload": "a", "content_type": "x\r\nEvil: 1"})[0], 400)

    def test_events_since(self):
        self.hub.event("test", "eins")
        _, evs = self.call("GET", "/api/events")
        last = evs[-1]["seq"]
        self.hub.event("test", "zwei")
        _, evs = self.call("GET", f"/api/events?since={last}")
        self.assertEqual([e["msg"] for e in evs], ["zwei"])

    def test_epg_refresh_trigger(self):
        self.assertEqual(self.call("POST", "/api/epg/refresh")[0], 202)

    def test_unknown_endpoint(self):
        self.assertEqual(self.call("GET", "/api/gibtsnicht")[0], 404)
        self.assertEqual(self.call("DELETE", "/api/status")[0], 404)


if __name__ == "__main__":
    unittest.main()
