#!/usr/bin/env python3
"""Ausprobieren ohne Receiver: startet die Web-App mit einem simulierten Receiver.

    python3 -I -B demo.py            # dann http://127.0.0.1:8099/ oeffnen

Simuliert werden die Netzwerk-Fernbedienung (UDP), die Lautstaerke (fuer die An/Standby-Erkennung)
und der Medienserver mit ein paar Beispiel-Aufnahmen. Die Programmdaten sind echt (werden einmal
geladen). Alles landet in data/demo/ – die echte Einrichtung in data/ bleibt unberuehrt.
"""
import argparse
import datetime
import html
import os
import re
import socket
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["TB_DATA_DIR"] = os.path.join(HERE, "data", "demo")  # vor dem Import von tb.config
sys.path.insert(0, HERE)

from tb import config  # noqa: E402
from tb.epg import EPG  # noqa: E402
from tb.hub import Hub  # noqa: E402
from tb.media import MediaLibrary  # noqa: E402
from tb.rcu import KEYS, MACROS, RemoteControl  # noqa: E402
from tb.scheduler import Scheduler  # noqa: E402
from tb.store import Store  # noqa: E402
from tb.web import App, serve  # noqa: E402

CODE_TO_KEY = {v: k for k, v in KEYS.items()}


class FakeReceiver:
    """Netzwerk-Fernbedienung (UDP) + Lautstaerke/Medienserver (HTTP) wie beim DIGIT ISIO S2."""

    def __init__(self, recordings):
        self.on = True
        self.volume = 30
        self.recordings = recordings
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", 0))
        self.rcu_port = self.udp.getsockname()[1]
        threading.Thread(target=self._udp_loop, daemon=True).start()
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.http_port = self.http.server_address[1]
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def _udp_loop(self):
        while True:
            data, addr = self.udp.recvfrom(65535)
            msg = data.rstrip(b"\x00").decode("utf-8", "replace")
            if msg.startswith("<deviceInformationRequest"):
                reply = ('<deviceInformationResponse name="Demo-Receiver" softwareVer="demo" '
                         'serial="0000000000000000"></deviceInformationResponse>')
            elif msg.startswith("<authenticationRequest"):
                reply = '<authenticationResponse result="SUCCESS" />'
            else:
                reply = msg
                m = re.search(r'code="(\d+)" state="pressed"', msg)
                if m:
                    self._press(CODE_TO_KEY.get(int(m.group(1)), ""))
            self.udp.sendto(reply.encode() + b"\x00", addr)

    def _press(self, key):
        if key == "POWER":
            self.on = not self.on
        elif key.isdigit() or key == "OK":
            self.on = True  # Programmplatz waehlen weckt ihn (wie beim echten Geraet)
        elif self.on and key == "VOL_UP":
            self.volume = min(100, self.volume + 1)
        elif self.on and key == "VOL_DOWN":
            self.volume = max(0, self.volume - 1)

    def _browse(self, body):
        oid = html.unescape(re.search(r"<ObjectID>(.*?)</ObjectID>", body).group(1))
        start = int(re.search(r"<StartingIndex>(\d+)", body).group(1))
        count = int(re.search(r"<RequestedCount>(\d+)", body).group(1)) or 200
        items = self.recordings if oid == "3$536871012" else []
        page = items[start:start + count]
        didl = "<DIDL-Lite>" + "".join(page) + "</DIDL-Lite>"
        return (f"<s:Envelope><s:Body><u:BrowseResponse><Result>{html.escape(didl)}</Result>"
                f"<NumberReturned>{len(page)}</NumberReturned><TotalMatches>{len(items)}</TotalMatches>"
                "</u:BrowseResponse></s:Body></s:Envelope>")

    def _handler(self):
        rx = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8", "replace")
                if self.path.startswith("/ContentDirectory"):
                    xml = rx._browse(body)
                elif "GetVolume" in body:
                    xml = f"<s:Envelope><s:Body><CurrentVolume>{rx.volume}</CurrentVolume></s:Body></s:Envelope>"
                elif "GetMute" in body:
                    xml = "<s:Envelope><s:Body><CurrentMute>0</CurrentMute></s:Body></s:Envelope>"
                else:
                    xml = "<s:Envelope><s:Body/></s:Envelope>"
                data = xml.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/xml")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        return H


