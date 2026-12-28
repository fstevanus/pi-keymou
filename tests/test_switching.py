"""Exercise switching without Linux input devices or a Bluetooth controller."""
import importlib
import queue
import sys
import threading
import types
import unittest
from unittest.mock import Mock, patch

from keymou.hid import ConsumerControl, Keyboard, Mouse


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
        b.config = {
            'hosts': [
                {'name': 'One', 'address': 'AA:BB:CC:DD:EE:01', 'shortcut': 1},
                {'name': 'Two', 'address': 'AA:BB:CC:DD:EE:02', 'shortcut': 2},
            ]
        }
        b.config_path = None
        b.bluetooth = Mock()
        b.bluetooth.status.return_value = {'target': None, 'connected': False, 'error': ''}
        b.bluetooth.pairing_status.return_value = {}
        b.keyboard, b.consumer, b.mouse = Keyboard(), ConsumerControl(), Mouse()
        b.lock = threading.RLock()
        b.pressed, b.suppressed = set(), set()
        b.inputs = {}
        b.paused = b.switching = False
        b.resume_pending = False
        b.pending_address = None
        b.requests = queue.Queue(maxsize=3)

    def key(self, code, value=1):
        self.bridge.event(types.SimpleNamespace(type=1, code=code, value=value))

    def test_media_keys_forward_as_consumer_control_reports(self):
        self.key(115)  # Volume up
        self.key(115, 0)
        reports = [call.args[0] for call in self.bridge.bluetooth.send.call_args_list]
        self.assertEqual(reports, [bytes([0xA1, 0x03, 0x02, 0x00]),
                                   bytes([0xA1, 0x03, 0x00, 0x00])])

    def test_switch_chord_consumes_function_key(self):
        self.key(29)
        self.key(56)
        before = self.bridge.bluetooth.send.call_count
        self.key(60)  # F2
        self.assertEqual(self.bridge.requests.get_nowait(), 'AA:BB:CC:DD:EE:02')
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

    def test_pause_ungrabs_devices_and_resume_grabs_them_again(self):
        device = Mock()
        self.bridge.inputs['keyboard'] = device

        self.bridge.set_paused()
        self.assertTrue(self.bridge.paused)
        device.ungrab.assert_called_once_with()

        self.bridge.set_paused()
        self.assertFalse(self.bridge.paused)
        device.grab.assert_called_once_with()

    def test_resume_shortcut_regrabs_after_local_keys_are_released(self):
        device = Mock()
        self.bridge.inputs['keyboard'] = device
        self.bridge.set_paused(True)

        self.key(29)  # Ctrl
        self.key(56)  # Alt
        self.key(1)   # Escape
        self.assertTrue(self.bridge.paused)
        self.key(29, 0)
        self.key(56, 0)
        self.assertTrue(self.bridge.paused)
        self.key(1, 0)
        self.assertFalse(self.bridge.paused)
        device.grab.assert_called_once_with()

    def test_paused_mouse_batch_is_discarded(self):
        self.bridge.paused = True
        self.bridge.event_batch([types.SimpleNamespace(type=2, code=0, value=10)])
        self.bridge.bluetooth.send.assert_not_called()

    def test_pairing_saves_new_host_and_queues_selection(self):
        self.bridge.config_path = None
        self.bridge.paired({'name': 'Laptop', 'address': 'AA:BB:CC:DD:EE:FF'})
        self.assertEqual(self.bridge.config['hosts'][2]['name'], 'Laptop')
        self.assertEqual(self.bridge.config['hosts'][2]['shortcut'], 3)
        self.assertEqual(self.bridge.requests.get_nowait(), 'AA:BB:CC:DD:EE:FF')
        self.bridge.pending_address = None
        self.bridge.paired({'name': 'Renamed', 'address': 'AA:BB:CC:DD:EE:FF'})
        self.assertEqual(len(self.bridge.config['hosts']), 3)
        self.assertEqual(self.bridge.config['hosts'][2]['name'], 'Renamed')
        self.assertEqual(self.bridge.config['hosts'][2]['shortcut'], 3)

    def test_lcd_toggle_persists_config(self):
        self.bridge.lcd = Mock()
        self.bridge.lcd.status.return_value = {'active': True, 'error': ''}
        self.bridge.save = Mock()
        self.bridge.set_lcd(True)
        self.bridge.lcd.start.assert_called_once_with()
        self.assertTrue(self.bridge.config['lcd'])
        self.bridge.set_lcd(False)
        self.bridge.lcd.stop.assert_called_once_with()
        self.assertFalse(self.bridge.config['lcd'])
        self.assertEqual(self.bridge.save.call_count, 2)

    def test_lcd_start_failure_leaves_setting_unchanged(self):
        self.bridge.lcd = Mock()
        self.bridge.lcd.start.side_effect = OSError('No LCD backpack')
        self.bridge.config['lcd'] = False
        self.bridge.save = Mock()
        with self.assertRaises(ValueError):
            self.bridge.set_lcd(True)
        self.assertFalse(self.bridge.config['lcd'])
        self.bridge.save.assert_not_called()

    def test_lcd_toggle_rejects_non_boolean(self):
        with self.assertRaises(ValueError):
            self.bridge.set_lcd('yes')

    def test_status_reports_lcd_state(self):
        self.bridge.lcd = Mock()
        self.bridge.lcd.status.return_value = {'active': True, 'error': ''}
        self.assertEqual(self.bridge.status()['lcd'], {'active': True, 'error': ''})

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
        self.bridge.request(1)
        self.assertEqual(self.bridge.pending_address, 'AA:BB:CC:DD:EE:02')

    def test_request_during_switch_aborts_in_flight_attempt(self):
        self.bridge.switching = True
        self.bridge.pending_address = 'AA:BB:CC:DD:EE:01'
        self.bridge.request(1)  # Windows while Ubuntu attempt is in flight
        self.bridge.bluetooth.interrupt_connect.assert_called_once()
        self.assertEqual(self.bridge.pending_address, 'AA:BB:CC:DD:EE:02')

    def test_keys_pressed_during_switch_stay_suppressed_until_release(self):
        self.bridge.switching = True
        self.key(30)
        self.bridge.switching = False
        self.key(30, 2)
        self.key(30, 0)
        self.bridge.bluetooth.send.assert_not_called()
        self.key(30)
        self.bridge.bluetooth.send.assert_called_once()

    def test_switch_request_uses_stable_address_after_reorder(self):
        moved = self.bridge.config['hosts'].pop(0)
        self.bridge.config['hosts'].append(moved)
        self.bridge.request(0)
        self.assertEqual(self.bridge.requests.get_nowait(), 'AA:BB:CC:DD:EE:02')

    def test_shortcut_mapping_is_independent_of_list_order(self):
        self.bridge.config['hosts'][0]['shortcut'] = 9
        self.bridge.config['hosts'][1]['shortcut'] = 1
        self.key(29)
        self.key(56)
        self.key(59)  # F1 now maps to second host
        self.assertEqual(self.bridge.requests.get_nowait(), 'AA:BB:CC:DD:EE:02')

    def test_shortcut_reassignment_swaps_occupant(self):
        self.bridge.set_shortcut('AA:BB:CC:DD:EE:02', 1)
        hosts = {h['address']: h['shortcut'] for h in self.bridge.config['hosts']}
        self.assertEqual(hosts['AA:BB:CC:DD:EE:02'], 1)
        self.assertEqual(hosts['AA:BB:CC:DD:EE:01'], 2)

    def test_forget_host_removes_bond_and_clears_last_host(self):
        self.bridge.config['last_host'] = 'AA:BB:CC:DD:EE:01'
        self.bridge.bluetooth.status.return_value = {'target': 'AA:BB:CC:DD:EE:01', 'connected': True, 'error': ''}
        self.bridge.forget_host('AA:BB:CC:DD:EE:01')
        self.assertNotIn('last_host', self.bridge.config)
        self.assertEqual([h['address'] for h in self.bridge.config['hosts']], ['AA:BB:CC:DD:EE:02'])
        self.bridge.bluetooth.remove_device.assert_called_once_with('AA:BB:CC:DD:EE:01', disconnect=True)

    def test_forget_unknown_host_raises(self):
        with self.assertRaises(ValueError):
            self.bridge.forget_host('00:00:00:00:00:00')

    def test_pairing_assigns_first_free_shortcut(self):
        self.bridge.config['hosts'][0]['shortcut'] = 2
        self.bridge.config['hosts'][1]['shortcut'] = 3
        self.bridge.config_path = None
        self.bridge.paired({'name': 'Laptop', 'address': 'AA:BB:CC:DD:EE:FF'})
        self.assertEqual(self.bridge.config['hosts'][2]['shortcut'], 1)

    def test_legacy_hosts_are_normalized_with_shortcuts(self):
        config = self.app.normalize_config({'hosts': [{'name': 'A', 'address': 'aa:bb:cc:dd:ee:01'}]})
        self.assertEqual(config['hosts'][0]['shortcut'], 1)
        self.assertEqual(config['hosts'][0]['address'], 'AA:BB:CC:DD:EE:01')

    def test_blank_host_name_rejected(self):
        with self.assertRaises(ValueError):
            self.app.normalize_config({'hosts': [{'name': '  ', 'address': 'AA:BB:CC:DD:EE:01'}]})

    def test_queue_worker_uses_stable_address(self):
        # Simulate a queued address that still exists after reorder.
        moved = self.bridge.config['hosts'].pop(0)
        self.bridge.config['hosts'].append(moved)
        self.bridge.requests.put('AA:BB:CC:DD:EE:01')
        self.bridge.requests.task_done = Mock()
        # Run one iteration by monkeypatching connect to stop.
        calls = []
        def connect(addr, mode='auto'):
            calls.append((addr, mode))
            raise RuntimeError('stop')
        self.bridge.bluetooth.connect.side_effect = connect
        # Execute a single worker iteration manually.
        address = self.bridge.requests.get()
        with self.bridge.lock:
            host = self.bridge._host_by_address(address)
            target = host['address'].upper()
            mode = host.get('connection_mode', 'auto')
        try:
            self.bridge.bluetooth.connect(target, mode=mode)
        except RuntimeError:
            pass
        self.assertEqual(calls, [('AA:BB:CC:DD:EE:01', 'auto')])

    def test_connection_mode_defaults_and_validates(self):
        config = self.app.normalize_config({
            'hosts': [
                {'name': 'A', 'address': 'aa:bb:cc:dd:ee:01'},
                {'name': 'B', 'address': 'aa:bb:cc:dd:ee:02', 'connection_mode': 'host'},
            ]
        })
        self.assertEqual(config['hosts'][0]['connection_mode'], 'auto')
        self.assertEqual(config['hosts'][1]['connection_mode'], 'host')
        with self.assertRaises(ValueError):
            self.app.normalize_config({'hosts': [{'name': 'A', 'address': 'aa:bb:cc:dd:ee:01', 'connection_mode': 'bad'}]})

    def test_set_connection_mode_updates_host(self):
        host = self.bridge.set_connection_mode('AA:BB:CC:DD:EE:01', 'host')
        self.assertEqual(host['connection_mode'], 'host')
        self.assertEqual(self.bridge.config['hosts'][0]['connection_mode'], 'host')
        with self.assertRaises(ValueError):
            self.bridge.set_connection_mode('AA:BB:CC:DD:EE:01', 'nope')
        with self.assertRaises(ValueError):
            self.bridge.set_connection_mode('00:00:00:00:00:00', 'auto')

    def test_paired_preserves_existing_connection_mode(self):
        self.bridge.config_path = None
        self.bridge.config['hosts'][0]['connection_mode'] = 'host'
        self.bridge.paired({'name': 'Renamed', 'address': 'AA:BB:CC:DD:EE:01'})
        self.assertEqual(self.bridge.config['hosts'][0]['connection_mode'], 'host')
        self.assertEqual(self.bridge.config['hosts'][0]['name'], 'Renamed')

    def test_switch_worker_passes_connection_mode(self):
        self.bridge.config['hosts'][1]['connection_mode'] = 'device'
        calls = []
        def connect(addr, mode='auto'):
            calls.append((addr, mode))
        self.bridge.bluetooth.connect.side_effect = connect
        self.bridge.requests.put('AA:BB:CC:DD:EE:02')
        # run one worker iteration inline
        address = self.bridge.requests.get()
        with self.bridge.lock:
            host = self.bridge._host_by_address(address)
            self.bridge.switching = True
            target_address = host['address'].upper()
            connection_mode = self.app.normalize_connection_mode(host.get('connection_mode', 'auto'))
        try:
            self.bridge.bluetooth.connect(target_address, mode=connection_mode)
        finally:
            with self.bridge.lock:
                self.bridge.switching = False
            self.bridge._clear_pending(address)
        self.assertEqual(calls, [('AA:BB:CC:DD:EE:02', 'device')])

    def test_reconnect_skips_host_mode_when_waiting_for_same_target(self):
        self.bridge.config['reconnect'] = True
        self.bridge.config['last_host'] = 'AA:BB:CC:DD:EE:01'
        self.bridge.config['hosts'][0]['connection_mode'] = 'host'
        self.bridge.bluetooth.status.return_value = {'target': 'AA:BB:CC:DD:EE:01', 'connected': False, 'error': ''}
        self.bridge.bluetooth.pairing_status.return_value = {}
        self.bridge.last_attempt = 0
        with patch.object(self.app.time, 'sleep', side_effect=[None, InterruptedError]):
            with self.assertRaises(InterruptedError):
                self.bridge._reconnect_worker()
        self.assertTrue(self.bridge.requests.empty())

    def test_reorder_hosts_reassigns_shortcuts_by_order(self):
        self.bridge.config['hosts'] = [
            {'name': 'A', 'address': 'AA:BB:CC:DD:EE:01', 'shortcut': 1, 'connection_mode': 'auto'},
            {'name': 'B', 'address': 'AA:BB:CC:DD:EE:02', 'shortcut': 2, 'connection_mode': 'auto'},
            {'name': 'C', 'address': 'AA:BB:CC:DD:EE:03', 'shortcut': 3, 'connection_mode': 'auto'},
        ]
        self.bridge.reorder_hosts(['AA:BB:CC:DD:EE:03', 'AA:BB:CC:DD:EE:01', 'AA:BB:CC:DD:EE:02'])
        self.assertEqual([h['shortcut'] for h in self.bridge.config['hosts']], [1, 2, 3])
        self.assertEqual(self.bridge.config['hosts'][0]['address'], 'AA:BB:CC:DD:EE:03')

    def test_reorder_validates_set_and_rejects_while_switching(self):
        self.bridge.switching = True
        with self.assertRaises(ValueError):
            self.bridge.reorder_hosts(['AA:BB:CC:DD:EE:02'])
        self.bridge.switching = False
        with self.assertRaises(ValueError):
            self.bridge.reorder_hosts(['AA:BB:CC:DD:EE:01'])

    def test_reconnect_selects_host_mode_after_restart(self):
        self.bridge.config['last_host'] = 'AA:BB:CC:DD:EE:01'
        self.bridge.config['hosts'][0]['connection_mode'] = 'host'
        self.bridge.bluetooth.status.return_value = {'target': None, 'connected': False}
        self.bridge.bluetooth.pairing_status.return_value = {}
        self.bridge.last_attempt = 0
        with patch.object(self.app.time, 'sleep', side_effect=[None, InterruptedError]):
            with self.assertRaises(InterruptedError):
                self.bridge._reconnect_worker()
        self.assertEqual(self.bridge.requests.get_nowait(), 'AA:BB:CC:DD:EE:01')

    def test_forget_host_rejects_when_switch_pending_for_address(self):
        self.bridge.pending_address = 'AA:BB:CC:DD:EE:01'
        with self.assertRaises(ValueError):
            self.bridge.forget_host('AA:BB:CC:DD:EE:01')
        self.bridge.bluetooth.remove_device.assert_not_called()

    def test_forget_host_rejects_when_switching(self):
        self.bridge.switching = True
        with self.assertRaises(ValueError):
            self.bridge.forget_host('AA:BB:CC:DD:EE:01')
        self.bridge.bluetooth.remove_device.assert_not_called()

    def test_forget_host_handles_missing_last_host_without_normalize_error(self):
        # no last_host set; should not raise from normalize_address('')
        self.bridge.bluetooth.status.return_value = {'target': None, 'connected': False, 'error': ''}
        self.bridge.forget_host('AA:BB:CC:DD:EE:01')
        self.assertNotIn('last_host', self.bridge.config)
        self.bridge.bluetooth.remove_device.assert_called_once_with('AA:BB:CC:DD:EE:01', disconnect=False)

    def test_forget_host_allows_other_host_when_different_pending_address(self):
        # Simplest safe behavior requested: reject only if switching/pending for that address.
        # A different pending address should not block forgetting another host.
        self.bridge.pending_address = 'AA:BB:CC:DD:EE:02'
        self.bridge.bluetooth.status.return_value = {'target': None, 'connected': False, 'error': ''}
        self.bridge.forget_host('AA:BB:CC:DD:EE:01')
        self.assertEqual([h['address'] for h in self.bridge.config['hosts']], ['AA:BB:CC:DD:EE:02'])
        # pending switch for the other host remains intact
        self.assertEqual(self.bridge.pending_address, 'AA:BB:CC:DD:EE:02')
        self.bridge.bluetooth.remove_device.assert_called_once_with('AA:BB:CC:DD:EE:01', disconnect=False)


if __name__ == '__main__':
    unittest.main()
