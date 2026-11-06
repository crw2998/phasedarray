import ctypes
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Config(ctypes.Structure):
    _fields_ = [("wifi_ssid", ctypes.c_char * 33), ("wifi_password", ctypes.c_char * 65),
                ("upload_url", ctypes.c_char * 384), ("upload_password", ctypes.c_char * 129),
                ("seconds", ctypes.c_uint)]


class ConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not os.environ.get("IDF_PATH"):
            raise unittest.SkipTest("Set IDF_PATH to test the parser with the pinned SDK's cJSON")
        sdk = Path(os.environ["IDF_PATH"])
        cls.build = tempfile.TemporaryDirectory()
        build = Path(cls.build.name)
        (build / "sdkconfig.h").write_text("")
        (build / "redirect.c").write_text(r'''
#include <stdio.h>
#include <string.h>
static char config_path[4096];
void test_config_path(const char *path) {snprintf(config_path, sizeof config_path, "%s", path);}
FILE *__real_fopen(const char *, const char *);
FILE *__wrap_fopen(const char *path, const char *mode) {
    return __real_fopen(!strcmp(path, "/sdcard/CONFIG.TXT") ? config_path : path, mode);
}
''')
        library = build / "config.so"
        subprocess.run([
            "cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-O2",
            "-I", str(build), "-I", str(sdk / "components/esp_common/include"),
            "-I", str(sdk / "components/json/cJSON"), str(ROOT / "main/config.c"),
            str(sdk / "components/json/cJSON/cJSON.c"), str(build / "redirect.c"),
            "-Wl,--wrap=fopen", "-lm", "-o", str(library),
        ], check=True)
        cls.lib = ctypes.CDLL(str(library))
        cls.lib.stream_read_config.argtypes = [ctypes.POINTER(Config)]
        cls.lib.stream_read_config.restype = ctypes.c_int
        cls.lib.test_config_path.argtypes = [ctypes.c_char_p]

    @classmethod
    def tearDownClass(cls):
        cls.build.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "CONFIG.TXT"
        self.lib.test_config_path(str(self.path).encode())
        self.valid = dict(wifi_ssid="network", wifi_password="wifi-password",
                          upload_url="https://receiver.example/", upload_password="upload-password-at-least-24-characters",
                          seconds=60)

    def parse(self, data):
        self.path.write_text(json.dumps(data))
        result = Config()
        code = self.lib.stream_read_config(ctypes.byref(result))
        return code, result

    def test_real_config_parser_reads_values_and_normalizes_url(self):
        code, result = self.parse(self.valid)
        self.assertEqual(code, 0)
        self.assertEqual(result.wifi_ssid, b"network")
        self.assertEqual(result.upload_url, b"https://receiver.example")
        self.assertEqual(result.seconds, 60)

    def test_bad_urls_header_injection_lengths_and_durations_rejected(self):
        cases = [
            ("upload_url", "http://receiver.example"), ("upload_url", "https://user@receiver.example"),
            ("upload_password", "password\r\nInjected: header"), ("upload_password", "short"),
            ("wifi_ssid", "s" * 33), ("wifi_password", "p" * 65),
            ("wifi_password", "short"), ("wifi_password", "z" * 64),
            ("seconds", 0), ("seconds", 301), ("seconds", True), ("seconds", 1.5),
        ]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                data = dict(self.valid, **{field: value})
                code, result = self.parse(data)
                self.assertNotEqual(code, 0)
                self.assertEqual(result.upload_password, b"")

    def test_missing_malformed_and_oversized_file(self):
        result = Config()
        self.assertNotEqual(self.lib.stream_read_config(ctypes.byref(result)), 0)
        for text in ("{", "x" * 2049, json.dumps(self.valid) + "junk", "{}"):
            self.path.write_text(text)
            self.assertNotEqual(self.lib.stream_read_config(ctypes.byref(result)), 0)


if __name__ == "__main__":
    unittest.main()
