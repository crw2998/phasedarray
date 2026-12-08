# /// script
# requires-python = ">=3.11"
# dependencies = ["pyserial>=3.5"]
# ///
"""PACAL serial console logger for the array probe Pi.

Holds the E7's serial console (USB-Serial-JTAG, or UART0 on J3 via the Pi's
/dev/serial0), appends every line to ~/pacal/console.log
(UTC timestamps, rotated at 20 MB), and sends lines written to the FIFO
~/pacal/cmd to the device. While ~/pacal/pause exists the port is released
(for esptool). Reopens automatically after resets / unplugging.
Commands that carry secrets (set ssid/pass/token) are redacted in the log.
"""
import datetime
import glob
import os
import re
import select
import time

import serial

HOME = os.path.expanduser("~/pacal")
LOG = os.path.join(HOME, "console.log")
FIFO = os.path.join(HOME, "cmd")
PAUSE = os.path.join(HOME, "pause")
MAXLOG = 20 * 1024 * 1024
SECRET_KEYS = ("set ssid", "set pass", "set token")
# Firmware <= 0.2.1 prints "pass=(8 chars, ...abcd)": drop the revealed tail.
MASK_TAIL = re.compile(r"\b(pass|token)=\((\d+ chars), \.\.\.[^)]*\)")


def scrub(line):
    return MASK_TAIL.sub(r"\1=(\2, hidden)", line)


def port():
    """The E7's USB-Serial-JTAG port (waits for it to appear). PACAL_PORT
    overrides, e.g. PACAL_PORT=/dev/serial0 for the J3 UART0 link."""
    if os.environ.get("PACAL_PORT"):
        return os.environ["PACAL_PORT"]
    c = sorted(glob.glob("/dev/serial/by-id/usb-Espressif*"))
    if not c:
        raise FileNotFoundError("E7 USB serial port not present")
    return c[0]


def ts():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class Log:
    def __init__(self):
        self.f = open(LOG, "a", buffering=1)

    def write(self, line):
        if self.f.tell() > MAXLOG:
            self.f.close()
            os.replace(LOG, LOG + ".1")
            self.f = open(LOG, "a", buffering=1)
        self.f.write(f"{ts()} {line}\n")


def redact(cmd):
    low = cmd.lower()
    for k in SECRET_KEYS:
        if low.startswith(k):
            return f"{cmd[:len(k)]} <redacted>"
    return cmd


def main():
    os.makedirs(HOME, exist_ok=True)
    if not os.path.exists(FIFO):
        os.mkfifo(FIFO, 0o600)
    log = Log()
    log.write("[probe] console logger started")
    fifo_fd = os.open(FIFO, os.O_RDWR | os.O_NONBLOCK)
    ser, buf, cmdbuf, noport = None, b"", b"", False
    while True:
        if os.path.exists(PAUSE):
            if ser:
                ser.close()
                ser = None
                log.write("[probe] port released (pause)")
            time.sleep(0.2)
            continue
        if ser is None:
            try:
                s = serial.Serial()
                s.port, s.baudrate, s.timeout = port(), 115200, 0
                # Linux cdc_acm raises DTR and RTS on open. Keep both high so
                # pyserial makes no transition: on the ESP32-S3 USB-Serial-JTAG,
                # RTS high with DTR low resets the chip.
                s.dtr = True
                s.rts = True
                s.open()
                ser = s
                noport = False
                log.write(f"[probe] opened {s.port}")
                # Flush any partial line the device holds (after a reboot the
                # first command otherwise arrives with junk in front of it).
                ser.write(b"\n")
            except Exception as e:
                if not noport:
                    log.write(f"[probe] cannot open port: {e}")
                    noport = True
                time.sleep(0.5)
                continue
        try:
            r, _, _ = select.select([ser.fileno(), fifo_fd], [], [], 0.5)
            if ser.fileno() in r:
                data = ser.read(4096)
                if not data:
                    raise serial.SerialException("device disconnected")
                buf += data
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    log.write(scrub(line.rstrip(b"\r").decode("utf-8", "replace")))
            if fifo_fd in r:
                cmdbuf += os.read(fifo_fd, 4096)
                while b"\n" in cmdbuf:
                    c, cmdbuf = cmdbuf.split(b"\n", 1)
                    c = c.strip()
                    if c:
                        ser.write(c + b"\n")
                        log.write("[probe] > " + redact(c.decode("utf-8", "replace")))
        except (serial.SerialException, OSError) as e:
            log.write(f"[probe] port error: {e}; reopening")
            try:
                ser.close()
            except Exception:
                pass
            ser, buf = None, b""
            time.sleep(0.5)


if __name__ == "__main__":
    main()
