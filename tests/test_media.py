"""Aufnahmeliste gegen einen simulierten DLNA-ContentDirectory-Server."""
import html
import re
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import helpers  # noqa: F401

from tb.media import MediaLibrary, parse_didl


def item(iid, title, date, url, cls="object.item.videoItem", dur="0:45:10.000", size="1500000000"):
    return (f'<item id="{iid}" parentID="p" restricted="1"><dc:title>{html.escape(title)}</dc:title>'
            f'<dc:date>{date}</dc:date><upnp:channelName>Das Erste HD</upnp:channelName>'
            f'<res protocolInfo="http-get:*:video/mpeg:*" duration="{dur}" size="{size}">{url}</res>'
            f'<upnp:class>{cls}</upnp:class></item>')


class FakeCD:
    def __init__(self, tree):
        self.tree = tree  # oid -> (containers[(id,title)], items[str])
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"])).decode()
                oid = html.unescape(re.search(r"<ObjectID>(.*?)</ObjectID>", body).group(1))
                start = int(re.search(r"<StartingIndex>(\d+)", body).group(1))
                count = int(re.search(r"<RequestedCount>(\d+)", body).group(1))
                conts, items = outer.tree.get(oid, ([], []))
                entries = [f'<container id="{c}" childCount="1"><dc:title>{t}</dc:title></container>'
                           for c, t in conts] + items
                page = entries[start:start + min(count, 2)]  # Seiten zu 2 erzwingen
                didl = "<DIDL-Lite>" + "".join(page) + "</DIDL-Lite>"
                xml = (f"<s:Envelope><s:Body><u:BrowseResponse><Result>{html.escape(didl)}</Result>"
                       f"<NumberReturned>{len(page)}</NumberReturned><TotalMatches>{len(entries)}</TotalMatches>"
                       "</u:BrowseResponse></s:Body></s:Envelope>").encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(xml)))
                self.end_headers()
                self.wfile.write(xml)

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.port = self.srv.server_address[1]

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


class MediaTest(unittest.TestCase):
    def test_parse_didl(self):
        didl = ('<DIDL-Lite><container id="3$1"><dc:title>Ordner &amp; Co</dc:title></container>'
                + item("i1", "Tatort: Ende", "2026-11-30T00:48:00", "http://x/a.ts") + "</DIDL-Lite>")
        conts, items = parse_didl(didl)
        self.assertEqual(conts, [{"id": "3$1", "title": "Ordner & Co"}])
        it = items[0]
        self.assertEqual((it["title"], it["channel"], it["duration"], it["size"], it["url"]),
                         ("Tatort: Ende", "Das Erste HD", "0:45:10.000", 1500000000, "http://x/a.ts"))

    def test_recordings_recursive_paged_sorted(self):
        tree = {
            "3$536871012": ([("3$536871012$a", "Serie")],
                            [item("r1", "12 Alt", "2026-11-01T20:15:00", "http://x/1.ts"),
                             item("r2", "Neu", "2026-11-30T00:48:00", "http://x/2.ts"),
                             item("m1", "Radio", "2026-11-29T10:00:00", "http://x/3.ts", cls="object.item.audioItem")]),
            "3$536871012$a": ([], [item("r3", "Folge 1", "2026-11-15T21:00:00", "http://x/4.ts")]),
        }
        cd = FakeCD(tree)
        try:
            r = MediaLibrary("127.0.0.1", port=cd.port).recordings()
        finally:
            cd.close()
        self.assertIsNone(r["error"])
        self.assertEqual([i["title"] for i in r["items"]], ["Neu", "Folge 1", "Alt"])
        self.assertEqual(r["items"][2]["nr"], 12, "Archivnummer vom Titel abgetrennt")

    def test_fallback_to_all_videos_and_empty(self):
        cd = FakeCD({"3$536870962": ([], [item("v1", "Video", "2026-11-30T01:00:00", "http://x/v.ts")])})
        try:
            r = MediaLibrary("127.0.0.1", port=cd.port).recordings()
            self.assertEqual([i["title"] for i in r["items"]], ["Video"])
        finally:
            cd.close()
        cd = FakeCD({})
        try:
            self.assertEqual(MediaLibrary("127.0.0.1", port=cd.port).recordings()["items"], [])
        finally:
            cd.close()

    def test_unreachable_reports_error(self):
        r = MediaLibrary("127.0.0.1", port=9, timeout=1).recordings()
        self.assertEqual(r["items"], [])
        self.assertTrue(r["error"])


if __name__ == "__main__":
    unittest.main()
