"""Host protocol/PCM tests and cross-language checks for the actual C codec.

Run with the ESP-IDF Python environment or uv:
uv run --with pyserial==3.5 python -B -m unittest discover -s bringup/capture/tests -v
"""
from array import array
import base64
import ctypes
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave
import zlib

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("array_capture", ROOT / "tools/capture.py")
capture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)


class FakeSerial:
    def __init__(self, payload, *, corrupt=False, wrong_length=False):
        self.payload = payload
        self.corrupt = corrupt
        self.wrong_length = wrong_length
        self.pending = bytearray()
        self.metadata = dict(protocol=1, sample_rate=48000, slots=8, bits=16,
                             chunk_bytes=768, capture_id=12, frames=len(payload)//16,
                             bytes=len(payload), crc32=zlib.crc32(payload) & 0xffffffff)

    @property
    def in_waiting(self):
        return min(7, len(self.pending))  # Exercise fragmented lines.

    def read(self, count):
        data = bytes(self.pending[:count])
        del self.pending[:count]
        return data

    def write(self, request):
        command = request.decode().strip()
        if command == "info":
            response = "boot chatter\r\nARRAY INFO " + json.dumps(self.metadata) + "\r\n"
        elif command.startswith("get "):
            offset = int(command.split()[1])
            data = self.payload[offset:offset+768]
            if self.corrupt and offset == 0:
                data = bytes([data[0] ^ 1]) + data[1:]
            if self.wrong_length:
                data = data[:-1]
            # A delayed duplicate must not get appended as a fresh chunk.
            response = ("ARRAY DATA 11 0 YQ==\r\n"
                        f"ARRAY DATA 12 {offset} {base64.b64encode(data).decode()}\r\n")
        else:
            response = "ARRAY ERROR simulated_failure\r\n"
        self.pending.extend(response.encode())


class CaptureTests(unittest.TestCase):
    def setUp(self):
        samples = array("h", (frame * 8 + slot - 1000 for frame in range(240) for slot in range(8)))
        if sys.byteorder != "little":
            samples.byteswap()
        self.payload = samples.tobytes()

    def test_fragmented_download_and_stale_duplicate(self):
        client = capture.Client(FakeSerial(self.payload))
        metadata = client.info()
        self.assertEqual(client.download(metadata), self.payload)

    def test_corruption_rejected(self):
        client = capture.Client(FakeSerial(self.payload, corrupt=True))
        with self.assertRaisesRegex(capture.CaptureError, "CRC mismatch"):
            client.download(client.info())

    def test_wrong_chunk_length_rejected(self):
        client = capture.Client(FakeSerial(self.payload, wrong_length=True))
        with self.assertRaisesRegex(capture.CaptureError, "chunk length"):
            client.download(client.info())

    def test_invalid_metadata_rejected(self):
        client = capture.Client(FakeSerial(self.payload))
        metadata = client.info()
        metadata["bytes"] += 1
        with self.assertRaises(capture.CaptureError):
            client.download(metadata)

    def test_wrong_firmware_format_rejected(self):
        connection = FakeSerial(self.payload)
        connection.metadata["sample_rate"] = 16000
        with self.assertRaisesRegex(capture.CaptureError, "Unsupported"):
            capture.Client(connection).info()

    def test_pcm_order_wavs_and_metadata(self):
        with tempfile.TemporaryDirectory() as name:
            output = Path(name) / "test"
            stats = capture.write_results(output, self.payload, {}, "M1", "1A")
            with wave.open(str(output / "all-slots.wav"), "rb") as wav:
                self.assertEqual((wav.getnchannels(), wav.getframerate(), wav.getnframes()), (8,48000,240))
                self.assertEqual(wav.readframes(240), self.payload)
            for slot in range(8):
                with wave.open(str(output / f"slot-{slot}.wav"), "rb") as wav:
                    data = array("h")
                    data.frombytes(wav.readframes(240))
                    if sys.byteorder != "little":
                        data.byteswap()
                    self.assertEqual(list(data), [frame*8+slot-1000 for frame in range(240)])
            manifest = json.loads((output / "capture.json").read_text())
            self.assertFalse(manifest["mapping_verified"])
            self.assertTrue(all(item["physical_port"] is None for item in stats))
            with self.assertRaises(FileExistsError):
                capture.write_results(output, self.payload, {}, "M1", "1A")

    def test_zero_signal_has_valid_json_and_clipping_is_counted(self):
        channels, stats = capture.split_and_measure(bytes(16 * 4))
        self.assertTrue(all(s["ac_rms_dbfs"] is None for s in stats))
        json.dumps(stats, allow_nan=False)
        samples = array("h", [-32768,32767,0,0,0,0,0,0] * 3)
        if sys.byteorder != "little":
            samples.byteswap()
        _, stats = capture.split_and_measure(samples.tobytes())
        self.assertEqual([s["clipped_samples"] for s in stats[:3]], [3,3,0])

    def test_c_codec_matches_python(self):
        with tempfile.TemporaryDirectory() as name:
            library = Path(name) / "codec.so"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                            str(ROOT / "main/codec.c"), "-o", str(library)], check=True)
            codec = ctypes.CDLL(str(library))
            codec.capture_crc32.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
            codec.capture_crc32.restype = ctypes.c_uint32
            codec.capture_base64.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p]
            for payload in [b"", b"f", b"fo", b"foo", b"123456789", bytes(range(256))*3]:
                self.assertEqual(codec.capture_crc32(payload,len(payload)), zlib.crc32(payload) & 0xffffffff)
                encoded = ctypes.create_string_buffer(4*((len(payload)+2)//3)+1)
                codec.capture_base64(payload,len(payload),encoded)
                self.assertEqual(encoded.value, base64.b64encode(payload))


if __name__ == "__main__":
    unittest.main()
