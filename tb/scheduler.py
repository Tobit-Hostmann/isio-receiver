"""Zeitsteuerung: fuehrt geplante Aufnahmen ueber die lokale Fernbedienung aus.

Ablauf je Aufnahme (am Geraet erprobt 30.11.2026):
  1. WAKE_LEAD (2 min) vor Beginn-minus-Vorlauf: Ein/Aus-Zustand per Lautstaerke-Probe
     (siehe rcu.py). Im Standby -> Programmplatz waehlen (Ziffern wecken ihn), warten bis er
     "an" ist, 10 s Ruhe. Ist er schon an, wird NICHTS gedrueckt. Vermerk was_off.
  2. Zum Beginn minus Vorlauf: (falls noch nicht geweckt: wie 1.) Programmplatz waehlen,
     4 s warten, REC.
  3. Zum Ende plus Nachlauf: STOP, Abfrage abwarten, OK (= speichern). War der Receiver
     vorher aus, wird er danach wieder in den Standby geschaltet (wie TechniSats eigene Timer).

Folgeaufnahmen (ab 30.11.2026 abends):
  * Gleicher Sender, Beginn spaetestens CHAIN_GAP nach dem Ende der laufenden Aufnahme (auch
    ueberlappend durch Vor-/Nachlauf): KEIN Stopp – die Aufnahme laeuft durch und wird von der
    Folgeaufnahme uebernommen (eine Datei auf der Platte). Gestoppt wird erst am Ende der letzten.
  * Anderer Sender, nur Vor-/Nachlauf ueberlappen: am echten Ende der ersten Sendung wird deren
    Nachlauf gekuerzt (Stopp + Speichern) und sofort auf die zweite umgeschaltet. Gleichzeitige
    Sendungen auf verschiedenen Sendern laesst schon das Planen nicht zu (store.add).
  * War der Receiver vorher aus, geht er erst nach der letzten Aufnahme der Kette in den Standby.

Grenzen:
  * Nur eine Aufnahme gleichzeitig (REC/STOP wirken auf das sichtbare Programm).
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
CHAIN_GAP = 10 * 60    # Folgeaufnahme auf demselben Sender, die so kurz danach beginnt -> durchlaufen
PENDING = (LOKAL, GESENDET, BESTAETIGT)


def annotate_chain(timers):
    """Fuer die Anzeige: markiert, wo die Zeitsteuerung nicht stoppt/startet, sondern uebergibt.
    chain_next / chain_prev = {id, title, mode}; mode "durch" = gleicher Sender, Aufnahme laeuft
    ohne Stopp weiter; "umschalten" = anderer Sender, Nachlauf wird gekuerzt und sofort umgeschaltet.
    Gleiche Regeln wie tick()/_follower()."""
    active = [t for t in timers if t.get("state") in PENDING + (AUFNAHME,)]
    active.sort(key=lambda t: window(t)[0])
    for t in active:
        a_t, b_t = window(t)
        best = None
        for o in active:
            if o is t or o["start"] < t["start"] or (o["start"] == t["start"] and o["id"] <= t["id"]):
                continue
            a_o = window(o)[0]
            same = o.get("channel_id") == t.get("channel_id")
            if (same and a_o <= b_t + CHAIN_GAP) or (not same and a_o < b_t):
                if best is None or a_o < window(best[0])[0]:
                    best = (o, "durch" if same else "umschalten")
        if best:
            o, mode = best
            t["chain_next"] = {"id": o["id"], "title": o["title"], "mode": mode}
            o.setdefault("chain_prev", {"id": t["id"], "title": t["title"], "mode": mode})
    return timers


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
            st = (self.store.get(t["id"]) or t).get("state")  # kann sich in diesem Durchlauf geaendert haben
            if st == AUFNAHME and now >= b:
                self._finish(t)
                running = [r for r in running if r["id"] != t["id"]]
                nxt = self.store.get(t["id"]).get("handed_to")
                if nxt:
                    running.append(self.store.get(nxt))
            elif st in PENDING and a <= now < b:
                if now - a > START_GRACE and now - a > (b - a) / 2:
                    self.store.update_state(t["id"], VERPASST, "Server lief zur Startzeit nicht")
                    self.hub.event("timer", f"Aufnahme verpasst: {t['title']}", timer_id=t["id"])
                    continue
                others = [r for r in running if r["id"] != t["id"]]
                if (others and others[0].get("channel_id") != t.get("channel_id")
                        and now >= others[0]["stop"] and now >= t["start"] - t.get("pre", 0) * 60):
                    # laufende Aufnahme ist nur noch im Nachlauf -> Nachlauf kuerzen, umschalten
                    self._finish(others[0], cut_for=t)
                    running = [r for r in running if r["id"] != others[0]["id"]]
                    others = []
                if others:
                    # wartet: gleicher Sender -> wird am Ende der laufenden uebernommen,
                    # anderer Sender -> startet, sobald die laufende gestoppt ist
                    if not t.get("waiting"):
                        same = others[0].get("channel_id") == t.get("channel_id")
                        self.store.update_fields(t["id"], waiting=True, woken=True)
                        self.hub.event("timer", (f"„{t['title']}“ laeuft im Anschluss an „{others[0]['title']}“ durch"
                                                 if same else
                                                 f"„{t['title']}“ wartet, bis „{others[0]['title']}“ fertig ist"),
                                       timer_id=t["id"])
                    continue
                if self._begin(t):
                    running.append(dict(t, state=AUFNAHME))
            elif st in PENDING and a - self.wake_lead <= now < a and not t.get("woken"):
                if running:  # Receiver nimmt gerade auf, ist also an
                    self.store.update_fields(t["id"], woken=True)
                    continue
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

    def _follower(self, t):
        """Folgeaufnahme auf demselben Sender, die direkt anschliesst (oder schon ueberlappt)."""
        now = self.now()
        best = None
        for o in self.store.timers():
            if o["id"] == t["id"] or o.get("state") not in PENDING or o.get("channel_id") != t.get("channel_id"):
                continue
            a, b = window(o)
            if a <= now + CHAIN_GAP and b > now and (best is None or a < window(best)[0]):
                best = o
        return best

    def _finish(self, t, cut_for=None):
        latest = self.store.get(t["id"]) or t
        nxt = None if cut_for else self._follower(t)
        if nxt:
            # nicht stoppen: die Aufnahme laeuft durch und gehoert ab jetzt zur Folgeaufnahme
            fields = {"woken": True, "waiting": False, "chained_from": t["id"]}
            if latest.get("was_off"):
                fields["was_off"] = True
            self.store.update_fields(nxt["id"], **fields)
            self.store.update_state(nxt["id"], AUFNAHME, f"läuft durch von „{t['title']}“ (kein Stopp dazwischen)")
            self.store.update_fields(t["id"], handed_to=nxt["id"])
            self.store.update_state(t["id"], BEENDET, f"läuft nahtlos weiter mit „{nxt['title']}“ (eine Datei)")
            self.hub.event("timer", f"Aufnahme läuft durch: {t['title']} → {nxt['title']}", timer_id=t["id"])
            return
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
        if cut_for:
            note += f", Nachlauf gekürzt für „{cut_for['title']}“"
        if latest.get("was_off"):
            soon = self._other_pending_soon(t)
            if soon:
                # erst nach der naechsten Aufnahme wieder in den Standby
                self.store.update_fields(soon["id"], was_off=True)
            else:
                time.sleep(self.dialog_wait)
                try:
                    if self.rcu.ensure_standby():
                        note += ", danach wieder in Standby"
                except RcuError as e:
                    note += f", Ausschalten fehlgeschlagen: {e}"
        self.store.update_state(t["id"], BEENDET, note)
        self.hub.event("timer", f"Aufnahme beendet: {t['title']}", timer_id=t["id"])

    def _other_pending_soon(self, t):
        """Nicht ausschalten, wenn gleich die naechste Aufnahme startet (gibt sie zurueck)."""
        now = self.now()
        for o in self.store.timers():
            if o["id"] != t["id"] and o.get("state") in PENDING:
                if window(o)[0] - now < self.wake_lead + 300:
                    return o
        return None
