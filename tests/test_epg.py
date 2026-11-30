import os
import unittest

from helpers import sample_xmltv

from tb.epg import EPG, parse_time, parse_xmltv

DATA_CACHE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "epg.xml.gz")


class ParseTime(unittest.TestCase):
    def test_utc(self):
        self.assertEqual(parse_time("20261129030000 +0000"), 1795921200)

    def test_offsets(self):
        utc = parse_time("20261129030000 +0000")
        self.assertEqual(parse_time("20261129040000 +0100"), utc)
        self.assertEqual(parse_time("20261128220000 -0500"), utc)

    def test_without_offset_is_utc(self):
        self.assertEqual(parse_time("20261129030000"), 1795921200)


class ParseXmltv(unittest.TestCase):
    def test_plain_with_bom(self):
        data, base = sample_xmltv()
        chans, progs = parse_xmltv(data)
        self.assertEqual([c["name"] for c in chans], ["Das Erste", "ZDF"])
        self.assertEqual(len(progs["Das.Erste.de"]), 6)
        # defekter Eintrag wird uebersprungen
        self.assertEqual(len(progs["ZDF.de"]), 6)
        p = progs["Das.Erste.de"][3]
        self.assertEqual(p["start"], base + 3600)
        self.assertEqual(p["title"], "Tagesschau")
        self.assertEqual(p["desc"], "Zeile eins.\nZeile zwei & \"mehr\".")
        self.assertEqual(p["icon"], "http://example.invalid/1.jpg")

    def test_gzip_and_timezone(self):
        data, base = sample_xmltv(gz=True)
        _, progs = parse_xmltv(data)
        # ZDF ist in +0100 notiert, muss aber dieselben UTC-Zeiten ergeben
        self.assertEqual([p["start"] for p in progs["ZDF.de"]],
                         [p["start"] for p in progs["Das.Erste.de"]])
        self.assertEqual(progs["ZDF.de"][0]["start"], base - 7200)


class Queries(unittest.TestCase):
    def setUp(self):
        self.epg = EPG()
        data, self.base = sample_xmltv()
        self.epg.load_bytes(data, "test")

    def test_range_includes_running_programme(self):
        r = self.epg.range(self.base + 1800, self.base + 1801, ["Das.Erste.de"])
        self.assertEqual([p["start"] for p in r["Das.Erste.de"]], [self.base])

    def test_range_boundaries(self):
        r = self.epg.range(self.base, self.base + 7200)
        self.assertEqual(len(r["Das.Erste.de"]), 2)
        self.assertNotIn("desc", r["Das.Erste.de"][0])  # Raster ohne Beschreibung

    def test_range_unknown_channel(self):
        self.assertEqual(self.epg.range(self.base, self.base + 3600, ["gibtsnicht"]), {})

    def test_get_and_at(self):
        p = self.epg.get("Das.Erste.de", self.base + 3600)
        self.assertEqual(p["title"], "Tagesschau")
        self.assertEqual(p["ch_name"], "Das Erste")
        self.assertIsNone(self.epg.get("Das.Erste.de", self.base + 1))
        self.assertEqual(self.epg.at("ZDF.de", self.base + 10)["start"], self.base)

    def test_search_future_only(self):
        hits = self.epg.search("tagesschau", frm=self.base)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["ch_name"], "Das Erste")
        self.assertEqual(self.epg.search("tagesschau", frm=self.base + 3 * 3600), [])
        self.assertEqual(self.epg.search("  "), [])

    def test_info(self):
        i = self.epg.info()
        self.assertEqual((i["channels"], i["programmes"]), (2, 12))
        self.assertEqual(i["from"], self.base - 7200)

    def test_failed_refresh_keeps_old_data(self):
        res = self.epg.refresh("http://127.0.0.1:9/nichts.xml", timeout=2)
        self.assertIsNone(res)
        self.assertTrue(self.epg.error)
        self.assertEqual(self.epg.info()["programmes"], 12)


@unittest.skipUnless(os.path.exists(DATA_CACHE), "kein echter EPG-Zwischenspeicher vorhanden")
class RealSource(unittest.TestCase):
    def test_real_file_parses(self):
        epg = EPG()
        n_ch, n_p = epg.load_file(DATA_CACHE)
        self.assertGreater(n_ch, 50)
        self.assertGreater(n_p, 1000)
        self.assertIn("Das.Erste.de", epg.channel_ids())


if __name__ == "__main__":
    unittest.main()
