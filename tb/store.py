"""Geplante Aufnahmen (Timer) und Favoriten, gespeichert als JSON-Datei."""
import json
import os
import threading
import time
import uuid

MAX_DURATION = 12 * 3600
MAX_PADDING_MIN = 120

# Zustaende eines Timers gegenueber dem Receiver
LOKAL = "lokal"            # nur hier gespeichert, Receiver weiss nichts (Protokoll unbekannt)
GESENDET = "gesendet"      # Befehl liegt in der Warteschlange / wurde ausgeliefert
BESTAETIGT = "bestaetigt"  # Receiver hat bestaetigt (sobald Protokoll bekannt)
FEHLER = "fehler"
# Zustaende fuer Aufnahmen per lokaler Fernbedienung (Zeitsteuerung im Server)
AUFNAHME = "aufnahme"      # Server hat umgeschaltet und REC gedrueckt
BEENDET = "beendet"        # Server hat STOP gedrueckt
VERPASST = "verpasst"      # Server lief zur Startzeit nicht / Programmplatz fehlte


ACTIVE = (LOKAL, GESENDET, BESTAETIGT, AUFNAHME)


def _hm(ts):
    return time.strftime("%H:%M", time.localtime(ts))


class ValidationError(ValueError):
    pass


def phase(timer, now=None):
    """'geplant' | 'laeuft' | 'vorbei' anhand der Uhrzeit (inkl. Vor-/Nachlauf)."""
    now = now if now is not None else time.time()
    a = timer["start"] - timer.get("pre", 0) * 60
    b = timer["stop"] + timer.get("post", 0) * 60
    if now < a:
        return "geplant"
    if now < b:
        return "laeuft"
    return "vorbei"


def window(timer):
    return timer["start"] - timer.get("pre", 0) * 60, timer["stop"] + timer.get("post", 0) * 60


class Store:
    def __init__(self, path, default_favorites=()):
        self.path = path
        self._lock = threading.Lock()
        self._data = {"timers": [], "favorites": list(default_favorites), "slots": {}}
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            self._data["timers"] = loaded.get("timers", [])
            if "favorites" in loaded:
                self._data["favorites"] = loaded["favorites"]
            self._data["slots"] = loaded.get("slots", {})

    def _save(self):
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    # --- Favoriten --------------------------------------------------------
    def favorites(self):
        with self._lock:
            return list(self._data["favorites"])

    def set_favorites(self, ids):
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids):
            raise ValidationError("Favoriten muessen eine Liste von Sender-IDs sein")
        seen = []
        for i in ids:
            if i not in seen:
                seen.append(i)
        with self._lock:
            self._data["favorites"] = seen
            self._save()
        return seen

    # --- Programmplaetze am Receiver (Sender-ID -> Nummer) -----------------
    def slots(self):
        with self._lock:
            return dict(self._data["slots"])

    def slot(self, channel_id):
        with self._lock:
            return self._data["slots"].get(channel_id)

    def set_slot(self, channel_id, number):
        if not isinstance(channel_id, str) or not channel_id:
            raise ValidationError("Sender fehlt")
        with self._lock:
            if number in (None, "", 0, "0"):
                self._data["slots"].pop(channel_id, None)
            else:
                try:
                    n = int(number)
                except (TypeError, ValueError):
                    raise ValidationError("Programmplatz muss eine Zahl sein")
                if not 1 <= n <= 9999:
                    raise ValidationError("Programmplatz zwischen 1 und 9999")
                self._data["slots"][channel_id] = n
            self._save()
            return dict(self._data["slots"])

    # --- Timer ------------------------------------------------------------
    def timers(self):
        with self._lock:
            out = [dict(t) for t in self._data["timers"]]
        now = time.time()
        for t in out:
            t["phase"] = phase(t, now)
        out.sort(key=lambda t: t["start"])
        return out

    def get(self, tid):
        with self._lock:
            for t in self._data["timers"]:
                if t["id"] == tid:
                    return dict(t)
        return None

    def add(self, channel_id, channel_name, start, stop, title="", pre=0, post=0,
            source="manuell", now=None):
        now = now if now is not None else time.time()
        try:
            start, stop, pre, post = int(start), int(stop), int(pre), int(post)
        except (TypeError, ValueError):
            raise ValidationError("Start, Ende, Vor- und Nachlauf muessen Zahlen sein")
        if not channel_id:
            raise ValidationError("Kein Sender angegeben")
        if stop <= start:
            raise ValidationError("Das Ende muss nach dem Beginn liegen")
        if stop - start > MAX_DURATION:
            raise ValidationError("Eine Aufnahme darf hoechstens 12 Stunden dauern")
        if not (0 <= pre <= MAX_PADDING_MIN and 0 <= post <= MAX_PADDING_MIN):
            raise ValidationError("Vor- und Nachlauf zwischen 0 und 120 Minuten")
        if stop + post * 60 <= now:
            raise ValidationError("Diese Sendung ist schon vorbei")
        t = {
            "id": uuid.uuid4().hex[:12],
            "channel_id": channel_id,
            "channel_name": channel_name or channel_id,
            "title": (title or "").strip() or f"Aufnahme {channel_name or channel_id}",
            "start": start,
            "stop": stop,
            "pre": pre,
            "post": post,
            "source": source,
            "created": int(now),
            "state": LOKAL,
        }
        with self._lock:
            for x in self._data["timers"]:
                if x["channel_id"] == channel_id and x["start"] == start and x["stop"] == stop:
                    raise ValidationError("Diese Aufnahme ist schon geplant")
            for x in self._data["timers"]:
                # Der Receiver nimmt nur eine Sendung gleichzeitig auf. Ueberschneiden sich nur
                # Vor-/Nachlauf, ist das erlaubt (Zeitsteuerung uebergibt nahtlos).
                if (x.get("state") in ACTIVE and x["channel_id"] != channel_id
                        and x["start"] < stop and start < x["stop"]):
                    raise ValidationError(
                        f"Geht nicht: gleichzeitig mit „{x['title']}“ ({x.get('channel_name', x['channel_id'])}, "
                        f"{_hm(x['start'])}–{_hm(x['stop'])}). Der Receiver kann nur eine Sendung "
                        "gleichzeitig aufnehmen.")
            conflicts = [x["id"] for x in self._data["timers"] if _overlap(x, t)]
            self._data["timers"].append(t)
            self._save()
        out = dict(t)
        out["conflicts"] = conflicts
        return out

    def update_state(self, tid, state, note=""):
        with self._lock:
            for t in self._data["timers"]:
                if t["id"] == tid:
                    t["state"] = state
                    if note:
                        t["note"] = note
                    t["state_changed"] = int(time.time())
                    self._save()
                    return dict(t)
        return None

    def update_fields(self, tid, **fields):
        """Zusatzfelder eines Timers setzen (z. B. was_off), ohne den Zustand zu aendern."""
        with self._lock:
            for t in self._data["timers"]:
                if t["id"] == tid:
                    t.update(fields)
                    self._save()
                    return dict(t)
        return None

    def delete(self, tid):
        with self._lock:
            before = len(self._data["timers"])
            self._data["timers"] = [t for t in self._data["timers"] if t["id"] != tid]
            changed = len(self._data["timers"]) != before
            if changed:
                self._save()
            return changed


def _overlap(a, b):
    a1, a2 = window(a)
    b1, b2 = window(b)
    return a1 < b2 and b1 < a2
