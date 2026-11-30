"""Der Server, den der Receiver anruft (Ersatz fuer www.techniaccess.de / isio.technibutler.de).

Gesichertes Wissen (siehe README, Abschnitt „Cloud-Leitung"):
  * HTTPS, TLS 1.2, der Receiver prueft das Zertifikat NICHT.
  * GET /tsd_proxy/device.yaws?dev_id=...&dev_name=...  mit Basic-Auth (ignorieren wir).
  * device.yaws ist ein Long-Poll: Antwort offen halten (~45 s) oder bis ein Befehl da ist.

Jeder Port erkennt selbst, ob TLS oder Klartext-HTTP ankommt (erstes Byte 0x16 = TLS).
Zugangsdaten (Authorization-Header) werden NIE geloggt.
"""
import os
import socket
import ssl
import threading
import urllib.parse

SENSITIVE_HEADERS = {"authorization", "proxy-authorization", "cookie"}


def make_tls_context(cert, key):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1
    try:
        ctx.set_ciphers("ALL:@SECLEVEL=0")  # macOS-LibreSSL braucht das fuer den Receiver
    except ssl.SSLError:
        ctx.set_ciphers("ALL")
    ctx.load_cert_chain(cert, key)
    return ctx


def read_request(s, max_body=1 << 20):
    data = b""
    while b"\r\n\r\n" not in data:
        ch = s.recv(65536)
        if not ch:
            break
        data += ch
        if len(data) > 1 << 16 and b"\r\n\r\n" not in data:
            raise ValueError("Header zu gross")
    if not data:
        return None
    head, _, body = data.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    reqline = lines[0] if lines else ""
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    cl = int(headers.get("content-length", "0") or "0")
    cl = min(cl, max_body)
    while len(body) < cl:
        ch = s.recv(65536)
        if not ch:
            break
        body += ch
    return reqline, headers, body


class Gateway:
    def __init__(self, hub, tls_ctx, hold=45.0, idle_timeout=90.0, host="0.0.0.0"):
        self.hub = hub
        self.tls_ctx = tls_ctx
        self.hold = hold
        self.idle_timeout = idle_timeout
        self.host = host
        self._socks = []
        self._stop = threading.Event()
        self.ports = []
        self.close_after_command = True

    # --- Lebenszyklus -----------------------------------------------------
    def listen(self, port):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, port))
        srv.listen(30)
        self._socks.append(srv)
        real_port = srv.getsockname()[1]
        self.ports.append(real_port)
        threading.Thread(target=self._accept_loop, args=(srv,), daemon=True,
                         name=f"gw-accept-{real_port}").start()
        self.hub.event("server", f"Receiver-Gateway lauscht auf Port {real_port}")
        return real_port

    def stop(self):
        self._stop.set()
        for s in self._socks:
            try:
                s.close()
            except OSError:
                pass

    def _accept_loop(self, srv):
        while not self._stop.is_set():
            try:
                conn, addr = srv.accept()
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn, addr), daemon=True).start()

    # --- Verbindung -------------------------------------------------------
    def _handle(self, conn, addr):
        ip = addr[0]
        conn.settimeout(self.idle_timeout)
        s = conn
        first_request = True
        try:
            first = conn.recv(1, socket.MSG_PEEK)
            if not first:
                conn.close()
                return
            if first[0] == 0x16:  # TLS-Handshake
                try:
                    s = self.tls_ctx.wrap_socket(conn, server_side=True)
                except (ssl.SSLError, OSError) as e:
                    self.hub.event("fehler", f"{ip} TLS-Handshake fehlgeschlagen: {e!r}", ip=ip)
                    conn.close()
                    return
            while not self._stop.is_set():
                req = read_request(s)
                if req is None:
                    break
                reqline, headers, body = req
                parts = reqline.split(" ")
                method, target = (parts + ["", ""])[:2]
                path, _, qs = target.partition("?")
                query = {k: v[0] for k, v in urllib.parse.parse_qs(qs).items()}
                if first_request:
                    first_request = False
                    safe = {k: v for k, v in headers.items() if k not in SENSITIVE_HEADERS}
                    self.hub.event("verbindung", f"{ip} neue Verbindung: {reqline.split('?')[0]}",
                                   ip=ip, reqline=reqline.split("?")[0] + " " + reqline.rsplit(" ", 1)[-1],
                                   headers=safe)
                code, payload, ctype = self.respond(ip, method, path, query, headers, body)
                # Nach einem Befehl die Verbindung schliessen: der Receiver liest sonst
                # offenbar bis zu seinem eigenen Timeout weiter (beobachtet: immer 45 s Pause).
                close = bool(payload) and self.close_after_command
                resp = (f"HTTP/1.1 {code} {'OK' if code == 200 else 'Not Found'}\r\n"
                        f"Content-Type: {ctype}\r\n"
                        f"Content-Length: {len(payload)}\r\n"
                        f"Connection: {'close' if close else 'keep-alive'}\r\n\r\n").encode() + payload
                s.sendall(resp)
                if close or headers.get("connection", "").lower() == "close":
                    break
        except socket.timeout:
            pass
        except (ConnectionError, ssl.SSLError, OSError, ValueError) as e:
            self.hub.event("fehler", f"{ip} Verbindungsfehler: {e!r}", ip=ip)
        finally:
            try:
                s.close()
            except OSError:
                pass

    def respond(self, ip, method, path, query, headers, body):
        """Gibt (code, payload_bytes, content_type) zurueck."""
        if path.endswith("/device.yaws"):
            dev_id = query.get("dev_id", "unbekannt")
            self.hub.seen(dev_id, query.get("dev_name", ""), ip)
            extra = {k: v for k, v in query.items() if k not in ("dev_id", "dev_name")}
            if extra or method != "GET":
                self.hub.event("receiver", f"{dev_id} {method} device.yaws mit Zusatzdaten",
                               dev_id=dev_id, query=extra)
            if body:
                # Rueckmeldung des Receivers (z.B. auf einen Befehl) -> immer festhalten
                self.hub.event("receiver", f"{dev_id} schickt Daten mit device.yaws",
                               dev_id=dev_id, body=body[:4000].decode("utf-8", "replace"))
            cmd = self.hub.wait_command(dev_id, self.hold)
            if cmd is None:
                return 200, b"", "text/plain"
            payload, ctype, note = cmd
            self.hub.event("befehl", f"Befehl an {dev_id} ausgeliefert{': ' + note if note else ''}",
                           dev_id=dev_id, payload=payload[:4000].decode("utf-8", "replace"))
            return 200, payload, ctype

        # Unbekannter Pfad: alles (ausser Zugangsdaten) protokollieren, damit wir das
        # Protokoll weiter verstehen. Sofort leer antworten.
        safe_headers = {k: v for k, v in headers.items() if k not in SENSITIVE_HEADERS}
        self.hub.event("unbekannt", f"{ip} {method} {path}", ip=ip, query=query,
                       headers=safe_headers, body=body[:4000].decode("utf-8", "replace"))
        return 200, b"", "text/plain"
