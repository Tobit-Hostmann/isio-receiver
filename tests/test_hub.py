import threading
import time
import unittest

import helpers  # noqa: F401

from tb import protocol
from tb.hub import Hub


class HubTest(unittest.TestCase):
    def test_wait_times_out(self):
        h = Hub()
        t0 = time.time()
        self.assertIsNone(h.wait_command("d", 0.2))
        self.assertGreaterEqual(time.time() - t0, 0.19)

    def test_enqueue_wakes_waiter(self):
        h = Hub()
        got = {}
        th = threading.Thread(target=lambda: got.setdefault("c", h.wait_command("d", 5)))
        th.start()
        time.sleep(0.1)
        h.enqueue("d", "<x/>", note="n")
        th.join(2)
        self.assertEqual(got["c"], (b"<x/>", "text/xml", "n"))

    def test_queues_are_per_device(self):
        h = Hub()
        h.enqueue("a", b"1")
        self.assertIsNone(h.wait_command("b", 0.05))
        self.assertEqual(h.queued("a"), 1)

    def test_online_offline(self):
        h = Hub(offline_after=0.2)
        h.seen("d", "ISIO", "1.2.3.4")
        self.assertTrue(h.devices()[0]["online"])
        time.sleep(0.25)
        self.assertFalse(h.devices()[0]["online"])
        h.seen("d")
        self.assertTrue(h.devices()[0]["online"])
        self.assertEqual(h.devices()[0]["dev_name"], "ISIO")  # leerer Name ueberschreibt nicht
        msgs = [e["msg"] for e in h.events()]
        self.assertTrue(any("ersten Mal" in m for m in msgs))
        self.assertTrue(any("wieder da" in m for m in msgs))

    def test_primary_is_most_recent(self):
        h = Hub()
        self.assertEqual(h.primary_dev_id("default"), "default")
        h.seen("a")
        time.sleep(0.01)
        h.seen("b")
        self.assertEqual(h.primary_dev_id("default"), "b")

    def test_event_ring_and_hook(self):
        h = Hub(max_events=3)
        seen = []
        h.on_event = seen.append
        for i in range(5):
            h.event("k", str(i))
        self.assertEqual([e["msg"] for e in h.events()], ["2", "3", "4"])
        self.assertEqual([e["msg"] for e in h.events(since=4)], ["4"])
        self.assertEqual(len(seen), 5)

    def test_broken_hook_does_not_break_events(self):
        h = Hub()
        h.on_event = lambda ev: 1 / 0
        h.event("k", "x")
        self.assertEqual(len(h.events()), 1)


class ProtocolTest(unittest.TestCase):
    def test_unknown_protocol_sends_nothing(self):
        self.assertFalse(protocol.KNOWN)
        self.assertIsNone(protocol.build_record_command({"id": "x"}))



class RecordRequestTest(unittest.TestCase):
    def test_tsd_time_and_req6(self):
        self.assertEqual(protocol.to_tsd(946684800 + 60), 60)
        self.assertEqual(protocol.from_tsd(60), 946684860)
        r = protocol.record_request(946684800 + 3600, 946684800 + 7200, ch_id=12, l_id=4, pre_min=5, post_min=10)
        self.assertEqual(r, "req_6.xml?req_id=6&start=3600&stop=7200&e_id=-1&r_id=0&ch_id=12&l_id=4"
                            "&preroll=5&postroll=10&type_id=6&pr=0&monit=0&title=a")


if __name__ == "__main__":
    unittest.main()
