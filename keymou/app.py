"""Headless USB input capture, switching, and local dashboard."""
import argparse
import functools
import hmac
import json
import logging
import os
import queue
import select
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from evdev import InputDevice, ecodes as E, list_devices

from .bluetooth import Bluetooth
from .hid import CONSUMER_KEY_BITS, ConsumerControl, Keyboard, KeyboardRolloverError, Mouse

LOG = logging.getLogger(__name__)


def normalize_address(address):
    if not isinstance(address, str):
        raise ValueError('Host address must be text')
    address = address.strip().upper()
    if not address:
        raise ValueError('Host address is required')
    return address


def normalize_shortcut(shortcut, *, allow_none=False):
    if shortcut is None and allow_none:
        return None
    if isinstance(shortcut, bool) or not isinstance(shortcut, int) or not 1 <= shortcut <= 10:
        raise ValueError('Shortcut must be an integer from 1 to 10')
    return shortcut


def normalize_connection_mode(mode, *, default='auto'):
    if mode is None:
        return default
    if not isinstance(mode, str):
        raise ValueError('Connection mode must be text')
    mode = mode.strip().lower()
    if mode not in {'auto', 'host', 'device'}:
        raise ValueError("Connection mode must be 'auto', 'host', or 'device'")
    return mode


def normalize_hosts(hosts):
    if hosts is None:
        return []
    if not isinstance(hosts, list):
        raise ValueError('hosts must be a list')
    normalized = []
    seen_addresses = set()
    used_shortcuts = set()
    for index, host in enumerate(hosts):
        if not isinstance(host, dict):
            raise ValueError('Each host must be an object')
        name = host.get('name')
        if not isinstance(name, str) or not name.strip():
            raise ValueError('Host name is required')
        address = normalize_address(host.get('address', ''))
        if address in seen_addresses:
            raise ValueError(f'Duplicate host address: {address}')
        shortcut = host.get('shortcut', index + 1)
        shortcut = normalize_shortcut(shortcut)
        if shortcut in used_shortcuts:
            raise ValueError(f'Duplicate shortcut F{shortcut}')
        connection_mode = normalize_connection_mode(host.get('connection_mode', 'auto'))
        seen_addresses.add(address)
        used_shortcuts.add(shortcut)
        normalized.append({'name': name.strip(), 'address': address, 'shortcut': shortcut,
                           'connection_mode': connection_mode})
    if len(normalized) > 10:
        raise ValueError('Configure up to ten hosts')
    return normalized


def normalize_config(config):
    if not isinstance(config, dict):
        raise ValueError('Configuration must be a JSON object')
    config.setdefault('token', '')
    config.setdefault('hosts', [])
    config.setdefault('devices', [])
    config.setdefault('reconnect', True)
    config.setdefault('lcd', True)
    if not isinstance(config['lcd'], bool):
        raise ValueError('lcd must be true or false')
    config['hosts'] = normalize_hosts(config.get('hosts', []))
    last_host = config.get('last_host')
    if last_host is None or last_host == '':
        config.pop('last_host', None)
    else:
        config['last_host'] = normalize_address(last_host)
    return config