def demo_recordings():
    shows = [("Tagesschau", "Das Erste HD", "0:15:00"), ("Tatort", "Das Erste HD", "1:29:40"),
             ("heute journal", "ZDF HD", "0:30:10"), ("Terra X", "ZDF HD", "0:44:50"),
             ("Die Sendung mit der Maus", "Das Erste HD", "0:29:30"), ("Länderspiel", "RTL HD", "2:05:00")]
    out, today = [], datetime.date.today()
    for i, (title, ch, dur) in enumerate(shows):
        day = today - datetime.timedelta(days=i * 2 + 1)
        h, m, s = (int(x) for x in dur.split(":"))
        size = (h * 3600 + m * 60 + s) * 1_000_000
        out.append(f'<item id="r{i}" parentID="3$536871012" restricted="1">'
                   f'<dc:title>{120 - i} {html.escape(title)}</dc:title><dc:date>{day.isoformat()}</dc:date>'
                   f'<upnp:channelName>{ch}</upnp:channelName>'
                   f'<res protocolInfo="http-get:*:video/mpeg:*" duration="{dur}.000" size="{size}">'
                   f'http://127.0.0.1/demo/{i}.ts</res><upnp:class>object.item.videoItem</upnp:class></item>')
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=8099, help="Port der Web-App (Standard 8099)")
    ap.add_argument("--host", default="127.0.0.1", help="Adresse (Standard nur dieser Rechner)")
    args = ap.parse_args()

    os.makedirs(config.DATA_DIR, exist_ok=True)
    hub = Hub(offline_after=config.OFFLINE_AFTER)
    hub.on_event = lambda ev: print(f"[{ev['kind']}] {ev['msg']}", flush=True)

    epg = EPG()
    cache = os.path.join(config.DATA_DIR, "epg.xml.gz")
    fresh = os.path.exists(cache) and (datetime.datetime.now().timestamp() - os.path.getmtime(cache)) < 12 * 3600
    if fresh:
        epg.load_file(cache)
    else:
        print("Lade Programmdaten (einige MB) …", flush=True)
        if not epg.refresh(config.EPG_URL, cache):
            print(f"Programmdaten nicht ladbar: {epg.error}")
            return 1

    for lst in epg.progs.values():  # Demo ohne Senderbilder (Bildrechte der Sender)
        for p in lst:
            p.pop("icon", None)

    rx = FakeReceiver(demo_recordings())
    rcu = RemoteControl("127.0.0.1", port=rx.rcu_port, press_gap=0.05, digit_gap=0.1)
    rcu.upnp_port = rx.http_port
    media = MediaLibrary("127.0.0.1", port=rx.http_port)
    MACROS["HBBTV_AUS"] = ("HbbTV", config.HBBTV_KEYS)

    store = Store(os.path.join(config.DATA_DIR, "zustand.json"), config.DEFAULT_FAVORITES)
    if not store.slots():
        ids = {c["id"] for c in epg.channels}
        favs = [c for c in config.DEFAULT_FAVORITES if c in ids]
        for nr, cid in enumerate(favs, 1):
            store.set_slot(cid, nr)
        store.set_favorites(favs)
    Scheduler(store, rcu, hub).start()

    app = App(hub, epg, store, config.STATIC_DIR, "", rcu=rcu, media=media)
    serve(app, args.host, args.port)
    print(f"\nDemo läuft: http://{args.host}:{args.port}/   (Beenden mit Strg+C)\n", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
