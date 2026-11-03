# /// script
# requires-python = ">=3.10"
# dependencies = ["pyserial==3.5"]
# ///
"""Request a short capture and download verified PCM over native USB serial.

uv run --script bringup/capture/tools/capture.py --port /dev/cu.usbmodem1101 \
    --board-id M1 --connector 1A --output recordings/M1-1A
"""
from __future__ import annotations

import argparse
from array import array
import base64
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import time
import wave
import zlib

import serial


class CaptureError(RuntimeError):
    pass


class Client:
    def __init__(self, connection):
        self.connection = connection
        self.pending = bytearray()

    def send(self, command):
        self.connection.write((command + "\n").encode("ascii"))

    def line(self, deadline):
        while time.monotonic() < deadline:
            if b"\n" in self.pending:
                line, _, rest = self.pending.partition(b"\n")
                self.pending = bytearray(rest)
                return line.rstrip(b"\r").decode("utf-8", errors="replace")
            chunk = self.connection.read(max(1, min(self.connection.in_waiting, 4096)))
            self.pending.extend(chunk)
            if len(self.pending) > 16384:
                raise CaptureError("Serial response exceeds 16 KiB without a newline")
        raise TimeoutError("Timed out waiting for a response from capture firmware")

    def info(self):
        self.send("info")
        deadline = time.monotonic() + 5
        while True:
            line = self.line(deadline)
            if line.startswith("ARRAY INFO "):
                result = json.loads(line[len("ARRAY INFO "):])
                if (result.get("protocol"), result.get("sample_rate"), result.get("slots"),
                        result.get("bits"), result.get("chunk_bytes")) != (1, 48000, 8, 16, 768):
                    raise CaptureError(f"Unsupported firmware format: {result}")
                return result
            if line.startswith("ARRAY ERROR "):
                raise CaptureError(line)

    def record(self, seconds):
        self.send(f"record {seconds}")
        deadline = time.monotonic() + seconds + 20
        requested_id = None
        while True:
            line = self.line(deadline)
            if line.startswith("ARRAY BEGIN "):
                requested_id = int(line.split()[2])
                print(f"Recording {seconds} seconds: speak or play a tone near the microphone.", flush=True)
            elif line.startswith("ARRAY DONE ") and requested_id is not None:
                if int(line.split()[2]) == requested_id:
                    result = self.info()
                    if result["capture_id"] != requested_id or result["frames"] != seconds * 48000:
                        raise CaptureError("Capture identity or frame count changed unexpectedly")
                    return result
            elif line.startswith("ARRAY ERROR "):
                raise CaptureError(line)
            elif line.startswith(("ARRAY NOTE ", "ARRAY SLOT ")):
                print(line)

    def download(self, metadata):
        total = metadata["bytes"]
        if not 0 < total <= 5 * 48000 * 8 * 2 or total != metadata["frames"] * 16:
            raise CaptureError("No complete recording is available, or its size is invalid")
        payload = bytearray()
        for offset in range(0, total, 768):
            received = False
            for attempt in range(3):
                self.send(f"get {offset}")
                deadline = time.monotonic() + 3
                try:
                    while True:
                        line = self.line(deadline)
                        if line.startswith("ARRAY ERROR "):
                            raise CaptureError(line)
                        if not line.startswith("ARRAY DATA "):
                            continue
                        fields = line.split()
                        if len(fields) != 5:
                            raise CaptureError("Malformed DATA response")
                        if int(fields[2]) != metadata["capture_id"] or int(fields[3]) != offset:
                            continue  # Ignore a delayed duplicate from a previous request.
                        data = base64.b64decode(fields[4], validate=True)
                        if len(data) != min(768, total - offset):
                            raise CaptureError("Incorrect chunk length")
                        payload.extend(data)
                        received = True
                        break
                except TimeoutError:
                    if attempt == 2:
                        raise
                if received:
                    break
            if offset % (768 * 250) == 0:
                print(f"Downloading: {len(payload)}/{total} bytes", end="\r", flush=True)
        if (zlib.crc32(payload) & 0xffffffff) != metadata["crc32"]:
            raise CaptureError("Recording CRC mismatch; no WAVs written. Retry with --download-only.")
        print(f"Downloaded and CRC-verified {total} bytes.                 ")
        return bytes(payload)


