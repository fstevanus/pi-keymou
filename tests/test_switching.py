"""Exercise switching without Linux input devices or a Bluetooth controller."""
import importlib
import queue
import sys
import threading
import types
import unittest
from unittest.mock import Mock, patch

from keymou.hid import Keyboard, Mouse


class SwitchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        codes = types.SimpleNamespace(EV_SYN=0, SYN_DROPPED=3, EV_KEY=1, EV_REL=2,
            KEY_LEFTCTRL=29, KEY_RIGHTCTRL=97, KEY_LEFTALT=56, KEY_RIGHTALT=100,
            KEY_F1=59, KEY_F10=68, KEY_ESC=1, BTN_MOUSE=272,
            REL_X=0, REL_Y=1, REL_WHEEL=8)
        evdev = types.ModuleType('evdev')
        evdev.ecodes = codes
        evdev.InputDevice = Mock()
        evdev.list_devices = Mock()
        bluetooth = types.ModuleType('keymou.bluetooth')
        bluetooth.Bluetooth = Mock()
        with patch.dict(sys.modules, {'evdev': evdev, 'keymou.bluetooth': bluetooth}):
            cls.app = importlib.import_module('keymou.app')

    def setUp(self):
        self.bridge = self.app.Bridge.__new__(self.app.Bridge)
        b = self.bridge
        b.config = {'hosts': [{'address': 'one'}, {'address': 'two'}]}
        b.bluetooth = Mock()
        b.keyboard, b.mouse = Keyboard(), Mouse()
        b.lock = threading.RLock()
        b.pressed, b.suppressed = set(), set()
        b.paused = b.switching = False
        b.requests = queue.Queue(maxsize=1)

    def key(self, code, value=1):
        self.bridge.event(types.SimpleNamespace(type=1, code=code, value=value))

    def test_switch_chord_consumes_function_key(self):
        self.key(29)
        self.key(56)
        before = self.bridge.bluetooth.send.call_count
        self.key(60)  # F2
        self.assertEqual(self.bridge.requests.get_nowait(), 1)
        self.key(60, 0)
        self.assertEqual(self.bridge.bluetooth.send.call_count, before)

    def test_pause_releases_and_suppresses_held_keys(self):
        self.key(30)  # A
        self.key(29)
        self.key(56)
        self.key(1)  # Escape
        self.assertTrue(self.bridge.paused)
        reports = [c.args[0] for c in self.bridge.bluetooth.send.call_args_list]
        self.assertIn(Keyboard().release_all(), reports)
        self.assertIn(Mouse().release_all(), reports)
        before = len(reports)
        self.key(48)  # B while paused
        self.key(48, 0)
        self.assertEqual(self.bridge.bluetooth.send.call_count, before)

    def test_mouse_batch_combines_axes_without_delaying_clicks(self):
        def event(kind, code, value):
            return types.SimpleNamespace(type=kind, code=code, value=value)
        self.bridge.event_batch([
            event(2, 0, 12), event(2, 1, -4), event(0, 0, 0),
            event(2, 0, 3), event(1, 272, 1), event(2, 1, 2),
        ])
        reports = [c.args[0] for c in self.bridge.bluetooth.send.call_args_list]
        self.assertEqual(reports, [bytes([161, 2, 0, 15, 252, 0]),
                                   bytes([161, 2, 1, 0, 0, 0]),
                                   bytes([161, 2, 1, 0, 2, 0])])

    def test_paused_mouse_batch_is_discarded(self):
        self.bridge.paused = True
        self.bridge.event_batch([types.SimpleNamespace(type=2, code=0, value=10)])
        self.bridge.bluetooth.send.assert_not_called()

    def test_pairing_saves_new_host_and_queues_selection(self):
        self.bridge.config_path = None
        self.bridge.paired({'name': 'Laptop', 'address': 'AA:BB:CC:DD:EE:FF'})
        self.assertEqual(self.bridge.config['hosts'][2]['name'], 'Laptop')
        self.assertEqual(self.bridge.requests.get_nowait(), 2)
        self.bridge.paired({'name': 'Renamed', 'address': 'AA:BB:CC:DD:EE:FF'})
        self.assertEqual(len(self.bridge.config['hosts']), 3)
        self.assertEqual(self.bridge.config['hosts'][2]['name'], 'Renamed')

    def test_dashboard_token_optional(self):
        handler = self.app.Handler.__new__(self.app.Handler)
        handler.headers = {}
        handler.token = ''
        self.assertTrue(handler.authorized())
        handler.token = 'private-token'
        self.assertFalse(handler.authorized())
        handler.headers['Authorization'] = 'Bearer private-token'
        self.assertTrue(handler.authorized())

    def test_dashboard_rejects_cross_site_writes(self):
        handler = self.app.Handler.__new__(self.app.Handler)
        handler.headers = {'Origin': 'https://untrusted.example', 'Host': 'pi-keymou.local:8080'}
        handler.reply = Mock()
        handler.do_POST()
        self.assertEqual(handler.reply.call_args.args[0], 403)

    def test_save_persists_private_configuration(self):
        import tempfile
        import json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            self.bridge.config_path = Path(directory) / 'config.json'
            self.bridge.config['last_host'] = 'AA:BB:CC:DD:EE:FF'
            self.bridge.save()
            self.assertEqual(json.loads(self.bridge.config_path.read_text())['last_host'], 'AA:BB:CC:DD:EE:FF')
            self.assertEqual(self.bridge.config_path.stat().st_mode & 0o777, 0o600)

    def test_queue_is_bounded_and_slots_validated(self):
        for slot in (-1, 2, True, '0', None):
            with self.assertRaises(ValueError):
                self.bridge.request(slot)
        self.bridge.request(0)
        with self.assertRaises(ValueError):
            self.bridge.request(1)

    def test_keys_pressed_during_switch_stay_suppressed_until_release(self):
        self.bridge.switching = True
        self.key(30)
        self.bridge.switching = False
        self.key(30, 2)
        self.key(30, 0)
        self.bridge.bluetooth.send.assert_not_called()
        self.key(30)
        self.bridge.bluetooth.send.assert_called_once()


if __name__ == '__main__':
    unittest.main()
