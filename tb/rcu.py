"""Lokale Netzwerk-Fernbedienung des ISIO-Receivers (ohne TechniSat-Cloud).

Herausgefunden am 30.11.2026 aus der TechniSat-CONNECT-App (QML + Qt-Metadaten) und am Geraet
bestaetigt:
  * UDP, Port 8090, Nachrichten sind XML-Texte mit abschliessendem Null-Byte.
  * Suche:      <deviceInformationRequest/>          -> <deviceInformationResponse name=.. serial=..>
  * Anmeldung:  <authenticationRequest pin="0000" /> -> <authenticationResponse result="SUCCESS" />
  * Taste:      <rcuButtonRequest code="N" state="pressed|released|hold" />  (Receiver echot sie)
Die PIN ist am Receiver unter Sonderfunktionen -> Mobile Apps einstellbar (Standard 0000).
"""
import socket
import threading
import time

PORT = 8090

# Tastencodes = Reihenfolge der Qt-Enum QRemoteControlButtonsEnum in der App (Werte 0..67)
KEYS = {name: i for i, name in enumerate(
    "0 1 2 3 4 5 6 7 8 9 SWITCHDEC 01 MUTE DUMMY14 LIST VOL_UP VOL_DOWN HELP PROG_UP PROG_DOWN "
    "BACK AB STILL EPG EXT TXT OFF TOGGLEIRC TVSAT INFO UP DOWN MENU TOGGLEAUTV LEFT RIGHT OK "
    "RED GREEN YELLOW BLUE HOOK SLEEP REC PIP ZOOM GENRE HDMI MORE REWIND STOP PLAYPAUSE WIND "
    "SC_SAT1 SC_SAT2 SC_TV1 SC_TV2 SC_VCR1 SC_VCR2 DUMMY59 AD SUBTITLE NAV PAGE_UP PAGE_DOWN "
    "PVR WWW TIMER".split())}
# Ein/Aus: Die App belegt ihre Standby-Taste mit B_DRV_01 (=11), NICHT mit OFF (26).
# Am Geraet bestaetigt: OFF (26) bewirkt nichts. FHEM-Modul nutzt fuer "onoff" ebenfalls 11.
KEYS["POWER"] = KEYS["01"]
# Option-Taste ("OPT"): B_DRV_HOOK (41), am Geraet bestaetigt 30.11.2026 (MORE/48 bewirkt nichts).
KEYS["OPT"] = KEYS["HOOK"]

# Fuer die Oberflaeche: Anzeigename je Taste (nur sinnvolle Tasten)
LABELS = {
    "POWER": "Ein/Aus", "MUTE": "Ton aus", "VOL_UP": "Lauter", "VOL_DOWN": "Leiser",
    "PROG_UP": "P+", "PROG_DOWN": "P−", "MENU": "Menü", "BACK": "Zurück", "EPG": "EPG",
    "INFO": "Info", "OPT": "Option", "OK": "OK", "UP": "▲", "DOWN": "▼", "LEFT": "◀", "RIGHT": "▶",
    "RED": "Rot", "GREEN": "Grün", "YELLOW": "Gelb", "BLUE": "Blau", "REC": "● Aufnahme",
    "STOP": "■ Stopp", "PLAYPAUSE": "▶❚❚", "REWIND": "◀◀", "WIND": "▶▶", "PVR": "Archiv",
    "LIST": "Liste", "TXT": "Text", "TIMER": "Timer", "SLEEP": "Sleep", "NAV": "Navigator",
    **{str(i): str(i) for i in range(10)},
}


# Tastenfolgen fuer einen Knopf (Name -> (Anzeigename, Tasten)). Zwischen den Tasten MACRO_WAIT
# Pause, damit das Menue mitkommt.
# HbbTV: OPT oeffnet das Optionsmenue (DIGIT ISIO S2: Ton, Untertitel, HbbTV, Status, Hilfe), jedes
# weitere OPT springt einen Eintrag weiter -> 3x OPT = HbbTV, daneben "an/aus"; UP waehlt "aus",
# OK bestaetigt (am Geraet erprobt 30.11.2026). Bei anderen Geraeten in data/config.json unter
# "hbbtv_keys" anpassbar.
MACROS = {
    "HBBTV_AUS": ("HbbTV", ["OPT", "OPT", "OPT", "UP", "OK"]),
}
MACRO_WAIT = 0.8


