"""BlueZ Classic Bluetooth HID transport (Linux only)."""
import logging
import socket
import threading
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from .hid import HID_DESCRIPTOR

LOG = logging.getLogger(__name__)
UUID = '00001124-0000-1000-8000-00805f9b34fb'
PATH = '/org/keymou/profile'
AGENT_PATH = '/org/keymou/agent'
PAIRING_WINDOW_SECONDS = 120


def service_record():
    return f'''<record>
<attribute id="0x0001"><sequence><uuid value="0x1124"/></sequence></attribute>
<attribute id="0x0004"><sequence><sequence><uuid value="0x0100"/><uint16 value="0x0011"/></sequence><sequence><uuid value="0x0011"/></sequence></sequence></attribute>
<attribute id="0x0005"><sequence><uuid value="0x1002"/></sequence></attribute>
<attribute id="0x0009"><sequence><sequence><uuid value="0x1124"/><uint16 value="0x0101"/></sequence></sequence></attribute>
<attribute id="0x000d"><sequence><sequence><sequence><uuid value="0x0100"/><uint16 value="0x0013"/></sequence><sequence><uuid value="0x0011"/></sequence></sequence></sequence></attribute>
<attribute id="0x0100"><text value="Keymou keyboard and mouse"/></attribute>
<attribute id="0x0200"><uint16 value="0x0100"/></attribute>
<attribute id="0x0201"><uint16 value="0x0111"/></attribute>
<attribute id="0x0202"><uint8 value="0xc0"/></attribute>
<attribute id="0x0203"><uint8 value="0x00"/></attribute>
<attribute id="0x0204"><boolean value="true"/></attribute>
<attribute id="0x0205"><boolean value="true"/></attribute>
<attribute id="0x0206"><sequence><sequence><uint8 value="0x22"/><text encoding="hex" value="{HID_DESCRIPTOR.hex()}"/></sequence></sequence></attribute>
<attribute id="0x0207"><sequence><sequence><uint16 value="0x0409"/><uint16 value="0x0100"/></sequence></sequence></attribute>
<attribute id="0x020b"><uint16 value="0x0100"/></attribute>
<attribute id="0x020c"><uint16 value="0x0c80"/></attribute>
<attribute id="0x020d"><boolean value="false"/></attribute>
<attribute id="0x020e"><boolean value="true"/></attribute>
<attribute id="0x020f"><uint16 value="0x0640"/></attribute>
<attribute id="0x0210"><uint16 value="0x0320"/></attribute>
</record>'''


class Profile(dbus.service.Object):
    def __init__(self, bus, bridge):
        super().__init__(bus, PATH)
        self.bridge = bridge

    @dbus.service.method('org.bluez.Profile1', in_signature='', out_signature='')
    def Release(self):
        self.bridge.disconnect()

    @dbus.service.method('org.bluez.Profile1', in_signature='oha{sv}', out_signature='')
    def NewConnection(self, device, fd, properties):
        address = str(device).split('/dev_')[-1].replace('_', ':')
        channel = socket.socket(fileno=fd.take())
        self.bridge.accept_control(address, channel)

    @dbus.service.method('org.bluez.Profile1', in_signature='o', out_signature='')
    def RequestDisconnection(self, device):
        address = str(device).split('/dev_')[-1].replace('_', ':')
        if address == self.bridge.target:
            self.bridge.disconnect()


