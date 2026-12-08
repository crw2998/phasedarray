import http.client
import importlib.util
import io
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import wave
import zlib

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("receiver", ROOT / "receiver.py")
receiver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(receiver)
PASSWORD = "test-password-at-least-24-characters"


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.server = receiver.Receiver(("127.0.0.1", 0), self.temp.name, PASSWORD)
        self.server_errors = []
        self.server.handle_error = lambda request, address: self.server_errors.append(repr(sys.exception()))
        self.worker = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.port = self.server.server_address[1]
        self.payload = bytes(range(256)) * 3000  # One second of 8-channel PCM.

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()
        self.temp.cleanup()
        self.assertEqual(self.server_errors, [], "Unhandled receiver thread exception")

    def request(self, method, path, body=None, *, password=PASSWORD, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = dict(headers or {})
        if password is not None:
            headers["Authorization"] = "Bearer " + password
        if isinstance(body, dict):
            body = json.dumps(body)
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body, headers)
        reply = connection.getresponse()
        status, data = reply.status, reply.read()
        connection.close()
        return status, data

    def create(self):
        status, data = self.request("POST", "/v1/captures", {"seconds": 1, "device_id": "host-test"})
        self.assertEqual(status, 201)
        return json.loads(data)["id"]

    def upload(self, capture_id, data=None):
        return self.request("POST", f"/v1/captures/{capture_id}/audio", self.payload if data is None else data)

    def finish(self, capture_id, **changes):
        body = dict(frames=48000, crc32=zlib.crc32(self.payload), capture_ok=True, sd_ok=True,
                    metrics={"ring_overruns": 0})
        body.update(changes)
        return self.request("POST", f"/v1/captures/{capture_id}/finish", body)

    def test_all_routes_require_password_and_unknown_files_are_hidden(self):
        for path in ("/health", "/v1/captures", "/password.txt", "/../password.txt"):
            self.assertEqual(self.request("GET", path, password=None)[0], 401)
        self.assertEqual(self.request("GET", "/health", password="wrong")[0], 401)
        self.assertEqual(self.request("GET", "/health")[0], 200)
        self.assertEqual(self.request("GET", "/password.txt")[0], 404)

    def test_complete_transfer_crc_and_wav_match_independent_reader(self):
        capture_id = self.create()
        status, data = self.upload(capture_id)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data), {"bytes": len(self.payload), "crc32": zlib.crc32(self.payload)})
        self.assertEqual(self.request("GET", f"/v1/captures/{capture_id}/audio.wav")[0], 409)
        self.assertEqual(self.finish(capture_id)[0], 200)
        self.assertEqual(self.finish(capture_id)[0], 200)  # Idempotent completion.
        status, data = self.request("GET", f"/v1/captures/{capture_id}/audio.wav")
        self.assertEqual(status, 200)
        with wave.open(io.BytesIO(data)) as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()), (8, 2, 48000, 48000))
            self.assertEqual(wav.readframes(48000), self.payload)

    def test_wrong_crc_and_failed_capture_never_publish_audio(self):
        for changes in ({"crc32": zlib.crc32(self.payload) ^ 1}, {"capture_ok": False}, {"frames": 47999}):
            capture_id = self.create()
            self.assertEqual(self.upload(capture_id)[0], 200)
            self.assertEqual(self.finish(capture_id, **changes)[0], 422)
            self.assertFalse((Path(self.temp.name) / capture_id / "AUDIO.WAV").exists())

    def test_corrupted_upload_rejected_against_source_crc(self):
        capture_id = self.create()
        corrupted = bytes([self.payload[0] ^ 1]) + self.payload[1:]
        self.assertEqual(self.upload(capture_id, corrupted)[0], 200)
        self.assertEqual(self.finish(capture_id)[0], 422)

    def test_upload_acknowledgment_allows_immediate_finalization(self):
        capture_id = self.create()
        reply_sent, allow_return = threading.Event(), threading.Event()
        original_reply = receiver.Handler.reply

        def pause_after_audio_reply(handler, status, body):
            original_reply(handler, status, body)
            if handler.path == f"/v1/captures/{capture_id}/audio":
                reply_sent.set()
                allow_return.wait(3)

        # Hold the upload handler after its response reaches the client. The
        # completion endpoint must already be usable, regardless of scheduling.
        with mock.patch.object(receiver.Handler, "reply", pause_after_audio_reply):
            try:
                self.assertEqual(self.upload(capture_id)[0], 200)
                self.assertTrue(reply_sent.wait(1))
                self.assertEqual(self.finish(capture_id)[0], 200)
            finally:
                allow_return.set()

    def test_wrong_lengths_bad_duration_and_quota_are_rejected(self):
        for value in (0, 301, True, "60"):
            self.assertEqual(self.request("POST", "/v1/captures", {"seconds": value})[0], 400)
        capture_id = self.create()
        self.assertEqual(self.upload(capture_id, b"short")[0], 400)
        self.server.quota = 1
        self.assertEqual(self.request("POST", "/v1/captures", {"seconds": 1})[0], 507)

    def test_upload_is_written_while_request_is_still_in_progress(self):
        capture_id = self.create()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.putrequest("POST", f"/v1/captures/{capture_id}/audio")
        connection.putheader("Authorization", "Bearer " + PASSWORD)
        connection.putheader("Content-Length", str(len(self.payload)))
        connection.endheaders()
        connection.send(self.payload[:65536])
        time.sleep(1.05)
        connection.send(self.payload[65536:131072])
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            meta = json.loads(self.request("GET", f"/v1/captures/{capture_id}")[1])
            if meta["received_bytes"]:
                break
            time.sleep(.01)
        self.assertEqual(meta["status"], "receiving")
        self.assertGreater(meta["received_bytes"], 0)
        self.assertLess(meta["received_bytes"], len(self.payload))
        self.assertEqual(self.finish(capture_id)[0], 409)
        connection.send(self.payload[131072:])
        reply = connection.getresponse()
        self.assertEqual(reply.status, 200)
        reply.read()
        connection.close()
        self.assertEqual(self.finish(capture_id)[0], 200)

    def test_interrupted_upload_remains_incomplete(self):
        capture_id = self.create()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        connection.putrequest("POST", f"/v1/captures/{capture_id}/audio")
        connection.putheader("Authorization", "Bearer " + PASSWORD)
        connection.putheader("Content-Length", str(len(self.payload)))
        connection.endheaders()
        connection.send(b"partial audio")
        connection.close()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            meta = json.loads(self.request("GET", f"/v1/captures/{capture_id}")[1])
            if meta["status"] == "incomplete":
                break
            time.sleep(.01)
        self.assertEqual(meta["status"], "incomplete")
        self.assertFalse((Path(self.temp.name) / capture_id / "AUDIO.WAV").exists())

    def test_failure_of_sd_does_not_discard_verified_remote_audio(self):
        capture_id = self.create()
        self.upload(capture_id)
        self.assertEqual(self.finish(capture_id, sd_ok=False)[0], 200)
        meta = json.loads(self.request("GET", f"/v1/captures/{capture_id}")[1])
        self.assertEqual(meta["status"], "verified")
        self.assertFalse(meta["sd_ok"])

    def test_nonfinite_metrics_do_not_publish_and_can_be_retried(self):
        capture_id = self.create()
        self.upload(capture_id)
        self.assertEqual(self.finish(capture_id, metrics={"invalid": float("nan")})[0], 400)
        self.assertEqual(self.finish(capture_id)[0], 200)


class BroadcastTests(unittest.TestCase):
    def test_actual_c_queue_with_concurrent_consumers(self):
        with tempfile.TemporaryDirectory() as name:
            binary = Path(name) / "broadcast-test"
            subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", "-pthread",
                            "-I", str(ROOT / "main"), str(ROOT / "main/broadcast.c"),
                            str(ROOT / "tests/broadcast_test.c"), "-o", str(binary)], check=True)
            subprocess.run([str(binary)], check=True, timeout=15)


if __name__ == "__main__":
    unittest.main()
