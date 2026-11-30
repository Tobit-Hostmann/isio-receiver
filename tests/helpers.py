"""Gemeinsame Test-Helfer: erzeugt ein XMLTV-Beispiel relativ zur aktuellen Zeit."""
import datetime
import gzip
import os
import sys
import time

SERVER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if SERVER_DIR not in sys.path:
    sys.path.insert(0, SERVER_DIR)


def xt(t, offset="+0000"):
    sign = 1 if offset[0] == "+" else -1
    secs = sign * (int(offset[1:3]) * 3600 + int(offset[3:5]) * 60)
    d = datetime.datetime.fromtimestamp(t + secs, tz=datetime.timezone.utc)
    return d.strftime("%Y%m%d%H%M%S") + " " + offset


def hour_floor(t=None):
    t = int(t if t is not None else time.time())
    return t - t % 3600


def sample_xmltv(base=None, gz=False, bom=True):
    """Zwei Sender, je 6 Sendungen a 1 h ab base-2h. Liefert (bytes, base)."""
    base = base if base is not None else hour_floor()
    progs = []
    for ch in ("Das.Erste.de", "ZDF.de"):
        for i in range(-2, 4):
            a = base + i * 3600
            name = "Tagesschau" if (ch == "Das.Erste.de" and i == 1) else f"{ch.split('.')[0]} Sendung {i}"
            # ZDF mit +0100-Notation, um Zeitzonen zu pruefen
            off = "+0100" if ch == "ZDF.de" else "+0000"
            progs.append(
                f'  <programme start="{xt(a, off)}" stop="{xt(a + 3600, off)}" channel="{ch}">\n'
                f'    <title lang="de">{name}</title>\n'
                f'    <sub-title lang="de">Folge {i}</sub-title>\n'
                f'    <desc lang="de">Zeile eins.\\nZeile zwei &amp; \\"mehr\\".</desc>\n'
                f'    <category lang="de">Nachrichten</category>\n'
                f'    <icon src="http://example.invalid/{i}.jpg" />\n'
                f'  </programme>\n')
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n<tv>\n'
           '  <channel id="Das.Erste.de"><display-name lang="de">Das Erste</display-name></channel>\n'
           '  <channel id="ZDF.de"><display-name lang="de">ZDF</display-name></channel>\n'
           + "".join(progs) +
           '  <programme start="kaputt" stop="" channel="ZDF.de"><title>Defekt</title></programme>\n'
           '</tv>\n')
    data = xml.encode("utf-8")
    if bom:
        data = b"\xef\xbb\xbf" + data
    if gz:
        data = gzip.compress(data)
    return data, base
