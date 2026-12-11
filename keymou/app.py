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
from .hid import Keyboard, KeyboardRolloverError, Mouse

LOG = logging.getLogger(__name__)


class Bridge:
    def __init__(self, config, config_path=None):
        self.config = config
        self.config_path = Path(config_path) if config_path else None
        self.bluetooth = Bluetooth(config.get('adapter', 'hci0'))
        self.keyboard, self.mouse = Keyboard(), Mouse()
        self.lock = threading.RLock()
        self.pressed = set()
        self.suppressed = set()
        self.inputs = {}
        self.paused = False
        self.switching = False
        self.requests = queue.Queue(maxsize=1)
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

    def paired(self, host):
        try:
            with self.lock:
                hosts = self.config['hosts']
                slot = next((i for i, h in enumerate(hosts) if h['address'].upper() == host['address'].upper()), None)
                if slot is None:
                    if len(hosts) >= 10:
                        raise ValueError('All ten computer slots are occupied')
                    hosts.append(host)
                    slot = len(hosts) - 1
                else:
                    hosts[slot] = host
                self.save()
            self.request(slot)
        except Exception:
            LOG.exception('Could not save or select paired computer')

    def _reconnect_worker(self):
        while True:
            time.sleep(5)
            with self.lock:
                address = self.config.get('last_host')
                if (not self.config.get('reconnect', True) or not address or self.switching
                        or not self.requests.empty() or self.bluetooth.status()['connected']
                        or self.bluetooth.pairing_status().get('active')
                        or time.monotonic() - self.last_attempt < 15):
                    continue
                slot = next((i for i, h in enumerate(self.config['hosts']) if h['address'].upper() == address), None)
                if slot is not None:
                    try:
                        self.requests.put_nowait(slot)
                    except queue.Full:
                        pass

    def request(self, slot):
        if not isinstance(slot, int) or isinstance(slot, bool) or not 0 <= slot < len(self.config['hosts']):
            raise ValueError('Unknown computer slot')
        try:
            self.requests.put_nowait(slot)
        except queue.Full:
            raise ValueError('A switch is already queued')

    def release(self):
        self.bluetooth.send(self.keyboard.release_all())
        self.bluetooth.send(self.mouse.release_all())

    def _switch_worker(self):
        while True:
            slot = self.requests.get()
            with self.lock:
                self.switching = True
                self.last_attempt = time.monotonic()
                self.config['last_host'] = self.config['hosts'][slot]['address'].upper()
                try:
                    self.save()
                except OSError:
                    LOG.exception('Cannot persist selected computer')
                self.release()
                self.suppressed.update(self.pressed)
            try:
                self.bluetooth.connect(self.config['hosts'][slot]['address'].upper())
            except Exception:
                LOG.exception('Switch failed')
            finally:
                with self.lock:
                    self.switching = False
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
                if event.value == 1 and ctrl and alt:
                    if E.KEY_F1 <= event.code <= E.KEY_F10:
                        self.suppressed.add(event.code)
                        slot = event.code - E.KEY_F1
                        if slot < len(self.config['hosts']):
                            try:
                                self.request(slot)
                            except ValueError as exc:
                                LOG.warning('%s', exc)
                        return
                    if event.code == E.KEY_ESC:
                        self.release()
                        self.paused = not self.paused
                        self.suppressed.update(self.pressed)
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
                    report = self.mouse.button(event.code, event.value) if event.code >= E.BTN_MOUSE else self.keyboard.press(event.code, event.value)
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
                is_input = E.KEY_A in keys or E.BTN_LEFT in keys
                # Automatic mode captures USB only. Explicit paths support other buses.
                if not is_input or (not selected and device.info.bustype != E.BUS_USB):
                    device.close()
                    continue
                device.grab()
                self.inputs[path] = device
                LOG.info('Captured %s (%s)', device.name, path)
            except OSError as exc:
                if device:
                    device.close()
                LOG.warning('Cannot capture %s: %s', path, exc)

    def status(self):
        return {**self.bluetooth.status(), 'paused': self.paused, 'switching': self.switching,
                'hosts': self.config['hosts'], 'inputs': [d.name for d in list(self.inputs.values())],
                'pairing': self.bluetooth.pairing_status()}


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
                self.bridge.request(data['slot'])
            elif self.path == '/api/pair/start':
                if len(self.bridge.config['hosts']) >= 10:
                    raise ValueError('All ten computer slots are occupied')
                self.bridge.bluetooth.start_pairing()
            elif self.path == '/api/pair/stop':
                self.bridge.bluetooth.stop_pairing()
            elif self.path == '/api/pair/answer':
                self.bridge.bluetooth.answer_pairing(accept=data.get('accept', False), passkey=data.get('passkey'))
            elif self.path == '/api/pause':
                with self.bridge.lock:
                    self.bridge.release()
                    self.bridge.paused = not self.bridge.paused
                    self.bridge.suppressed.update(self.bridge.pressed)
            else:
                return self.reply(404, {'error': 'Not found'})
            self.reply(202, {'ok': True})
        except (ValueError, KeyError, TypeError) as exc:
            self.reply(400, {'error': str(exc)})
        except Exception:
            LOG.exception('Dashboard action failed')
            self.reply(503, {'error': 'Bluetooth action failed; check service logs and try again'})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--config', default='/etc/keymou.json')
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    config = json.loads(Path(args.config).read_text())
    config.setdefault('token', '')
    if not isinstance(config['token'], str) or (config['token'] and (len(config['token']) < 24 or config['token'] == 'REPLACE_WITH_A_RANDOM_TOKEN')):
        parser.error('Set a random dashboard token of at least 24 characters')
    if not 0 <= len(config.get('hosts', [])) <= 10:
        parser.error('Configure up to ten hosts')
    config.setdefault('hosts', [])
    bridge = Bridge(config, args.config)
    server = ThreadingHTTPServer((config.get('listen', '127.0.0.1'), config.get('port', 8080)),
                                functools.partial(Handler, bridge=bridge, token=config['token']))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if config.get('connect_on_start', False) and config['hosts'] and not config.get('last_host'):
        bridge.request(0)
    try:
        bridge.capture()
    finally:
        server.shutdown()
        bridge.bluetooth.disconnect()


if __name__ == '__main__':
    main()