class Bridge:
    def __init__(self, config, config_path=None):
        self.config = normalize_config(config)
        self.config_path = Path(config_path) if config_path else None
        self.bluetooth = Bluetooth(self.config.get('adapter', 'hci0'))
        self.keyboard, self.consumer, self.mouse = Keyboard(), ConsumerControl(), Mouse()
        self.lock = threading.RLock()
        self.lcd = LcdController(self)
        self.pressed = set()
        self.suppressed = set()
        self.inputs = {}
        self.paused = False
        self.resume_pending = False
        self.switching = False
        self.pending_address = None
        self.requests = queue.Queue(maxsize=3)
        self.bluetooth.on_paired = self.paired
        self.last_attempt = 0.0
        threading.Thread(target=self._switch_worker, daemon=True).start()
        threading.Thread(target=self._reconnect_worker, daemon=True).start()

    def save(self):
        if self.config_path:
            temporary = self.config_path.with_suffix('.tmp')
            with open(temporary, 'w', opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
                json.dump(self.config, stream, indent=2)
            temporary.chmod(0o600)
            temporary.replace(self.config_path)

    def _host_index(self, address):
        address = normalize_address(address)
        return next((i for i, h in enumerate(self.config['hosts']) if h['address'].upper() == address), None)

    def _host_by_address(self, address):
        index = self._host_index(address)
        return None if index is None else self.config['hosts'][index]

    def _host_by_shortcut(self, shortcut):
        shortcut = normalize_shortcut(shortcut)
        return next((h for h in self.config['hosts'] if h.get('shortcut') == shortcut), None)

    def _shortcut_owner(self, shortcut, *, exclude_address=None):
        shortcut = normalize_shortcut(shortcut)
        exclude = None if exclude_address is None else normalize_address(exclude_address)
        return next((h for h in self.config['hosts']
                     if h.get('shortcut') == shortcut and h['address'].upper() != exclude), None)

    def _next_shortcut(self):
        used = {h.get('shortcut') for h in self.config['hosts']}
        for shortcut in range(1, 11):
            if shortcut not in used:
                return shortcut
        return None

    def paired(self, host):
        try:
            with self.lock:
                hosts = self.config['hosts']
                address = normalize_address(host['address'])
                name = host.get('name')
                if not isinstance(name, str) or not name.strip():
                    name = address
                index = self._host_index(address)
                if index is None:
                    if len(hosts) >= 10:
                        raise ValueError('All ten computer slots are occupied')
                    shortcut = self._next_shortcut()
                    if shortcut is None:
                        raise ValueError('All ten computer slots are occupied')
                    hosts.append({'name': name.strip(), 'address': address, 'shortcut': shortcut,
                                  'connection_mode': 'auto'})
                else:
                    existing = hosts[index]
                    hosts[index] = {'name': name.strip(), 'address': address,
                                    'shortcut': existing.get('shortcut'),
                                    'connection_mode': existing.get('connection_mode', 'auto')}
                self.config['hosts'] = normalize_hosts(hosts)
                self.save()
            self.request_address(address)
        except Exception:
            LOG.exception('Could not save or select paired computer')

    def _reconnect_worker(self):
        while True:
            time.sleep(5)
            with self.lock:
                address = self.config.get('last_host')
                status = self.bluetooth.status()
                connected = status.get('connected')
                target = normalize_address(status.get('target') or '') if status.get('target') else None
                # Only auto-dial when nothing is selected or waiting. If a target
                # is set, a switch is pending or a host-initiated connection is
                # being waited for; auto-restoring another host would tear it down.
                if (not self.config.get('reconnect', True) or not address or self.switching
                        or target is not None
                        or self.pending_address is not None or not self.requests.empty() or connected
                        or self.bluetooth.pairing_status().get('active')
                        or time.monotonic() - self.last_attempt < 15):
                    continue
                host = self._host_by_address(address)
                if host is None:
                    continue
                mode = normalize_connection_mode(host.get('connection_mode', 'auto'))
                # Host-initiated mode waits for the computer to connect to the Pi.
                # Do not repeatedly force outbound connects; also avoid retry loops
                # when this target is already the one we're waiting on.
                if mode == 'host' and target == host['address'].upper():
                    continue
                try:
                    self.requests.put_nowait(host['address'])
                    self.pending_address = host['address']
                except queue.Full:
                    pass

    def request(self, slot):
        if not isinstance(slot, int) or isinstance(slot, bool) or not 0 <= slot < len(self.config['hosts']):
            raise ValueError('Unknown computer slot')
        return self.request_address(self.config['hosts'][slot]['address'])

    def request_address(self, address):
        address = normalize_address(address)
        with self.lock:
            if self._host_by_address(address) is None:
                raise ValueError('Unknown computer')
            if self.switching or self.pending_address is not None:
                # Interruptible switching: abort the in-flight attempt and queue
                # the new selection instead of refusing while connecting.
                self.bluetooth.interrupt_connect()
            try:
                self.requests.put_nowait(address)
            except queue.Full:
                raise ValueError('Too many switches queued')
            self.pending_address = address
        return address

    def _clear_pending(self, address):
        with self.lock:
            if self.pending_address == address:
                self.pending_address = None

    def set_shortcut(self, address, shortcut):
        address = normalize_address(address)
        shortcut = normalize_shortcut(shortcut)
        with self.lock:
            host = self._host_by_address(address)
            if host is None:
                raise ValueError('Unknown computer')
            owner = self._shortcut_owner(shortcut, exclude_address=address)
            if owner is host:
                return host
            if owner is not None:
                owner_shortcut = host.get('shortcut')
                owner['shortcut'] = owner_shortcut
            host['shortcut'] = shortcut
            self.config['hosts'] = normalize_hosts(self.config['hosts'])
            self.save()
            return host

    def set_connection_mode(self, address, mode):
        address = normalize_address(address)
        mode = normalize_connection_mode(mode)
        with self.lock:
            host = self._host_by_address(address)
            if host is None:
                raise ValueError('Unknown computer')
            host['connection_mode'] = mode
            self.config['hosts'] = normalize_hosts(self.config['hosts'])
            self.save()
            return host

    def reorder_hosts(self, addresses):
        """Reorder hosts; the dashboard order defines the F1..F10 shortcuts."""
        if not isinstance(addresses, list):
            raise ValueError('Expected a list of addresses in order')
        normalized = [normalize_address(a) for a in addresses]
        with self.lock:
            current = {h['address'].upper(): h for h in self.config['hosts']}
            if len(normalized) != len(current) or set(normalized) != set(current):
                raise ValueError('Reorder must include each configured computer exactly once')
            if self.switching or self.pending_address is not None or not self.requests.empty():
                raise ValueError('Cannot reorder while a switch is queued')
            self.config['hosts'] = []
            for index, address in enumerate(normalized, start=1):
                host = dict(current[address])
                host['shortcut'] = index
                self.config['hosts'].append(host)
            self.config['hosts'] = normalize_hosts(self.config['hosts'])
            self.save()
            return [dict(h) for h in self.config['hosts']]

    def forget_host(self, address):
        address = normalize_address(address)
        with self.lock:
            host = self._host_by_address(address)
            if host is None:
                raise ValueError('Unknown computer')
            # Simplest safe behavior: reject if switching/pending for that address.
            if self.switching or self.pending_address == address:
                raise ValueError('Cannot forget a computer while it is being switched')
            status_target = self.bluetooth.status().get('target')
            is_target = bool(status_target) and normalize_address(status_target) == address
            # Keep selection serialized with bond removal and config mutation.
            # If removal fails, leave the saved host intact.
            self.bluetooth.remove_device(address, disconnect=is_target)
            self.config['hosts'] = [h for h in self.config['hosts'] if h['address'].upper() != address]
            last_host = self.config.get('last_host')
            if last_host and normalize_address(last_host) == address:
                self.config.pop('last_host', None)
            if self.pending_address == address:
                self.pending_address = None
            self.save()
            return host

    def release(self):
        self.bluetooth.send(self.keyboard.release_all())
        self.bluetooth.send(self.consumer.release_all())
        self.bluetooth.send(self.mouse.release_all())

    def set_paused(self, paused=None):
        with self.lock:
            if paused is None:
                paused = not self.paused
            if self.paused == paused:
                return
            changed = []
            operation = 'ungrab' if paused else 'grab'
            rollback = 'grab' if paused else 'ungrab'
            try:
                for device in self.inputs.values():
                    getattr(device, operation)()
                    changed.append(device)
            except OSError:
                LOG.exception('Cannot %s input devices', operation)
                for device in changed:
                    try:
                        getattr(device, rollback)()
                    except OSError:
                        LOG.exception('Cannot restore input grab state')
                return
            self.release()
            self.paused = paused
            self.resume_pending = False
            self.suppressed.update(self.pressed)

    def _switch_worker(self):
        while True:
            address = self.requests.get()
            try:
                with self.lock:
                    host = self._host_by_address(address)
                    if host is None:
                        LOG.warning('Skipping switch to removed computer %s', address)
                        continue
                    self.switching = True
                    self.last_attempt = time.monotonic()
                    self.config['last_host'] = host['address'].upper()
                    target_address = host['address'].upper()
                    connection_mode = normalize_connection_mode(host.get('connection_mode', 'auto'))
                    try:
                        self.save()
                    except OSError:
                        LOG.exception('Cannot persist selected computer')
                    self.release()
                    self.suppressed.update(self.pressed)
                try:
                    self.bluetooth.connect(target_address, mode=connection_mode)
                except Exception:
                    LOG.exception('Switch failed')
            finally:
                with self.lock:
                    self.switching = False
                self._clear_pending(address)
                self.requests.task_done()

    def event(self, event):
        with self.lock:
            if event.type == E.EV_SYN and event.code == E.SYN_DROPPED:
                self.release()
                self.suppressed.update(self.pressed)
                return
            if event.type == E.EV_KEY:
                if event.value == 1:
                    self.pressed.add(event.code)
                elif event.value == 0:
                    self.pressed.discard(event.code)
                ctrl = bool(self.pressed & {E.KEY_LEFTCTRL, E.KEY_RIGHTCTRL})
                alt = bool(self.pressed & {E.KEY_LEFTALT, E.KEY_RIGHTALT})
                if self.resume_pending and event.value == 0 and not self.pressed & {
                        E.KEY_LEFTCTRL, E.KEY_RIGHTCTRL, E.KEY_LEFTALT,
                        E.KEY_RIGHTALT, E.KEY_ESC}:
                    self.resume_pending = False
                    self.set_paused(False)
                if event.value == 1 and ctrl and alt:
                    if E.KEY_F1 <= event.code <= E.KEY_F10 and not self.paused:
                        self.suppressed.add(event.code)
                        shortcut = event.code - E.KEY_F1 + 1
                        host = self._host_by_shortcut(shortcut)
                        if host is not None:
                            try:
                                self.request_address(host['address'])
                            except ValueError as exc:
                                LOG.warning('%s', exc)
                        return
                    if event.code == E.KEY_ESC:
                        if self.paused:
                            self.suppressed.add(event.code)
                            self.resume_pending = True
                        else:
                            self.set_paused(True)
                        return
                if event.code in self.suppressed:
                    if event.value == 0:
                        self.suppressed.discard(event.code)
                    return
                if self.paused or self.switching:
                    if event.value:
                        self.suppressed.add(event.code)
                    return
                try:
                    if event.code >= E.BTN_MOUSE:
                        report = self.mouse.button(event.code, event.value)
                    else:
                        report = self.consumer.press(event.code, event.value)
                        if report is None:
                            report = self.keyboard.press(event.code, event.value)
                    self.bluetooth.send(report)
                except KeyboardRolloverError:
                    self.release()
                    self.suppressed.update(self.pressed)
            elif event.type == E.EV_REL and not self.paused and not self.switching:
                values = {E.REL_X: 'dx', E.REL_Y: 'dy', E.REL_WHEEL: 'wheel'}
                if event.code in values:
                    for report in self.mouse.move(**{values[event.code]: event.value}):
                        self.bluetooth.send(report)

    def event_batch(self, events):
        """Combine queued relative axes, flushing before clicks or other events.

        Reading an evdev batch already costs a syscall; combining its movement
        needs no extra timer and avoids queuing separate X and Y HID packets.
        """
        motion = {'dx': 0, 'dy': 0, 'wheel': 0}
        axes = {E.REL_X: 'dx', E.REL_Y: 'dy', E.REL_WHEEL: 'wheel'}

        def flush():
            with self.lock:
                if not self.paused and not self.switching:
                    for report in self.mouse.move(**motion):
                        self.bluetooth.send(report)
            for axis in motion:
                motion[axis] = 0

        for event in events:
            if event.type == E.EV_REL and event.code in axes:
                motion[axes[event.code]] += event.value
            elif event.type == E.EV_SYN and event.code == 0:  # SYN_REPORT
                continue
            else:
                if event.type == E.EV_SYN and event.code == E.SYN_DROPPED:
                    for axis in motion:
                        motion[axis] = 0
                flush()
                self.event(event)
        flush()

    def capture(self):
        last_scan = 0
        try:
            while True:
                if time.monotonic() - last_scan > 2:
                    self._scan()
                    last_scan = time.monotonic()
                ready, _, _ = select.select(list(self.inputs.values()), [], [], 0.2)
                for device in ready:
                    try:
                        self.event_batch(device.read())
                    except OSError:
                        with self.lock:
                            self.release()
                            self.pressed.clear()
                            self.suppressed.clear()
                        self.inputs.pop(device.path, None)
                        device.close()
        finally:
            self.release()
            for device in self.inputs.values():
                device.close()

    def _scan(self):
        selected = self.config.get('devices', [])
        paths = [str(Path(p).resolve()) for p in selected] if selected else list_devices()
        for path in paths:
            if path in self.inputs:
                continue
            device = None
            try:
                device = InputDevice(path)
                capabilities = device.capabilities()
                keys = capabilities.get(E.EV_KEY, [])
                is_input = E.KEY_A in keys or E.BTN_LEFT in keys or any(
                    code in CONSUMER_KEY_BITS for code in keys)
                # Automatic mode captures USB only. Explicit paths support other buses.
                if not is_input or (not selected and device.info.bustype != E.BUS_USB):
                    device.close()
                    continue
                with self.lock:
                    if not self.paused:
                        device.grab()
                    self.inputs[path] = device
                LOG.info('Captured %s (%s)', device.name, path)
            except OSError as exc:
                if device:
                    device.close()
                LOG.warning('Cannot capture %s: %s', path, exc)

    def set_lcd(self, enabled):
        if not isinstance(enabled, bool):
            raise ValueError('enabled must be true or false')
        if enabled:
            try:
                self.lcd.start()
            except Exception as exc:
                raise ValueError(f'LCD unavailable: {exc}') from exc
        else:
            self.lcd.stop()
        with self.lock:
            self.config['lcd'] = enabled
            self.save()

    def status(self):
        with self.lock:
            hosts = [dict(host) for host in self.config['hosts']]
            inputs = [d.name for d in list(self.inputs.values())]
            pending = self.pending_address
        status = self.bluetooth.status()
        status['target'] = normalize_address(status.get('target') or '') if status.get('target') else None
        lcd = self.lcd.status() if getattr(self, 'lcd', None) else {'active': False, 'error': ''}
        return {**status, 'paused': self.paused, 'switching': self.switching or pending is not None,
                'pending_target': pending, 'hosts': hosts, 'inputs': inputs,
                'pairing': self.bluetooth.pairing_status(), 'lcd': lcd}


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, bridge, token, **kwargs):
        self.bridge, self.token = bridge, token
        super().__init__(*args, **kwargs)

    def reply(self, code, body, content_type='application/json'):
        payload = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(payload)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def authorized(self):
        return not self.token or hmac.compare_digest(self.headers.get('Authorization', ''), 'Bearer ' + self.token)

    def do_GET(self):
        if self.path == '/':
            return self.reply(200, Path(__file__).with_name('dashboard.html').read_text(), 'text/html; charset=utf-8')
        if not self.authorized():
            return self.reply(401, {'error': 'Enter the dashboard token'})
        if self.path == '/api/status':
            return self.reply(200, self.bridge.status())
        if self.path == '/api/paired':
            return self.reply(200, self.bridge.bluetooth.devices())
        self.reply(404, {'error': 'Not found'})

    def do_POST(self):
        # Reject cross-site browser writes even on token-free private networks.
        from urllib.parse import urlsplit
        origin = self.headers.get('Origin')
        if (self.headers.get('Sec-Fetch-Site') == 'cross-site'
                or (origin and urlsplit(origin).netloc != self.headers.get('Host'))):
            return self.reply(403, {'error': 'Cross-origin requests are not allowed'})
        if self.headers.get('Content-Type', '').split(';')[0].strip() != 'application/json':
            return self.reply(415, {'error': 'Expected application/json'})
        if not self.authorized():
            return self.reply(401, {'error': 'Invalid token'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 1024:
                raise ValueError('Invalid request size')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('Expected a JSON object')
            if self.path == '/api/switch':
                if 'address' in data:
                    self.bridge.request_address(data['address'])
                else:
                    self.bridge.request(data['slot'])
            elif self.path == '/api/host/shortcut':
                self.bridge.set_shortcut(data['address'], data['shortcut'])
            elif self.path == '/api/host/reorder':
                self.bridge.reorder_hosts(data['addresses'])
            elif self.path == '/api/host/mode':
                self.bridge.set_connection_mode(data['address'], data['mode'])
            elif self.path == '/api/host/forget':
                self.bridge.forget_host(data['address'])
            elif self.path == '/api/pair/start':
                with self.bridge.lock:
                    if len(self.bridge.config['hosts']) >= 10:
                        raise ValueError('All ten computer slots are occupied')
                self.bridge.bluetooth.start_pairing()
            elif self.path == '/api/pair/stop':
                self.bridge.bluetooth.stop_pairing()
            elif self.path == '/api/pair/answer':
                self.bridge.bluetooth.answer_pairing(accept=data.get('accept', False), passkey=data.get('passkey'))
            elif self.path == '/api/pause':
                self.bridge.set_paused()
            elif self.path == '/api/lcd':
                self.bridge.set_lcd(data.get('enabled'))
            else:
                return self.reply(404, {'error': 'Not found'})
            self.reply(202, {'ok': True})
        except (ValueError, KeyError, TypeError) as exc:
            self.reply(400, {'error': str(exc)})
        except Exception:
            LOG.exception('Dashboard action failed')
            self.reply(503, {'error': 'Bluetooth action failed; check service logs and try again'})


def lcd_status_lines(status):
    """Map bridge status to the two 16-column LCD lines."""
    line1 = time.strftime('%d/%m ') + time.strftime('%a') + time.strftime(' %H:%M')
    host = next((h for h in status.get('hosts', []) if h.get('address', '').upper() == (status.get('target') or '').upper()), None)
    name = (host or {}).get('name')
    if status.get('switching'):
        line2 = 'Switching…'
    elif status.get('paused'):
        line2 = 'Paused'
    elif status.get('pairing', {}).get('active'):
        line2 = 'Pairing mode on'
    elif status.get('connected'):
        line2 = name or status.get('target') or 'Connected'
    else:
        line2 = 'No connection'
    return line1, line2


class LcdController:
    def __init__(self, bridge):
        self.bridge = bridge
        self.lock = threading.Lock()
        self.thread = None
        self.stop_event = None
        self.error = ''

    def status(self):
        return {'active': self.thread is not None and self.thread.is_alive(),
                'error': self.error}

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return
            try:
                from .lcd import Lcd1602
                lcd = Lcd1602.detect(lambda number: __import__('smbus2').SMBus(number))
            except ImportError:
                self.error = 'smbus2 is not installed'
                LOG.info('LCD disabled: %s', self.error)
                raise OSError(self.error)
            except Exception as exc:
                self.error = str(exc)
                LOG.info('LCD disabled: %s', exc)
                raise
            LOG.info('LCD status display enabled')
            self.error = ''
            stop = threading.Event()

            def loop():
                last = None
                try:
                    while not stop.wait(1):
                        try:
                            lines = lcd_status_lines(self.bridge.status())
                            if lines != last:
                                lcd.text(*lines)
                                last = lines
                        except Exception:
                            LOG.exception('LCD update failed; disabling LCD')
                            self.error = 'LCD update failed'
                            break
                finally:
                    lcd.close()

            thread = threading.Thread(target=loop, daemon=True)
            self.stop_event = stop
            self.thread = thread
            thread.start()

    def stop(self):
        with self.lock:
            stop, thread = self.stop_event, self.thread
            self.stop_event = self.thread = None
            self.error = ''
            if stop:
                stop.set()
            if thread:
                thread.join(timeout=2)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default='/etc/keymou.json')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    config = json.loads(Path(args.config).read_text())
    config.setdefault('token', '')
    if not isinstance(config['token'], str) or (config['token'] and (len(config['token']) < 24 or config['token'] == 'REPLACE_WITH_A_RANDOM_TOKEN')):
        parser.error('Set a random dashboard token of at least 24 characters')
    try:
        config = normalize_config(config)
    except ValueError as exc:
        parser.error(str(exc))
    bridge = Bridge(config, args.config)
    server = ThreadingHTTPServer((config.get('listen', '127.0.0.1'), config.get('port', 8080)),
                                functools.partial(Handler, bridge=bridge, token=config['token']))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if config.get('connect_on_start', False) and config['hosts'] and not config.get('last_host'):
        bridge.request(0)
    if config.get('lcd', True):
        try:
            bridge.lcd.start()
        except Exception:
            pass
    try:
        bridge.capture()
    finally:
        bridge.lcd.stop()
        server.shutdown()
        bridge.bluetooth.disconnect()


if __name__ == '__main__':
    main()
