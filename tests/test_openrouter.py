"""No accounts or network needed. Run unittest discover -s tests."""
import contextlib
from email.message import Message
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import openrouter_video as client  # noqa: E402

MODEL = "bytedance/seedance-2.5-flash"
ROW = {"id": MODEL, "supported_durations": [4, 6, 30],
       "supported_frame_images": ["first_frame", "last_frame"],
       "supported_resolutions": ["480p", "720p"], "supported_aspect_ratios": ["16:9"],
       "generate_audio": True, "input_modalities": [{"type": "text"}, {"type": "image"}]}
A = "https://example.org/a.jpg"
B = "https://example.org/b.jpg"


class Tests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        enter = self.stack.enter_context
        self.root = Path(enter(TemporaryDirectory()))
        self.prompt = self.root / "prompt.txt"
        self.prompt.write_text("少年回头", encoding="utf-8-sig")
        self.args = ["--model", MODEL, "--prompt-file", str(self.prompt)]
        self.http = enter(patch.object(client.HTTP, "open", side_effect=AssertionError("network")))
        enter(patch.object(client, "JOBS", self.root / "jobs"))
        enter(patch.dict(client.os.environ, {"OPENROUTER_API_KEY": "mock",
                                            "OPENROUTER_API_ORIGIN": "https://openrouter.ai"}))
        self.out = enter(contextlib.redirect_stdout(io.StringIO()))
        enter(contextlib.redirect_stderr(io.StringIO()))

    def test_default_preview(self):
        with patch.dict(client.os.environ, {}, clear=True):
            client.main(self.args + ["--image", A, "--image", B, "--audio", "off"])
        body = json.loads(self.out.getvalue())["request"]
        self.assertEqual(body["prompt"], "少年回头")
        self.assertEqual(body["input_references"], [client.image(A), client.image(B)])
        self.assertNotIn("frame_images", body)
        self.assertFalse(body["generate_audio"])
        self.assertFalse(client.JOBS.exists())
        self.http.assert_not_called()

    def test_frame_roles_and_catalog_check(self):
        with patch.object(client, "catalog", return_value={MODEL: ROW}):
            client.main(self.args + ["--first-frame", A, "--last-frame", B, "--check"])
        body = json.loads(self.out.getvalue())["request"]
        self.assertEqual([x["frame_type"] for x in body["frame_images"]],
                         ["first_frame", "last_frame"])
        self.assertNotIn("input_references", body)
        self.assertNotIn("generate_audio", body)
        self.http.assert_not_called()

    def test_preview_redacts_signed_query_only(self):
        signed = A + "?token=private"
        body = {"input_references": [client.image(signed)]}
        self.assertNotIn("private", json.dumps(client.preview(body)))
        self.assertEqual(body["input_references"][0]["image_url"]["url"], signed)

    def test_reject_invalid_before_submit(self):
        with patch.object(client, "catalog", return_value={MODEL: ROW}):
            for flags in [["--seconds", "7"], ["--resolution", "4K"], ["--ratio", "9:16"],
                          ["--image", A, "--first-frame", B], ["--image", "file:///abc"],
                          ["--last-frame", B], ["--image", "https://127.0.0.1/"]]:
                with self.subTest(flags=flags), self.assertRaises(ValueError):
                    client.main(self.args + flags + ["--submit"])
        self.assertFalse(client.JOBS.exists())

    def test_no_fake_audio_or_frame_support(self):
        row = dict(ROW, supported_frame_images=[], generate_audio=False)
        with patch.object(client, "catalog", return_value={MODEL: row}):
            for flags in [["--audio", "on"], ["--first-frame", A]]:
                with self.assertRaises(ValueError):
                    client.main(self.args + flags + ["--submit"])

    def test_no_key_in_catalog(self):
        self.http.side_effect = [io.BytesIO(b'{"data":[{"id":"a"}]}')]
        client.main(["--list-models", "--model", "a"])
        req = self.http.call_args.args[0]
        self.assertEqual(req.get_method(), "GET")
        self.assertFalse(req.has_header("Authorization"))

    def test_duplicate(self):
        with patch.object(client, "catalog", return_value={MODEL: ROW}):
            self.http.side_effect = [io.BytesIO(b'{"id":"abc-123","status":"pending"}')]
            client.main(self.args + ["--submit"])
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                client.main(self.args + ["--submit"])
        self.http.assert_called_once()
        self.assertEqual(self.http.call_args.args[0].get_method(), "POST")
        self.assertIn("abc-123", next(client.JOBS.glob("*.json")).read_text())

    def test_ambiguous_post_is_locked(self):
        with patch.object(client, "fetch", side_effect=TimeoutError) as send:
            with self.assertRaises(TimeoutError):
                client.submit({"model": MODEL})
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                client.submit({"model": MODEL})
            send.assert_called_once()

    def test_poll_and_download_preserve_server_url(self):
        url = client.api() + "/abc/content?index=0"
        video = io.BytesIO(b"mock-video")
        video.headers = Message()
        video.headers["Content-Type"] = "video/mp4"
        result = {"status": "completed", "unsigned_urls": [url]}
        self.http.side_effect = [io.BytesIO(b'{"status":"in_progress"}'),
                                 io.BytesIO(json.dumps(result).encode()), video]
        target = self.root / "out.mp4"
        with patch.object(client.time, "sleep"):
            client.main(["--status", "abc", "--download", str(target)])
        self.assertEqual(target.read_bytes(), b"mock-video")
        self.assertEqual(self.http.call_args.args[0].full_url, url)
        self.assertTrue(all(c.args[0].get_method() == "GET" for c in self.http.call_args_list))
        self.assertNotIn(url, self.out.getvalue())

    def test_never_forward_credentials(self):
        for url in [A, "https://openrouter.ai.evil.org/api/v1/videos/1",
                    "https://openrouter.ai@example.org/api/v1/videos/1",
                    "https://us.openrouter.ai/api/v1/videos/1"]:
            with self.assertRaises(ValueError):
                client.download({"status": "completed", "unsigned_urls": [url]}, self.root / "f")
        self.assertIsNone(client.NoRedirect().redirect_request(None, None, 302, "", {}, A))
        self.http.assert_not_called()

    def test_implicit_submit_flag_disabled(self):
        with self.assertRaises(SystemExit):
            client.main(self.args + ["--sub"])
        self.http.assert_not_called()


if __name__ == "__main__":
    unittest.main()
