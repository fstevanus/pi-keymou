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
# Numeric Linux constants; some CPython builds omit the named attributes.
AF_BLUETOOTH = getattr(socket, 'AF_BLUETOOTH', 31)
SOCK_SEQPACKET = getattr(socket, 'SOCK_SEQPACKET', 5)
BTPROTO_L2CAP = getattr(socket, 'BTPROTO_L2CAP', 0)
BT_SECURITY = getattr(socket, 'BT_SECURITY', 4)
SOL_BLUETOOTH = getattr(socket, 'SOL_BLUETOOTH', 274)
HID_UUID = UUID
HID_UUIDS = {UUID, '00001124-0000-1000-8000-00805f9b34fb'}
DEFAULT_CONNECT_TIMEOUT = 20.0
AUTO_INBOUND_GRACE = 1.5


def _dbus_error(name, message=''):
    # dbus-python accepts (message, name=name); keep compatibility with tests/mocks.
    try:
        return dbus.exceptions.DBusException(message or name, name=name)
    except Exception:
        err = dbus.DBusException(message or name)
        try:
            err._dbus_error_name = name
        except Exception:
            pass
        return err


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
<attribute id="0x020e"><boolean value="false"/></attribute>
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
            raise _dbus_error('org.bluez.Error.Rejected', 'Service not authorized')


