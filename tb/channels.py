"""Programmplaetze automatisch vom Receiver uebernehmen.

Der DLNA-Medienserver des Receivers (Port 9100, Ordner Videos -> "TV-Liste") liefert die
Sender genau in der Reihenfolge der Programmplaetze. Position 1 = Platz 1 usw.
Diese Namen werden den Sendern der Programmdaten (XMLTV) zugeordnet.
"""
import re

TV_LIST = "3$536870992"

# Namen, die automatisch nicht eindeutig passen (Receivername -> XMLTV-ID)
ALIASES = {
    "NDR FS HD": "NDR.de", "NDR FS": "NDR.de", "hr-fernsehen HD": "HR.de", "hr-fernsehen": "HR.de",
    "SWR HD": "SWR/SR.de", "SWR BW HD": "SWR/SR.de", "SWR RP HD": "SWR/SR.de", "rbb HD": "RBB.de",
    "zdf_neo HD": "ZDFneo.de", "zdf_neo": "ZDFneo.de", "Pro7 MAXX": "ProSieben.MAXX.de",
    "phoenix HD": "PHOENIX.de", "ARD alpha HD": "ARD.alpha.de", "KiKA HD": "KIKA.de",
    "TELE 5": "Tele.5.de", "Eurosport 1 Deutschland": "Eurosport.1.de",
    "Nick/Comedy Central": "nick.de", "DOKUSAT SD": "Dokusat.de", "AnixeHD Serie": "ANIXE.de",
    "Bibel TV HD": "Bibel.TV.de", "CNN Int.": "CNN.International.de", "QVC ZWEI HD": "QVC2.de",
    "CNBC Europe": "CNBC.de", "RNF": "Rhein-Neckar.Fernsehen.de",
}


def norm(name):
    s = name.lower()
    s = re.sub(r"\b(hd|sd|deutschland)\b", " ", s)
    return re.sub(r"[^a-z0-9äöü]+", "", s)


def match(receiver_names, epg_channels):
    """receiver_names: Namen in Platz-Reihenfolge; epg_channels: [{id, name}].
    Rueckgabe: ({xmltv_id: platz}, [(platz, name) ohne Programmdaten]). Erster Platz gewinnt."""
    by_norm = {}
    for c in epg_channels:
        by_norm.setdefault(norm(c["name"]), c["id"])
        by_norm.setdefault(norm(c["id"].rsplit(".de", 1)[0]), c["id"])
    ids = {c["id"] for c in epg_channels}
    slots, missing = {}, []
    for i, name in enumerate(receiver_names, start=1):
        cid = ALIASES.get(name) or by_norm.get(norm(name))
        if cid in ids:
            slots.setdefault(cid, i)
        else:
            missing.append((i, name))
    return slots, missing


def receiver_channel_names(media, limit=2000):
    """Sendernamen in Platz-Reihenfolge aus der TV-Liste des Receivers (seitenweise)."""
    names, start = [], 0
    while start < limit:
        (_conts, items), total = media.browse(TV_LIST, start, 200)
        names.extend(f'{it["nr"]} {it["title"]}' if it.get("nr") else it["title"] for it in items)
        start += len(items)
        if not items or start >= total:
            break
    return names
