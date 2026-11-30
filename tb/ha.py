"""Ein/Aus-Anzeige ueber den Smart Plug des Receivers in Home Assistant.

Messung am 30.11.2026: Receiver an 9–10 W, Standby (Schnellstart, Netzwerk aktiv) 8 W.
Der Plug misst in ganzen Watt -> Schwelle 8,5 W. Nur fuer die ANZEIGE; die Zeitsteuerung
entscheidet weiter mit der Lautstaerke-Probe (rcu.power_state), weil 1 W Abstand knapp ist.

Zugang: Langlebiges HA-Token in der Datei data/ha_token (selbst anlegen, chmod 600).
Ohne Token liefert power() einfach None und die Oberflaeche zeigt keinen Zustand.
"""
import json
import os
import time
import urllib.request

AN = "an"
STANDBY = "standby"


class PlugMonitor:
    def __init__(self, url, entity, token_file, threshold=8.5, max_age=10.0):
        self.url = url.rstrip("/")
        self.entity = entity
        self.token_file = token_file
        self.threshold = threshold
        self.max_age = max_age
        self._cache = (0.0, None)
        self.error = None

    def _token(self):
        try:
            with open(self.token_file, encoding="utf-8") as f:
                tok = f.read().strip()
            return tok or None
        except OSError:
            return None

    def configured(self):
        return self._token() is not None

    def read_watts(self):
        tok = self._token()
        if not tok:
            self.error = "kein Home-Assistant-Token hinterlegt"
            return None
        req = urllib.request.Request(f"{self.url}/api/states/{self.entity}",
                                     headers={"Authorization": f"Bearer {tok}"})
        try:
            with urllib.request.urlopen(req, timeout=4) as r:
                data = json.load(r)
            w = float(data.get("state"))
            self.error = None
            return w
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
            return None

    def power(self):
        """{'state': 'an'|'standby'|None, 'watts': float|None, 'error': str|None} (gecacht)."""
        t, val = self._cache
        if val is None or time.time() - t > self.max_age:
            w = self.read_watts()
            st = None if w is None else (AN if w > self.threshold else STANDBY)
            val = {"state": st, "watts": w, "error": self.error}
            self._cache = (time.time(), val)
        return val