class RcuError(Exception):
    pass


# --- Ein/Aus-Zustand -------------------------------------------------------
# Am Geraet ermittelt (30.11.2026):
#  * UDP-Geraetesuche, Port 9000, Ping und DLNA-TransportState sind KEIN verlaesslicher
#    Hinweis (TransportState war je nach Schaltweg mal so, mal so).
#  * Verlaesslich: Die DLNA-Lautstaerke (RenderingControl#GetVolume) folgt den VOL-Tasten
#    nur, wenn der Receiver AN ist (20 -> 22). Im Standby bleibt sie stehen.
#    -> Probe: Lautstaerke lesen, eine Stufe antippen, lesen, sofort zuruecksetzen.
#  * Zifferntasten (Programmplatz + OK) WECKEN den Receiver aus dem Standby. REC im Standby
#    wird ignoriert. POWER (Code 11) schaltet um.
AN = "an"
STANDBY = "standby"


def _soap_body(service, action, args):
    return ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="urn:schemas-upnp-org:service:{service}:1">{args}</u:{action}>'
            '</s:Body></s:Envelope>')


def parse_tag(xml_text, tag):
    import re
    m = re.search(rf"<{tag}>\s*([^<]*?)\s*</{tag}>", xml_text or "")
    return m.group(1) if m else None


class PowerMixin:
    upnp_port = 9000
    probe_wait = 1.2

    def _soap(self, service, action, args, timeout=4.0):
        import urllib.request
        req = urllib.request.Request(
            f"http://{self.ip}:{self.upnp_port}/{service}/Control",
            _soap_body(service, action, args).encode(),
            {"Content-Type": 'text/xml; charset="utf-8"',
             "SOAPACTION": f'"urn:schemas-upnp-org:service:{service}:1#{action}"'})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode("utf-8", "replace")
        except Exception:
            return None

    def get_volume(self):
        v = parse_tag(self._soap("RenderingControl", "GetVolume",
                                 "<InstanceID>0</InstanceID><Channel>Master</Channel>"), "CurrentVolume")
        return int(v) if v is not None and v.isdigit() else None

    def get_mute(self):
        return parse_tag(self._soap("RenderingControl", "GetMute",
                                    "<InstanceID>0</InstanceID><Channel>Master</Channel>"), "CurrentMute")

    def power_state(self, sleep=time.sleep):
        """'an', 'standby' oder None. ACHTUNG: tippt kurz die Lautstaerke an (und stellt sie
        zurueck) – nicht fuer Dauerabfragen der Oberflaeche verwenden."""
        v0 = self.get_volume()
        if v0 is None:
            return None
        mute0 = self.get_mute()
        test, back = ("VOL_DOWN", "VOL_UP") if v0 > 0 else ("VOL_UP", "VOL_DOWN")
        self.press(test)
        sleep(self.probe_wait)
        v1 = self.get_volume()
        if v1 is None:
            return None
        if v1 == v0:
            return STANDBY
        self.press(back)  # zuruecksetzen
        sleep(self.probe_wait)
        if mute0 == "1" and self.get_mute() == "0":
            self.press("MUTE")  # Lautstaerketaste hat Stummschaltung aufgehoben -> wieder stumm
        return AN

    def ensure_on(self, wake_slot, boot_timeout=90.0, settle=10.0, poll=5.0, sleep=time.sleep, clock=time.time):
        """Weckt den Receiver, falls er im Standby ist, durch Waehlen des Programmplatzes.
        Rueckgabe: True = war aus (jetzt an), False = war schon an (nichts gedrueckt).
        Unbekannter Zustand -> RcuError."""
        st = self.power_state(sleep=sleep)
        if st == AN:
            return False
        if st is None:
            raise RcuError("Ein/Aus-Zustand nicht ermittelbar (DLNA Port 9000 antwortet nicht)")
        self.switch_channel(wake_slot)  # Ziffern + OK wecken ihn
        end = clock() + boot_timeout
        while clock() < end:
            sleep(poll)
            if self.power_state(sleep=sleep) == AN:
                sleep(settle)
                return True
        raise RcuError("Receiver ist nach dem Wecken nicht angegangen")

    def ensure_standby(self, sleep=time.sleep):
        """Schaltet aus, falls an. Rueckgabe True, wenn ausgeschaltet wurde."""
        if self.power_state(sleep=sleep) == AN:
            self.press("POWER")
            return True
        return False


