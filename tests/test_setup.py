"""Einstellungen, Geraetesuche und automatische Programmplaetze."""
import json
import os
import socket
import tempfile
import threading
import unittest

from helpers import sample_xmltv

from tb import config
from tb.channels import match, receiver_channel_names
from tb.epg import EPG
from tb.hub import Hub
from tb.media import MediaLibrary
from tb.rcu import discover
from tb.store import Store
from tb.web import App
from test_media import FakeCD, item


class ConfigTest(unittest.TestCase):
    def test_defaults_without_file(self):
        cfg = config.load("/nicht/vorhanden.json")
        self.assertEqual(cfg["receiver_ip"], "")
        self.assertEqual(cfg["rcu_pin"], "0000")
        self.assertFalse(cfg["cloud_gateway"]["enabled"])
        self.assertEqual(cfg["home_assistant"]["url"], "")

    def test_partial_file_is_merged(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.json")
            with open(p, "w") as f:
                json.dump({"receiver_ip": "10.0.0.5", "home_assistant": {"url": "http://ha:8123"}}, f)
            cfg = config.load(p)
        self.assertEqual(cfg["receiver_ip"], "10.0.0.5")
        self.assertEqual(cfg["home_assistant"]["url"], "http://ha:8123")
        self.assertEqual(cfg["home_assistant"]["threshold_watts"], 8.5, "Rest bleibt Standard")

    def test_save_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "sub", "config.json")
            cfg = config.load(p)
            cfg["receiver_ip"] = "10.0.0.9"
            config.save(cfg, p)
            self.assertEqual(config.load(p)["receiver_ip"], "10.0.0.9")

    def test_example_config_is_valid(self):
        with open(os.path.join(config.SERVER_DIR, "config.example.json")) as f:
            self.assertIn("receiver_ip", json.load(f))


class DiscoverTest(unittest.TestCase):
    def test_finds_fake_receiver(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        srv.bind(("127.0.0.1", 0))
        port = srv.getsockname()[1]

        def answer():
            data, addr = srv.recvfrom(1000)
            if b"deviceInformationRequest" in data:
                srv.sendto(b'<deviceInformationResponse name="Digit ISIO S2" softwareVer="2.64" '
                           b'serial="00a1b2c3d4e5f607"></deviceInformationResponse>\x00', addr)

        threading.Thread(target=answer, daemon=True).start()
        try:
            found = discover(timeout=1, port=port, targets=("127.0.0.1",))
        finally:
            srv.close()
        self.assertEqual(found, [{"ip": "127.0.0.1", "name": "Digit ISIO S2", "serial": "00a1b2c3d4e5f607",
                                  "software": "2.64"}])

    def test_nothing_found(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        self.assertEqual(discover(timeout=0.5, port=port, targets=("127.0.0.1",)), [])


EPG_CHANNELS = [{"id": "Das.Erste.de", "name": "Das Erste"}, {"id": "ZDF.de", "name": "ZDF"},
                {"id": "ARTE.de", "name": "ARTE"}, {"id": "NDR.de", "name": "NDR"},
                {"id": "123.tv.de", "name": "123.tv"}]


class ChannelMatchTest(unittest.TestCase):
    def test_match_names_aliases_and_duplicates(self):
        names = ["Das Erste HD", "ZDF HD", "Regional TV", "arte HD", "NDR FS HD", "ARTE"]
        slots, missing = match(names, EPG_CHANNELS)
        self.assertEqual(slots, {"Das.Erste.de": 1, "ZDF.de": 2, "ARTE.de": 4, "NDR.de": 5})
        self.assertEqual(missing, [(3, "Regional TV")])

    def test_receiver_list_paged_and_names_with_digits(self):
        tv = [item(f"t{i}", n, "", f"http://x/{i}.ts", cls="object.item.videoItem.videoBroadcast")
              for i, n in enumerate(["Das Erste HD", "ZDF HD", "123 tv"])]
        cd = FakeCD({"3$536870992": ([], tv)})
        try:
            names = receiver_channel_names(MediaLibrary("127.0.0.1", port=cd.port))
        finally:
            cd.close()
        self.assertEqual(names, ["Das Erste HD", "ZDF HD", "123 tv"], "Ziffern am Namensanfang bleiben erhalten")

    def test_import_slots_endpoint_logic(self):
        tv = [item(f"t{i}", n, "", f"http://x/{i}.ts", cls="object.item.videoItem.videoBroadcast")
              for i, n in enumerate(["ZDF HD", "Das Erste HD", "Unbekannt"])]
        cd = FakeCD({"3$536870992": ([], tv)})
        tmp = tempfile.TemporaryDirectory()
        try:
            epg = EPG()
            epg.load_bytes(sample_xmltv()[0], "t")
            store = Store(os.path.join(tmp.name, "z.json"))
            app = App(Hub(), epg, store, config.STATIC_DIR, "", media=MediaLibrary("127.0.0.1", port=cd.port))
            r = app.import_slots(set_favorites=True)
        finally:
            cd.close()
        self.assertEqual((r["matched"], r["missing"]), (2, 1))
        self.assertEqual(store.slots(), {"ZDF.de": 1, "Das.Erste.de": 2})
        self.assertEqual(store.favorites(), ["ZDF.de", "Das.Erste.de"])
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
