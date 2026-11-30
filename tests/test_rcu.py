"""Fernbedienung gegen einen simulierten Receiver (UDP) und Zeitsteuerung mit vorspulbarer Uhr."""
import os
import socket
import tempfile
import threading
import unittest

import helpers  # noqa: F401

from tb.hub import Hub
from tb.rcu import KEYS, RcuError, RemoteControl
from tb.scheduler import Scheduler
from tb.store import AUFNAHME, BEENDET, FEHLER, VERPASST, Store


class FakeReceiver:
    """Antwortet wie der echte ISIO S2 (beobachtet 30.11.2026)."""

    def __init__(self, pin="0000"):
        self.pin = pin
        self.received = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self._stop = False
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while not self._stop:
            try:
                data, addr = self.sock.recvfrom(65535)
            except OSError:
                return
            msg = data.rstrip(b"\x00").decode()
            self.received.append((msg, data.endswith(b"\x00")))
            if msg.startswith("<deviceInformationRequest"):
                reply = '<deviceInformationResponse name="Digit ISIO S2" serial="x"></deviceInformationResponse>'
            elif msg.startswith("<authenticationRequest"):
                ok = f'pin="{self.pin}"' in msg
                reply = f'<authenticationResponse result="{"SUCCESS" if ok else "FAILED"}" />'
            else:
                reply = msg  # Echo wie das Original
            self.sock.sendto(reply.encode() + b"\x00", addr)

    def close(self):
        self._stop = True
        self.sock.close()

    def buttons(self, expect=0, timeout=2.0):
        import time
        end = time.time() + timeout
        while True:
            b = [m for m, _ in self.received if m.startswith("<rcuButtonRequest")]
            if len(b) >= expect or time.time() > end:
                return b
            time.sleep(0.01)


def rc_for(fake, pin="0000"):
    return RemoteControl("127.0.0.1", pin=pin, port=fake.port, timeout=0.5, press_gap=0, digit_gap=0)


class RemoteControlTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeReceiver()

    def tearDown(self):
        self.fake.close()

    def test_key_codes_match_app_enum(self):
        self.assertEqual((KEYS["0"], KEYS["9"], KEYS["MUTE"], KEYS["BACK"], KEYS["INFO"]), (0, 9, 12, 20, 29))
        self.assertEqual((KEYS["MENU"], KEYS["OK"], KEYS["REC"], KEYS["STOP"], KEYS["TIMER"]), (32, 36, 43, 50, 67))
        self.assertEqual(KEYS["POWER"], 11)
        self.assertEqual(len(KEYS), 69)

    def test_info(self):
        self.assertIn('name="Digit ISIO S2"', rc_for(self.fake).info())

    def test_press_sends_auth_then_pressed_released_with_nul(self):
        rc_for(self.fake).press("REC")
        buttons = self.fake.buttons(expect=2)
        msgs = self.fake.received
        self.assertEqual(msgs[0], ('<authenticationRequest pin="0000" />', True))
        self.assertEqual(buttons, ['<rcuButtonRequest code="43" state="pressed" />',
                                               '<rcuButtonRequest code="43" state="released" />'])
        self.assertTrue(all(nul for _, nul in msgs))

    def test_switch_channel_digits_then_ok(self):
        rc_for(self.fake).switch_channel(12)
        codes = [b.split('"')[1] for b in self.fake.buttons(expect=6) if "pressed" in b]
        self.assertEqual(codes, ["1", "2", "36"])

    def test_wrong_pin(self):
        with self.assertRaises(RcuError):
            rc_for(self.fake, pin="1234").press("OK")
        self.assertEqual(self.fake.buttons(), [])

    def test_no_receiver(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        rc = RemoteControl("127.0.0.1", port=port, timeout=0.3)
        with self.assertRaises(RcuError):
            rc.press("OK")

    def test_bad_input(self):
        rc = rc_for(self.fake)
        for bad in ("XYZ", 99, -1):
            with self.subTest(bad=bad), self.assertRaises(RcuError):
                rc.press(bad)
        for bad in ("abc", 0, 10000):
            with self.subTest(bad=bad), self.assertRaises(RcuError):
                rc.switch_channel(bad)


class PowerTest(unittest.TestCase):
    """Lautstaerke-Probe: Im Standby bleibt die DLNA-Lautstaerke stehen, an folgt sie VOL-Tasten."""

    def _rc(self, on_seq, volume=20, mute="0"):
        rc = RemoteControl("127.0.0.1")
        state = {"vol": volume, "mute": mute, "on": list(on_seq)}
        rc.pressed = []

        def is_on():
            return state["on"][0] if len(state["on"]) == 1 else state["on"].pop(0)

        def press(*keys):
            rc.pressed.extend(keys)
            on = state["on"][0]
            for k in keys:
                if k in ("VOL_UP", "VOL_DOWN") and on:
                    state["vol"] += 2 if k == "VOL_UP" else -2
                    state["mute"] = "0"
                if k == "MUTE" and on:
                    state["mute"] = "1"

        rc.press = press
        rc.switch_channel = lambda n: rc.pressed.append(f"PLATZ{n}")
        rc.get_volume = lambda: state["vol"]
        rc.get_mute = lambda: state["mute"]
        rc._is_on = is_on
        rc.state = state
        return rc

    def test_parse_tag(self):
        from tb.rcu import parse_tag
        self.assertEqual(parse_tag("<CurrentVolume>20</CurrentVolume>", "CurrentVolume"), "20")
        self.assertIsNone(parse_tag("kaputt", "CurrentVolume"))

    def test_probe_on_restores_volume(self):
        rc = self._rc([True])
        self.assertEqual(rc.power_state(sleep=lambda s: None), "an")
        self.assertEqual(rc.pressed, ["VOL_DOWN", "VOL_UP"])
        self.assertEqual(rc.state["vol"], 20)

    def test_probe_on_restores_mute(self):
        rc = self._rc([True], mute="1")
        self.assertEqual(rc.power_state(sleep=lambda s: None), "an")
        self.assertEqual(rc.pressed[-1], "MUTE")
        self.assertEqual(rc.state["mute"], "1")

    def test_probe_volume_zero_uses_up(self):
        rc = self._rc([True], volume=0)
        self.assertEqual(rc.power_state(sleep=lambda s: None), "an")
        self.assertEqual(rc.pressed, ["VOL_UP", "VOL_DOWN"])

    def test_probe_standby(self):
        rc = self._rc([False])
        self.assertEqual(rc.power_state(sleep=lambda s: None), "standby")
        self.assertEqual(rc.pressed, ["VOL_DOWN"])

    def test_probe_unreachable(self):
        rc = self._rc([True])
        rc.get_volume = lambda: None
        self.assertIsNone(rc.power_state(sleep=lambda s: None))

    def test_ensure_on_when_on_does_nothing_but_probe(self):
        rc = self._rc([True])
        self.assertFalse(rc.ensure_on(5, sleep=lambda s: None))
        self.assertNotIn("POWER", rc.pressed)
        self.assertNotIn("PLATZ5", rc.pressed)

    def test_ensure_on_wakes_with_channel_digits(self):
        rc = self._rc([False])
        orig = rc.switch_channel
        def wake(n):
            orig(n)
            rc.state["on"] = [True]
        rc.switch_channel = wake
        slept = []
        self.assertTrue(rc.ensure_on(5, sleep=slept.append, settle=10, poll=5))
        self.assertIn("PLATZ5", rc.pressed)
        self.assertNotIn("POWER", rc.pressed, "zum Einschalten nie POWER (Umschalter!)")
        self.assertEqual(slept[-1], 10)

    def test_ensure_on_unknown_never_presses(self):
        rc = self._rc([True])
        rc.get_volume = lambda: None
        with self.assertRaises(RcuError):
            rc.ensure_on(5, sleep=lambda s: None)
        self.assertEqual(rc.pressed, [])

    def test_ensure_on_timeout(self):
        rc = self._rc([False])
        t = [0.0]
        with self.assertRaises(RcuError):
            rc.ensure_on(5, sleep=lambda s: t.__setitem__(0, t[0] + s), clock=lambda: t[0], boot_timeout=10)

    def test_ensure_standby(self):
        rc = self._rc([True])
        self.assertTrue(rc.ensure_standby(sleep=lambda s: None))
        self.assertEqual(rc.pressed[-1], "POWER")
        rc2 = self._rc([False])
        self.assertFalse(rc2.ensure_standby(sleep=lambda s: None))
        self.assertNotIn("POWER", rc2.pressed)


class FakeRcu:
    def __init__(self, fail=False, power="an"):
        self.calls = []
        self.fail = fail
        self.power = power

    def power_state(self):
        return self.power

    def ensure_on(self, slot, **kw):
        if self.fail:
            raise RcuError("Receiver antwortet nicht")
        if self.power == "standby":
            self.calls.append(("wake", slot))
            self.power = "an"
            return True
        return False

    def ensure_standby(self):
        if self.power == "an":
            self.calls.append(("press", "POWER"))
            self.power = "standby"
            return True
        return False

    def switch_channel(self, n):
        if self.fail:
            raise RcuError("Receiver antwortet nicht")
        self.calls.append(("channel", n))

    def press(self, *keys):
        if self.fail:
            raise RcuError("Receiver antwortet nicht")
        self.calls.append(("press",) + keys)


class SchedulerTest(unittest.TestCase):
    T0 = 1_800_000_000

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(os.path.join(self.tmp.name, "z.json"))
        self.hub = Hub()
        self.rcu = FakeRcu()
        self.clock = [self.T0]
        self.sched = Scheduler(self.store, self.rcu, self.hub, now=lambda: self.clock[0], switch_wait=0,
                               dialog_wait=0)
        self.sched_rcu_reset = lambda r: setattr(self.sched, "rcu", r)

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, cid="ZDF.de", start=600, stop=3600, pre=5, post=10):
        return self.store.add(cid, cid, self.T0 + start, self.T0 + stop, "Krimi", pre, post, now=self.T0)

    def state(self, t):
        return self.store.get(t["id"])["state"]

    def test_full_cycle(self):
        self.store.set_slot("ZDF.de", 2)
        t = self.add()
        self.clock[0] = self.T0 + 600 - 5 * 60 - 1   # 1 s vor Vorlauf (Receiver ist an -> nichts druecken)
        self.sched.tick()
        self.assertEqual(self.rcu.calls, [])
        self.assertTrue(self.store.get(t["id"])["woken"])
        self.clock[0] += 2                             # Vorlauf erreicht
        self.sched.tick()
        self.assertEqual(self.rcu.calls, [("channel", 2), ("press", "REC")])
        self.assertEqual(self.state(t), AUFNAHME)
        self.sched.tick()                              # nicht doppelt starten
        self.assertEqual(len(self.rcu.calls), 2)
        self.clock[0] = self.T0 + 3600 + 10 * 60       # Ende + Nachlauf
        self.sched.tick()
        # STOP oeffnet die Abfrage verwerfen/speichern, OK speichert
        self.assertEqual(self.rcu.calls[-2:], [("press", "STOP"), ("press", "OK")])
        self.assertEqual(self.state(t), BEENDET)

    def test_standby_wake_early_and_restore(self):
        self.rcu.power = "standby"
        self.store.set_slot("ZDF.de", 2)
        t = self.add()
        self.clock[0] = self.T0 + 600 - 5 * 60 - 120  # 2 min vor Start: einschalten
        self.sched.tick()
        self.assertEqual(self.rcu.calls, [("wake", 2)])
        self.assertTrue(self.store.get(t["id"])["was_off"])
        self.clock[0] = self.T0 + 600 - 5 * 60       # Start: schon an -> kein zweites POWER
        self.sched.tick()
        self.assertEqual(self.rcu.calls[1:], [("channel", 2), ("press", "REC")])
        self.clock[0] = self.T0 + 3600 + 600
        self.sched.tick()
        self.assertEqual(self.rcu.calls[-3:], [("press", "STOP"), ("press", "OK"), ("press", "POWER")])
        self.assertEqual(self.rcu.power, "standby")
        self.assertIn("Standby", self.store.get(t["id"])["note"])

    def test_receiver_on_stays_on(self):
        self.store.set_slot("ZDF.de", 2)
        t = self.add()
        self.clock[0] = self.T0 + 600 - 5 * 60
        self.sched.tick()
        self.clock[0] = self.T0 + 3600 + 600
        self.sched.tick()
        self.assertNotIn(("press", "POWER"), self.rcu.calls)
        self.assertEqual(self.rcu.power, "an")

    def test_no_standby_if_next_recording_soon(self):
        self.rcu.power = "standby"
        self.store.set_slot("ZDF.de", 2)
        a = self.add(start=600, stop=1200, pre=0, post=0)
        self.add(start=1500, stop=2400, pre=0, post=0)
        self.clock[0] = self.T0 + 600
        self.sched.tick()
        self.clock[0] = self.T0 + 1200
        self.sched.tick()
        self.assertEqual(self.store.get(a["id"])["state"], BEENDET)
        self.assertEqual(self.rcu.power, "an", "naechste Aufnahme in 5 min -> anlassen")

    def test_missing_slot(self):
        t = self.add()
        self.clock[0] = self.T0 + 600
        self.sched.tick()
        self.assertEqual(self.rcu.calls, [])
        self.assertEqual(self.state(t), FEHLER)
        self.assertIn("Programmplatz", self.store.get(t["id"])["note"])

    def test_receiver_unreachable(self):
        self.store.set_slot("ZDF.de", 2)
        self.sched.rcu = FakeRcu(fail=True)
        t = self.add()
        self.clock[0] = self.T0 + 600
        self.sched.tick()
        self.assertEqual(self.state(t), FEHLER)

    def test_overlap_second_not_started(self):
        self.store.set_slot("ZDF.de", 2)
        self.store.set_slot("RTL.de", 3)
        a = self.add()
        b = self.add(cid="RTL.de", start=1200, stop=2400, pre=0, post=0)
        self.clock[0] = self.T0 + 600
        self.sched.tick()
        self.clock[0] = self.T0 + 1200
        self.sched.tick()
        self.assertEqual(self.state(a), AUFNAHME)
        self.assertEqual(self.state(b), FEHLER)
        self.assertEqual([c for c in self.rcu.calls if c[0] == "channel"], [("channel", 2)])

    def test_late_start_within_grace_and_missed(self):
        self.store.set_slot("ZDF.de", 2)
        t = self.add()
        self.clock[0] = self.T0 + 600 + 60               # Server kam 6 min nach Vorlaufbeginn
        self.sched.tick()
        self.assertEqual(self.state(t), AUFNAHME)
        u = self.add(start=7200, stop=9000, pre=0, post=0)
        self.clock[0] = self.T0 + 9500                   # komplett verpasst
        self.sched.tick()
        self.assertEqual(self.state(u), VERPASST)


if __name__ == "__main__":
    unittest.main()
