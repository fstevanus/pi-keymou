import os
import sys
import unittest

# Allow running tests directly from the project root without installation.
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from keymou.hid import (
    HID_DESCRIPTOR,
    KEYBOARD_REPORT_ID,
    MOUSE_REPORT_ID,
    CONSUMER_REPORT_ID,
    ConsumerControl,
    Keyboard,
    Mouse,
    KeyboardRolloverError,
    KEY_A,
    KEY_B,
    KEY_C,
    KEY_D,
    KEY_E,
    KEY_F,
    KEY_G,
    KEY_1,
    KEY_ENTER,
    KEY_F1,
    KEY_F12,
    KEY_LEFT,
    KEY_RIGHTALT,
    KEY_RIGHTCTRL,
    KEY_LEFTSHIFT,
    KEY_SPACE,
    KEY_TAB,
    KEY_UP,
    KEY_GRAVE,
    KEY_102ND,
    KEY_PLAY,
    BTN_LEFT,
    BTN_RIGHT,
    BTN_SIDE,
)


class TestHIDDescriptor(unittest.TestCase):
    def test_descriptor_contains_keyboard_and_mouse_report_ids(self):
        self.assertIsInstance(HID_DESCRIPTOR, (bytes, bytearray))
        # Report ID markers for keyboard and mouse.
        self.assertIn(bytes([0x85, KEYBOARD_REPORT_ID]), HID_DESCRIPTOR)
        self.assertIn(bytes([0x85, MOUSE_REPORT_ID]), HID_DESCRIPTOR)
        self.assertIn(bytes([0x85, CONSUMER_REPORT_ID]), HID_DESCRIPTOR)
        self.assertIn(bytes([0x05, 0x0C, 0x09, 0x01, 0xA1, 0x01]), HID_DESCRIPTOR)
        # Keyboard application and mouse application usages.
        self.assertIn(bytes([0x05, 0x01, 0x09, 0x06, 0xA1, 0x01]), HID_DESCRIPTOR)
        self.assertIn(bytes([0x05, 0x01, 0x09, 0x02, 0xA1, 0x01]), HID_DESCRIPTOR)


class TestKeyboard(unittest.TestCase):
    def test_press_and_release_basic_key_report_layout(self):
        kb = Keyboard()
        report = kb.press(KEY_A, 1)
        self.assertEqual(report, bytes([0xA1, 0x01, 0x00, 0x00, 0x04, 0, 0, 0, 0, 0]))

        release = kb.press(KEY_A, 0)
        self.assertEqual(release, bytes([0xA1, 0x01, 0x00, 0x00, 0, 0, 0, 0, 0, 0]))

    def test_modifier_handling_and_release_all(self):
        kb = Keyboard()
        mod_report = kb.press(KEY_LEFTSHIFT, 1)
        self.assertEqual(mod_report[:4], bytes([0xA1, 0x01, 0x02, 0x00]))
        self.assertEqual(mod_report[4:], bytes([0, 0, 0, 0, 0, 0]))

        combo = kb.press(KEY_A, 1)
        self.assertEqual(combo, bytes([0xA1, 0x01, 0x02, 0x00, 0x04, 0, 0, 0, 0, 0]))

        # Releasing modifier keeps key pressed.
        mod_up = kb.press(KEY_LEFTSHIFT, 0)
        self.assertEqual(mod_up, bytes([0xA1, 0x01, 0x00, 0x00, 0x04, 0, 0, 0, 0, 0]))

        cleared = kb.release_all()
        self.assertEqual(cleared, bytes([0xA1, 0x01, 0x00, 0x00, 0, 0, 0, 0, 0, 0]))

    def test_multiple_modifiers_bitfield(self):
        kb = Keyboard()
        kb.press(KEY_LEFTSHIFT, 1)
        report = kb.press(KEY_RIGHTALT, 1)
        # left shift = bit1 (0x02), right alt = bit6 (0x40)
        self.assertEqual(report[2], 0x42)
        report2 = kb.press(KEY_RIGHTCTRL, 1)
        self.assertEqual(report2[2], 0x52)

    def test_rollover_error_on_seventh_non_modifier_key(self):
        kb = Keyboard()
        keys = [KEY_A, KEY_B, KEY_C, KEY_D, KEY_E, KEY_F]
        for k in keys:
            rep = kb.press(k, 1)
            self.assertIsNotNone(rep)
        with self.assertRaises(KeyboardRolloverError):
            kb.press(KEY_G, 1)
        # State should remain the original 6 keys (no 7th key inserted).
        self.assertEqual(kb.release_all(), bytes([0xA1, 0x01, 0, 0, 0, 0, 0, 0, 0, 0]))

    def test_unknown_key_is_ignored(self):
        kb = Keyboard()
        self.assertIsNone(kb.press(9999, 1))
        self.assertIsNone(kb.press(9999, 0))
        # No state change.
        self.assertEqual(kb.release_all(), bytes([0xA1, 0x01, 0, 0, 0, 0, 0, 0, 0, 0]))

    def test_repeat_does_not_emit_report(self):
        kb = Keyboard()
        first = kb.press(KEY_A, 1)
        self.assertIsNotNone(first)
        repeat = kb.press(KEY_A, 2)
        self.assertIsNone(repeat)

    def test_function_arrows_and_international_keys_mapped(self):
        kb = Keyboard()
        self.assertEqual(kb.press(KEY_F1, 1)[4], 0x3A)
        self.assertEqual(kb.press(KEY_F1, 0)[4], 0x00)
        self.assertEqual(kb.press(KEY_F12, 1)[4], 0x45)
        kb.press(KEY_F12, 0)
        self.assertEqual(kb.press(KEY_UP, 1)[4], 0x52)
        kb.press(KEY_UP, 0)
        self.assertEqual(kb.press(KEY_LEFT, 1)[4], 0x50)
        kb.press(KEY_LEFT, 0)
        # International basics
        self.assertEqual(kb.press(KEY_GRAVE, 1)[4], 0x35)
        kb.press(KEY_GRAVE, 0)
        self.assertEqual(kb.press(KEY_102ND, 1)[4], 0x64)
        kb.press(KEY_102ND, 0)
        # Common control keys
        self.assertEqual(kb.press(KEY_TAB, 1)[4], 0x2B)
        kb.press(KEY_TAB, 0)
        self.assertEqual(kb.press(KEY_SPACE, 1)[4], 0x2C)
        kb.press(KEY_SPACE, 0)
        self.assertEqual(kb.press(KEY_ENTER, 1)[4], 0x28)
        kb.press(KEY_ENTER, 0)
        self.assertEqual(kb.press(KEY_1, 1)[4], 0x1E)