def discover(timeout=2.5, port=PORT, targets=("255.255.255.255",)):
    """Sucht ISIO-Receiver im Heimnetz (UDP-Broadcast). Rueckgabe: [{ip, name, serial, software}]."""
    import re
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(0.4)
    s.bind(("0.0.0.0", 0))
    found = {}
    try:
        for t in targets:
            s.sendto(b"<deviceInformationRequest/>\x00", (t, port))
        end = time.time() + timeout
        while time.time() < end:
            try:
                data, addr = s.recvfrom(65535)
            except socket.timeout:
                continue
            txt = data.rstrip(b"\x00").decode("utf-8", "replace")
            if "deviceInformationResponse" not in txt:
                continue
            attr = dict(re.findall(r'(\w+)="([^"]*)"', txt))
            found[addr[0]] = {"ip": addr[0], "name": attr.get("name", "?"), "serial": attr.get("serial", ""),
                              "software": attr.get("softwareVer", "")}
    finally:
        s.close()
    return list(found.values())


class RemoteControl(PowerMixin):
    def __init__(self, ip, pin="0000", port=PORT, timeout=1.5, press_gap=0.15, digit_gap=0.35):
        self.ip = ip
        self.pin = pin
        self.port = port
        self.timeout = timeout
        self.press_gap = press_gap
        self.digit_gap = digit_gap
        self._lock = threading.Lock()

    # --- Grundlagen -------------------------------------------------------
    def _exchange(self, sock, msg, expect_reply=True):
        sock.sendto(msg.encode("utf-8") + b"\x00", (self.ip, self.port))
        if not expect_reply:
            return None
        try:
            data, _ = sock.recvfrom(65535)
        except socket.timeout:
            return None
        return data.rstrip(b"\x00").decode("utf-8", "replace")

    def _socket(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(self.timeout)
        s.bind(("0.0.0.0", 0))
        return s

    def info(self):
        """Antwort auf die Geraetesuche (str) oder None, wenn der Receiver nicht antwortet."""
        with self._socket() as s:
            return self._exchange(s, "<deviceInformationRequest/>")

    def _auth(self, s):
        r = self._exchange(s, f'<authenticationRequest pin="{self.pin}" />')
        if r is None:
            raise RcuError("Receiver antwortet nicht (aus, Standby ohne Netz oder falsche IP)")
        if 'result="SUCCESS"' not in r:
            raise RcuError("Anmeldung abgelehnt – PIN am Receiver pruefen (Mobile Apps)")

    # --- Tasten -----------------------------------------------------------
    def press(self, *keys):
        """Drueckt eine oder mehrere Tasten nacheinander (Namen aus KEYS oder Zahlencodes)."""
        codes = [self.code(k) for k in keys]
        with self._lock, self._socket() as s:
            self._auth(s)
            for i, c in enumerate(codes):
                self._exchange(s, f'<rcuButtonRequest code="{c}" state="pressed" />', expect_reply=False)
                time.sleep(self.press_gap)
                self._exchange(s, f'<rcuButtonRequest code="{c}" state="released" />', expect_reply=False)
                if i < len(codes) - 1:
                    time.sleep(self.digit_gap)
        return codes

    def switch_channel(self, number):
        """Programmplatz waehlen: Ziffern nacheinander, dann OK."""
        try:
            n = int(number)
        except (TypeError, ValueError):
            raise RcuError("Programmplatz muss eine Zahl sein")
        if not 1 <= n <= 9999:
            raise RcuError("Programmplatz zwischen 1 und 9999")
        return self.press(*list(str(n)), "OK")

    @staticmethod
    def code(key):
        if isinstance(key, int):
            if not 0 <= key <= max(KEYS.values()):
                raise RcuError(f"Unbekannter Tastencode {key}")
            return key
        k = str(key).upper()
        if k not in KEYS:
            raise RcuError(f"Unbekannte Taste {key}")
        return KEYS[k]

