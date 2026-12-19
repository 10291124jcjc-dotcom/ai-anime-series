"""Offline smoke, transport and guardrail tests. No third-party packages."""
import contextlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import direct_video as dv


class Response(io.BytesIO):
    def __init__(self, value):
        super().__init__(value if isinstance(value, bytes) else json.dumps(value).encode())
        self.headers = {}


class DirectVideoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.prompt = Path(tmp.name) / "prompt.txt"
        self.prompt.write_text("他低头看向桌上的花。", encoding="utf-8-sig")
        self.dest = Path(tmp.name) / "movie.mp4"
        self.url = "https://cdn.example.org/sample.png?token=not-for-display"
        self.seed = ["seedance", "--model", dv.FLASH, "--prompt-file", str(self.prompt)]
        self.mm = ["minimax", "--model", dv.HAILUO, "--prompt-file", str(self.prompt)]
        env = patch.dict(os.environ, {"ARK_API_KEY": "fake-ark", "MINIMAX_API_KEY": "fake-mm"})
        env.start()
        self.addCleanup(env.stop)
        stub = patch.object(dv, "open_once", side_effect=AssertionError("unexpected network"))
        self.request = stub.start()
        self.addCleanup(stub.stop)

    def run_args(self, args):
        return dv.run(dv.parse(args))

    def test_dry_run_no_key_no_network(self):
        with patch.dict(os.environ, {}, clear=True):
            preview = self.run_args(self.seed + ["--image", self.url, "--audio", self.url])
            self.assertTrue(preview["dry_run"])
            self.assertNotIn("not-for-display", json.dumps(preview))
            with self.assertRaises(ValueError):
                self.run_args(self.mm + ["--submit"])
        self.request.assert_not_called()

    def test_first_frame_uses_adaptive(self):
        data = self.run_args(self.seed + ["--first-frame", self.url])["body"]
        self.assertEqual(data["ratio"], "adaptive")
        self.assertEqual(data["content"][1]["role"], "first_frame")

    def test_seedance_reference_order(self):
        self.request.side_effect = [Response({"id": "cgt-test"})]
        out = self.run_args(self.seed + ["--seconds", "30", "--submit", "--audio", self.url,
                                         "--image", self.url, "--image", "https://a.example.org/test.png"])
        self.assertEqual(out["task_id"], "cgt-test")
        req = self.request.call_args.args[0]
        self.assertEqual(req.full_url, dv.ARK)
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Authorization"), "Bearer fake-ark")
        self.assertNotIn("Authorization", req.headers)
        body = json.loads(req.data)
        self.assertEqual(body["duration"], 30)
        self.assertTrue(body["generate_audio"])
        self.assertEqual(body["content"][0]["text"], "他低头看向桌上的花。")
        self.assertEqual([x["role"] for x in body["content"][1:]],
                         ["reference_image", "reference_image", "reference_audio"])
        self.assertEqual(body["content"][1]["image_url"]["url"], self.url)

    def test_hailuo_regions(self):
        for region, host in (("cn", "api.minimax.cn"), ("global", "api.minimax.io")):
            self.request.side_effect = [Response({"task_id": "42", "base_resp": {"status_code": 0}})]
            self.run_args(self.mm + ["--first-frame", self.url, "--seconds", "10",
                                     "--region", region, "--submit"])
            req = self.request.call_args.args[0]
            self.assertEqual(req.host, host)
            self.assertEqual(json.loads(req.data), dict(model=dv.HAILUO, duration=10,
                             first_frame_image=self.url, prompt="他低头看向桌上的花。",
                             resolution="768P", prompt_optimizer=False))

    def test_paid_invalid_inputs_never_sent(self):
        for args in (self.seed + ["--seconds", "31"], self.seed + ["--resolution", "1080p"],
                     self.seed + ["--model", "seedance-2.5-flash-cn"],
                     self.seed + ["--first-frame", self.url, "--audio", self.url],
                     self.seed + ["--audio", self.url] * 6, self.seed + ["--image", self.url] * 11,
                     self.seed + ["--image", "http://bad.example.org/"],
                     self.seed + ["--image", "https://user:pw@bad.example.org/"],
                     self.mm + ["--audio", self.url], self.mm + ["--resolution", "720P"],
                     self.mm + ["--seconds", "10", "--resolution", "1080p"],
                     self.mm + ["--model", dv.FAST]):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.run_args(args + ["--submit"])
        self.prompt.write_text("@material:123", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.run_args(self.seed + ["--submit"])
        self.request.assert_not_called()

    def test_explicit_submit_only(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for extra in (["--sub"], ["--submit", "--task-id", "a"], ["--download", "a"]):
                with self.assertRaises(SystemExit):
                    dv.parse(self.seed + extra)
        self.request.assert_not_called()

    def test_post_timeout_no_retry(self):
        self.request.side_effect = TimeoutError()
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(dv.main(self.seed + ["--submit"]), 2)
        self.assertIn("查单", err.getvalue())
        self.assertEqual(self.request.call_count, 1)

    def test_query_and_download_no_auth_on_cdn(self):
        for provider in ("seedance", "minimax"):
            with self.subTest(provider=provider):
                self.request.reset_mock()
                file_url = "https://cdn.example.org/vid.mp4?token=private"
                if provider == "seedance":
                    chain = [Response({"status": "succeeded", "content": {"video_url": file_url}})]
                else:
                    chain = [Response({"status": "Success", "file_id": "110"}),
                             Response({"file": {"download_url": file_url}})]
                self.request.side_effect = chain + [Response(b"video data")]
                out = self.dest.with_name(provider + ".mp4")
                result = self.run_args([provider, "--task-id", "123", "--download", str(out)])
                self.assertEqual(out.read_bytes(), b"video data")
                self.assertNotIn("private", json.dumps(result))
                requests = [call.args[0] for call in self.request.call_args_list]
                self.assertTrue(all(r.get_method() == "GET" for r in requests))
                self.assertTrue(all(r.get_header("Authorization") for r in requests[:-1]))
                self.assertIsNone(requests[-1].get_header("Authorization"))
                if provider == "minimax":
                    self.assertEqual(requests[0].selector, "/v1/query/video_generation?task_id=123")
                    self.assertEqual(requests[1].selector, "/v1/files/retrieve?file_id=110")

    def test_no_redirect_or_overwrite(self):
        self.assertIsNone(dv.NoRedirect().redirect_request(None, None, 302, "", {}, self.url))
        self.dest.write_bytes(b"old")
        self.request.side_effect = [Response(b"updated")]
        with self.assertRaises(FileExistsError):
            dv.download(self.url, self.dest)
        self.assertEqual(self.dest.read_bytes(), b"old")
        with self.assertRaises(ValueError):
            dv.download("http://example.org/movie", self.dest)

    def test_incomplete_download_and_pending(self):
        bad = Response(b"half")
        bad.headers["Content-Length"] = "8"
        self.request.side_effect = [bad, Response({"status": "Processing"})]
        with self.assertRaises(ValueError):
            dv.download(self.url, self.dest)
        result = self.run_args(["minimax", "--task-id", "123", "--download", str(self.dest)])
        self.assertEqual(result["status"], "Processing")
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
