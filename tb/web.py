"""Oberflaeche + JSON-API (Standard: Port 8080)."""
import json
import mimetypes
import os
import re
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from html import escape as html_escape

from . import protocol
from .auth import COOKIE, SESSION_DAYS, client_ip
from .rcu import LABELS, MACRO_WAIT, MACROS, RcuError
from .scheduler import annotate_chain
from .store import GESENDET, ValidationError

MAX_JSON = 256 * 1024
MAX_RANGE = 36 * 3600


class App:
    """Haelt alle Teile zusammen; der HTTP-Handler ruft nur App-Methoden auf."""

    def __init__(self, hub, epg, store, static_dir, default_dev_id, epg_refresher=None, rcu=None, plug=None,
                 media=None, auth=None):
        self.auth = auth    # tb.auth.Auth oder None (dann kein Login, z. B. in Tests)
        self.media = media  # tb.media.MediaLibrary oder None
        self.plug = plug  # tb.ha.PlugMonitor oder None
        self.rcu = rcu  # lokale Fernbedienung (tb.rcu.RemoteControl) oder None
        self.hub = hub
        self.epg = epg
        self.store = store
        self.static_dir = static_dir
        self.default_dev_id = default_dev_id
        self.epg_refresher = epg_refresher  # callable ohne Argumente
        self.started = time.time()
        self._rcu_cache = (0.0, None)


    def rcu_info_cached(self, max_age=20.0):
        """Antwort der Geraetesuche, hoechstens alle 20 s neu gefragt (Statusanzeige)."""
        if self.rcu is None:
            return None
        t, info = self._rcu_cache
        if time.time() - t > max_age:
            try:
                info = self.rcu.info()
            except OSError:
                info = None
            self._rcu_cache = (time.time(), info)
        return info

    def status(self):
        return {
            "now": time.time(),
            "started": self.started,
            "devices": self.hub.devices(),
            "primary": self.hub.primary_dev_id(self.default_dev_id),
            "protocol_known": protocol.KNOWN,
            "rcu": self.rcu is not None,
            "rcu_online": self.rcu_info_cached() is not None,
            "power": self.plug.power() if self.plug else None,
            "epg": self.epg.info(),
        }

    def channels(self):
        favs = self.store.favorites()
        slots = self.store.slots()
        ids = self.epg.channel_ids()
        names = {c["id"]: c["name"] for c in self.epg.channels}
        return [{"id": i, "name": names.get(i, i), "fav": i in favs, "slot": slots.get(i),
                 "fav_pos": favs.index(i) if i in favs else None} for i in ids]

    def import_slots(self, set_favorites=False):
        """Programmplaetze aus der TV-Liste des Receivers uebernehmen (DLNA, Port 9100)."""
        from .channels import match, receiver_channel_names
        if self.media is None:
            raise ValidationError("Receiver ist nicht eingerichtet")
        try:
            names = receiver_channel_names(self.media)
        except OSError as e:
            raise ValidationError(f"Senderliste nicht abrufbar ({e}). Am Receiver UPnP-Server einschalten.")
        if not names:
            raise ValidationError("Der Receiver liefert keine Senderliste (UPnP-Server/„Live-Inhalte streamen“ an?)")
        slots, missing = match(names, self.epg.channels)
        for cid, nr in slots.items():
            self.store.set_slot(cid, nr)
        if set_favorites and slots:
            self.store.set_favorites([c for c, _ in sorted(slots.items(), key=lambda x: x[1])])
        self.hub.event("server", f"Programmplaetze uebernommen: {len(slots)} Sender, {len(missing)} ohne Programmdaten")
        return {"matched": len(slots), "missing": len(missing), "receiver_channels": len(names)}

    def _need_rcu(self):
        if self.rcu is None:
            raise ValidationError("Fernbedienung ist nicht eingerichtet")
        return self.rcu

    def rcu_press(self, key):
        codes = self._need_rcu().press(key)
        self.hub.event("fernbedienung", f"Taste {key} gedrueckt", codes=codes)
        return {"ok": True}

    def rcu_macro(self, name, wait=MACRO_WAIT):
        if name not in MACROS:
            raise ValidationError("Unbekannte Tastenfolge")
        label, keys = MACROS[name]
        rcu = self._need_rcu()
        for i, k in enumerate(keys):
            if i:
                time.sleep(wait)
            rcu.press(k)
        self.hub.event("fernbedienung", f"{label}: {' '.join(keys)} gedrueckt")
        return {"ok": True}

    def rcu_channel(self, number):
        self._need_rcu().switch_channel(number)
        self.hub.event("fernbedienung", f"Auf Programmplatz {number} geschaltet")
        return {"ok": True}

    def record_now(self, channel_id=None):
        rcu = self._need_rcu()
        if channel_id:
            slot = self.store.slot(channel_id)
            if not slot:
                raise ValidationError("Fuer diesen Sender ist kein Programmplatz eingetragen")
            if hasattr(rcu, "ensure_on"):
                rcu.ensure_on(slot)
            rcu.switch_channel(slot)
            time.sleep(4.0)
        rcu.press("REC")
        self.hub.event("fernbedienung", "Sofortaufnahme gestartet" + (f" ({channel_id})" if channel_id else ""))
        return {"ok": True}

    def create_timer(self, body):
        pre = body.get("pre", 0)
        post = body.get("post", 0)
        if body.get("programme"):
            prog = body["programme"]
            if not isinstance(prog, dict):
                raise ValidationError("programme muss {ch, start} sein")
            cid, start = prog.get("ch"), prog.get("start")
            try:
                p = self.epg.get(cid, int(start)) if cid and start is not None else None
            except (TypeError, ValueError):
                p = None
            if p is None:
                raise ValidationError("Sendung nicht im Programm gefunden")
            title = p["title"] + (f" – {p['sub']}" if p.get("sub") else "")
            t = self.store.add(cid, p["ch_name"], p["start"], p["stop"], title, pre, post, source="epg")
        else:
            cid = body.get("channel_id")
            if cid not in self.epg.channel_ids():
                raise ValidationError("Unbekannter Sender")
            t = self.store.add(cid, self.epg.channel_name(cid), body.get("start"), body.get("stop"),
                               body.get("title", ""), pre, post, source="manuell")
        self.hub.event("timer", f"Aufnahme geplant: {t['title']} ({t['channel_name']})", timer_id=t["id"])
        cmd = protocol.build_record_command(t)
        if cmd is not None:
            payload, ctype = cmd
            self.hub.enqueue(self.hub.primary_dev_id(self.default_dev_id), payload, ctype,
                             note=f"Aufnahme {t['title']}")
            self.store.update_state(t["id"], GESENDET)
            t["state"] = GESENDET
        return t


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "tb-ui/1.0"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # kein Rauschen auf stdout
            pass

        # --- Helfer -------------------------------------------------------
        def _send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
            if not isinstance(body, (bytes, bytearray)):
                body = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _err(self, code, msg):
            self._send(code, {"error": msg})

        def _json_body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_JSON:
                raise ValidationError("Anfrage zu gross")
            raw = self.rfile.read(n) if n else b""
            if not raw:
                return {}
            try:
                data = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ValidationError("Ungueltiges JSON")
            if not isinstance(data, dict):
                raise ValidationError("JSON-Objekt erwartet")
            return data

        def _route(self, method):
            url = urllib.parse.urlsplit(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
            try:
                if app.auth is not None:
                    gate = self._auth_gate(method, url.path)
                    if gate is not None:
                        return gate
                return self._dispatch(method, url.path, q)
            except ValidationError as e:
                return self._err(400, str(e))
            except (BrokenPipeError, ConnectionResetError):
                return None
            except Exception as e:  # nie den Server sterben lassen
                app.hub.event("fehler", f"Oberflaeche: {method} {url.path}: {e!r}")
                return self._err(500, "Interner Fehler")

        def do_GET(self):
            self._route("GET")

        def do_HEAD(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_PUT(self):
            self._route("PUT")

        def do_DELETE(self):
            self._route("DELETE")

        # --- Anmeldung (nur fuer Zugriffe ueber Cloudflare) ----------------
        PUBLIC = ("/login", "/logout", "/static/app.css", "/static/manifest.webmanifest",
                  "/static/icon-192.png", "/static/icon-512.png", "/static/apple-touch-icon.png")

        def _auth_gate(self, method, path):
            """None = weiter; sonst wurde schon geantwortet."""
            auth = app.auth
            if path == "/logout":
                return self._send(303, b"", "text/plain", {
                    "Location": "/login", "Set-Cookie": f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax"})
            if path == "/login":
                return self._login(method)
            if auth.allowed(self.headers, self.headers.get("Cookie")) or path in self.PUBLIC:
                return None
            if path.startswith("/api/"):
                return self._err(401, "Anmeldung erforderlich")
            return self._send(303, b"", "text/plain", {"Location": "/login"})

        def _login(self, method):
            auth = app.auth
            ip = client_ip(self.headers, self.client_address[0])
            msg = ""
            if not auth.password_set():
                msg = "Der Zugang von außen ist noch nicht freigeschaltet (kein Passwort gesetzt)."
            elif method == "POST":
                if auth.blocked(ip):
                    msg = "Zu viele Fehlversuche. Bitte 15 Minuten warten."
                else:
                    n = min(int(self.headers.get("Content-Length") or 0), 4096)
                    form = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8", "replace"))
                    if auth.check_password((form.get("password") or [""])[0]):
                        app.hub.event("server", f"Anmeldung von außen erfolgreich ({ip})")
                        return self._send(303, b"", "text/plain", {
                            "Location": "/",
                            "Set-Cookie": f"{COOKIE}={auth.make_session()}; Path=/; Max-Age={SESSION_DAYS * 86400}; "
                                          "HttpOnly; Secure; SameSite=Lax"})
                    auth.fail(ip)
                    app.hub.event("fehler", f"Fehlgeschlagene Anmeldung von außen ({ip})")
                    time.sleep(1.0)
                    msg = "Passwort falsch."
            with open(os.path.join(app.static_dir, "login.html"), "rb") as f:
                page = f.read().replace(b"{{MSG}}", html_escape(msg).encode())
            return self._send(200 if not msg or msg == "Passwort falsch." else 403, page, "text/html; charset=utf-8")

        # --- Routen -------------------------------------------------------
        def _dispatch(self, method, path, q):
            if method == "GET" and path in ("/", "/index.html"):
                return self._static("index.html")
            if method == "GET" and path.startswith("/static/"):
                return self._static(path[len("/static/"):])

            if path == "/api/status" and method == "GET":
                return self._send(200, app.status())
            if path == "/api/channels" and method == "GET":
                return self._send(200, app.channels())
            if path == "/api/epg" and method == "GET":
                try:
                    frm = int(float(q.get("from", time.time())))
                    to = int(float(q.get("to", frm + 6 * 3600)))
                except ValueError:
                    raise ValidationError("from/to muessen Zahlen sein")
                if to <= frm or to - frm > MAX_RANGE:
                    raise ValidationError("Zeitraum ungueltig (max. 36 h)")
                ids = [i for i in q.get("ch", "").split(",") if i] or None
                return self._send(200, app.epg.range(frm, to, ids))
            if path == "/api/programme" and method == "GET":
                try:
                    p = app.epg.get(q.get("ch", ""), int(q.get("start", "")))
                except ValueError:
                    raise ValidationError("start muss eine Zahl sein")
                return self._send(200, p) if p else self._err(404, "Sendung nicht gefunden")
            if path == "/api/search" and method == "GET":
                return self._send(200, app.epg.search(q.get("q", "")))

            if path == "/api/timers":
                if method == "GET":
                    return self._send(200, annotate_chain(app.store.timers()))
                if method == "POST":
                    return self._send(201, app.create_timer(self._json_body()))
            m = re.fullmatch(r"/api/timers/([0-9a-f]{6,32})", path)
            if m and method == "DELETE":
                t = app.store.get(m.group(1))
                if not app.store.delete(m.group(1)):
                    return self._err(404, "Aufnahme nicht gefunden")
                app.hub.event("timer", f"Aufnahme geloescht: {t['title']}", timer_id=t["id"])
                return self._send(200, {"ok": True})

            if path == "/api/recordings" and method == "GET":
                if app.media is None:
                    return self._send(200, {"items": [], "error": "Medienserver nicht eingerichtet"})
                return self._send(200, app.media.recordings(force=q.get("force") == "1"))

            if path == "/api/slots/import" and method == "POST":
                return self._send(200, app.import_slots(bool(self._json_body().get("favorites"))))

            if path == "/api/slots" and method == "PUT":
                b = self._json_body()
                return self._send(200, {"slots": app.store.set_slot(b.get("channel_id"), b.get("number"))})

            if path.startswith("/api/rcu"):
                try:
                    if path == "/api/rcu" and method == "GET":
                        info = app.rcu.info() if app.rcu else None
                        return self._send(200, {"configured": app.rcu is not None, "info": info,
                                                "keys": [{"key": k, "label": v} for k, v in LABELS.items()]})
                    if path == "/api/rcu/press" and method == "POST":
                        return self._send(200, app.rcu_press(self._json_body().get("key")))
                    if path == "/api/rcu/macro" and method == "POST":
                        return self._send(200, app.rcu_macro(self._json_body().get("name")))
                    if path == "/api/rcu/channel" and method == "POST":
                        return self._send(200, app.rcu_channel(self._json_body().get("number")))
                    if path == "/api/rcu/record-now" and method == "POST":
                        return self._send(200, app.record_now(self._json_body().get("channel_id")))
                except RcuError as e:
                    return self._err(502, str(e))

            if path == "/api/favorites" and method == "PUT":
                return self._send(200, {"favorites": app.store.set_favorites(self._json_body().get("ids"))})

            if path == "/api/events" and method == "GET":
                try:
                    since = int(q.get("since", "0"))
                except ValueError:
                    since = 0
                return self._send(200, app.hub.events(since))

            if path == "/api/receiver/send" and method == "POST":
                body = self._json_body()
                payload = body.get("payload", "")
                if not isinstance(payload, str) or not payload.strip():
                    raise ValidationError("Leerer Befehl")
                ctype = body.get("content_type") or "text/xml"
                if not re.fullmatch(r"[\w.+-]+/[\w.+-]+(; ?charset=[\w-]+)?", ctype):
                    raise ValidationError("Ungueltiger Content-Type")
                dev = body.get("dev_id") or app.hub.primary_dev_id(app.default_dev_id)
                app.hub.enqueue(dev, payload, ctype, note="Experiment aus der Oberflaeche")
                return self._send(202, {"queued": app.hub.queued(dev), "dev_id": dev})

            if path == "/api/epg/refresh" and method == "POST":
                if app.epg_refresher is None:
                    return self._err(501, "Keine EPG-Quelle eingestellt")
                threading.Thread(target=app.epg_refresher, daemon=True).start()
                return self._send(202, {"ok": True})

            if path.startswith("/api/"):
                return self._err(404, "Unbekannter Endpunkt")
            return self._err(404, "Nicht gefunden")

        def _static(self, rel):
            root = os.path.realpath(app.static_dir)
            full = os.path.realpath(os.path.join(root, rel))
            if not full.startswith(root + os.sep) or not os.path.isfile(full):
                return self._err(404, "Nicht gefunden")
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if full.endswith(".webmanifest"):
                ctype = "application/manifest+json"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            with open(full, "rb") as f:
                return self._send(200, f.read(), ctype)

    return Handler


class QuietServer(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        import sys
        if isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            return  # Browser hat die Verbindung geschlossen – kein Fehler
        super().handle_error(request, client_address)


def serve(app, host, port):
    httpd = QuietServer((host, port), make_handler(app))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True, name="ui").start()
    return httpd
