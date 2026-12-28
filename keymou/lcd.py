"""HD44780 1602 LCD over a PCF8574 I2C backpack (optional status display).

Imported lazily and loaded defensively: if smbus2, the I2C bus, or the LCD is
missing, the rest of Keymou keeps working without it.
"""
import logging
import time

LOG = logging.getLogger(__name__)

# PCF8574 backpack pin mapping (widely used default).
RS, RW, EN = 0b00000001, 0b00000010, 0b00000100
BACKLIGHT = 0b00001000
LCD_ADDRESSES = (0x27, 0x3F)


class Lcd1602:
    """4-bit HD44780 driver through an I2C backpack."""

    def __init__(self, bus, address):
        self.bus = bus
        self.address = address
        self.backlight = BACKLIGHT
        self._send(0x00)  # init
        time.sleep(0.05)
        for nibble in (0x03, 0x03, 0x03, 0x02):
            self._write4(nibble << 4)
            time.sleep(0.005)
        for command in (0x28, 0x0C, 0x06, 0x01):  # 4-bit/2-line, display on, entry mode, clear
            self.command(command)
            time.sleep(0.002 if command != 0x01 else 0.05)

    @classmethod
    def detect(cls, open_bus, bus_number=1):
        """Probe the common backpack addresses; returns an instance or None."""
        try:
            bus = open_bus(bus_number)
        except Exception as exc:
            raise OSError(f'Cannot open I2C bus {bus_number}: {exc}') from exc
        try:
            for address in LCD_ADDRESSES:
                try:
                    # Read one byte; a responding backpack ACKs its address.
                    bus.read_byte(address)
                    return cls(bus, address)
                except OSError:
                    continue
            raise OSError(f'No LCD backpack found on I2C bus {bus_number} at {LCD_ADDRESSES}')
        except Exception:
            bus.close()
            raise

    def _send(self, byte):
        self.bus.write_byte(self.address, byte | self.backlight)

    def _write4(self, nibble, rs=0):
        self._send(nibble | rs | EN)
        self._send(nibble | rs)

    def command(self, command):
        self._write4(command & 0xF0)
        self._write4((command & 0x0F) << 4)

    def _write_char(self, char):
        value = ord(char) & 0xFF
        self._write4(value & 0xF0, RS)
        self._write4((value & 0x0F) << 4, RS)

    def text(self, line1='', line2=''):
        """Write both lines, padded to 16 columns without clearing artifacts."""
        self.command(0x80)  # line 1
        for char in line1[:16].ljust(16):
            self._write_char(char)
        self.command(0xC0)  # line 2
        for char in line2[:16].ljust(16):
            self._write_char(char)

    def clear(self):
        self.command(0x01)
        time.sleep(0.05)

    def close(self):
        try:
            self.backlight = 0
            self._send(0x00)  # backlight off, lines blank
        except Exception:
            pass
        finally:
            self.bus.close()
