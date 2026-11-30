"""Zustand aller Receiver: wann zuletzt gemeldet, Befehls-Warteschlange, Ereignis-Log.

Der Hub ist die einzige Stelle, an der Gateway (Receiver-Seite) und Web (Nutzer-Seite)
zusammenkommen. Er ist threadsicher.
"""
import collections
import queue
import threading
import time


class Hub:
    def __init__(self, offline_after=120, max_events=500):
        self.offline_after = offline_after
        self._lock = threading.Lock()
        self._devices = {}
        self._queues = collections.defaultdict(queue.Queue)
        self._events = collections.deque(maxlen=max_events)
        self._seq = 0
        self.on_event = None  # optional: callable(ev), z.B. in Logdatei schreiben

    # --- Ereignisse -------------------------------------------------------
    def event(self, kind, msg, **data):
        with self._lock:
            self._seq += 1
            ev = {"seq": self._seq, "t": time.time(), "kind": kind, "msg": msg}
            if data:
                ev["data"] = data
            self._events.append(ev)
        if self.on_event:
            try:
                self.on_event(ev)
            except Exception:
                pass
        return ev

    def events(self, since=0, limit=200):
        with self._lock:
            out = [e for e in self._events if e["seq"] > since]
        return out[-limit:]

    # --- Receiver ---------------------------------------------------------
    def seen(self, dev_id, dev_name="", ip=""):
        now = time.time()
        with self._lock:
            d = self._devices.get(dev_id)
            if d is None:
                d = {"dev_id": dev_id, "first_seen": now, "polls": 0}
                self._devices[dev_id] = d
                new = True
            else:
                new = False
            was_offline = (now - d.get("last_seen", now)) > self.offline_after
            d.update(last_seen=now, polls=d["polls"] + 1)
            if dev_name:
                d["dev_name"] = dev_name
            if ip:
                d["ip"] = ip
        if new:
            self.event("receiver", f"Receiver {dev_name or dev_id} meldet sich zum ersten Mal", dev_id=dev_id, ip=ip)
        elif was_offline:
            self.event("receiver", f"Receiver {dev_name or dev_id} ist wieder da", dev_id=dev_id, ip=ip)

    def devices(self):
        now = time.time()
        with self._lock:
            out = []
            for d in self._devices.values():
                x = dict(d)
                x["online"] = (now - d["last_seen"]) <= self.offline_after
                x["queued"] = self._queues[d["dev_id"]].qsize()
                out.append(x)
        out.sort(key=lambda d: -d["last_seen"])
        return out

    def primary_dev_id(self, default):
        devs = self.devices()
        return devs[0]["dev_id"] if devs else default

    # --- Befehle ----------------------------------------------------------
    def enqueue(self, dev_id, payload, content_type="text/xml", note=""):
        if isinstance(payload, str):
            payload = payload.encode("utf-8")
        self._queues[dev_id].put((payload, content_type, note))
        self.event("befehl", f"Befehl fuer {dev_id} in Warteschlange{': ' + note if note else ''}",
                   dev_id=dev_id, bytes=len(payload))

    def wait_command(self, dev_id, timeout):
        """Blockiert bis ein Befehl da ist oder timeout abläuft. None = nichts."""
        try:
            return self._queues[dev_id].get(timeout=timeout)
        except queue.Empty:
            return None

    def queued(self, dev_id):
        return self._queues[dev_id].qsize()
