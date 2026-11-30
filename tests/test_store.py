import json
import os
import tempfile
import unittest

import helpers  # noqa: F401

from tb.store import LOKAL, Store, ValidationError, phase

NOW = 1_800_000_000


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "sub", "zustand.json")
        self.s = Store(self.path, ["A", "B"])

    def tearDown(self):
        self.dir.cleanup()

    def add(self, **kw):
        args = dict(channel_id="ZDF.de", channel_name="ZDF", start=NOW + 3600, stop=NOW + 7200,
                    title="Krimi", pre=5, post=10, now=NOW)
        args.update(kw)
        return self.s.add(**args)

    def test_add_and_persist(self):
        t = self.add()
        self.assertEqual(t["state"], LOKAL)
        self.assertEqual(t["conflicts"], [])
        again = Store(self.path)
        self.assertEqual([x["id"] for x in again.timers()], [t["id"]])
        self.assertEqual(again.favorites(), ["A", "B"])

    def test_validation(self):
        bad = [
            dict(stop=NOW + 3600),                 # Ende = Beginn
            dict(stop=NOW + 3600 + 13 * 3600),     # zu lang
            dict(pre=-1), dict(post=500),
            dict(start=NOW - 7200, stop=NOW - 3600, post=0),  # vorbei
            dict(channel_id=""),
            dict(start="abc"),
        ]
        for kw in bad:
            with self.subTest(kw=kw), self.assertRaises(ValidationError):
                self.add(**kw)
        self.assertEqual(self.s.timers(), [])

    def test_running_programme_allowed(self):
        t = self.add(start=NOW - 600, stop=NOW + 600)
        self.assertEqual(t["title"], "Krimi")

    def test_duplicate_rejected(self):
        self.add()
        with self.assertRaises(ValidationError):
            self.add()

    def test_conflict_reported_with_padding(self):
        a = self.add()
        # beginnt 5 min nach Ende von a -> wegen 10 min Nachlauf trotzdem Konflikt
        b = self.add(channel_id="RTL.de", start=NOW + 7500, stop=NOW + 9000, pre=0, post=0)
        self.assertEqual(b["conflicts"], [a["id"]])
        c = self.add(channel_id="VOX.de", start=NOW + 9000, stop=NOW + 9600, pre=0, post=0)
        self.assertEqual(c["conflicts"], [])

    def test_simultaneous_other_channel_rejected(self):
        self.add()                                            # ZDF 1:00-2:00
        with self.assertRaises(ValidationError) as cm:        # RTL 1:30-2:30 -> gleichzeitig
            self.add(channel_id="RTL.de", channel_name="RTL", start=NOW + 5400, stop=NOW + 9000)
        self.assertIn("nur eine Sendung", str(cm.exception))
        # gleicher Sender ueberlappend ist erlaubt (laeuft durch), direkt anschliessend auch
        self.add(start=NOW + 5400, stop=NOW + 9000)
        self.add(channel_id="RTL.de", start=NOW + 9000, stop=NOW + 9600)
        # erledigte Aufnahmen blockieren nicht
        t = self.add(channel_id="VOX.de", start=NOW + 20000, stop=NOW + 21000)
        self.s.update_state(t["id"], "beendet")
        self.add(channel_id="SAT1.de", start=NOW + 20000, stop=NOW + 21000)

    def test_delete_and_state(self):
        t = self.add()
        self.assertEqual(self.s.update_state(t["id"], "gesendet")["state"], "gesendet")
        self.assertTrue(self.s.delete(t["id"]))
        self.assertFalse(self.s.delete(t["id"]))
        self.assertIsNone(self.s.update_state(t["id"], "x"))

    def test_phase(self):
        t = {"start": 100, "stop": 200, "pre": 1, "post": 1}
        self.assertEqual(phase(t, 39), "geplant")
        self.assertEqual(phase(t, 40), "laeuft")
        self.assertEqual(phase(t, 259), "laeuft")
        self.assertEqual(phase(t, 260), "vorbei")

    def test_favorites(self):
        self.assertEqual(self.s.set_favorites(["X", "Y", "X"]), ["X", "Y"])
        with open(self.path) as f:
            self.assertEqual(json.load(f)["favorites"], ["X", "Y"])
        with self.assertRaises(ValidationError):
            self.s.set_favorites("X")
        with self.assertRaises(ValidationError):
            self.s.set_favorites([1])


if __name__ == "__main__":
    unittest.main()
