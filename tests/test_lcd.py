"""LCD status mapping and driver behaviour without I2C hardware."""
import importlib.util
import sys
import types
import unittest
from unittest.mock import Mock


def load_app():
    """Import keymou.app with evdev/bluetooth stubbed like test_switching."""
    codes = types.SimpleNamespace(EV_SYN=0, SYN_DROPPED=3, EV_KEY=1, EV_REL=2)
    evdev = types.ModuleType('evdev')
    evdev.ecodes = codes
    evdev.InputDevice = Mock()
    evdev.list_devices = Mock()
    bluetooth = types.ModuleType('keymou.bluetooth')
    bluetooth.Bluetooth = Mock()
    with __import__('unittest').mock.patch.dict(sys.modules, {'evdev': evdev, 'keymou.bluetooth': bluetooth}):
        spec = importlib.util.spec_from_file_location('keymou._app_lcd_test', 'keymou/app.py')
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return module


class LcdStatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = load_app()

    def status(self, **kwargs):
        base = {'connected': False, 'error': '', 'target': None, 'paused': False,
                'switching': False, 'pairing': {}, 'hosts': []}
        base.update(kwargs)
        return base

    def test_line1_format(self):
        import time as time_module
        expected = time_module.strftime('%d/%m %a %H:%M')
        line1, _ = self.app.lcd_status_lines(self.status())
        self.assertEqual(line1, expected)

    def test_lines_reflect_connection_states(self):
        hosts = [{'name': 'Ubuntu (hydra)', 'address': 'AA:BB:CC:DD:EE:01'}]
        cases = [
            (self.status(), 'No connection'),
            (self.status(connected=True, target='AA:BB:CC:DD:EE:01', hosts=hosts), 'Ubuntu (hydra)'),
            (self.status(switching=True), 'Switching…'),
            (self.status(paused=True), 'Paused'),
            (self.status(pairing={'active': True}), 'Pairing mode on'),
            (self.status(connected=True, target='AA:BB:CC:DD:EE:99'), 'AA:BB:CC:DD:EE:99'),
        ]
        for status, expected in cases:
            self.assertEqual(self.app.lcd_status_lines(status)[1], expected)

    def test_controller_reports_detect_failure(self):
        controller = self.app.LcdController(Mock())
        fake = types.SimpleNamespace(SMBus=lambda number: FakeBus())
        with __import__('unittest').mock.patch.dict(sys.modules, {'smbus2': fake}):
            with self.assertRaises(OSError):
                controller.start()
        status = controller.status()
        self.assertFalse(status['active'])
        self.assertIn('No LCD backpack', status['error'])

    def test_controller_starts_and_stops_with_device(self):
        bridge = Mock()
        bridge.status.return_value = {'connected': False, 'target': None, 'paused': False,
                                      'switching': False, 'pairing': {}, 'hosts': []}
        controller = self.app.LcdController(bridge)
        bus = FakeBus(respond_to=(0x27,))
        fake = types.SimpleNamespace(SMBus=lambda number: bus)
        with __import__('unittest').mock.patch.dict(sys.modules, {'smbus2': fake}):
            controller.start()
            self.assertTrue(controller.status()['active'])
        controller.stop()
        self.assertFalse(controller.status()['active'])
        self.assertTrue(bus.closed)


class FakeBus:
    def __init__(self, respond_to=()):
        self.respond_to = respond_to
        self.writes = []
        self.closed = False

    def read_byte(self, address):
        if address in self.respond_to:
            return 0
        raise OSError('no device')

    def write_byte(self, address, value):
        if address not in self.respond_to:
            raise OSError('no device')
        self.writes.append((address, value))

    def close(self):
        self.closed = True


def load_lcd_module():
    spec = importlib.util.spec_from_file_location('keymou._lcd_test', 'keymou/lcd.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class Lcd1602Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lcd_module = load_lcd_module()

    def test_detect_finds_second_address_when_first_missing(self):
        bus = FakeBus(respond_to=(0x3F,))
        lcd = self.lcd_module.Lcd1602.detect(lambda number: bus)
        self.assertEqual(lcd.address, 0x3F)

    def test_detect_raises_without_device_and_closes_bus(self):
        bus = FakeBus()
        with self.assertRaises(OSError):
            self.lcd_module.Lcd1602.detect(lambda number: bus)
        self.assertTrue(bus.closed)

    def test_text_writes_both_lines_padded(self):
        bus = FakeBus(respond_to=(0x27,))
        lcd = self.lcd_module.Lcd1602(bus, 0x27)
        before = len(bus.writes)
        lcd.text('Hi', 'there')
        self.assertGreater(len(bus.writes), before)
        count = len(bus.writes)
        lcd.close()
        # After close, backlight is off; the final writes carry no backlight bit.
        self.assertTrue(all(not value & 0x08 for _, value in bus.writes[count:]))


if __name__ == '__main__':
    unittest.main()
