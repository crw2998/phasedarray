"""Exercise actual C storage code with real files and injected I/O failures.

python3 -B -m unittest discover -s bringup/sd_capture/tests -v
"""
import ctypes
import errno
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import wave
import zlib

ROOT = Path(__file__).resolve().parents[1]
CAPTURE = ROOT.parent / "capture"


class SaveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.TemporaryDirectory()
        library = Path(cls.build.name) / "store.so"
        subprocess.run([
            "cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-shared", "-fPIC",
            "-I", str(CAPTURE / "main"), str(ROOT / "main/wav_store.c"),
            str(CAPTURE / "main/codec.c"), str(ROOT / "tests/fault_io.c"),
            "-Wl,--wrap=write,--wrap=fsync,--wrap=rename", "-o", str(library),
        ], check=True)
        cls.lib = ctypes.CDLL(str(library), use_errno=True)
        cls.lib.wav_store_save.argtypes = [
            ctypes.c_char_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32,
            ctypes.c_uint32, ctypes.c_int64, ctypes.c_void_p, ctypes.c_size_t,
            ctypes.c_void_p, ctypes.c_void_p,
        ]
        cls.lib.wav_store_save.restype = ctypes.c_int
        cls.lib.capture_crc32_update.argtypes = [ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
        cls.lib.capture_crc32_update.restype = ctypes.c_uint32

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.lib.store_test_failure(0)
        self.payload = b"".join(struct.pack("<8h", *(f * 8 + s - 1000 for s in range(8)))
                                for f in range(240))

    def save(self, *, payload=None, crc=None, frames=None, scratch_size=16384):
        payload = self.payload if payload is None else payload
        crc = zlib.crc32(payload) if crc is None else crc
        frames = len(payload) // 16 if frames is None else frames
        scratch = ctypes.create_string_buffer(scratch_size)
        source = ctypes.create_string_buffer(payload)
        folder = ctypes.create_string_buffer(9)
        result = self.lib.wav_store_save(
            str(self.root).encode(), source, frames, 42, crc, 5000486,
            scratch, scratch_size, None, folder,
        )
        return result, ctypes.get_errno(), folder.value.decode()

    def assert_no_published_wav(self):
        self.assertEqual(list(self.root.glob("*/AUDIO.WAV")), [])
        self.assertEqual(list(self.root.glob("*/INFO.TXT")), [])

    def test_five_second_wav_and_readback_metadata(self):
        payload = self.payload * 1000  # 240000 frames, 3.84 MB.
        result, _, name = self.save(payload=payload)
        self.assertEqual(result, 0)
        self.assertEqual(name, "REC00001")
        directory = self.root / name
        self.assertEqual((directory / "AUDIO.WAV").stat().st_size, 3840044)
        with wave.open(str(directory / "AUDIO.WAV")) as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()),
                             (8, 2, 48000, 240000))
            self.assertEqual(wav.readframes(240000), payload)
        info = json.loads((directory / "INFO.TXT").read_text())
        self.assertEqual(info["crc32"], zlib.crc32(payload))
        self.assertEqual(info["capture_id"], 42)
        self.assertEqual(info["frames"], 240000)
        self.assertEqual(info["elapsed_us"], 5000486)
        self.assertEqual(info["mapping"], "unverified")
        self.assertTrue(info["readback_verified"])
        self.assertFalse((directory / "AUDIO.TMP").exists())

    def test_existing_and_failed_capture_names_are_preserved(self):
        (self.root / "REC00001").mkdir()
        previous = self.root / "REC00001/AUDIO.WAV"
        previous.write_bytes(b"preserve previous recording")
        (self.root / "REC00002").write_bytes(b"unrelated existing file")
        self.assertEqual(self.save()[2], "REC00003")
        self.assertEqual(self.save()[2], "REC00004")
        self.assertEqual(previous.read_bytes(), b"preserve previous recording")
        self.assertEqual((self.root / "REC00002").read_bytes(), b"unrelated existing file")

    def test_crc_mismatch_never_publishes_wav(self):
        result, error, name = self.save(crc=zlib.crc32(self.payload) ^ 1)
        self.assertEqual((result, error, name), (-1, errno.EILSEQ, ""))
        self.assert_no_published_wav()
        self.assertEqual(self.save()[2], "REC00002")

    def test_short_writes_and_interrupted_write_are_completed(self):
        self.lib.store_test_failure(2)
        self.assertEqual(self.save(scratch_size=512)[0], 0)
        with wave.open(str(self.root / "REC00001/AUDIO.WAV")) as wav:
            self.assertEqual(wav.readframes(240), self.payload)

    def test_disk_full_during_pcm_write_never_publishes_wav(self):
        self.lib.store_test_failure(1)
        result, error, _ = self.save(scratch_size=512)
        self.assertEqual((result, error), (-1, errno.ENOSPC))
        self.assert_no_published_wav()

    def test_flush_and_rename_failures_never_report_success(self):
        for mode in (3, 4, 5):
            with self.subTest(mode=mode):
                self.lib.store_test_failure(mode)
                result, error, name = self.save()
                self.assertEqual((result, error, name), (-1, errno.EIO, ""))
                self.assert_no_published_wav()

    def test_invalid_lengths_do_not_create_recording_folders(self):
        for frames in (0, 240001):
            with self.subTest(frames=frames):
                self.assertEqual(self.save(frames=frames)[:2], (-1, errno.EINVAL))
        self.assertEqual(self.save(scratch_size=511)[:2], (-1, errno.EINVAL))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_incremental_crc_matches_python(self):
        previous = 0
        for start in range(0, len(self.payload), 113):
            chunk = self.payload[start:start + 113]
            previous = self.lib.capture_crc32_update(previous, chunk, len(chunk))
        self.assertEqual(previous, zlib.crc32(self.payload))


if __name__ == "__main__":
    unittest.main()
