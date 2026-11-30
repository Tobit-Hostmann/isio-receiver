#!/usr/bin/env python3
"""Startet die Web-App (Standard Port 8080) mit Zeitsteuerung der Aufnahmen.

    python3 -I -B main.py              # normaler Betrieb
    python3 -I -B main.py --gateway    # zusaetzlich die alte Cloud-Leitung (optional, siehe README)

Einstellungen: data/config.json (anlegen mit `python3 einrichten.py`).
Nur Python-Standardbibliothek (3.9+).
"""
import argparse
import datetime
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tb import config  # noqa: E402
from tb.epg import EPG  # noqa: E402
from tb.gateway import Gateway, make_tls_context  # noqa: E402
from tb.auth import Auth  # noqa: E402
from tb.ha import PlugMonitor  # noqa: E402
from tb.hub import Hub  # noqa: E402
from tb.media import MediaLibrary  # noqa: E402
from tb.rcu import MACROS, RemoteControl, discover  # noqa: E402
from tb.scheduler import Scheduler  # noqa: E402
from tb.store import Store  # noqa: E402
from tb.web import App, serve  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gateway", action="store_true",
                    help="zusaetzlich die Cloud-Leitung (443/80) starten (optional, siehe README)")
    ap.add_argument("--no-gateway", action="store_true", help=argparse.SUPPRESS)  # alter Schalter, ohne Wirkung
    ap.add_argument("--gateway-only", action="store_true",
                    help="NUR die Cloud-Leitung, ohne Oberflaeche und ohne Zeitsteuerung")
    ap.add_argument("--ui-port", type=int, default=config.UI_PORT)
    ap.add_argument("--hold", type=float, default=config.LONGPOLL_HOLD)
    ap.add_argument("--epg-file", help="XMLTV-Datei statt Download verwenden")
    args = ap.parse_args()

    os.makedirs(config.DATA_DIR, exist_ok=True)
    log_path = os.path.join(config.DATA_DIR, "ereignisse.log")

    hub = Hub(offline_after=config.OFFLINE_AFTER)

    def write_log(ev):
        line = f"{datetime.datetime.fromtimestamp(ev['t']):%Y-%m-%d %H:%M:%S} [{ev['kind']}] {ev['msg']}"
        if ev.get("data"):
            line += " " + json.dumps(ev["data"], ensure_ascii=False)
        print(line, flush=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

    hub.on_event = write_log

    def start_gateway():
        gw = Gateway(hub, make_tls_context(config.CERT, config.KEY), hold=args.hold)
        for port in config.GATEWAY_PORTS:
            try:
                gw.listen(port)
            except OSError as e:
                hub.event("fehler", f"Gateway-Port {port} nicht verfuegbar: {e}")

    if args.gateway_only:
        start_gateway()
        hub.event("server", "Nur Gateway aktiv (keine Oberflaeche, keine Zeitsteuerung)")
        threading.Event().wait()
        return

    epg = EPG()
    cache = os.path.join(config.DATA_DIR, "epg.xml.gz")

    def refresh_epg():
        hub.event("epg", "Lade Programmdaten …")
        res = epg.refresh(config.EPG_URL, cache)
        if res:
            hub.event("epg", f"Programmdaten geladen: {res[0]} Sender, {res[1]} Sendungen")
        else:
            hub.event("fehler", f"Programmdaten nicht ladbar: {epg.error}")

    if args.epg_file:
        n = epg.load_file(args.epg_file)
        hub.event("epg", f"Programmdaten aus Datei: {n[0]} Sender, {n[1]} Sendungen")
        refresher = None
    else:
        if os.path.exists(cache):
            try:
                n = epg.load_file(cache)
                hub.event("epg", f"Programmdaten aus Zwischenspeicher: {n[0]} Sender, {n[1]} Sendungen")
            except Exception as e:
                hub.event("fehler", f"Zwischenspeicher kaputt: {e!r}")
        refresher = refresh_epg

        def loop():
            while True:
                age = time.time() - (os.path.getmtime(cache) if os.path.exists(cache) else 0)
                if age > config.EPG_REFRESH_HOURS * 3600:
                    refresh_epg()
                time.sleep(600)

        threading.Thread(target=loop, daemon=True, name="epg").start()

    MACROS["HBBTV_AUS"] = ("HbbTV", config.HBBTV_KEYS)
    store = Store(os.path.join(config.DATA_DIR, "zustand.json"), config.DEFAULT_FAVORITES)

    if (args.gateway or config.GATEWAY_ENABLED) and not args.no_gateway:
        start_gateway()

    receiver_ip = config.RECEIVER_IP
    if not receiver_ip:
        found = discover()
        if found:
            receiver_ip = found[0]["ip"]
            hub.event("server", f"Receiver gefunden: {found[0]['name']} unter {receiver_ip} "
                                "(Tipp: mit `python3 einrichten.py` fest eintragen)")
        else:
            hub.event("fehler", "Kein Receiver gefunden – bitte `python3 einrichten.py` ausfuehren "
                                "oder receiver_ip in data/config.json eintragen")
    rcu = RemoteControl(receiver_ip, pin=config.RCU_PIN) if receiver_ip else None
    if rcu:
        Scheduler(store, rcu, hub).start()
        hub.event("server", f"Zeitsteuerung aktiv (Fernbedienung {receiver_ip}:8090)")

    plug = None
    if config.HA_ENABLED:
        plug = PlugMonitor(config.HA_URL, config.HA_PLUG_POWER, config.HA_TOKEN_FILE, threshold=config.HA_THRESHOLD)
        hub.event("server", "Smart-Plug-Anzeige " + ("aktiv" if plug.configured() else
                  f"eingerichtet, aber Token fehlt: {config.HA_TOKEN_FILE}"))
    app = App(hub, epg, store, config.STATIC_DIR, config.DEFAULT_DEV_ID, refresher, rcu=rcu, plug=plug,
              media=MediaLibrary(receiver_ip) if receiver_ip else None, auth=Auth(config.DATA_DIR))
    serve(app, config.UI_HOST, args.ui_port)
    hub.event("server", f"Oberflaeche laeuft auf http://{config.UI_HOST}:{args.ui_port}/")

    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
