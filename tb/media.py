"""Liste der fertigen Aufnahmen ueber den DLNA-Medienserver des Receivers.

Ermittelt 30.11.2026: ContentDirectory auf http://<receiver>:9100/ContentDirectory/Control.
Baum: Videos (3) -> "Eigene TV-Aufnahmen" (3$536871012), "Alle Videos" (3$536870962),
"Datum", "Verzeichnis", "TV-Liste" (Live-Sender). Die Aufnahme-Ordner sind nur gefuellt,
wenn die Festplatte im Receiver-Menue fuers Netzwerk freigegeben ist.
"""
import html
import re
import threading
import time
import urllib.request

REC_FOLDERS = ("3$536871012", "3$536870962")  # Eigene TV-Aufnahmen, dann Alle Videos


def _browse_body(oid, start, count):
    return ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            '<u:Browse xmlns:u="urn:schemas-upnp-org:service:ContentDirectory:1">'
            f'<ObjectID>{html.escape(oid)}</ObjectID><BrowseFlag>BrowseDirectChildren</BrowseFlag>'
            f'<Filter>*</Filter><StartingIndex>{start}</StartingIndex><RequestedCount>{count}</RequestedCount>'
            '<SortCriteria></SortCriteria></u:Browse></s:Body></s:Envelope>')


def _tag(xml, tag):
    m = re.search(rf"<{tag}[^>]*>([^<]*)</{tag}>", xml)
    return html.unescape(m.group(1)).strip() if m else None


def parse_didl(didl):
    """DIDL-Lite -> (container[list], items[list of dict])."""
    containers = [{"id": html.unescape(cid), "title": html.unescape(title)}
                  for cid, title in re.findall(r'<container id="([^"]*)".*?<dc:title>([^<]*)</dc:title>', didl, re.S)]
    items = []
    for raw in re.findall(r"<item .*?</item>", didl, re.S):
        res = re.search(r"<res([^>]*)>([^<]*)</res>", raw)
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', res.group(1))) if res else {}
        title = _tag(raw, "dc:title") or "?"
        nr = None
        m = re.match(r"^(\d{1,5}) (.+)$", title)  # Receiver stellt die Archivnummer voran
        if m:
            nr, title = int(m.group(1)), m.group(2)
        items.append({
            "id": html.unescape(re.search(r'<item id="([^"]*)"', raw).group(1)),
            "title": title,
            "nr": nr,
            "date": _tag(raw, "dc:date"),
            "channel": _tag(raw, "upnp:channelName"),
            "desc": _tag(raw, "dc:description") or _tag(raw, "upnp:longDescription"),
            "duration": attrs.get("duration"),
            "size": int(attrs["size"]) if attrs.get("size", "").isdigit() else None,
            "url": html.unescape(res.group(2)).strip() if res else None,
            "class": _tag(raw, "upnp:class"),
        })
    return containers, items


class MediaLibrary:
    def __init__(self, ip, port=9100, max_age=60.0, timeout=15.0):
        self.base = f"http://{ip}:{port}/ContentDirectory/Control"
        self.max_age = max_age
        self.timeout = timeout
        self._lock = threading.Lock()
        self._cache = (0.0, None)
        self.error = None

    def browse(self, oid, start=0, count=200):
        req = urllib.request.Request(self.base, _browse_body(oid, start, count).encode(), {
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPACTION": '"urn:schemas-upnp-org:service:ContentDirectory:1#Browse"'})
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            x = r.read().decode("utf-8", "replace")
        m = re.search(r"<Result>(.*)</Result>", x, re.S)
        total = re.search(r"<TotalMatches>(\d+)</TotalMatches>", x)
        return parse_didl(html.unescape(m.group(1)) if m else ""), int(total.group(1)) if total else 0

    def _collect(self, oid, depth=0, seen=None):
        """Alle Video-Items unterhalb eines Ordners (rekursiv, max. 4 Ebenen, mit Seitenweise-Abruf)."""
        seen = seen if seen is not None else set()
        out, start = [], 0
        while True:
            (conts, items), total = self.browse(oid, start)
            for it in items:
                if it["id"] not in seen and (it["class"] or "").startswith("object.item.videoItem"):
                    seen.add(it["id"])
                    out.append(it)
            if depth < 4:
                for c in conts:
                    out.extend(self._collect(c["id"], depth + 1, seen))
            start += len(conts) + len(items)
            if not (conts or items) or start >= total:
                break
        return out

    def recordings(self, force=False):
        with self._lock:
            t, val = self._cache
            if val is not None and not force and time.time() - t < self.max_age:
                return val
            try:
                recs = []
                for folder in REC_FOLDERS:
                    recs = self._collect(folder)
                    if recs:
                        break
                recs.sort(key=lambda r: (r.get("date") or "", r.get("nr") or 0), reverse=True)
                self.error = None
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
                recs = []
            val = {"items": recs, "error": self.error, "fetched": time.time()}
            self._cache = (time.time(), val)
            return val
