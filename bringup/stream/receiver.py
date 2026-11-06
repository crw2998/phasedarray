#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Password-protected, bounded receiver for the ESP32-S3 live PCM test.

Run behind the VM's HTTPS ingress. All endpoints require a Bearer password.
The receiver never serves its working directory or configuration files.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import struct
import threading
import time
import zlib

RATE, CHANNELS, FRAME_BYTES = 48000, 8, 16
ID = re.compile(r"^[0-9a-f]{32}$")


def wav_header(size):
    return struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", size + 36, b"WAVE", b"fmt ",
                       16, 1, CHANNELS, RATE, RATE * FRAME_BYTES, FRAME_BYTES, 16, b"data", size)


def now():
    return datetime.now(timezone.utc).isoformat()


class Receiver(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, root, password, *, quota_bytes=2 * 1024**3):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.password = password.encode()
        if len(self.password) < 24:
            raise ValueError("Upload password must be at least 24 characters")
        self.quota = quota_bytes
        self.lock = threading.Lock()
        self.receiving = set()
        self.slots = threading.BoundedSemaphore(2)
        super().__init__(address, Handler)

    def metadata(self, capture_id):
        if not ID.fullmatch(capture_id):
            raise ValueError("Invalid capture ID")
        return json.loads((self.root / capture_id / "status.json").read_text())

    def save_metadata(self, capture_id, metadata):
        directory = self.root / capture_id
        temporary = directory / "status.tmp"
        temporary.write_text(json.dumps(metadata, indent=2, allow_nan=False) + "\n")
        os.replace(temporary, directory / "status.json")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ArrayReceiver/1"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, fmt, *args):
        # No headers, passwords or request bodies in logs.
        print(json.dumps({"at": now(), "http": fmt % args}), flush=True)

    def reply(self, status, value):
        data = json.dumps(value, allow_nan=False).encode()
        self.close_connection = True
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass  # An interrupted upload may already have closed its socket.

    def authorized(self):
        supplied = self.headers.get("Authorization", "").encode()
        if secrets.compare_digest(supplied, b"Bearer " + self.server.password):
            return True
        self.reply(401, {"error": "Upload password required"})
        return False

    def length(self, maximum):
        if self.headers.get("Transfer-Encoding"):
            raise ValueError("Use Content-Length, not Transfer-Encoding")
        values = self.headers.get_all("Content-Length", [])
        if len(values) != 1 or not values[0].isdigit():
            raise ValueError("Exactly one Content-Length is required")
        size = int(values[0])
        if size < 0 or size > maximum:
            raise ValueError("Request body exceeds the limit")
        return size

    def json_body(self):
        size = self.length(8192)
        data = self.rfile.read(size)
        if len(data) != size:
            raise ValueError("Incomplete JSON body")
        value = json.loads(data)
        if not isinstance(value, dict):
            raise ValueError("JSON object required")
        return value

    def do_GET(self):
        if not self.authorized():
            return
        try:
            if self.path == "/health":
                return self.reply(200, {"status": "ok", "protocol": 1})
            if self.path == "/v1/captures":
                with self.server.lock:
                    entries = [self.server.metadata(p.name) for p in self.server.root.iterdir()
                               if p.is_dir() and ID.fullmatch(p.name)]
                return self.reply(200, {"captures": entries})
            match = re.fullmatch(r"/v1/captures/([0-9a-f]{32})(/audio.wav)?", self.path)
            if not match:
                return self.reply(404, {"error": "Unknown endpoint"})
            capture_id = match[1]
            with self.server.lock:
                meta = self.server.metadata(capture_id)
            if not match[2]:
                return self.reply(200, meta)
            if meta["status"] != "verified":
                return self.reply(409, {"error": "Capture is not verified"})
            path = self.server.root / capture_id / "AUDIO.WAV"
            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            with path.open("rb") as source:
                shutil.copyfileobj(source, self.wfile, 65536)
        except FileNotFoundError:
            self.reply(404, {"error": "Unknown capture"})
        except (ValueError, OSError) as error:
            self.reply(400, {"error": str(error)})

    def do_POST(self):
        if not self.authorized():
            return
        try:
            if self.path == "/v1/captures":
                return self.create()
            match = re.fullmatch(r"/v1/captures/([0-9a-f]{32})/(audio|finish)", self.path)
            if not match:
                return self.reply(404, {"error": "Unknown endpoint"})
            if match[2] == "audio":
                return self.audio(match[1])
            return self.finalize_capture(match[1])
        except FileNotFoundError:
            self.reply(404, {"error": "Unknown capture"})
        except (ValueError, json.JSONDecodeError) as error:
            self.reply(400, {"error": str(error)})
        except (OSError, socket.timeout) as error:
            self.reply(503, {"error": type(error).__name__})

    def create(self):
        request = self.json_body()
        seconds = request.get("seconds")
        if type(seconds) is not int or not 1 <= seconds <= 300:
            raise ValueError("seconds must be 1..300")
        device = request.get("device_id", "esp32s3")
        if not isinstance(device, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", device):
            raise ValueError("Invalid device_id")
        total = seconds * RATE * FRAME_BYTES
        with self.server.lock:
            entries = [self.server.metadata(p.name) for p in self.server.root.iterdir()
                       if p.is_dir() and ID.fullmatch(p.name)]
            reserved = sum(m["expected_bytes"] + 44 for m in entries)
            if len(entries) >= 100 or reserved + total + 44 > self.server.quota:
                return self.reply(507, {"error": "Receiver quota reached"})
            if shutil.disk_usage(self.server.root).free < total + 128 * 1024**2:
                return self.reply(507, {"error": "Insufficient free disk space"})
            capture_id = secrets.token_hex(16)
            (self.server.root / capture_id).mkdir(mode=0o700)
            meta = {"id": capture_id, "created_at": now(), "device_id": device,
                    "status": "created", "seconds": seconds, "sample_rate": RATE,
                    "channels": CHANNELS, "bits": 16, "mapping": "unverified",
                    "expected_bytes": total, "received_bytes": 0}
            self.server.save_metadata(capture_id, meta)
        self.reply(201, {"id": capture_id, "bytes": total})

    def audio(self, capture_id):
        with self.server.lock:
            meta = self.server.metadata(capture_id)
            if meta["status"] != "created" or capture_id in self.server.receiving:
                return self.reply(409, {"error": "Audio upload already started"})
            if self.length(meta["expected_bytes"]) != meta["expected_bytes"]:
                raise ValueError("PCM length does not match the session")
            if not self.server.slots.acquire(blocking=False):
                return self.reply(503, {"error": "Receiver busy"})
            self.server.receiving.add(capture_id)
            meta.update(status="receiving", upload_started_at=now())
            self.server.save_metadata(capture_id, meta)
        received, crc, last_report = 0, 0, time.monotonic()
        started = last_report
        path = self.server.root / capture_id / "AUDIO.PART"
        try:
            with path.open("xb") as destination:
                destination.write(wav_header(meta["expected_bytes"]))
                while received < meta["expected_bytes"]:
                    data = self.rfile.read(min(65536, meta["expected_bytes"] - received))
                    if not data:
                        raise ValueError("PCM upload ended early")
                    destination.write(data)
                    crc = zlib.crc32(data, crc)
                    received += len(data)
                    if time.monotonic() - last_report >= 1:
                        with self.server.lock:
                            meta.update(received_bytes=received, crc32=crc)
                            self.server.save_metadata(capture_id, meta)
                        last_report = time.monotonic()
                destination.flush()
                os.fsync(destination.fileno())
            with self.server.lock:
                meta.update(status="uploaded", received_bytes=received, crc32=crc,
                            upload_finished_at=now(), upload_wall_seconds=time.monotonic() - started)
                self.server.save_metadata(capture_id, meta)
            print(json.dumps({"capture": capture_id, "uploaded_bytes": received, "crc32": crc}), flush=True)
            response_status, response = 200, {"bytes": received, "crc32": crc}
        except (OSError, ValueError) as error:
            with self.server.lock:
                meta.update(status="incomplete", received_bytes=received, crc32=crc,
                            error=type(error).__name__)
                self.server.save_metadata(capture_id, meta)
            response_status, response = 400, {"error": "Incomplete upload", "bytes": received}
        finally:
            with self.server.lock:
                self.server.receiving.discard(capture_id)
            self.server.slots.release()
        # Receipt allows the client to call /finish immediately. Release the
        # upload ownership before acknowledging, including incomplete uploads.
        self.reply(response_status, response)

    def finalize_capture(self, capture_id):
        request = self.json_body()
        required = ("frames", "crc32", "capture_ok", "sd_ok")
        if any(key not in request for key in required):
            raise ValueError("Missing completion fields")
        if type(request["frames"]) is not int or type(request["crc32"]) is not int:
            raise ValueError("frames and crc32 must be integers")
        if type(request["capture_ok"]) is not bool or type(request["sd_ok"]) is not bool:
            raise ValueError("capture_ok and sd_ok must be booleans")
        with self.server.lock:
            meta = self.server.metadata(capture_id)
            if capture_id in self.server.receiving:
                return self.reply(409, {"error": "Audio is still being received"})
            if meta["status"] == "verified":
                if request["crc32"] == meta["crc32"] and request["frames"] * FRAME_BYTES == meta["received_bytes"]:
                    return self.reply(200, {"verified": True, "crc32": meta["crc32"]})
                return self.reply(409, {"error": "Capture already finalized"})
            valid = (meta["status"] == "uploaded" and request["capture_ok"] and
                     request["frames"] * FRAME_BYTES == meta["expected_bytes"] and
                     request["crc32"] == meta["crc32"])
            metrics = request.get("metrics", {})
            if not isinstance(metrics, dict) or any(type(v) not in (int, float, bool) or
                                                   (type(v) is float and not math.isfinite(v)) for v in metrics.values()):
                raise ValueError("Metrics must be numeric")
            meta.update(source_frames=request["frames"], source_crc32=request["crc32"],
                        capture_ok=request["capture_ok"], sd_ok=request["sd_ok"], metrics=metrics,
                        completed_at=now())
            if valid:
                os.rename(self.server.root / capture_id / "AUDIO.PART", self.server.root / capture_id / "AUDIO.WAV")
                meta["status"] = "verified"
                with (self.server.root / capture_id / "AUDIO.WAV").open("rb") as source:
                    meta["wav_sha256"] = hashlib.file_digest(source, "sha256").hexdigest()
            else:
                meta["status"] = "invalid"
            self.server.save_metadata(capture_id, meta)
        self.reply(200 if valid else 422, {"verified": valid, "crc32": meta.get("crc32")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bind", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8796)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--password-file", type=Path, required=True)
    args = parser.parse_args()
    password = args.password_file.read_text().strip()
    server = Receiver((args.bind, args.port), args.data, password)
    print(json.dumps({"listening": args.bind, "port": args.port, "data": str(args.data)}), flush=True)
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
