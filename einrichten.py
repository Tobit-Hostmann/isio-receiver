#!/usr/bin/env python3
"""Einrichtungs-Assistent.

    python3 einrichten.py

1. sucht den Receiver im Heimnetz (oder fragt nach der Adresse)
2. prueft die Anmeldung der Netzwerk-Fernbedienung (PIN, Standard 0000)
3. speichert data/config.json
4. laedt die Programmdaten und uebernimmt die Programmplaetze vom Receiver
5. optional: Passwort fuer Zugriff von aussen, Smart Plug ueber Home Assistant
6. zeigt, wie man den Server startet und automatisch starten laesst
"""
import getpass
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from tb import config  # noqa: E402
from tb.channels import match, receiver_channel_names  # noqa: E402
from tb.epg import EPG  # noqa: E402
from tb.media import MediaLibrary  # noqa: E402
from tb.rcu import RcuError, RemoteControl, discover  # noqa: E402
from tb.store import Store  # noqa: E402


def ask(prompt, default=""):
    v = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    return v or default


def yes(prompt, default=True):
    v = input(f"{prompt} [{'J/n' if default else 'j/N'}]: ").strip().lower()
    return default if not v else v in ("j", "ja", "y", "yes")


def main():
    print("\n=== Receiver – Einrichtung ===\n")
    cfg = config.load()

    # 1) Receiver finden
    print("Suche Receiver im Heimnetz …")
    found = discover(timeout=3)
    for i, r in enumerate(found, 1):
        print(f"  {i}) {r['name']}  {r['ip']}  (Software {r['software']})")
    if found:
        choice = ask("Welcher Receiver?", "1")
        ip = found[int(choice) - 1]["ip"] if choice.isdigit() and 0 < int(choice) <= len(found) else choice
    else:
        print("  Keiner gefunden. Ist der Receiver an/im Standby mit Netzwerk und die Netzwerk-Fernbedienung")
        print("  aktiviert (Einstellungen → Sonderfunktionen → Mobile Apps)?")
        ip = ask("IP-Adresse des Receivers", cfg["receiver_ip"])
    if not ip:
        print("Ohne Receiver-Adresse geht es nicht.")
        return 1

    # 2) PIN pruefen
    pin = ask("PIN der Netzwerk-Fernbedienung (Mobile Apps → Kanal)", str(cfg["rcu_pin"]))
    rc = RemoteControl(ip, pin=pin)
    try:
        with rc._socket() as s:
            rc._auth(s)
        print("  ✓ Fernbedienung erreichbar, Anmeldung erfolgreich")
    except RcuError as e:
        print(f"  ✗ {e}")
        if not yes("Trotzdem speichern?", False):
            return 1

    cfg["receiver_ip"], cfg["rcu_pin"] = ip, pin
    cfg["ui_port"] = int(ask("Port der Web-App", str(cfg["ui_port"])))

    # 5b) optional Home Assistant
    if yes("Smart Plug mit Strommessung über Home Assistant für die An/Standby-Anzeige nutzen?", False):
        ha = cfg["home_assistant"]
        ha["url"] = ask("Home-Assistant-Adresse", ha["url"] or "http://homeassistant.local:8123")
        ha["power_sensor"] = ask("Entität des Leistungssensors (z. B. sensor.receiver_leistung)", ha["power_sensor"])
        ha["threshold_watts"] = float(ask("Ab wie vielen Watt gilt der Receiver als an?", str(ha["threshold_watts"])))
        print(f"  → Lege ein langlebiges HA-Token in {os.path.join(config.DATA_DIR, ha['token_file'])} ab (Rechte 600).")

    config.save(cfg)
    print(f"\n  ✓ Einstellungen gespeichert: {config.CONFIG_FILE}")

    # 4) Programmdaten + Programmplaetze
    if yes("\nProgrammdaten laden und Programmplätze vom Receiver übernehmen?"):
        epg = EPG()
        cache = os.path.join(config.DATA_DIR, "epg.xml.gz")
        print("  Lade Programmdaten (einige MB) …")
        if not epg.refresh(cfg["epg_url"], cache):
            print(f"  ✗ Programmdaten nicht ladbar: {epg.error}")
        else:
            try:
                names = receiver_channel_names(MediaLibrary(ip))
            except OSError as e:
                names = []
                print(f"  ✗ Senderliste nicht abrufbar ({e})")
            if not names:
                print("  Tipp: Am Receiver Einstellungen → Sonderfunktionen → UPnP: UPnP-Server an,")
                print("        „Live-Inhalte streamen“ an. Später geht es auch im Tab „Receiver“ per Knopf.")
            else:
                slots, missing = match(names, epg.channels)
                store = Store(os.path.join(config.DATA_DIR, "zustand.json"), config.DEFAULT_FAVORITES)
                for cid, nr in slots.items():
                    store.set_slot(cid, nr)
                store.set_favorites([c for c, _ in sorted(slots.items(), key=lambda x: x[1])])
                print(f"  ✓ {len(slots)} Sender mit Programmplatz übernommen, {len(missing)} ohne Programmdaten")

    # 5) Passwort fuer Zugriff von aussen
    if yes("\nSoll die Web-App auch von unterwegs (über einen Cloudflare-Tunnel o. Ä.) erreichbar sein?", False):
        print("  Dafür braucht es ein Passwort:")
        os.system(f'"{sys.executable}" "{os.path.join(config.SERVER_DIR, "set_password.py")}"')

    # 6) Start
    here = config.SERVER_DIR
    print("\n=== Fertig ===")
    print(f"Starten:      python3 -I -B {os.path.join(here, 'main.py')}")
    print(f"Web-App:      http://<dieser-rechner>:{cfg['ui_port']}/")
    print("Autostart (cron, ohne root):")
    print(f"  (crontab -l 2>/dev/null; echo '@reboot sleep 30 && {here}/run.sh'; "
          f"echo '*/5 * * * * {here}/run.sh') | crontab -")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (KeyboardInterrupt, EOFError):
        print("\nAbgebrochen.")
        sys.exit(1)
