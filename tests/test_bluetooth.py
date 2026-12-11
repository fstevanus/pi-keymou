import importlib.util
import sys
import types
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock


class FakeDBusException(Exception):
    def __init__(self, *args, name=None):
        super().__init__(*args)
        self._name = name or (args[1] if len(args) > 1 else '')

    def get_dbus_name(self):
        return self._name


class FakeSocket:
    def __init__(self, fileno=None, *, fail_connect=None, fail_security=False):
        self._fileno = fileno
        self.fail_connect = fail_connect
        self.fail_security = fail_security
        self.closed = False
        self.shutdown_calls = []
        self.timeout = None
        self.connected_to = None
        self.sent = []
        self.sockopts = []
        self.bound = None
        self.listen_backlog = None
        self._recv = []

    def setsockopt(self, level, opt, value):
        if self.fail_security:
            raise OSError('security boom')
        self.sockopts.append((level, opt, value))

    def bind(self, addr):
        self.bound = addr

    def listen(self, backlog):
        self.listen_backlog = backlog

    def settimeout(self, value):
        self.timeout = value

    def connect(self, addr):
        if self.fail_connect:
            raise self.fail_connect
        self.connected_to = addr

    def send(self, data):
        self.sent.append(bytes(data))
        return len(data)

    def recv(self, n):
        if self._recv:
            item = self._recv.pop(0)
            if isinstance(item, Exception):
                raise item
            return item
        return b''

    def shutdown(self, how):
        self.shutdown_calls.append(how)

    def close(self):
        self.closed = True

    def take(self):
        return self._fileno


class FakeFD:
    def __init__(self, fileno=99):
        self._fileno = fileno

    def take(self):
        return self._fileno


def load_bluetooth_module():
    # Stub dbus / gi / glib.
    dbus = types.ModuleType('dbus')
    dbus.SystemBus = Mock()
    dbus.Boolean = lambda v: bool(v)
    dbus.UInt32 = int
    dbus.String = str
    dbus.exceptions = types.SimpleNamespace(DBusException=FakeDBusException)

    class DummyObject:
        def __init__(self, *args, **kwargs):
            pass

    def service_method(*args, **kwargs):
        def deco(fn):
            return fn
        return deco

    dbus.service = types.ModuleType('dbus.service')
    dbus.service.Object = DummyObject
    dbus.service.method = service_method

    dbus.mainloop = types.ModuleType('dbus.mainloop')
    dbus.mainloop.glib = types.ModuleType('dbus.mainloop.glib')
    dbus.mainloop.glib.DBusGMainLoop = lambda set_as_default=False: None

    gi = types.ModuleType('gi')
    gi.repository = types.ModuleType('gi.repository')
    class _GLib:
        @staticmethod
        def MainLoop():
            loop = Mock()
            loop.run = Mock()
            loop.quit = Mock()
            return loop
        @staticmethod
        def idle_add(fn, *args):
            fn(*args)
            return 1
        @staticmethod
        def timeout_add_seconds(timeout, fn):
            return 1
        @staticmethod
        def source_remove(timer):
            return None
    gi.repository.GLib = _GLib

    modules = {
        'dbus': dbus,
        'dbus.service': dbus.service,
        'dbus.mainloop': dbus.mainloop,
        'dbus.mainloop.glib': dbus.mainloop.glib,
        'gi': gi,
        'gi.repository': gi.repository,
    }

    path = Path(__file__).resolve().parents[1] / 'keymou' / 'bluetooth.py'
    name = 'keymou._bluetooth_test'
    sys.modules.pop(name, None)
    with unittest.mock.patch.dict(sys.modules, modules):
        spec = importlib.util.spec_from_file_location(name, path)
        mod = importlib.util.module_from_spec(spec)
        # Ensure dataclass/annotations etc see our stubs during exec.
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    # Keep module usable after context by leaving it in sys.modules under unique name.
    return mod


class BluetoothLogicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.btmod = load_bluetooth_module()

    def make_bt(self):
        bt = self.btmod.Bluetooth.__new__(self.btmod.Bluetooth)
        bt.lock = threading.RLock()
        bt.target = None
        bt.generation = 0
        bt.outbound = False
        bt.control = bt.interrupt = None
        bt.control_origin = bt.interrupt_origin = None
        bt._connecting = set()
        bt.error = ''
        bt.security = 'medium'
        bt.address = 'AA:BB:CC:DD:EE:00'
        bt.listener = FakeSocket()
        bt._pairing_active = False
        bt._pending = None
        bt._pairing_message = ''
        bt._pairing_display = None
        return bt

    def test_accept_control_rejects_wrong_target_and_stale_generation(self):
        bt = self.make_bt()
        bt.target = '11:22:33:44:55:66'
        bt.generation = 5
        wrong = FakeSocket()
        bt.accept_control('AA:AA:AA:AA:AA:AA', wrong, generation=5)
        self.assertTrue(wrong.closed)
        self.assertIsNone(bt.control)

        stale = FakeSocket()
        bt.accept_control('11:22:33:44:55:66', stale, generation=4)
        self.assertTrue(stale.closed)
        self.assertIsNone(bt.control)

    def test_inbound_control_not_replaced_by_stale_outbound(self):
        bt = self.make_bt()
        bt.target = '11:22:33:44:55:66'
        bt.generation = 7
        inbound = FakeSocket()
        outbound = FakeSocket()
        # simulate inbound accepted first
        bt.control = inbound
        bt.control_origin = 'inbound'
        bt.accept_control('11:22:33:44:55:66', outbound, generation=7, origin='outbound')
        self.assertIs(bt.control, inbound)
        self.assertTrue(outbound.closed)
        self.assertFalse(inbound.closed)

    def test_accept_interrupt_requires_paired_selected_target(self):
        bt = self.make_bt()
        bt.target = '11:22:33:44:55:66'
        bt.generation = 1
        bt._is_paired = Mock(return_value=False)
        # run one iteration via patched listener.accept
        channel = FakeSocket()
        calls = {'n': 0}
        def accept():
            calls['n'] += 1
            if calls['n'] == 1:
                return channel, ('11:22:33:44:55:66', 19)
            raise KeyboardInterrupt()
        bt.listener.accept = accept
        bt._apply_socket_security = Mock()
        with self.assertRaises(KeyboardInterrupt):
            bt._accept_interrupt()
        self.assertTrue(channel.closed)
        self.assertIsNone(bt.interrupt)

    def test_interrupt_not_paired_with_outbound_control(self):
        bt = self.make_bt()
        bt.target = '11:22:33:44:55:66'
        bt.generation = 2
        bt.control = FakeSocket()
        bt.control_origin = 'outbound'
        bt._is_paired = Mock(return_value=True)
        bt._apply_socket_security = Mock()
        channel = FakeSocket()
        calls = {'n': 0}
        def accept():
            calls['n'] += 1
            if calls['n'] == 1:
                return channel, ('11:22:33:44:55:66', 19)
            raise KeyboardInterrupt()
        bt.listener.accept = accept
        with self.assertRaises(KeyboardInterrupt):
            bt._accept_interrupt()
        self.assertTrue(channel.closed)
        self.assertIsNone(bt.interrupt)
        self.assertIsNotNone(bt.control)

    def test_stale_control_loop_does_not_disconnect_new_connection(self):
        bt = self.make_bt()
        bt.target = '11:22:33:44:55:66'
        bt.generation = 3
        old = FakeSocket()
        old._recv = [b'']  # EOF
        new = FakeSocket()
        bt.control = new
        bt.control_origin = 'inbound'
        bt.interrupt = FakeSocket()
        bt.interrupt_origin = 'inbound'
        before_gen = bt.generation
        bt._control_loop(old)
        self.assertIs(bt.control, new)
        self.assertIsNotNone(bt.interrupt)
        self.assertEqual(bt.generation, before_gen)
        self.assertFalse(new.closed)

    def test_disconnect_locked_clears_channels_and_bumps_generation(self):
        bt = self.make_bt()
        c, i = FakeSocket(), FakeSocket()
        bt.control, bt.interrupt = c, i
        bt.control_origin = bt.interrupt_origin = 'inbound'
        bt.generation = 4
        bt._disconnect_locked(reason='boom')
        self.assertEqual(bt.generation, 5)
        self.assertIsNone(bt.control)
        self.assertIsNone(bt.interrupt)
        self.assertIsNone(bt.control_origin)
        self.assertTrue(c.closed)
        self.assertTrue(i.closed)
        self.assertEqual(bt.error, 'boom')

    def test_host_mode_idempotent_when_already_waiting_for_same_target(self):
        bt = self.make_bt()
        bt.target = '11:22:33:44:55:66'
        bt.generation = 9
        c, i = FakeSocket(), FakeSocket()
        bt.control, bt.interrupt = c, i
        bt.control_origin = bt.interrupt_origin = 'inbound'
        bt.devices = Mock(return_value=[{'address': '11:22:33:44:55:66', 'name': 'X'}])
        bt.disconnect = Mock(side_effect=AssertionError('disconnect should not be called'))
        bt.connect('11:22:33:44:55:66', mode='host', timeout=6)
        self.assertIs(bt.control, c)
        self.assertIs(bt.interrupt, i)
        self.assertEqual(bt.generation, 9)
        self.assertFalse(c.closed)
        self.assertFalse(i.closed)

    def test_host_mode_accepts_timeout_over_5_and_returns(self):
        bt = self.make_bt()
        bt.devices = Mock(return_value=[{'address': '11:22:33:44:55:66', 'name': 'X'}])
        bt.disconnect = Mock()
        bt.connect('11:22:33:44:55:66', mode='host', timeout=6.5)
        bt.disconnect.assert_called_once()
        self.assertEqual(bt.target, '11:22:33:44:55:66')

    def test_security_failclosed_setsockopt_error(self):
        bt = self.make_bt()
        ch = FakeSocket(fail_security=True)
        with self.assertRaises(ConnectionError):
            bt._apply_socket_security(ch, 'medium')

    def test_security_failclosed_missing_constants(self):
        bt = self.make_bt()
        # simulate missing constants
        old_bt = getattr(self.btmod.socket, 'BT_SECURITY', None)
        old_sol = getattr(self.btmod.socket, 'SOL_BLUETOOTH', None)
        try:
            self.btmod.socket.BT_SECURITY = None
            self.btmod.socket.SOL_BLUETOOTH = None
            with self.assertRaises(ConnectionError):
                bt._apply_socket_security(FakeSocket(), 'medium')
        finally:
            if old_bt is None:
                try:
                    delattr(self.btmod.socket, 'BT_SECURITY')
                except Exception:
                    pass
            else:
                self.btmod.socket.BT_SECURITY = old_bt
            if old_sol is None:
                try:
                    delattr(self.btmod.socket, 'SOL_BLUETOOTH')
                except Exception:
                    pass
            else:
                self.btmod.socket.SOL_BLUETOOTH = old_sol

    def test_listener_security_applied_before_bind(self):
        # Reconstruct a minimal init-like sequence around listener setup.
        bt = self.make_bt()
        listener = FakeSocket()
        bt.listener = listener
        # emulate the code path: security then bind/listen
        bt._apply_socket_security(bt.listener, bt.security)
        bt.listener.bind((bt.address, 19))
        bt.listener.listen(2)
        self.assertEqual(listener.sockopts[0][0], getattr(self.btmod.socket, 'SOL_BLUETOOTH', 274))
        self.assertEqual(listener.sockopts[0][1], getattr(self.btmod.socket, 'BT_SECURITY', 4))
        self.assertEqual(listener.bound, (bt.address, 19))
        self.assertEqual(listener.listen_backlog, 2)

    def test_outbound_failure_does_not_kill_inbound_channels(self):
        bt = self.make_bt()
        bt.target = '11:22:33:44:55:66'
        bt.generation = 10
        bt.devices = Mock(return_value=[{'address': '11:22:33:44:55:66', 'name': 'X'}])
        # existing inbound-complete connection
        inbound_control = FakeSocket()
        inbound_interrupt = FakeSocket()
        bt.control = inbound_control
        bt.interrupt = inbound_interrupt
        bt.control_origin = 'inbound'
        bt.interrupt_origin = 'inbound'

        # Make outbound connect create a control socket that fails during connect.
        created = []
        def fake_socket(*args, **kwargs):
            s = FakeSocket(fail_connect=OSError('no route'))
            created.append(s)
            return s
        old_socket = self.btmod.socket.socket
        self.btmod.socket.socket = fake_socket
        old_sleep = self.btmod.time.sleep
        self.btmod.time.sleep = lambda *_: None
        try:
            # An outbound attempt against an already-connected target must not
            # disturb the established inbound connection.
            bt.connect('11:22:33:44:55:66', mode='device', timeout=6)
        finally:
            self.btmod.socket.socket = old_socket
            self.btmod.time.sleep = old_sleep
        self.assertEqual(created, [])

        # inbound connection must remain intact
        self.assertIs(bt.control, inbound_control)
        self.assertIs(bt.interrupt, inbound_interrupt)
        self.assertFalse(inbound_control.closed)
        self.assertFalse(inbound_interrupt.closed)

    def test_stale_outbound_does_not_override_inbound_control_during_connect(self):
        bt = self.make_bt()
        bt.devices = Mock(return_value=[{'address': '11:22:33:44:55:66', 'name': 'X'}])
        bt._is_paired = Mock(return_value=True)

        inbound_control = FakeSocket()
        inbound_interrupt = FakeSocket()
        outbound_control = FakeSocket()
        outbound_interrupt = FakeSocket()
        sockets = [outbound_control, outbound_interrupt]

        def fake_socket(*args, **kwargs):
            return sockets.pop(0)

        old_socket = self.btmod.socket.socket
        old_sleep = self.btmod.time.sleep
        self.btmod.socket.socket = fake_socket
        self.btmod.time.sleep = lambda *_: None
        try:
            # start from disconnected state
            bt.target = None
            bt.generation = 0
            # run connect in thread; simulate inbound takeover after outbound control is created/accepted
            def run():
                try:
                    bt.connect('11:22:33:44:55:66', mode='auto', timeout=6)
                except Exception:
                    pass
            t = threading.Thread(target=run)
            t.start()
            # wait until outbound control accepted
            for _ in range(200):
                with bt.lock:
                    if bt.control is outbound_control:
                        break
                time.sleep(0.01)
            # inbound takes over control+interrupt
            with bt.lock:
                bt.control = inbound_control
                bt.control_origin = 'inbound'
                bt.interrupt = inbound_interrupt
                bt.interrupt_origin = 'inbound'
                bt.outbound = True
                # generation remains same target/generation
            t.join(timeout=2)
            self.assertFalse(t.is_alive())
        finally:
            self.btmod.socket.socket = old_socket
            self.btmod.time.sleep = old_sleep

        self.assertIs(bt.control, inbound_control)
        self.assertIs(bt.interrupt, inbound_interrupt)
        self.assertFalse(inbound_control.closed)
        self.assertFalse(inbound_interrupt.closed)
        # outbound sockets should be closed or not current; must not replace inbound
        self.assertIsNot(bt.control, outbound_control)

    def test_auto_timeout_over_5_value_accepted(self):
        bt = self.make_bt()
        bt.devices = Mock(return_value=[{'address': '11:22:33:44:55:66', 'name': 'X'}])
        # Make socket.connect fail fast so we don't actually wait long.
        def fake_socket(*args, **kwargs):
            return FakeSocket(fail_connect=OSError('fast fail'))
        old_socket = self.btmod.socket.socket
        old_sleep = self.btmod.time.sleep
        self.btmod.socket.socket = fake_socket
        self.btmod.time.sleep = lambda *_: None
        try:
            with self.assertRaises(OSError):
                bt.connect('11:22:33:44:55:66', mode='device', timeout=7)
        finally:
            self.btmod.socket.socket = old_socket
            self.btmod.time.sleep = old_sleep


if __name__ == '__main__':
    unittest.main()