class TestConsumerControl(unittest.TestCase):
    def test_play_key_press_and_release(self):
        consumer = ConsumerControl()
        self.assertEqual(consumer.press(KEY_PLAY, 1), bytes([0xA1, 0x03, 0x80, 0x00]))
        self.assertEqual(consumer.press(KEY_PLAY, 0), bytes([0xA1, 0x03, 0x00, 0x00]))

    def test_media_keys_use_consumer_control_report_and_release(self):
        from keymou.hid import KEY_MUTE, KEY_VOLUMEUP, KEY_NEXTSONG, KEY_PLAYPAUSE
        consumer = ConsumerControl()
        self.assertEqual(consumer.press(KEY_MUTE, 1), bytes([0xA1, 0x03, 0x01, 0x00]))
        self.assertEqual(consumer.press(KEY_VOLUMEUP, 1), bytes([0xA1, 0x03, 0x03, 0x00]))
        self.assertEqual(consumer.press(KEY_NEXTSONG, 1), bytes([0xA1, 0x03, 0x0B, 0x00]))
        self.assertEqual(consumer.press(KEY_PLAYPAUSE, 1), bytes([0xA1, 0x03, 0x4B, 0x00]))
        self.assertIsNone(consumer.press(KEY_PLAYPAUSE, 2))
        self.assertEqual(consumer.press(KEY_VOLUMEUP, 0), bytes([0xA1, 0x03, 0x49, 0x00]))
        self.assertEqual(consumer.release_all(), bytes([0xA1, 0x03, 0x00, 0x00]))

    def test_unknown_consumer_key_is_ignored(self):
        consumer = ConsumerControl()
        self.assertIsNone(consumer.press(9999, 1))
        self.assertIsNone(consumer.press(9999, 0))


class TestMouse(unittest.TestCase):
    def test_button_press_release_and_unknown(self):
        m = Mouse()
        press = m.button(BTN_LEFT, 1)
        self.assertEqual(press, bytes([0xA1, 0x02, 0x01, 0, 0, 0]))
        # Unknown button ignored.
        self.assertIsNone(m.button(9999, 1))
        release = m.button(BTN_LEFT, 0)
        self.assertEqual(release, bytes([0xA1, 0x02, 0x00, 0, 0, 0]))

    def test_multiple_buttons_and_release_all(self):
        m = Mouse()
        m.button(BTN_LEFT, 1)
        report = m.button(BTN_RIGHT, 1)
        self.assertEqual(report[2], 0x03)  # left+right
        report2 = m.button(BTN_SIDE, 1)
        self.assertEqual(report2[2], 0x0B)  # adds side button (bit 3 -> 0x08)
        cleared = m.release_all()
        self.assertEqual(cleared, bytes([0xA1, 0x02, 0x00, 0, 0, 0]))

    def test_move_zero_returns_empty(self):
        m = Mouse()
        self.assertEqual(m.move(0, 0, 0), [])

    def test_move_signed_encoding_and_wheel(self):
        m = Mouse()
        reports = m.move(10, -5, 1)
        self.assertEqual(reports, [bytes([0xA1, 0x02, 0x00, 10, 0xFB, 0x01])])

    def test_move_chunking_large_deltas(self):
        m = Mouse()
        reports = m.move(300, 0, 0)
        # 300 = 127 + 127 + 46
        self.assertEqual(len(reports), 3)
        self.assertEqual(reports[0], bytes([0xA1, 0x02, 0x00, 127, 0, 0]))
        self.assertEqual(reports[1], bytes([0xA1, 0x02, 0x00, 127, 0, 0]))
        self.assertEqual(reports[2], bytes([0xA1, 0x02, 0x00, 46, 0, 0]))

    def test_move_chunking_negative_and_mixed_axes(self):
        m = Mouse()
        reports = m.move(-200, 5, 0)
        # -200 = -127 + -73, y only in first chunk logically but padded with zeros
        self.assertEqual(len(reports), 2)
        self.assertEqual(reports[0], bytes([0xA1, 0x02, 0x00, 0x81, 5, 0]))  # -127, 5
        self.assertEqual(reports[1], bytes([0xA1, 0x02, 0x00, 0xB7, 0, 0]))  # -73, 0

    def test_move_preserves_button_state(self):
        m = Mouse()
        m.button(BTN_LEFT, 1)
        reports = m.move(1, 2, -1)
        self.assertEqual(reports, [bytes([0xA1, 0x02, 0x01, 1, 2, 0xFF])])


if __name__ == "__main__":
    unittest.main()
