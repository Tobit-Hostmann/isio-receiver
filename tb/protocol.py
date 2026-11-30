"""Befehlsformat an den Receiver.

STAND 29.11.2026 23:50 – zur Haelfte bekannt.

BEKANNT (aus der TechniSat-CONNECT-App, Modul QRemoteProxyCommunication + QML timer-Logik):
Die App schickte an https://www.techniaccess.de/tsd_proxy/webaccess/<ANFRAGE>&dev_id=<id>
(mit TLS-Client-Zertifikat "webaccess-guest"); der TechniSat-Server reichte das an den
Receiver weiter. Anfragen (Antworten des Receivers sind XML):

  req_25.xml?req_id=25                      Geraete-Info / Erreichbarkeit (Discovery)
  req_19.xml?req_id=19&l_id=<liste>&sfi=1   Senderliste
  req_3.xml?req_id=3&l_id=..&ch_id=..&ge_id=-1&g_id=-1&start=<tsd>   EPG
  req_4.xml?req_id=4&e_id=<event>           Sendungsdetails
  req_18 / req_24                           Listen/Einstellungen (Details offen)
  req_23.xml?req_id=23                      Vor-/Nachlaufzeiten des Geraets
  req_5.xml?req_id=5                        alle Timer
  req_6.xml?req_id=6&start=<tsd>&stop=<tsd>&e_id=<event>&r_id=<wdh>&ch_id=<sender>
        &l_id=<liste>&preroll=<min>&postroll=<min>&type_id=<typ>&pr=<0|1>&monit=<n>&title=a
                                            Timer ANLEGEN
  req_8.xml?req_id=8&t_id=<timer>&...       Timer aendern (Parameter wie req_6)
  req_7.xml?req_id=7&t_id=<timer>           Timer loeschen
  type_id: 0 Erinnerung, 1 VCR, 5 Wecken, 6 Aufnahme auf Festplatte (PVR)
  r_id:    0 einmal, 1 taeglich, 2 woechentlich, 3 Mo-Fr, 4 Sa-So
  pr:      Perfect Recording;  t_id 65535 = "kein Timer"
  Fehler beim Anlegen: 1 existiert schon, 2 Ueberschneidung, 3 nur eine Sat-Aufnahme moeglich
  Zeit <tsd> = Sekunden seit 01.01.2000 UTC = Unix-Zeit - 946684800

UNBEKANNT: die "Verpackung", in der der Server diese Anfrage per device.yaws an den
Receiver gibt, und wie der Receiver die Antwort zurueckschickt. Getestet ohne Reaktion
(29.11.2026): blosser Pfad, mit /webaccess/ bzw. /tsd_proxy/webaccess/, mit dev_id und
reqestNum, komplette HTTP-Anfrage, diverse XML-/JSON-/Form-Huellen, ||SFIBR||-Trenner.
Gesichert: Nach einer Antwort mit Inhalt muss die Verbindung geschlossen werden, sonst
wartet der Receiver 45 s (siehe gateway.close_after_command).

Solange KNOWN False ist, legt die Oberflaeche Aufnahmen nur lokal an.
"""

KNOWN = False
TSD_EPOCH = 946684800  # 01.01.2000 00:00 UTC

TYPE_PVR = 6


def to_tsd(unix_seconds):
    return int(unix_seconds) - TSD_EPOCH


def from_tsd(tsd_seconds):
    return int(tsd_seconds) + TSD_EPOCH


def record_request(start, stop, ch_id, l_id, pre_min=0, post_min=0, e_id=-1, repeat=0,
                   type_id=TYPE_PVR, perfect_rec=0, monitoring=0):
    """Anfrage-String 'req_6' genau so, wie die App ihn baute."""
    return (f"req_6.xml?req_id=6&start={to_tsd(start)}&stop={to_tsd(stop)}&e_id={e_id}"
            f"&r_id={repeat}&ch_id={ch_id}&l_id={l_id}&preroll={pre_min}&postroll={post_min}"
            f"&type_id={type_id}&pr={perfect_rec}&monit={monitoring}&title=a")


def build_record_command(timer, receiver_channel=None):
    """Liefert (payload_bytes, content_type) fuer einen Aufnahme-Timer oder None."""
    if not KNOWN:
        return None
    raise NotImplementedError("Huelle fuer device.yaws eintragen")
