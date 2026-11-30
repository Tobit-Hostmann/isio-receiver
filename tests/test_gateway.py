"""Prueft das Receiver-Gateway ueber echte Sockets (TLS und Klartext), wie der Receiver es nutzt."""
import base64
import socket
import ssl
import threading
import time
import unittest

import helpers  # noqa: F401

from tb.gateway import Gateway, make_tls_context
from tb.hub import Hub

DEV = "00a1b2c3d4e5f607"
POLL = f"/tsd_proxy/device.yaws?dev_id={DEV}&dev_name=Digit%20ISIO%20S2"


def client_ctx():
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE
    try:
        c.set_ciphers("ALL:@SECLEVEL=0")
    except ssl.SSLError:
        pass
    return c


def read_response(s):
    data = b""
    while b"\r\n\r\n" not in data:
        ch = s.recv(65536)
        if not ch:
            raise ConnectionError("Verbindung zu")
        data += ch
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode().split("\r\n")
    headers = {k.lower(): v.strip() for k, v in (l.split(":", 1) for l in lines[1:])}
    n = int(headers.get("content-length", 0))
    while len(body) < n:
        body += s.recv(65536)
    return int(lines[0].split()[1]), headers, body


def request(s, path, body=b"", auth=True, method=None):
    method = method or ("POST" if body else "GET")
    h = f"{method} {path} HTTP/1.1\r\nHost: www.techniaccess.de\r\n"
    if auth:
        h += "Authorization: Basic " + base64.b64encode(b"geheim@example.invalid:passwort").decode() + "\r\n"
    if body:
        h += f"Content-Length: {len(body)}\r\n"
    s.sendall(h.encode() + b"\r\n" + body)
    return read_response(s)


def _test_cert():
    """Erzeugt fuer die Tests ein Wegwerf-Zertifikat (der echte Schluessel liegt nie im Repo)."""
    import shutil
    import subprocess
    import tempfile
    if shutil.which("openssl") is None:
        return None
    d = tempfile.mkdtemp()
    cert, key = f"{d}/c.pem", f"{d}/k.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", key, "-out", cert,
                    "-days", "2", "-subj", "/CN=test"], check=True, capture_output=True)
    return cert, key


CERT_PAIR = _test_cert()


@unittest.skipIf(CERT_PAIR is None, "openssl fehlt")
class GatewayTest(unittest.TestCase):
    def setUp(self):
        self.hub = Hub()
        self.gw = Gateway(self.hub, make_tls_context(*CERT_PAIR), hold=0.6, host="127.0.0.1")
        self.port = self.gw.listen(0)

    def tearDown(self):
        self.gw.stop()

    def connect(self, tls=True):
        raw = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        return client_ctx().wrap_socket(raw, server_hostname="www.techniaccess.de") if tls else raw

    def test_longpoll_holds_then_empty(self):
        with self.connect() as s:
            t0 = time.time()
            code, headers, body = request(s, POLL)
            took = time.time() - t0
        self.assertEqual(code, 200)
        self.assertEqual(body, b"")
        self.assertGreaterEqual(took, 0.5, "Antwort muss offen gehalten werden (sonst haemmert der Receiver)")
        dev = self.hub.devices()[0]
        self.assertEqual((dev["dev_id"], dev["dev_name"], dev["polls"]), (DEV, "Digit ISIO S2", 1))
        self.assertTrue(dev["online"])

    def test_command_delivered_to_waiting_poll(self):
        self.gw.hold = 10
        result = {}

        def poll():
            with self.connect() as s:
                t0 = time.time()
                result["resp"] = request(s, POLL)
                result["took"] = time.time() - t0

        th = threading.Thread(target=poll)
        th.start()
        time.sleep(0.3)
        self.hub.enqueue(DEV, "<cmd>test</cmd>", "text/xml", note="Test")
        th.join(5)
        code, headers, body = result["resp"]
        self.assertEqual(code, 200)
        self.assertEqual(body, b"<cmd>test</cmd>")
        self.assertEqual(headers["content-type"], "text/xml")
        self.assertLess(result["took"], 3, "Befehl muss sofort ausgeliefert werden, nicht erst nach Ablauf")
        kinds = [e["msg"] for e in self.hub.events() if e["kind"] == "befehl"]
        self.assertTrue(any("ausgeliefert" in m for m in kinds))

    def test_connection_closed_after_command(self):
        """Der Receiver liest sonst bis zu seinem Timeout weiter (beobachtet 29.11.2026)."""
        self.hub.enqueue(DEV, "<x/>")
        with self.connect() as s:
            code, headers, body = request(s, POLL)
            self.assertEqual((code, body, headers["connection"]), (200, b"<x/>", "close"))
            self.assertEqual(s.recv(10), b"")

    def test_extra_poll_params_logged(self):
        self.gw.hold = 0.1
        with self.connect() as s:
            request(s, POLL + "&req=7")
        ev = [e for e in self.hub.events() if "Zusatzdaten" in e["msg"]]
        self.assertEqual(ev[-1]["data"]["query"], {"req": "7"})

    def test_keepalive_multiple_polls_same_connection(self):
        self.gw.hold = 0.1
        with self.connect() as s:
            for _ in range(3):
                self.assertEqual(request(s, POLL)[0], 200)
        self.assertEqual(self.hub.devices()[0]["polls"], 3)

    def test_plain_http_works_too(self):
        self.gw.hold = 0.1
        with self.connect(tls=False) as s:
            self.assertEqual(request(s, POLL)[0], 200)
        self.assertEqual(len(self.hub.devices()), 1)

    def test_unknown_path_logged_without_credentials(self):
        with self.connect() as s:
            t0 = time.time()
            code, _, _ = request(s, "/tsd_proxy/other.yaws?x=1", body=b"<a/>")
            self.assertLess(time.time() - t0, 0.5, "unbekannte Pfade sofort beantworten")
        self.assertEqual(code, 200)
        ev = [e for e in self.hub.events() if e["kind"] == "unbekannt"][-1]
        self.assertEqual(ev["data"]["query"], {"x": "1"})
        self.assertEqual(ev["data"]["body"], "<a/>")
        self.assertNotIn("authorization", ev["data"]["headers"])
        self.assertNotIn("passwort", repr(self.hub.events()))
        self.assertNotIn(base64.b64encode(b"geheim@example.invalid:passwort").decode(), repr(self.hub.events()))

    def test_poll_body_recorded(self):
        self.gw.hold = 0.1
        with self.connect() as s:
            request(s, POLL, body=b"<status>ok</status>")
        ev = [e for e in self.hub.events() if e.get("data", {}).get("body")]
        self.assertEqual(ev[-1]["data"]["body"], "<status>ok</status>")

    def test_garbage_does_not_kill_server(self):
        with self.connect(tls=False) as s:
            s.sendall(b"\x16\x03\x01garbage-not-tls\r\n\r\n")
            try:
                s.recv(100)
            except OSError:
                pass
        self.gw.hold = 0.1
        with self.connect() as s:
            self.assertEqual(request(s, POLL)[0], 200)


if __name__ == "__main__":
    unittest.main()
