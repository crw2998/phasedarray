#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""Compare a completed SD recording with its password-protected receiver copy.

python3 bringup/stream/check_capture.py /Volumes/ARRAY/REC00002 --output recordings/e2e-1
The receiver password is read from CONFIG.TXT on the card, not command arguments.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import urllib.request
import wave
import zlib


def check(recording, config_path, output):
    metadata = json.loads((recording / "INFO.TXT").read_text())
    config = json.loads(config_path.read_text())
    capture_id = metadata["capture_id"]
    if not isinstance(capture_id, str) or not re.fullmatch(r"[0-9a-f]{32}", capture_id):
        raise ValueError("This is not an end-to-end streaming capture ID")
    base = config["upload_url"].rstrip("/")
    if not base.startswith("https://"):
        raise ValueError("HTTPS receiver URL required")
    headers = {"Authorization": "Bearer " + config["upload_password"]}
    with urllib.request.urlopen(urllib.request.Request(base + f"/v1/captures/{capture_id}", headers=headers), timeout=30) as response:
        remote = json.load(response)
    if remote["status"] != "verified" or not remote.get("sd_ok"):
        raise ValueError("Receiver does not report both copies successful")
    local = recording / "AUDIO.WAV"
    crc, size = 0, 0
    with wave.open(str(local)) as wav:
        if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getcomptype()) != (8, 2, 48000, "NONE"):
            raise ValueError("Unsupported WAV format")
        frames = wav.getnframes()
        while data := wav.readframes(65536):
            crc = zlib.crc32(data, crc)
            size += len(data)
    if (frames != metadata["frames"] or size != frames * 16 or size != remote["received_bytes"] or
            crc != metadata["crc32"] or crc != remote["crc32"]):
        raise ValueError("SD WAV, source metadata and receiver dimensions/CRC do not match")
    output.mkdir(parents=True)  # A fresh directory is required; never overwrite a capture.
    downloaded = output / "receiver.wav"
    request = urllib.request.Request(base + f"/v1/captures/{capture_id}/audio.wav", headers=headers)
    with urllib.request.urlopen(request, timeout=30) as response, downloaded.open("xb") as destination:
        shutil.copyfileobj(response, destination, 65536)
    with local.open("rb") as source:
        local_sha = hashlib.file_digest(source, "sha256").hexdigest()
    with downloaded.open("rb") as source:
        remote_sha = hashlib.file_digest(source, "sha256").hexdigest()
    if local_sha != remote_sha or remote_sha != remote["wav_sha256"]:
        raise ValueError("SD and downloaded WAV files are not byte-for-byte identical")
    report = {"capture_id": capture_id, "frames": frames, "pcm_bytes": size, "crc32": crc,
              "wav_sha256": local_sha, "files_identical": True, "receiver": remote}
    (output / "verification.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"PASS: {frames} frames/channel, {size} PCM bytes, CRC32={crc}; SD and receiver WAVs are identical.")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recording", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        check(args.recording, args.config or args.recording.parent / "CONFIG.TXT", args.output)
    except (OSError, ValueError, KeyError, wave.Error) as error:
        parser.exit(1, f"Verification failed: {error}\n")


if __name__ == "__main__":
    main()
