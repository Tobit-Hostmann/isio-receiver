"""Zentrale Einstellungen.

Reihenfolge (spaeter gewinnt):
  1. Standardwerte hier
  2. data/config.json (legt `python3 einrichten.py` an; Vorlage: config.example.json)
  3. Umgebungsvariablen TB_* (z. B. TB_RECEIVER_IP)

Pflicht ist nur die Adresse des Receivers – und selbst die sucht der Server notfalls selbst
im Heimnetz. Alles andere ist optional:
  * home_assistant  – An/Standby-Anzeige ueber einen Smart Plug mit Leistungsmessung
  * cloud_gateway   – Ersatz fuer die alte TechniSat-Cloud-Leitung (nur fuer Bastler, siehe README)
"""
import json
import os

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.environ.get("TB_DATA_DIR", os.path.join(SERVER_DIR, "data"))
STATIC_DIR = os.path.join(SERVER_DIR, "static")
CONFIG_FILE = os.environ.get("TB_CONFIG", os.path.join(DATA_DIR, "config.json"))

DEFAULTS = {
    "receiver_ip": "",
    "rcu_pin": "0000",
    "ui_host": "0.0.0.0",
    "ui_port": 8080,
    "epg_url": "https://epgshare01.online/epgshare01/epg_ripper_DE1.xml.gz",
    "epg_refresh_hours": 6,
    # Tastenfolge des Knopfs "HbbTV" (DIGIT ISIO S2: Optionsmenue -> 3. Eintrag -> aus)
    "hbbtv_keys": ["OPT", "OPT", "OPT", "UP", "OK"],
    "home_assistant": {
        "url": "",                 # z. B. http://homeassistant.local:8123
        "power_sensor": "",        # z. B. sensor.receiver_steckdose_leistung
        "token_file": "ha_token",  # relativ zu data/
        "threshold_watts": 8.5,    # darueber = an
    },
    "cloud_gateway": {
        "enabled": False,
        "device_id": "",
        "ports": [443, 80],
        "longpoll_hold": 45,
    },
}


def _merge(base, extra):
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = _merge(base[k], v) if isinstance(base.get(k), dict) and isinstance(v, dict) else v
    return out


def load(path=CONFIG_FILE):
    try:
        with open(path, encoding="utf-8") as f:
            user = json.load(f)
    except FileNotFoundError:
        user = {}
    return _merge(DEFAULTS, user)


def save(cfg, path=CONFIG_FILE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(path + ".tmp", path)


CFG = load()
_HA = CFG["home_assistant"]
_GW = CFG["cloud_gateway"]

CERT = os.path.join(SERVER_DIR, "tb_cert.pem")
KEY = os.path.join(SERVER_DIR, "tb_key.pem")

# Receiver
RECEIVER_IP = os.environ.get("TB_RECEIVER_IP", CFG["receiver_ip"])
RCU_PIN = os.environ.get("TB_RCU_PIN", str(CFG["rcu_pin"]))

# Oberflaeche
UI_HOST = os.environ.get("TB_UI_HOST", CFG["ui_host"])
UI_PORT = int(os.environ.get("TB_UI_PORT", CFG["ui_port"]))

# Programmdaten (XMLTV, 5 Tage, ~260 deutsche Sender, frei abrufbar)
EPG_URL = os.environ.get("TB_EPG_URL", CFG["epg_url"])
EPG_REFRESH_HOURS = float(os.environ.get("TB_EPG_REFRESH_HOURS", CFG["epg_refresh_hours"]))

# Knopf "HbbTV" in der Fernbedienung
HBBTV_KEYS = [str(k) for k in CFG["hbbtv_keys"]]

# Optional: Home Assistant (Smart Plug am Receiver, nur Anzeige an/Standby)
HA_URL = os.environ.get("TB_HA_URL", _HA["url"])
HA_PLUG_POWER = os.environ.get("TB_HA_PLUG_POWER", _HA["power_sensor"])
HA_TOKEN_FILE = os.environ.get("TB_HA_TOKEN_FILE", os.path.join(DATA_DIR, _HA["token_file"]))
HA_THRESHOLD = float(_HA["threshold_watts"])
HA_ENABLED = bool(HA_URL and HA_PLUG_POWER)

# Optional: Cloud-Leitung (device.yaws) – nur mit DNS-Umleitung sinnvoll, siehe README
GATEWAY_ENABLED = bool(_GW["enabled"])
GATEWAY_PORTS = [int(p) for p in os.environ.get("TB_GATEWAY_PORTS", ",".join(map(str, _GW["ports"]))).split(",") if p]
LONGPOLL_HOLD = float(os.environ.get("TB_LONGPOLL_HOLD", _GW["longpoll_hold"]))
DEFAULT_DEV_ID = _GW["device_id"]
OFFLINE_AFTER = 120

# Beim allerersten Start Favoriten (XMLTV-IDs), bis die Programmplaetze uebernommen sind
DEFAULT_FAVORITES = [
    "Das.Erste.de", "ZDF.de", "RTL.de", "SAT.1.de", "ProSieben.de", "kabel.eins.de",
    "RTLZWEI.de", "VOX.de", "3sat.de", "ARTE.de", "WDR.de", "NDR.de", "BR.de", "HR.de",
    "MDR.de", "SWR/SR.de", "RBB.de", "PHOENIX.de", "ZDFneo.de", "ZDFinfo.de", "ONE.de",
    "KIKA.de", "SUPER.RTL.de", "DMAX.de", "Tele.5.de", "sixx.de", "NITRO.de", "SPORT1.de",
]
