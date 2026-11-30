"""Programmdaten aus einer XMLTV-Quelle (Datei oder URL, .xml oder .xml.gz).

Der Receiver gibt sein EPG nicht heraus, deshalb nehmen wir eine oeffentliche Quelle.
Zeiten werden intern als Unix-Sekunden (UTC) gefuehrt; die Oberflaeche zeigt Ortszeit.
"""
import bisect
import datetime
import gzip
import io
import os
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET


def parse_time(s):
    """'20261129030000 +0000' -> Unix-Sekunden."""
    s = s.strip()
    dt = datetime.datetime.strptime(s[:14], "%Y%m%d%H%M%S").replace(tzinfo=datetime.timezone.utc)
    off = 0
    tz = s[14:].strip()
    if tz:
        sign = -1 if tz[0] == "-" else 1
        off = sign * (int(tz[1:3]) * 3600 + int(tz[3:5]) * 60)
    return int(dt.timestamp()) - off


def _text(el, tag):
    x = el.find(tag)
    if x is None or x.text is None:
        return ""
    return x.text.replace("\\n", "\n").replace('\\"', '"').strip()


def parse_xmltv(data):
    """bytes -> (channels[list of dict], programmes{channel_id: [dict sortiert nach start]})"""
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    channels = []
    progs = {}
    for _ev, el in ET.iterparse(io.BytesIO(data), events=("end",)):
        if el.tag == "channel":
            cid = el.get("id", "")
            channels.append({"id": cid, "name": _text(el, "display-name") or cid})
            el.clear()
        elif el.tag == "programme":
            try:
                p = {
                    "ch": el.get("channel", ""),
                    "start": parse_time(el.get("start", "")),
                    "stop": parse_time(el.get("stop", "")),
                    "title": _text(el, "title"),
                    "sub": _text(el, "sub-title"),
                    "desc": _text(el, "desc"),
                    "cat": _text(el, "category"),
                }
            except (ValueError, IndexError):
                el.clear()
                continue
            icon = el.find("icon")
            if icon is not None and icon.get("src"):
                p["icon"] = icon.get("src")
            if p["stop"] > p["start"]:
                progs.setdefault(p["ch"], []).append(p)
            el.clear()
    for lst in progs.values():
        lst.sort(key=lambda p: p["start"])
    return channels, progs


GRID_FIELDS = ("start", "stop", "title", "sub", "cat")


class EPG:
    def __init__(self):
        self._lock = threading.Lock()
        self.channels = []
        self.progs = {}
        self._starts = {}
        self.loaded_at = None
        self.source = None
        self.error = None

    # --- Laden ------------------------------------------------------------
    def load_bytes(self, data, source="?"):
        channels, progs = parse_xmltv(data)
        with self._lock:
            self.channels = channels
            self.progs = progs
            self._starts = {k: [p["start"] for p in v] for k, v in progs.items()}
            self.loaded_at = time.time()
            self.source = source
            self.error = None
        return len(channels), sum(len(v) for v in progs.values())

    def load_file(self, path):
        with open(path, "rb") as f:
            return self.load_bytes(f.read(), source=path)

    def refresh(self, url, cache_path=None, timeout=60):
        """Laedt von url; bei Erfolg wird cache_path ueberschrieben. Fehler -> self.error."""
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "tb-epg/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
            result = self.load_bytes(data, source=url)
            if cache_path:
                os.makedirs(os.path.dirname(cache_path), exist_ok=True)
                tmp = cache_path + ".tmp"
                with open(tmp, "wb") as f:
                    f.write(data)
                os.replace(tmp, cache_path)
            return result
        except Exception as e:  # Netzfehler, kaputtes XML ... -> alte Daten behalten
            self.error = f"{type(e).__name__}: {e}"
            return None

    # --- Abfragen ---------------------------------------------------------
    def channel_ids(self):
        with self._lock:
            return [c["id"] for c in self.channels]

    def channel_name(self, cid):
        with self._lock:
            for c in self.channels:
                if c["id"] == cid:
                    return c["name"]
        return cid

    def range(self, frm, to, channel_ids=None, fields=GRID_FIELDS):
        """Alle Sendungen, die [frm, to) beruehren, je Sender."""
        out = {}
        with self._lock:
            ids = channel_ids if channel_ids is not None else list(self.progs)
            for cid in ids:
                lst = self.progs.get(cid)
                if not lst:
                    continue
                starts = self._starts[cid]
                i = max(0, bisect.bisect_left(starts, frm) - 1)
                res = []
                for p in lst[i:]:
                    if p["start"] >= to:
                        break
                    if p["stop"] > frm:
                        res.append({k: p[k] for k in fields if k in p})
                if res:
                    out[cid] = res
        return out

    def get(self, cid, start):
        with self._lock:
            lst = self.progs.get(cid) or []
            starts = self._starts.get(cid) or []
            i = bisect.bisect_left(starts, start)
            if i < len(lst) and lst[i]["start"] == start:
                p = dict(lst[i])
                p["ch_name"] = self._name_unlocked(cid)
                return p
        return None

    def at(self, cid, t):
        """Sendung, die zum Zeitpunkt t auf cid laeuft."""
        with self._lock:
            starts = self._starts.get(cid) or []
            i = bisect.bisect_right(starts, t) - 1
            if i >= 0:
                p = self.progs[cid][i]
                if p["stop"] > t:
                    return dict(p)
        return None

    def search(self, q, frm=None, limit=100):
        q = q.strip().lower()
        if not q:
            return []
        frm = frm or time.time()
        hits = []
        with self._lock:
            for cid, lst in self.progs.items():
                for p in lst:
                    if p["stop"] <= frm:
                        continue
                    if q in p["title"].lower() or q in p["sub"].lower():
                        h = {k: p[k] for k in ("ch", "start", "stop", "title", "sub", "cat")}
                        h["ch_name"] = self._name_unlocked(cid)
                        hits.append(h)
        hits.sort(key=lambda h: h["start"])
        return hits[:limit]

    def _name_unlocked(self, cid):
        for c in self.channels:
            if c["id"] == cid:
                return c["name"]
        return cid

    def info(self):
        with self._lock:
            n = sum(len(v) for v in self.progs.values())
            first = min((v[0]["start"] for v in self.progs.values() if v), default=None)
            last = max((v[-1]["stop"] for v in self.progs.values() if v), default=None)
            return {"channels": len(self.channels), "programmes": n, "loaded_at": self.loaded_at,
                    "source": self.source, "error": self.error, "from": first, "to": last}
