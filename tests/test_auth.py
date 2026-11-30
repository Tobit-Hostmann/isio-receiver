"""Passwortschutz: Heimnetz frei, ueber Cloudflare nur mit Anmeldung."""
import http.client
import json
import os
import tempfile
import unittest
import urllib.parse

from helpers import sample_xmltv

from tb import auth as authmod
from tb import config
from tb.auth import Auth, hash_password
from tb.epg import EPG
from tb.hub import Hub
from tb.store import Store
from tb.web import App, serve

CF = {"Cf-Connecting-Ip": "203.0.113.7", "Cf-Ray": "abc-FRA"}


class AuthTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        epg = EPG()
        epg.load_bytes(sample_xmltv()[0], "t")
        self.auth = Auth(self.tmp.name)
        self.app = App(Hub(), epg, Store(os.path.join(self.tmp.name, "z.json")), config.STATIC_DIR,
                       "dev", auth=self.auth)
        self.httpd = serve(self.app, "127.0.0.1", 0)
        self.port = self.httpd.server_address[1]

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request(method, path, body=body, headers=headers or {})
        r = c.getresponse()
        data = r.read()
        hdrs = dict(r.getheaders())
        c.close()
        return r.status, hdrs, data

    def set_pw(self, pw="richtig-langes-passwort"):
        with open(os.path.join(self.tmp.name, "ui_auth.json"), "w") as f:
            json.dump(hash_password(pw, iterations=1000), f)

    def login(self, pw):
        return self.req("POST", "/login", dict(CF, **{"Content-Type": "application/x-www-form-urlencoded"}),
                        urllib.parse.urlencode({"password": pw}))

    def test_home_network_needs_no_login(self):
        self.assertEqual(self.req("GET", "/")[0], 200)
        self.assertEqual(self.req("GET", "/api/status")[0], 200)

    def test_external_without_password_is_locked(self):
        code, hdrs, _ = self.req("GET", "/", CF)
        self.assertEqual((code, hdrs["Location"]), (303, "/login"))
        self.assertEqual(self.req("GET", "/api/status", CF)[0], 401)
        code, _, page = self.req("GET", "/login", CF)
        self.assertEqual(code, 403)
        self.assertIn("nicht freigeschaltet".encode(), page)
        self.assertEqual(self.login("irgendwas")[0], 403)

    def test_public_assets_for_login_page(self):
        for p in ("/static/app.css", "/static/icon-192.png", "/static/manifest.webmanifest"):
            self.assertEqual(self.req("GET", p, CF)[0], 200, p)
        self.assertEqual(self.req("GET", "/static/app.js", CF)[0], 303)
        _, hdrs, _ = self.req("GET", "/static/manifest.webmanifest")
        self.assertEqual(hdrs["Content-Type"], "application/manifest+json")

    def test_login_flow_and_logout(self):
        self.set_pw()
        code, _, page = self.login("falsch")
        self.assertEqual(code, 200)
        self.assertIn("Passwort falsch".encode(), page)
        code, hdrs, _ = self.login("richtig-langes-passwort")
        self.assertEqual((code, hdrs["Location"]), (303, "/"))
        cookie = hdrs["Set-Cookie"]
        for flag in ("HttpOnly", "Secure", "SameSite=Lax"):
            self.assertIn(flag, cookie)
        token = cookie.split(";")[0]
        self.assertEqual(self.req("GET", "/api/status", dict(CF, Cookie=token))[0], 200)
        self.assertEqual(self.req("GET", "/", dict(CF, Cookie=token))[0], 200)
        # gefaelschter Cookie
        self.assertEqual(self.req("GET", "/api/status", dict(CF, Cookie=token[:-2] + "00"))[0], 401)
        # Abmelden loescht den Cookie
        _, hdrs, _ = self.req("GET", "/logout", CF)
        self.assertIn("Max-Age=0", hdrs["Set-Cookie"])

    def test_password_change_invalidates_sessions(self):
        self.set_pw()
        token = self.login("richtig-langes-passwort")[1]["Set-Cookie"].split(";")[0]
        self.set_pw("ein-ganz-neues-passwort")
        self.assertEqual(self.req("GET", "/api/status", dict(CF, Cookie=token))[0], 401)

    def test_lockout_after_many_failures(self):
        self.set_pw()
        orig = authmod.MAX_FAILS
        authmod.MAX_FAILS = 2
        self.auth.fail("203.0.113.7")
        self.auth.fail("203.0.113.7")
        try:
            code, _, page = self.login("richtig-langes-passwort")
        finally:
            authmod.MAX_FAILS = orig
        self.assertEqual(code, 403)
        self.assertIn("Fehlversuche".encode(), page)

    def test_session_expiry(self):
        self.set_pw()
        tok = self.auth.make_session(now=1000)
        self.assertTrue(self.auth.valid_session(tok, now=1001))
        self.assertFalse(self.auth.valid_session(tok, now=1000 + 31 * 86400))
        self.assertFalse(self.auth.valid_session("kaputt"))


if __name__ == "__main__":
    unittest.main()