class Agent(dbus.service.Object):
    def __init__(self, bus, bridge):
        super().__init__(bus, AGENT_PATH)
        self.bridge = bridge

    @dbus.service.method('org.bluez.Agent1', in_signature='', out_signature='')
    def Release(self):
        self.bridge._agent_released()

    @dbus.service.method('org.bluez.Agent1', in_signature='', out_signature='')
    def Cancel(self):
        self.bridge._agent_cancel()

    @dbus.service.method('org.bluez.Agent1', in_signature='ouq', out_signature='')
    def DisplayPasskey(self, device, passkey, entered):
        self.bridge._agent_display('passkey', device, str(passkey).zfill(6))

    @dbus.service.method('org.bluez.Agent1', in_signature='os', out_signature='')
    def DisplayPinCode(self, device, pincode):
        self.bridge._agent_display('pincode', device, str(pincode))

    @dbus.service.method('org.bluez.Agent1', in_signature='o', out_signature='u', async_callbacks=('ok', 'err'))
    def RequestPasskey(self, device, ok, err):
        self.bridge._agent_request('passkey', device, ok, err)

    @dbus.service.method('org.bluez.Agent1', in_signature='o', out_signature='s', async_callbacks=('ok', 'err'))
    def RequestPinCode(self, device, ok, err):
        self.bridge._agent_request('pincode', device, ok, err)

    @dbus.service.method('org.bluez.Agent1', in_signature='ou', out_signature='', async_callbacks=('ok', 'err'))
    def RequestConfirmation(self, device, passkey, ok, err):
        self.bridge._agent_request('confirm', device, ok, err, passkey=str(passkey).zfill(6))

    @dbus.service.method('org.bluez.Agent1', in_signature='o', out_signature='', async_callbacks=('ok', 'err'))
    def RequestAuthorization(self, device, ok, err):
        self.bridge._agent_request('authorize', device, ok, err)

    @dbus.service.method('org.bluez.Agent1', in_signature='os', out_signature='')
    def AuthorizeService(self, device, uuid):
        if not self.bridge._authorize_service(device, uuid):
            raise dbus.DBusException('org.bluez.Error.Rejected')


