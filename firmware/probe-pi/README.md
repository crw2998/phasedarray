# Array probe (Raspberry Pi)

A Raspberry Pi 3B+ wired to the E7 controller's USB-C. It lets an agent (or you)
flash firmware, read the serial console and send console commands without a
Mac in the loop. Set up 2 Dec 2026.

- Pi: Debian 13 (Raspberry Pi OS Lite), user `pi`. It sits on the same LAN as
  the array. Agents reach it over SSH through pi5 and elitedesk-3.
- Tools: `uv`/`uvx` in `~/.local/bin`. Everything Python runs through them
  (`uv run --script`, `uvx esptool`). Nothing is pip-installed.
- Power: the Pi's USB-A port is a *default USB* source, which reads about 190 mV
  on the controller's CC sense. Capture therefore needs
  `set supply usb-default` (firmware ≥ 0.2.3). See firmware/rust-stream/README.md.

## Files (install to the paths shown)

| File | Installed as | What it does |
|---|---|---|
| `console.py` | `~/pacal/console.py` | Serial console logger. It holds the E7's USB serial port and appends every line to `~/pacal/console.log` with UTC timestamps (rotated at 20 MB). Lines written to the FIFO `~/pacal/cmd` are sent to the device. While `~/pacal/pause` exists the port is released (for esptool). It reopens the port after resets. Secrets are redacted: `set ssid/pass/token` commands, and the password and token tails that firmware ≤ 0.2.1 printed. |
| `pacal-console.service` | `/etc/systemd/system/` | Runs the logger (`uv run --script`), User=pi, restarts it automatically. |
| `pacal-cmd` | `~/.local/bin/` | `pacal-cmd "status" [wait s]` sends one command and prints the console lines that follow. |
| `pacal-flash` | `~/.local/bin/` | `pacal-flash app.bin [sha256]` pauses the logger and runs `uvx esptool write-flash 0x10000` (app only, so NVS settings are kept). Set `PACAL_BOOTLOADER=bootloader.bin` to also write the bootloader at 0x0. It also contains a UART path for J3, which is unused: that link was abandoned because of a bad J3 GND joint. |

## Notes

- The logger keeps DTR and RTS high when it opens the port. Linux raises both on
  open, and on the ESP32-S3 USB-Serial-JTAG, RTS high with DTR low resets the
  chip, so leaving them alone means the logger never resets the board.
- The Pi's Wi-Fi power save is off (NetworkManager `802-11-wireless.powersave 2`).
  With it on, the Pi dropped off the network.
- The Pi's PL011 UART is enabled (`enable_uart=1`, `dtoverlay=disable-bt`, serial
  login console removed), left over from the J3 attempt. It does no harm.
