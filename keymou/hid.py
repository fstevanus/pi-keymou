"""Pure-Python HID report generation for Linux evdev input codes.

This module does not import evdev or require any Bluetooth/hardware stack.
It generates boot-keyboard, Consumer Control, and mouse input reports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional

# Linux evdev key/button codes (linux/input-event-codes.h)
KEY_RESERVED = 0
KEY_ESC = 1
KEY_1 = 2
KEY_2 = 3
KEY_3 = 4
KEY_4 = 5
KEY_5 = 6
KEY_6 = 7
KEY_7 = 8
KEY_8 = 9
KEY_9 = 10
KEY_0 = 11
KEY_MINUS = 12
KEY_EQUAL = 13
KEY_BACKSPACE = 14
KEY_TAB = 15
KEY_Q = 16
KEY_W = 17
KEY_E = 18
KEY_R = 19
KEY_T = 20
KEY_Y = 21
KEY_U = 22
KEY_I = 23
KEY_O = 24
KEY_P = 25
KEY_LEFTBRACE = 26
KEY_RIGHTBRACE = 27
KEY_ENTER = 28
KEY_LEFTCTRL = 29
KEY_A = 30
KEY_S = 31
KEY_D = 32
KEY_F = 33
KEY_G = 34
KEY_H = 35
KEY_J = 36
KEY_K = 37
KEY_L = 38
KEY_SEMICOLON = 39
KEY_APOSTROPHE = 40
KEY_GRAVE = 41
KEY_LEFTSHIFT = 42
KEY_BACKSLASH = 43
KEY_Z = 44
KEY_X = 45
KEY_C = 46
KEY_V = 47
KEY_B = 48
KEY_N = 49
KEY_M = 50
KEY_COMMA = 51
KEY_DOT = 52
KEY_SLASH = 53
KEY_RIGHTSHIFT = 54
KEY_KPASTERISK = 55
KEY_LEFTALT = 56
KEY_SPACE = 57
KEY_CAPSLOCK = 58
KEY_F1 = 59
KEY_F2 = 60
KEY_F3 = 61
KEY_F4 = 62
KEY_F5 = 63
KEY_F6 = 64
KEY_F7 = 65
KEY_F8 = 66
KEY_F9 = 67
KEY_F10 = 68
KEY_NUMLOCK = 69
KEY_SCROLLLOCK = 70
KEY_KP7 = 71
KEY_KP8 = 72
KEY_KP9 = 73
KEY_KPMINUS = 74
KEY_KP4 = 75
KEY_KP5 = 76
KEY_KP6 = 77
KEY_KPPLUS = 78
KEY_KP1 = 79
KEY_KP2 = 80
KEY_KP3 = 81
KEY_KP0 = 82
KEY_KPDOT = 83
KEY_102ND = 86
KEY_F11 = 87
KEY_F12 = 88
KEY_RO = 89
KEY_KATAKANA = 90
KEY_HIRAGANA = 91
KEY_HENKAN = 92
KEY_KATAKANAHIRAGANA = 93
KEY_MUHENKAN = 94
KEY_KPJPCOMMA = 95
KEY_KPENTER = 96
KEY_RIGHTCTRL = 97
KEY_KPSLASH = 98
KEY_SYSRQ = 99
KEY_RIGHTALT = 100
KEY_HOME = 102
KEY_UP = 103
KEY_PAGEUP = 104
KEY_LEFT = 105
KEY_RIGHT = 106
KEY_END = 107
KEY_DOWN = 108
KEY_PAGEDOWN = 109
KEY_INSERT = 110
KEY_DELETE = 111
KEY_MUTE = 113
KEY_VOLUMEDOWN = 114
KEY_VOLUMEUP = 115
KEY_POWER = 116
KEY_KPEQUAL = 117
KEY_KPPLUSMINUS = 118
KEY_PAUSE = 119
KEY_KPCOMMA = 121
KEY_EJECTCD = 161
KEY_NEXTSONG = 163
KEY_PLAYPAUSE = 164
KEY_PREVIOUSSONG = 165
KEY_STOPCD = 166
KEY_RECORD = 167
KEY_REWIND = 168
KEY_PLAYCD = 200
KEY_PLAY = 207
KEY_PAUSECD = 201
KEY_FASTFORWARD = 208
KEY_HANGEUL = 122
KEY_HANJA = 123
KEY_YEN = 124
KEY_LEFTMETA = 125
KEY_RIGHTMETA = 126
KEY_COMPOSE = 127

# Mouse button codes
BTN_LEFT = 0x110
BTN_RIGHT = 0x111
BTN_MIDDLE = 0x112
BTN_SIDE = 0x113
BTN_EXTRA = 0x114

# Additional function key codes (evdev)
KEY_F13 = 183
KEY_F14 = 184
KEY_F15 = 185
KEY_F16 = 186
KEY_F17 = 187
KEY_F18 = 188
KEY_F19 = 189
KEY_F20 = 190
KEY_F21 = 191
KEY_F22 = 192
KEY_F23 = 193
KEY_F24 = 194

KEYBOARD_REPORT_ID = 1
MOUSE_REPORT_ID = 2
CONSUMER_REPORT_ID = 3

# Boot keyboard, Consumer Control, and 5-button wheel mouse HID reports.
# Keyboard payload is 8 bytes; Consumer Control is 2 bytes; mouse is 4 bytes.
# Each input report is prefixed by 0xA1 + its report ID.
HID_DESCRIPTOR = bytes(
    [
        0x05, 0x01,  # Usage Page (Generic Desktop)
        0x09, 0x06,  # Usage (Keyboard)
        0xA1, 0x01,  # Collection (Application)
        0x85, KEYBOARD_REPORT_ID,  # Report ID (1)
        0x05, 0x07,  #   Usage Page (Keyboard/Keypad)
        0x19, 0xE0,  #   Usage Minimum (Left Control)
        0x29, 0xE7,  #   Usage Maximum (Right GUI)
        0x15, 0x00,  #   Logical Minimum (0)
        0x25, 0x01,  #   Logical Maximum (1)
        0x75, 0x01,  #   Report Size (1)
        0x95, 0x08,  #   Report Count (8)
        0x81, 0x02,  #   Input (Data,Var,Abs) Modifier byte
        0x95, 0x01,  #   Report Count (1)
        0x75, 0x08,  #   Report Size (8)
        0x81, 0x01,  #   Input (Const,Array,Abs) Reserved byte
        0x95, 0x06,  #   Report Count (6)
        0x75, 0x08,  #   Report Size (8)
        0x15, 0x00,  #   Logical Minimum (0)
        0x25, 0x94,  #   Logical Maximum (148, covers intl/lang basics)
        0x05, 0x07,  #   Usage Page (Keyboard/Keypad)
        0x19, 0x00,  #   Usage Minimum (0)
        0x29, 0x94,  #   Usage Maximum (148)
        0x81, 0x00,  #   Input (Data,Array) Key arrays (6 bytes)
        0xC0,        # End Collection
        0x05, 0x0C,  # Usage Page (Consumer)
        0x09, 0x01,  # Usage (Consumer Control)
        0xA1, 0x01,  # Collection (Application)
        0x85, CONSUMER_REPORT_ID,  # Report ID (3)
        0x15, 0x00,  #   Logical Minimum (0)
        0x25, 0x01,  #   Logical Maximum (1)
        0x09, 0xE2,  #   Usage (Mute)
        0x09, 0xE9,  #   Usage (Volume Increment)
        0x09, 0xEA,  #   Usage (Volume Decrement)
        0x09, 0xB5,  #   Usage (Scan Next Track)
        0x09, 0xB6,  #   Usage (Scan Previous Track)
        0x09, 0xB7,  #   Usage (Stop)
        0x09, 0xCD,  #   Usage (Play/Pause)
        0x09, 0xB0,  #   Usage (Play)
        0x09, 0xB1,  #   Usage (Pause)
        0x09, 0xB2,  #   Usage (Record)
        0x09, 0xB4,  #   Usage (Rewind)
        0x09, 0xB3,  #   Usage (Fast Forward)
        0x09, 0xB8,  #   Usage (Eject)
        0x75, 0x01,  #   Report Size (1)
        0x95, 0x0D,  #   Report Count (13)
        0x81, 0x02,  #   Input (Data,Var,Abs) Consumer controls
        0x75, 0x01,  #   Report Size (1)
        0x95, 0x03,  #   Report Count (3)
        0x81, 0x01,  #   Input (Const,Array,Abs) Padding to 16 bits
        0xC0,        # End Collection
        0x05, 0x01,  # Usage Page (Generic Desktop)
        0x09, 0x02,  # Usage (Mouse)
        0xA1, 0x01,  # Collection (Application)
        0x09, 0x01,  #   Usage (Pointer)
        0xA1, 0x00,  #   Collection (Physical)
        0x85, MOUSE_REPORT_ID,  # Report ID (2)
        0x05, 0x09,  #     Usage Page (Button)
        0x19, 0x01,  #     Usage Minimum (Button 1)
        0x29, 0x05,  #     Usage Maximum (Button 5)
        0x15, 0x00,  #     Logical Minimum (0)
        0x25, 0x01,  #     Logical Maximum (1)
        0x95, 0x05,  #     Report Count (5)
        0x75, 0x01,  #     Report Size (1)
        0x81, 0x02,  #     Input (Data,Var,Abs) Button bits
        0x95, 0x01,  #     Report Count (1)
        0x75, 0x03,  #     Report Size (3)
        0x81, 0x01,  #     Input (Const,Array,Abs) Padding
        0x05, 0x01,  #     Usage Page (Generic Desktop)
        0x09, 0x30,  #     Usage (X)
        0x09, 0x31,  #     Usage (Y)
        0x09, 0x38,  #     Usage (Wheel)
        0x15, 0x81,  #     Logical Minimum (-127)
        0x25, 0x7F,  #     Logical Maximum (127)
        0x75, 0x08,  #     Report Size (8)
        0x95, 0x03,  #     Report Count (3)
        0x81, 0x06,  #     Input (Data,Var,Rel) X,Y,Wheel
        0xC0,        #   End Collection
        0xC0,        # End Collection
    ]
)


# Modifier evdev code -> bit mask in the modifier byte.
MODIFIER_MASKS = {
    KEY_LEFTCTRL: 0x01,
    KEY_LEFTSHIFT: 0x02,
    KEY_LEFTALT: 0x04,
    KEY_LEFTMETA: 0x08,
    KEY_RIGHTCTRL: 0x10,
    KEY_RIGHTSHIFT: 0x20,
    KEY_RIGHTALT: 0x40,
    KEY_RIGHTMETA: 0x80,
}


# Linux evdev key code -> HID usage ID (Keyboard/Keypad page).
# Includes standard keys, arrows, F1-F12, keypad, and common international basics.
KEY_TO_HID = {
    KEY_A: 0x04,
    KEY_B: 0x05,
    KEY_C: 0x06,
    KEY_D: 0x07,
    KEY_E: 0x08,
    KEY_F: 0x09,
    KEY_G: 0x0A,
    KEY_H: 0x0B,
    KEY_I: 0x0C,
    KEY_J: 0x0D,
    KEY_K: 0x0E,
    KEY_L: 0x0F,
    KEY_M: 0x10,
    KEY_N: 0x11,
    KEY_O: 0x12,
    KEY_P: 0x13,
    KEY_Q: 0x14,
    KEY_R: 0x15,
    KEY_S: 0x16,
    KEY_T: 0x17,
    KEY_U: 0x18,
    KEY_V: 0x19,
    KEY_W: 0x1A,
    KEY_X: 0x1B,
    KEY_Y: 0x1C,
    KEY_Z: 0x1D,
    KEY_1: 0x1E,
    KEY_2: 0x1F,
    KEY_3: 0x20,
    KEY_4: 0x21,
    KEY_5: 0x22,
    KEY_6: 0x23,
    KEY_7: 0x24,
    KEY_8: 0x25,
    KEY_9: 0x26,
    KEY_0: 0x27,
    KEY_ENTER: 0x28,
    KEY_ESC: 0x29,
    KEY_BACKSPACE: 0x2A,
    KEY_TAB: 0x2B,
    KEY_SPACE: 0x2C,
    KEY_MINUS: 0x2D,
    KEY_EQUAL: 0x2E,
    KEY_LEFTBRACE: 0x2F,
    KEY_RIGHTBRACE: 0x30,
    KEY_BACKSLASH: 0x31,
    KEY_SEMICOLON: 0x33,
    KEY_APOSTROPHE: 0x34,
    KEY_GRAVE: 0x35,
    KEY_COMMA: 0x36,
    KEY_DOT: 0x37,
    KEY_SLASH: 0x38,
    KEY_CAPSLOCK: 0x39,
    KEY_F1: 0x3A,
    KEY_F2: 0x3B,
    KEY_F3: 0x3C,
    KEY_F4: 0x3D,
    KEY_F5: 0x3E,
    KEY_F6: 0x3F,
    KEY_F7: 0x40,
    KEY_F8: 0x41,
    KEY_F9: 0x42,
    KEY_F10: 0x43,
    KEY_F11: 0x44,
    KEY_F12: 0x45,
    KEY_SYSRQ: 0x46,
    KEY_SCROLLLOCK: 0x47,
    KEY_PAUSE: 0x48,
    KEY_INSERT: 0x49,
    KEY_HOME: 0x4A,
    KEY_PAGEUP: 0x4B,
    KEY_DELETE: 0x4C,
    KEY_END: 0x4D,
    KEY_PAGEDOWN: 0x4E,
    KEY_RIGHT: 0x4F,
    KEY_LEFT: 0x50,
    KEY_DOWN: 0x51,
    KEY_UP: 0x52,
    KEY_NUMLOCK: 0x53,
    KEY_KPSLASH: 0x54,
    KEY_KPASTERISK: 0x55,
    KEY_KPMINUS: 0x56,
    KEY_KPPLUS: 0x57,
    KEY_KPENTER: 0x58,
    KEY_KP1: 0x59,
    KEY_KP2: 0x5A,
    KEY_KP3: 0x5B,
    KEY_KP4: 0x5C,
    KEY_KP5: 0x5D,
    KEY_KP6: 0x5E,
    KEY_KP7: 0x5F,
    KEY_KP8: 0x60,
    KEY_KP9: 0x61,
    KEY_KP0: 0x62,
    KEY_KPDOT: 0x63,
    KEY_102ND: 0x64,  # Non-US \| (international)
    KEY_COMPOSE: 0x65,  # Application/Menu
    KEY_POWER: 0x66,
    KEY_KPEQUAL: 0x67,
    KEY_F13: 0x68,
    KEY_F14: 0x69,
    KEY_F15: 0x6A,
    KEY_F16: 0x6B,
    KEY_F17: 0x6C,
    KEY_F18: 0x6D,
    KEY_F19: 0x6E,
    KEY_F20: 0x6F,
    KEY_F21: 0x70,
    KEY_F22: 0x71,
    KEY_F23: 0x72,
    KEY_F24: 0x73,
    KEY_KPCOMMA: 0x85,
    KEY_KPPLUSMINUS: 0x86,
    KEY_RO: 0x87,  # International1 (Ro)
    KEY_KATAKANAHIRAGANA: 0x88,  # International2
    KEY_YEN: 0x89,  # International3
    KEY_HENKAN: 0x8A,  # International4
    KEY_MUHENKAN: 0x8B,  # International5
    KEY_KPJPCOMMA: 0x8C,  # International6
    KEY_HANGEUL: 0x90,  # Lang1
    KEY_HANJA: 0x91,  # Lang2
    KEY_KATAKANA: 0x92,  # Lang3
    KEY_HIRAGANA: 0x93,  # Lang4
}



# Linux evdev media key -> bit position in the Consumer Control report.
# The corresponding HID Consumer-page usages are declared in HID_DESCRIPTOR.
CONSUMER_KEY_BITS = {
    KEY_MUTE: 0,
    KEY_VOLUMEUP: 1,
    KEY_VOLUMEDOWN: 2,
    KEY_NEXTSONG: 3,
    KEY_PREVIOUSSONG: 4,
    KEY_STOPCD: 5,
    KEY_PLAYPAUSE: 6,
    KEY_PLAYCD: 7,
    KEY_PLAY: 7,
    KEY_PAUSECD: 8,
    KEY_RECORD: 9,
    KEY_REWIND: 10,
    KEY_FASTFORWARD: 11,
    KEY_EJECTCD: 12,
}


MOUSE_BUTTON_MASKS = {
    BTN_LEFT: 0x01,
    BTN_RIGHT: 0x02,
    BTN_MIDDLE: 0x04,
    BTN_SIDE: 0x08,
    BTN_EXTRA: 0x10,
}


def _clamp_i8(value: int) -> int:
    """Clamp an integer to signed 8-bit HID relative range [-127, 127]."""
    if not isinstance(value, int):
        raise TypeError(f"relative axis value must be int, got {type(value).__name__}")
    if value < -127:
        return -127
    if value > 127:
        return 127
    return value


def _i8_to_u8(value: int) -> int:
    """Convert signed int in [-127, 127] to unsigned byte value."""
    return value & 0xFF


class KeyboardRolloverError(RuntimeError):
    """Raised when more than 6 non-modifier keys are pressed simultaneously."""


@dataclass
class Keyboard:
    """Boot-keyboard HID report state.

    `press(code, value)` updates state and returns a report when state changes.
    `release_all()` clears all pressed keys/modifiers and returns a report.
    """

    _modifiers: int = 0
    _pressed: List[int] = field(default_factory=list)  # HID usages, in press order

    def _report_bytes(self) -> bytes:
        keys = list(self._pressed[:6]) + [0] * (6 - min(len(self._pressed), 6))
        payload = bytes([self._modifiers & 0xFF, 0x00, *keys])
        return bytes([0xA1, KEYBOARD_REPORT_ID]) + payload

    def _press_usage(self, usage: int) -> bool:
        if usage in self._pressed:
            return False
        if len(self._pressed) >= 6:
            raise KeyboardRolloverError("keyboard rollover: more than 6 keys pressed")
        self._pressed.append(usage)
        return True

    def _release_usage(self, usage: int) -> bool:
        if usage not in self._pressed:
            return False
        self._pressed.remove(usage)
        return True

    def press(self, code: int, value: int = 1) -> Optional[bytes]:
        """Handle an evdev-style key event.

        Args:
            code: Linux evdev key code.
            value: 1 for press, 0 for release, 2 for autorepeat.

        Returns:
            Report bytes when the HID state changes, otherwise None.
            Unknown keys are ignored and return None.
        """
        if not isinstance(code, int) or not isinstance(value, int):
            raise TypeError("code and value must be ints")
        if value not in (0, 1, 2):
            # Ignore unsupported event values (e.g. non-key semantics).
            return None
        if value == 2:
            # Autorepeat does not change HID state for a boot keyboard report.
            return None

        mask = MODIFIER_MASKS.get(code)
        if mask is not None:
            before = self._modifiers
            if value == 1:
                self._modifiers |= mask
            else:
                self._modifiers &= ~mask
            if self._modifiers == before:
                return None
            return self._report_bytes()

        usage = KEY_TO_HID.get(code)
        if usage is None:
            return None

        changed = self._press_usage(usage) if value == 1 else self._release_usage(usage)
        if not changed:
            return None
        return self._report_bytes()

    def release_all(self) -> bytes:
        """Release all keys/modifiers and return the resulting empty report."""
        self._modifiers = 0
        self._pressed.clear()
        return self._report_bytes()


@dataclass
class ConsumerControl:
    """State for HID Consumer Control media-key reports."""

    _pressed: int = 0

    def _report_bytes(self) -> bytes:
        return bytes([0xA1, CONSUMER_REPORT_ID, self._pressed & 0xFF,
                      (self._pressed >> 8) & 0xFF])

    def press(self, code: int, value: int = 1) -> Optional[bytes]:
        """Update a media key and return a report if its state changed."""
        if not isinstance(code, int) or not isinstance(value, int):
            raise TypeError("code and value must be ints")
        if value not in (0, 1):
            return None
        bit = CONSUMER_KEY_BITS.get(code)
        if bit is None:
            return None
        mask = 1 << bit
        before = self._pressed
        if value:
            self._pressed |= mask
        else:
            self._pressed &= ~mask
        return self._report_bytes() if self._pressed != before else None

    def release_all(self) -> bytes:
        """Release all held media keys."""
        self._pressed = 0
        return self._report_bytes()


def _split_axis(value: int) -> List[int]:
    """Split a relative movement into signed 8-bit report-sized chunks."""
    if value == 0:
        return [0]
    chunks: List[int] = []
    remaining = value
    while remaining != 0:
        step = max(-127, min(127, remaining))
        chunks.append(step)
        remaining -= step
    return chunks


@dataclass
class Mouse:
    """Boot-mouse HID report state.

    Buttons are tracked as state. `move()` emits one or more reports, chunking
    large relative deltas into multiple 8-bit reports.
    """

    _buttons: int = 0

    def _report_bytes(self, dx: int = 0, dy: int = 0, wheel: int = 0) -> bytes:
        dx = _clamp_i8(dx)
        dy = _clamp_i8(dy)
        wheel = _clamp_i8(wheel)
        payload = bytes(
            [
                self._buttons & 0x1F,
                _i8_to_u8(dx),
                _i8_to_u8(dy),
                _i8_to_u8(wheel),
            ]
        )
        return bytes([0xA1, MOUSE_REPORT_ID]) + payload

    def button(self, code: int, value: int) -> Optional[bytes]:
        """Handle a mouse button event.

        Args:
            code: Linux evdev button code (e.g. BTN_LEFT).
            value: 1 for press, 0 for release.

        Returns:
            Report bytes when the button state changes, otherwise None.
            Unknown buttons are ignored and return None.
        """
        if not isinstance(code, int) or not isinstance(value, int):
            raise TypeError("code and value must be ints")
        mask = MOUSE_BUTTON_MASKS.get(code)
        if mask is None:
            return None
        before = self._buttons
        if value:
            self._buttons |= mask
        else:
            self._buttons &= ~mask & 0x1F
        if self._buttons == before:
            return None
        return self._report_bytes()

    def move(self, dx: int = 0, dy: int = 0, wheel: int = 0) -> List[bytes]:
        """Emit mouse movement/wheel reports.

        Large deltas are chunked into multiple reports with signed 8-bit axes.
        Returns an empty list when there is no movement.
        """
        if dx == 0 and dy == 0 and wheel == 0:
            return []
        x_parts = _split_axis(dx) if dx != 0 else [0]
        y_parts = _split_axis(dy) if dy != 0 else [0]
        w_parts = _split_axis(wheel) if wheel != 0 else [0]
        n = max(len(x_parts), len(y_parts), len(w_parts))
        # Pad with zeros so axes finish independently.
        x_parts += [0] * (n - len(x_parts))
        y_parts += [0] * (n - len(y_parts))
        w_parts += [0] * (n - len(w_parts))
        return [self._report_bytes(x_parts[i], y_parts[i], w_parts[i]) for i in range(n)]

    def release_all(self) -> bytes:
        """Release all buttons and return the resulting report."""
        self._buttons = 0
        return self._report_bytes()
