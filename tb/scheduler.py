"""Zeitsteuerung: fuehrt geplante Aufnahmen ueber die lokale Fernbedienung aus.

Ablauf je Aufnahme (am Geraet erprobt 30.11.2026):
  1. WAKE_LEAD (2 min) vor Beginn-minus-Vorlauf: Ein/Aus-Zustand per Lautstaerke-Probe
     (siehe rcu.py). Im Standby -> Programmplatz waehlen (Ziffern wecken ihn), warten bis er
     "an" ist, 10 s Ruhe. Ist er schon an, wird NICHTS gedrueckt. Vermerk was_off.
  2. Zum Beginn minus Vorlauf: (falls noch nicht geweckt: wie 1.) Programmplatz waehlen,
     4 s warten, REC.
  3. Zum Ende plus Nachlauf: STOP, Abfrage abwarten, OK (= speichern). War der Receiver
     vorher aus, wird er danach wieder in den Standby geschaltet (wie TechniSats eigene Timer).

Grenzen:
  * Laeuft schon eine Aufnahme des Servers, wird eine ueberlappende zweite NICHT gestartet.
  * Im Standby ignoriert der Receiver REC – deshalb immer erst einschalten.
"""
import threading
import time

from .rcu import RcuError
from .store import AUFNAHME, BEENDET, BESTAETIGT, FEHLER, GESENDET, LOKAL, VERPASST, window

# STOP oeffnet die Abfrage "Aufnahme verwerfen / speichern" (Vorauswahl speichern) -> OK.
STOP_SEQUENCE = ["STOP", "OK"]
STOP_DIALOG_WAIT = 1.5
START_GRACE = 5 * 60   # so spaet nach Startzeit wird noch gestartet (z. B. nach Server-Neustart)
WAKE_LEAD = 120        # so frueh vor dem Start wird der Receiver eingeschaltet
SWITCH_WAIT = 4.0      # nach dem Umschalten bis REC
PENDING = (LOKAL, GESENDET, BESTAETIGT)


class Scheduler:
    def __init__(self, store, rcu, hub, interval=5.0, now=time.time, switch_wait=SWITCH_WAIT,
                 dialog_wait=STOP_DIALOG_WAIT, wake_lead=WAKE_LEAD, ensure_on_kwargs=None):
        self.store = store
        self.rcu = rcu
        self.hub = hub
        self.interval = interval
        self.now = now
        self.switch_wait = switch_wait
        self.dialog_wait = dialog_wait
        self.wake_lead = wake_lead
        self.ensure_on_kwargs = ensure_on_kwargs or {}
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="zeitsteuerung").start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception as e:  # nie sterben
                self.hub.event("fehler", f"Zeitsteuerung: {e!r}")
            self._stop.wait(self.interval)

    def tick(self):
        now = self.now()
        timers = self.store.timers()
        running = [t for t in timers if t.get("state") == AUFNAHME]
        for t in timers:
            a, b = window(t)
            st = t.get("state")
            if st == AUFNAHME and now >= b:
                self._finish(t)
            elif st in PENDING and a <= now < b:
                if now - a > START_GRACE and now - a > (b - a) / 2:
                    self.store.update_state(t["id"], VERPASST, "Server lief zur Startzeit nicht")
                    self.hub.event("timer", f"Aufnahme verpasst: {t['title']}", timer_id=t["id"])
                    continue
                others = [r for r in running if r["id"] != t["id"]]
                if others:
                    self.store.update_state(t["id"], FEHLER, f"Ueberschneidung mit „{others[0]['title']}“")
                    self.hub.event("fehler", f"Aufnahme nicht gestartet (Ueberschneidung): {t['title']}",
                                   timer_id=t["id"])
                    continue
                if self._begin(t):
                    running.append(dict(t, state=AUFNAHME))
            elif st in PENDING and a - self.wake_lead <= now < a and not t.get("woken"):
                self._wake(t)
            elif st in PENDING and now >= b:
                self.store.update_state(t["id"], VERPASST, "Zeitraum vorbei, nicht gestartet")

    # --- Schritte ---------------------------------------------------------
    def _ensure_on(self, t, slot):
        """Einschalten falls noetig; merkt sich, ob der Receiver vorher aus war."""
        was_off = self.rcu.ensure_on(slot, **self.ensure_on_kwargs)
        fields = {"woken": True}
        if was_off:
            fields["was_off"] = True
            self.hub.event("fernbedienung", f"Receiver fuer „{t['title']}“ eingeschaltet", timer_id=t["id"])
        self.store.update_fields(t["id"], **fields)

    def _wake(self, t):
        slot = self.store.slot(t["channel_id"])
        if not slot:
            return  # Fehler meldet _begin zur Startzeit
        try:
            self._ensure_on(t, slot)
        except RcuError as e:
            # noch nicht aufgeben: zur Startzeit wird es erneut versucht
            self.store.update_fields(t["id"], woken=True)
            self.hub.event("fehler", f"Einschalten fuer „{t['title']}“ fehlgeschlagen: {e}", timer_id=t["id"])

    def _begin(self, t):
        slot = self.store.slot(t["channel_id"])
        if not slot:
            self.store.update_state(t["id"], FEHLER, f"Kein Programmplatz fuer {t['channel_name']} eingetragen")
            self.hub.event("fehler", f"Aufnahme nicht gestartet, Programmplatz fehlt: {t['channel_name']}",
                           timer_id=t["id"])
            return False
        try:
            if not (self.store.get(t["id"]) or t).get("woken"):
                self._ensure_on(t, slot)
            self.rcu.switch_channel(slot)
            time.sleep(self.switch_wait)  # Umschalten abwarten
            self.rcu.press("REC")
        except RcuError as e:
            self.store.update_state(t["id"], FEHLER, str(e))
            self.hub.event("fehler", f"Aufnahme-Start fehlgeschlagen: {t['title']}: {e}", timer_id=t["id"])
            return False
        self.store.update_state(t["id"], AUFNAHME, f"Platz {slot}, REC gedrueckt")
        self.hub.event("timer", f"Aufnahme gestartet: {t['title']} (Platz {slot})", timer_id=t["id"])
        return True

    def _finish(self, t):
        try:
            for i, key in enumerate(STOP_SEQUENCE):
                if i:
                    time.sleep(self.dialog_wait)
                self.rcu.press(key)
        except RcuError as e:
            self.store.update_state(t["id"], FEHLER, f"Stopp fehlgeschlagen: {e}")
            self.hub.event("fehler", f"Aufnahme-Stopp fehlgeschlagen: {t['title']}: {e}", timer_id=t["id"])
            return
        note = "STOP + OK (speichern) gedrueckt"
        latest = self.store.get(t["id"]) or t
        if latest.get("was_off") and not self._other_pending_soon(t):
            time.sleep(self.dialog_wait)
            try:
                if self.rcu.ensure_standby():
                    note += ", danach wieder in Standby"
            except RcuError as e:
                note += f", Ausschalten fehlgeschlagen: {e}"
        self.store.update_state(t["id"], BEENDET, note)
        self.hub.event("timer", f"Aufnahme beendet: {t['title']}", timer_id=t["id"])

    def _other_pending_soon(self, t):
        """Nicht ausschalten, wenn gleich die naechste Aufnahme startet."""
        now = self.now()
        for o in self.store.timers():
            if o["id"] != t["id"] and o.get("state") in PENDING:
                if window(o)[0] - now < self.wake_lead + 300:
                    return True
        return False
