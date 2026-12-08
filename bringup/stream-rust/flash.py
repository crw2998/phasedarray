#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["esptool>=4.9,<6"]
# ///
"""Verify and flash the prebuilt Rust image; no Rust installation is needed."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="Serial device, e.g. /dev/cu.usbmodem1101")
    parser.add_argument("--baud", type=int, default=460800)
    parser.add_argument("--monitor", action="store_true", help="Open raw serial monitor after flashing; Ctrl+] exits")
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    manifest = json.loads((root / "manifest.json").read_text())
    if manifest["target"] != "esp32s3" or manifest["flash_size"] != "16MB":
        parser.error("Unexpected firmware target/flash size")
    images = manifest["images"]
    expected = {"0x0": "bootloader.bin", "0x8000": "partition-table.bin", "0x10000": "array-stream-rust.bin"}
    if {item["offset"]: item["filename"] for item in images} != expected or len(images) != 3:
        parser.error("Unexpected flash layout")
    for item in images:
        path = root / item["filename"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != item["sha256"]:
            parser.error("Image checksum mismatch: " + path.name)
    print(f"Verified {manifest['project']} v{manifest['version']}: ESP32-S3, 16 MB flash.", flush=True)
    if args.verify_only:
        return
    if not args.port:
        parser.error("--port is required for flashing")
    command = [sys.executable, "-m", "esptool", "--chip", "esp32s3", "--port", args.port,
               "--baud", str(args.baud), "--before", "default_reset", "--after", "hard_reset", "write_flash",
               "--flash_mode", "dio", "--flash_freq", "80m", "--flash_size", "16MB"]
    for item in images:
        command.extend([item["offset"], str(root / item["filename"])])
    subprocess.run(command, check=True)
    if args.monitor:
        subprocess.run([sys.executable, "-m", "serial.tools.miniterm", "--raw", "--dtr", "0", "--rts", "0", args.port, "115200"], check=True)


if __name__ == "__main__":
    main()