def split_and_measure(payload, slots=8):
    words = array("h")
    words.frombytes(payload)
    if sys.byteorder != "little":
        words.byteswap()
    if not words or len(words) % slots:
        raise CaptureError("PCM payload does not contain complete frames")
    channels, stats = [], []
    for slot in range(slots):
        samples = words[slot::slots]
        dc = sum(samples) / len(samples)
        rms = math.sqrt(max(0, sum(int(x) * x for x in samples) / len(samples) - dc * dc))
        stats.append({
            "dma_slot": slot, "frames": len(samples), "min": min(samples), "max": max(samples),
            "dc_counts": dc, "ac_rms_counts": rms,
            "ac_rms_dbfs": 20 * math.log10(rms / 32768) if rms else None,
            "clipped_samples": sum(x in (-32768, 32767) for x in samples),
            "physical_port": None,
        })
        if sys.byteorder != "little":
            samples.byteswap()
        channels.append(samples.tobytes())
    return channels, stats


def write_results(directory, payload, metadata, board_id, connector):
    channels, stats = split_and_measure(payload)
    directory.parent.mkdir(parents=True, exist_ok=True)
    directory.mkdir()  # Never overwrite a previous measurement.
    def wav(name, data, count):
        with wave.open(str(directory / name), "wb") as output:
            output.setnchannels(count)
            output.setsampwidth(2)
            output.setframerate(48000)
            output.writeframes(data)
    wav("all-slots.wav", payload, 8)
    for slot, data in enumerate(channels):
        wav(f"slot-{slot}.wav", data, 1)
    manifest = {
        "recorded_at_utc": datetime.now(timezone.utc).isoformat(),
        "board_id": board_id, "connected_port_label": connector,
        "mapping_verified": False, "device": metadata, "slots": stats,
        "note": "DMA slots are not physical port assignments. Unpopulated slots are invalid data.",
    }
    (directory / "capture.json").write_text(json.dumps(manifest, indent=2, allow_nan=False) + "\n")
    return stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--seconds", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--download-only", action="store_true", help="Fetch the retained recording without recording again")
    parser.add_argument("--board-id", default="unknown")
    parser.add_argument("--connector", choices=["1A", "1B", "2A", "2B", "3A", "3B", "4A", "4B", "multiple"], default="1A")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    output = args.output or Path("recordings") / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    if output.exists():
        parser.error(f"Output directory already exists: {output}; choose a new name")
    # Configure control lines before opening. Native USB has no UART baud-rate
    # bottleneck; 115200 is a conventional CDC line-coding value.
    connection = serial.Serial(port=None, baudrate=115200, timeout=0.1, write_timeout=3)
    connection.dtr = False
    connection.rts = False
    connection.port = args.port
    try:
        with connection:
            connection.reset_input_buffer()
            client = Client(connection)
            metadata = client.info()
            if not args.download_only:
                metadata = client.record(args.seconds)
            payload = client.download(metadata)
        stats = write_results(output, payload, metadata, args.board_id, args.connector)
    except (CaptureError, TimeoutError, ValueError, OSError, serial.SerialException) as error:
        print(f"Capture failed: {error}", file=sys.stderr)
        return 1
    print("DMA slot  AC RMS counts    dBFS    clipped")
    for stat in stats:
        db = "-inf" if stat["ac_rms_dbfs"] is None else f"{stat['ac_rms_dbfs']:.1f}"
        print(f"{stat['dma_slot']:8d} {stat['ac_rms_counts']:14.1f} {db:>7s} {stat['clipped_samples']:10d}")
    print(f"Saved {output}/all-slots.wav, slot-0.wav through slot-7.wav, and capture.json")
    print(f"Frames per slot: {metadata['frames']}; acquisition wall time: {metadata['elapsed_us']/1e6:.3f} s")
    print("Identify the responsive slot by listening/stimulus; highest RMS alone does not identify a mic.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