class Bluetooth:
    def __init__(self, adapter='hci0'):
        DBusGMainLoop(set_as_default=True)
        self.bus = dbus.SystemBus()
        self.lock = threading.RLock()
        self.target = None
        self.generation = 0
        self.outbound = False
        self.control = self.interrupt = None
        self.control_origin = self.interrupt_origin = None
        self._connecting = set()
        self.error = ''
        self.on_paired = None
        self.security = 'medium'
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
        self.listener = socket.socket(AF_BLUETOOTH, SOCK_SEQPACKET, BTPROTO_L2CAP)
        self._apply_socket_security(self.listener, self.security)
        self.listener.bind((self.address, 19))
        self.listener.listen(2)
        self.profile = Profile(self.bus, self)
        manager = dbus.Interface(self.bus.get_object('org.bluez', '/org/bluez'), 'org.bluez.ProfileManager1')
        # Explicit PSM: without it BlueZ does not open the control-channel
        # listener, so hosts dialing PSM 17 get "PSM not supported" refusals.
        manager.RegisterProfile(PATH, UUID, {'Name': 'Keymou', 'Role': 'server', 'PSM': dbus.UInt16(17), 'RequireAuthentication': True, 'RequireAuthorization': False, 'ServiceRecord': service_record()})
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

    def _normalize_address(self, address):
        return str(address or '').upper().strip()

    def _same_address(self, left, right):
        return bool(left) and bool(right) and self._normalize_address(left) == self._normalize_address(right)

    def _is_paired(self, address):
        address = self._normalize_address(address)
        try:
            return any(self._normalize_address(device.get('address')) == address for device in self.devices())
        except Exception:
            return False

    def _security_level(self, security):
        if security is None or security == '' or str(security).lower() == 'none':
            return None
        name = str(security).lower()
        levels = {'low': 1, 'medium': 2, 'high': 3, 'fips': 4}
        if name not in levels:
            raise ValueError(f'Unknown Bluetooth security level: {security}')
        return levels[name]

    def _apply_socket_security(self, channel, security='medium'):
        if getattr(socket, 'AF_BLUETOOTH', None) is None:
            raise ConnectionError('Bluetooth socket support is unavailable on this system')
        level = self._security_level(security)
        if level is None:
            return
        bt_security, sol_bluetooth = BT_SECURITY, SOL_BLUETOOTH
        if bt_security is None or sol_bluetooth is None:
            raise ConnectionError('Bluetooth socket security is unavailable on this system')
        try:
            channel.setsockopt(sol_bluetooth, bt_security, bytes([level, 0]))
        except OSError as exc:
            raise ConnectionError(f'Failed to enable Bluetooth security: {exc}') from exc

    def _close_channel(self, channel):
        if not channel:
            return
        try:
            channel.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        except Exception:
            pass
        try:
            channel.close()
        except Exception:
            pass

    def _set_error(self, message, *, generation=None):
        with self.lock:
            if generation is not None and generation != self.generation:
                return
            self.error = str(message)

    def accept_control(self, address, channel, generation=None, origin='inbound'):
        accepted = False
        origin = 'outbound' if origin == 'outbound' else 'inbound'
        with self.lock:
            same_target = self._same_address(address, self.target)
            generation_ok = generation is None or generation == self.generation
            # Accept selected paired host inbound control even during outbound.
            # Never let a stale outbound connect replace an established inbound channel.
            if same_target and generation_ok:
                if origin == 'outbound' and self.control and self.control_origin != 'outbound':
                    self._close_channel(channel)
                else:
                    if self.control:
                        self._close_channel(self.control)
                    self.control = channel
                    self.control_origin = origin
                    self.error = ''
                    accepted = True
            else:
                self._close_channel(channel)
        if accepted:
            threading.Thread(target=self._control_loop, args=(channel,), daemon=True).start()

    def _control_loop(self, channel):
        try:
            channel.settimeout(None)
        except Exception:
            pass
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
        except OSError as exc:
            LOG.debug('Control channel ended: %s', exc)
        except Exception:
            LOG.exception('Unexpected control channel error')
        finally:
            with self.lock:
                if self.control is channel:
                    # Only disconnect this connection generation; stale channels must not
                    # tear down a newer/complete connection.
                    self._disconnect_locked(reason='Control channel closed')

    def _accept_interrupt(self):
        while True:
            try:
                channel, peer = self.listener.accept()
            except OSError as exc:
                LOG.warning('Interrupt listener accept failed: %s', exc)
                time.sleep(0.2)
                continue
            except Exception:
                LOG.exception('Unexpected interrupt listener failure')
                time.sleep(0.2)
                continue
            try:
                with self.lock:
                    target = self.target
                    generation = self.generation
                    same_target = self._same_address(peer[0], target)
                    paired = same_target and self._is_paired(peer[0])
                if not same_target or not paired:
                    self._close_channel(channel)
                    continue
                # Accept selected paired host inbound even during outbound.
                try:
                    self._apply_socket_security(channel, getattr(self, 'security', 'medium'))
                except Exception as exc:
                    LOG.warning('Rejected interrupt connection from %s: %s', peer[0], exc)
                    self._close_channel(channel)
                    self._set_error('Bluetooth security negotiation failed', generation=generation)
                    continue
                try:
                    channel.settimeout(0.5)
                except Exception:
                    pass
                with self.lock:
                    if not self._same_address(peer[0], self.target) or generation != self.generation:
                        self._close_channel(channel)
                        continue
                    # Only replace the interrupt channel when the control channel belongs
                    # to the same inbound connection attempt. This prevents an old outbound
                    # control+new inbound interrupt mix.
                    if self.control and self.control_origin == 'outbound':
                        # Keep current control; inbound interrupt can't be paired with it safely.
                        # Let outbound finish/fail on its own; do not close existing interrupt.
                        self._close_channel(channel)
                        continue
                    if self.interrupt:
                        self._close_channel(self.interrupt)
                    self.interrupt = channel
                    self.interrupt_origin = 'inbound'
                    self.error = ''
                    LOG.info('Accepted inbound interrupt channel from %s', peer[0])
            except Exception:
                LOG.exception('Failed while handling inbound interrupt connection')
                try:
                    self._close_channel(channel)
                except Exception:
                    pass

    def _disconnect_locked(self, *, forget_target=False, reason=''):
        self.generation += 1
        if forget_target:
            self.target = None
        if reason:
            self.error = str(reason)
        channels = (self.control, self.interrupt)
        self.control = self.interrupt = None
        self.control_origin = self.interrupt_origin = None
        self.outbound = False
        connecting = list(self._connecting)
        self._connecting.clear()
        for channel in channels:
            self._close_channel(channel)
        for channel in connecting:
            self._close_channel(channel)

    def interrupt_connect(self):
        """Abort any in-flight outbound connect by closing its sockets."""
        with self.lock:
            sockets = list(self._connecting)
        for channel in sockets:
            self._close_channel(channel)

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

    def start_pairing(self, timeout=PAIRING_WINDOW_SECONDS):
        try:
            timeout = int(timeout)
        except (TypeError, ValueError):
            raise ValueError('Pairing timeout must be a whole number of seconds')
        if timeout <= 0:
            raise ValueError('Pairing timeout must be positive')
        with self.lock:
            was_active = self._pairing_active
            self._pairing_active = True
            self._pairing_deadline = time.monotonic() + timeout
            self._pairing_timeout_seconds = timeout
            self._pairing_message = f'Pairing window is open for {timeout} seconds.'
            if not was_active:
                self._pairing_display = None
                self._pending = None
        try:
            self._set_adapter('Pairable', dbus.Boolean(True))
            self._set_adapter('Discoverable', dbus.Boolean(True))
        except Exception as exc:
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
            timeout = int(getattr(self, '_pairing_timeout_seconds', PAIRING_WINDOW_SECONDS))
            self._pairing_timer = GLib.timeout_add_seconds(timeout, self._pairing_timeout)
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
                    err(_dbus_error('org.bluez.Error.Rejected'))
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
                err(_dbus_error('org.bluez.Error.Rejected'))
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
                err(_dbus_error('org.bluez.Error.Rejected'))
        except ValueError:
            try:
                err(_dbus_error('org.bluez.Error.Rejected'))
            except Exception:
                pass
            raise
        except Exception:
            try:
                err(_dbus_error('org.bluez.Error.Rejected'))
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
                err(_dbus_error('org.bluez.Error.Rejected'))
                return
            if self._pending is not None:
                err(_dbus_error('org.bluez.Error.Rejected'))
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

    def disconnect(self, *, forget_target=False, reason=''):
        with self.lock:
            self._disconnect_locked(forget_target=forget_target, reason=reason)

    def remove_device(self, address, *, disconnect=False):
        address = self._normalize_address(address)
        with self.lock:
            is_target = self._same_address(self.target, address)
        if disconnect and is_target:
            self.disconnect(forget_target=True)
        path = self._device_path(address)
        try:
            adapter = dbus.Interface(self.bus.get_object('org.bluez', self.adapter_path), 'org.bluez.Adapter1')
            adapter.RemoveDevice(path)
        except dbus.DBusException as exc:
            name = getattr(exc, 'get_dbus_name', lambda: '')()
            if name != 'org.bluez.Error.DoesNotExist':
                raise
        with self.lock:
            if self._same_address(self.target, address):
                self.target = None
                self.error = ''

    def connect(self, address, mode='auto', timeout=DEFAULT_CONNECT_TIMEOUT, security='medium'):
        """Connect to a paired host.

        mode:
          - 'auto': brief inbound grace, then outbound fallback.
          - 'host': select target and wait for inbound connections (no outbound).
          - 'device': outbound connect.
        """
        address = self._normalize_address(address)
        mode = str(mode or 'auto').lower()
        if mode not in ('auto', 'host', 'device'):
            raise ValueError("mode must be 'auto', 'host', or 'device'")
        try:
            timeout = float(timeout)
        except (TypeError, ValueError):
            raise ValueError('timeout must be a number of seconds')
        if timeout <= 0:
            raise ValueError('timeout must be positive')

        if address not in {self._normalize_address(d['address']) for d in self.devices()}:
            raise ValueError('Pair this computer with bluetoothctl first')

        with self.lock:
            if self._same_address(self.target, address) and (mode == 'host' or self.control or self.interrupt):
                # Keep an existing selection/connection to this target; tearing it
                # down would kill a host-initiated connection in progress.
                self.security = security
                self.error = ''
                return
            self.disconnect()
            self.target = address
            self.error = ''
            self.security = security
            generation = self.generation

        def connected():
            with self.lock:
                return generation == self.generation and self._same_address(self.target, address) and bool(self.control and self.interrupt)

        deadline = time.monotonic() + timeout
        inbound_grace = min(AUTO_INBOUND_GRACE, timeout)
        if mode == 'host':
            return  # Leave listeners available indefinitely; no retry teardown.
        if mode == 'auto':
            grace_deadline = time.monotonic() + (timeout if mode == 'host' else inbound_grace)
            while time.monotonic() < grace_deadline and time.monotonic() < deadline:
                if connected():
                    return
                time.sleep(0.05)
            if mode == 'host':
                if connected():
                    return
                self._set_error('Timed out waiting for host to connect', generation=generation)
                raise TimeoutError(f'Timed out waiting for host {address} to connect')

        if connected():
            return

        with self.lock:
            if generation != self.generation or not self._same_address(self.target, address):
                raise ConnectionError('Connection attempt was superseded')
            self.outbound = True
        control = None
        interrupt = None
        try:
            control = socket.socket(AF_BLUETOOTH, SOCK_SEQPACKET, BTPROTO_L2CAP)
            with self.lock:
                self._connecting.add(control)
            try:
                remaining = max(0.1, deadline - time.monotonic())
                control.settimeout(remaining)
                self._apply_socket_security(control, security)
                control.connect((address, 17))
                control.settimeout(None)
            except Exception:
                with self.lock:
                    self._connecting.discard(control)
                self._close_channel(control)
                control = None
                raise
            with self.lock:
                self._connecting.discard(control)
            self.accept_control(address, control, generation, origin='outbound')

            if connected():
                return

            with self.lock:
                current_control = self.control
                control_owned = current_control is control
                control_origin = self.control_origin
                has_interrupt = self.interrupt is not None
            if not control_owned:
                # Inbound may have taken over control; if fully connected, we're done.
                if connected():
                    return
                # If inbound control exists, do not attach an outbound interrupt to it.
                if current_control is not None and control_origin != 'outbound':
                    raise ConnectionError('Inbound control connection took over before outbound interrupt completed')
                raise ConnectionError('Control connection was not accepted')

            interrupt = socket.socket(AF_BLUETOOTH, SOCK_SEQPACKET, BTPROTO_L2CAP)
            with self.lock:
                self._connecting.add(interrupt)
            try:
                remaining = max(0.1, deadline - time.monotonic())
                interrupt.settimeout(remaining)
                self._apply_socket_security(interrupt, security)
                interrupt.connect((address, 19))
            except Exception:
                with self.lock:
                    self._connecting.discard(interrupt)
                self._close_channel(interrupt)
                interrupt = None
                raise
            with self.lock:
                self._connecting.discard(interrupt)
            with self.lock:
                if generation != self.generation or not self._same_address(self.target, address):
                    self._close_channel(interrupt)
                    raise ConnectionError('Connection attempt was superseded')
                if self.control is not control:
                    self._close_channel(interrupt)
                    if self.control and self.interrupt:
                        return
                    raise ConnectionError('Control connection was replaced before interrupt completed')
                # Do not replace an inbound interrupt with outbound interrupt.
                if self.interrupt and self.interrupt_origin != 'outbound':
                    self._close_channel(interrupt)
                    if self.control and self.interrupt:
                        return
                    raise ConnectionError('Inbound interrupt connection took over before outbound interrupt completed')
                if self.interrupt and self.interrupt is not interrupt:
                    self._close_channel(self.interrupt)
                interrupt.settimeout(0.5)
                self.interrupt = interrupt
                self.interrupt_origin = 'outbound'
                self.error = ''
            LOG.info('Connected outbound HID channels to %s', address)
        except Exception as exc:
            if connected():
                LOG.info('Inbound connection completed while outbound connect was in progress for %s', address)
                return
            control_to_close = None
            interrupt_to_close = None
            with self.lock:
                should_report = generation == self.generation and self._same_address(self.target, address)
                if should_report:
                    # Never tear down a connection we don't own. Inbound may have completed
                    # with different channel objects.
                    if self.control is control:
                        self.control = None
                        self.control_origin = None
                        control_to_close = control
                    if interrupt is not None and self.interrupt is interrupt:
                        self.interrupt = None
                        self.interrupt_origin = None
                        interrupt_to_close = interrupt
                    # If neither channel is ours but connection is not complete, record error
                    # without bumping generation or closing someone else's channels.
                    self.error = str(exc)
            if control_to_close:
                self._close_channel(control_to_close)
            if interrupt_to_close:
                self._close_channel(interrupt_to_close)
            # Also close locally created sockets that never became current.
            try:
                if control is not None and control_to_close is not control:
                    with self.lock:
                        is_current = self.control is control
                    if not is_current:
                        self._close_channel(control)
            except Exception:
                pass
            try:
                if interrupt is not None and interrupt_to_close is not interrupt:
                    with self.lock:
                        is_current = self.interrupt is interrupt
                    if not is_current:
                        self._close_channel(interrupt)
            except Exception:
                pass
            LOG.warning('Connection to %s failed (%s): %s', address, type(exc).__name__, exc)
            raise
        finally:
            with self.lock:
                if generation == self.generation and self._same_address(self.target, address):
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