class Bluetooth:
    def __init__(self, adapter='hci0'):
        DBusGMainLoop(set_as_default=True)
        self.bus = dbus.SystemBus()
        self.lock = threading.RLock()
        self.target = None
        self.generation = 0
        self.outbound = False
        self.control = self.interrupt = None
        self.error = ''
        self.on_paired = None
        self._pairing_active = False
        self._pairing_deadline = 0.0
        self._pairing_timer = None
        self._pairing_message = ''
        self._pairing_display = None
        self._pending = None
        self.adapter_path = '/org/bluez/' + adapter
        props = dbus.Interface(self.bus.get_object('org.bluez', self.adapter_path), 'org.freedesktop.DBus.Properties')
        props.Set('org.bluez.Adapter1', 'Powered', dbus.Boolean(True))
        props.Set('org.bluez.Adapter1', 'Alias', 'Keymou')
        self.address = str(props.Get('org.bluez.Adapter1', 'Address'))
        # BlueZ owns the control PSM; the application owns the interrupt PSM.
        self.listener = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
        self.listener.bind((self.address, 19))
        self.listener.listen(2)
        self.profile = Profile(self.bus, self)
        manager = dbus.Interface(self.bus.get_object('org.bluez', '/org/bluez'), 'org.bluez.ProfileManager1')
        manager.RegisterProfile(PATH, UUID, {'Name': 'Keymou', 'Role': 'server', 'RequireAuthentication': True, 'RequireAuthorization': False, 'ServiceRecord': service_record()})
        self.agent = Agent(self.bus, self)
        agent_manager = dbus.Interface(self.bus.get_object('org.bluez', '/org/bluez'), 'org.bluez.AgentManager1')
        try:
            agent_manager.UnregisterAgent(AGENT_PATH)
        except dbus.DBusException:
            pass
        agent_manager.RegisterAgent(AGENT_PATH, 'KeyboardDisplay')
        agent_manager.RequestDefaultAgent(AGENT_PATH)
        self.bus.add_signal_receiver(self._properties_changed, dbus_interface='org.freedesktop.DBus.Properties',
                                     signal_name='PropertiesChanged', path_keyword='path')
        self.loop = GLib.MainLoop()
        threading.Thread(target=self.loop.run, daemon=True).start()
        threading.Thread(target=self._accept_interrupt, daemon=True).start()
        self._close_pairing_window()

    def devices(self):
        manager = dbus.Interface(self.bus.get_object('org.bluez', '/'), 'org.freedesktop.DBus.ObjectManager')
        result = []
        for path, interfaces in manager.GetManagedObjects().items():
            device = interfaces.get('org.bluez.Device1', {})
            if str(path).startswith(self.adapter_path + '/') and device.get('Paired'):
                result.append({'address': str(device['Address']), 'name': str(device.get('Alias', device['Address']))})
        return result

    def accept_control(self, address, channel, generation=None):
        with self.lock:
            if address != self.target or (generation is None and self.outbound) or (generation is not None and generation != self.generation):
                channel.close()
                return
            if self.control:
                self.control.close()
            self.control = channel
        threading.Thread(target=self._control_loop, args=(channel,), daemon=True).start()

    def _control_loop(self, channel):
        try:
            while True:
                data = channel.recv(128)
                if not data:
                    break
                transaction = data[0] >> 4
                # Report protocol only; acknowledge output reports (keyboard LEDs).
                if transaction == 7:  # SET_PROTOCOL
                    channel.send(b'\x00' if data[0] & 1 else b'\x03')
                elif transaction == 6:  # GET_PROTOCOL
                    channel.send(b'\xa0\x01')
                elif transaction in (5, 9):  # SET_REPORT / SET_IDLE
                    channel.send(b'\x00')
                elif transaction == 8:  # GET_IDLE
                    channel.send(b'\xa0\x00')
                elif transaction == 1:  # HID_CONTROL
                    if data[0] & 15 == 5:  # virtual cable unplug
                        break
                else:
                    channel.send(b'\x03')  # unsupported request
        except OSError:
            pass
        finally:
            with self.lock:
                if self.control is channel:
                    self.disconnect()

    def _accept_interrupt(self):
        while True:
            channel, peer = self.listener.accept()
            with self.lock:
                if peer[0] != self.target or self.outbound:
                    channel.close()
                    continue
                if self.interrupt:
                    self.interrupt.close()
                channel.settimeout(0.2)
                self.interrupt = channel
                self.error = ''

    def _device_path(self, address):
        return self.adapter_path + '/dev_' + address.replace(':', '_')

    def _address(self, device):
        return str(device).split('/dev_')[-1].replace('_', ':')

    def _device_name(self, path):
        try:
            props = dbus.Interface(self.bus.get_object('org.bluez', path), 'org.freedesktop.DBus.Properties')
            return str(props.Get('org.bluez.Device1', 'Alias'))
        except Exception:
            return self._address(path)

    def _set_adapter(self, key, value):
        props = dbus.Interface(self.bus.get_object('org.bluez', self.adapter_path), 'org.freedesktop.DBus.Properties')
        props.Set('org.bluez.Adapter1', key, value)

    def _close_pairing_window(self):
        try:
            self._set_adapter('Discoverable', dbus.Boolean(False))
        except Exception as exc:
            LOG.warning('Could not disable discoverable: %s', exc)
        try:
            self._set_adapter('Pairable', dbus.Boolean(False))
        except Exception as exc:
            LOG.warning('Could not disable pairable: %s', exc)

    def start_pairing(self):
        with self.lock:
            was_active = self._pairing_active
            self._pairing_active = True
            self._pairing_deadline = time.monotonic() + PAIRING_WINDOW_SECONDS
            self._pairing_message = 'Pairing window is open for 120 seconds.'
            if not was_active:
                self._pairing_display = None
                self._pending = None
        try:
            self._set_adapter('Pairable', dbus.Boolean(True))
            self._set_adapter('Discoverable', dbus.Boolean(True))
        except Exception as exc:
            # Failed to open window: close state and adapter flags.
            with self.lock:
                self._pairing_active = False
                self._pairing_deadline = 0.0
                self._pairing_message = str(exc)
            self._close_pairing_window()
            raise
        GLib.idle_add(self._arm_pairing_timer)

    def _arm_pairing_timer(self):
        with self.lock:
            if self._pairing_timer is not None:
                GLib.source_remove(self._pairing_timer)
                self._pairing_timer = None
            if not self._pairing_active:
                return False
            self._pairing_timer = GLib.timeout_add_seconds(PAIRING_WINDOW_SECONDS, self._pairing_timeout)
        return False

    def _pairing_timeout(self):
        with self.lock:
            self._pairing_timer = None
        self.stop_pairing(reason='Pairing window timed out')
        return False

    def _clear_pairing_timer(self):
        with self.lock:
            timer = self._pairing_timer
            self._pairing_timer = None
        if timer is not None:
            GLib.source_remove(timer)
        return False

    def stop_pairing(self, reason='Pairing window closed'):
        pending = None
        with self.lock:
            self._pairing_active = False
            self._pairing_deadline = 0.0
            self._pairing_message = reason
            self._pairing_display = None
            if self._pending is not None:
                pending = self._pending
                self._pending = None
        # Timer removal is scheduled on the GLib loop to be thread-safe.
        GLib.idle_add(self._clear_pairing_timer)
        if pending:
            err = pending.get('err')
            if err:
                try:
                    err(dbus.DBusException('org.bluez.Error.Rejected'))
                except Exception:
                    pass
        self._close_pairing_window()

    def pairing_status(self):
        with self.lock:
            remaining = max(0, int(self._pairing_deadline - time.monotonic())) if self._pairing_active else 0
            pending = None
            if self._pending:
                pending = {
                    'kind': self._pending['kind'],
                    'address': self._pending['address'],
                    'name': self._pending['name'],
                    'passkey': self._pending.get('passkey'),
                }
            return {
                'active': self._pairing_active,
                'seconds_left': remaining,
                'message': self._pairing_message,
                'pending': pending,
                'display': dict(self._pairing_display) if self._pairing_display else None,
            }

    def answer_pairing(self, accept=True, passkey=None):
        pending = None
        with self.lock:
            if not self._pending:
                raise ValueError('No pairing request is waiting')
            pending = self._pending
            kind = pending['kind']
            if not isinstance(accept, bool):
                raise ValueError('accept must be true or false')
            if accept and kind == 'passkey':
                value = str(passkey).strip()
                if not value.isascii() or not value.isdigit() or not 1 <= len(value) <= 6:
                    raise ValueError('Enter a numeric passkey of up to six digits')
            if accept and kind == 'pincode':
                if passkey is None or not 1 <= len(str(passkey).strip().encode()) <= 16:
                    raise ValueError('PIN must be between 1 and 16 bytes')
            self._pending = None
        ok, err = pending['ok'], pending['err']
        try:
            if not accept:
                err(dbus.DBusException('org.bluez.Error.Rejected'))
                return
            if kind == 'confirm' or kind == 'authorize':
                ok()
            elif kind == 'passkey':
                if passkey is None or str(passkey).strip() == '':
                    raise ValueError('Passkey is required')
                ok(dbus.UInt32(int(str(passkey).strip())))
            elif kind == 'pincode':
                if passkey is None or str(passkey).strip() == '':
                    raise ValueError('PIN code is required')
                ok(str(passkey).strip())
            else:
                err(dbus.DBusException('org.bluez.Error.Rejected'))
        except ValueError:
            try:
                err(dbus.DBusException('org.bluez.Error.Rejected'))
            except Exception:
                pass
            raise
        except Exception:
            try:
                err(dbus.DBusException('org.bluez.Error.Rejected'))
            except Exception:
                pass
            raise

    def _agent_released(self):
        with self.lock:
            self._pending = None
            self._pairing_display = None

    def _agent_cancel(self):
        with self.lock:
            self._pending = None
            self._pairing_display = None
            self._pairing_message = 'Pairing request cancelled by Bluetooth adapter.'

    def _agent_display(self, kind, device, value):
        with self.lock:
            if not self._pairing_active:
                return
            self._pairing_display = {'kind': kind, 'address': self._address(device), 'name': self._device_name(device), 'value': value}
            self._pairing_message = f'Enter or confirm this code on the computer: {value}'

    def _agent_request(self, kind, device, ok, err, passkey=None):
        with self.lock:
            if not self._pairing_active:
                err(dbus.DBusException('org.bluez.Error.Rejected'))
                return
            if self._pending is not None:
                err(dbus.DBusException('org.bluez.Error.Rejected'))
                return
            self._pending = {
                'kind': kind,
                'device': str(device),
                'address': self._address(device),
                'name': self._device_name(device),
                'passkey': passkey,
                'ok': ok,
                'err': err,
            }
            if kind == 'confirm':
                self._pairing_message = f'Confirm passkey {passkey} matches the computer.'
            elif kind == 'authorize':
                self._pairing_message = 'Authorize the computer connection request.'
            elif kind == 'passkey':
                self._pairing_message = 'Enter the passkey shown on the computer.'
            elif kind == 'pincode':
                self._pairing_message = 'Enter the PIN code for the computer.'

    def _authorize_service(self, device, uuid):
        address = self._address(device)
        with self.lock:
            active = self._pairing_active
            target = self.target
        if active:
            return True
        # Accept only for the known paired selected target.
        if target and address.upper() == str(target).upper():
            try:
                return any(d['address'].upper() == address.upper() for d in self.devices())
            except Exception:
                return False
        return False

    def _properties_changed(self, interface, changed, invalidated=None, path=None, *args, **kwargs):
        if interface != 'org.bluez.Device1' or not path:
            return
        if str(path).startswith(self.adapter_path + '/') is False:
            return
        paired = changed.get('Paired')
        if paired is None:
            return
        if not bool(paired):
            return
        with self.lock:
            active = self._pairing_active
        if not active:
            return
        address = self._address(path)
        name = self._device_name(path)
        try:
            device = dbus.Interface(self.bus.get_object('org.bluez', path), 'org.freedesktop.DBus.Properties')
            device.Set('org.bluez.Device1', 'Trusted', dbus.Boolean(True))
        except Exception as exc:
            LOG.warning('Could not trust %s: %s', address, exc)
        host = {'name': name, 'address': address.upper()}
        callback = self.on_paired
        def finish():
            if callback:
                try:
                    callback(host)
                except Exception:
                    LOG.exception('on_paired callback failed')
            # Stop pairing after a successful pair; avoid racing a pending reply.
            with self.lock:
                pending = self._pending is not None
                active_now = self._pairing_active
            if active_now and not pending:
                self.stop_pairing(reason=f'Paired {name}.')
            return False
        GLib.idle_add(finish)

    def disconnect(self):
        with self.lock:
            self.generation += 1
            for channel in (self.control, self.interrupt):
                if channel:
                    try:
                        channel.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    channel.close()
            self.control = self.interrupt = None

    def connect(self, address):
        """Called by the single switching worker, never the event reader."""
        if address not in {d['address'] for d in self.devices()}:
            raise ValueError('Pair this computer with bluetoothctl first')
        with self.lock:
            self.disconnect()
            self.target = address
            self.error = ''
            self.outbound = True
            generation = self.generation
        try:
            control = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
            control.settimeout(5)
            try:
                control.connect((address, 17))
            except Exception:
                control.close()
                raise
            control.settimeout(None)
            self.accept_control(address, control, generation)
            interrupt = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_SEQPACKET, socket.BTPROTO_L2CAP)
            interrupt.settimeout(5)
            try:
                interrupt.connect((address, 19))
            except Exception:
                interrupt.close()
                raise
            with self.lock:
                if generation != self.generation or self.control is not control:
                    interrupt.close()
                    raise ConnectionError('Control connection closed during switch')
                if self.interrupt:
                    self.interrupt.close()
                interrupt.settimeout(0.2)
                self.interrupt = interrupt
        except Exception as exc:
            self.disconnect()
            self.error = str(exc)
            LOG.warning('Connection to %s failed: %s', address, exc)
        finally:
            with self.lock:
                self.outbound = False

    def send(self, report):
        with self.lock:
            if self.control and self.interrupt and report:
                try:
                    self.interrupt.send(report)
                except OSError as exc:
                    self.error = str(exc)
                    self.disconnect()

    def status(self):
        with self.lock:
            return {'target': self.target, 'connected': bool(self.control and self.interrupt), 'error': self.error}
