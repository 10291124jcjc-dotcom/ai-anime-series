"""Local fixtures only. Fail on unexpected transport calls."""
from contextlib import redirect_stderr
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import magi_video as magi


class Response(io.BytesIO):
    headers = {}


def response(**kwargs):
    return Response(json.dumps(kwargs).encode())


class TestMagi(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.prompt = self.root / "video.txt"
        self.prompt.write_text("下雨了。", encoding="utf-8-sig")
        self.args = ["--prompt-file", str(self.prompt)]
        self.dest = self.root / "out.mp4"
        self.query = ["--task-id", "123", "--download", str(self.dest)]
        for guard in (patch.dict(os.environ, {"SAND_API_KEY": "test-key"}),
                      patch.object(magi.transport, "open_once", side_effect=AssertionError("unexpected network"))):
            self.http = guard.start()
            self.addCleanup(guard.stop)

    def test_preview_is_local_and_redacted(self):
        del os.environ["SAND_API_KEY"]
        urls = ["--image", "https://example.org/i.png?sig=hidden", "--audio", "asset://529"]
        obj = magi.run(magi.parse(self.args + urls))
        self.assertTrue(obj["dry_run"])
        self.assertNotIn("hidden", str(obj))
        self.assertNotIn("529", str(obj))
        self.assertEqual(obj["body"]["resolution"], "1080p")
        self.assertEqual(obj["body"]["duration"], 12)
        self.assertTrue(obj["body"]["generateAudio"])
        with self.assertRaises(ValueError):
            magi.run(magi.parse(self.args + ["--submit"]))
        self.http.assert_not_called()

    def test_live_payload_mock_preserves_interleaving(self):
        self.prompt.write_text("@图片2 @音频1 @图片1", encoding="utf-8")
        self.http.side_effect = [response(id="9223372036854775807")]
        result = magi.run(magi.parse(self.args + [
            "--submit", "--image", "asset://42", "--audio", "https://example.org/ref.wav",
            "--image", "asset://101", "--seconds", "30", "--ratio", "9:16", "--no-audio"]))
        self.assertEqual(result["task_id"], "9223372036854775807")
        self.http.assert_called_once()
        req = self.http.call_args.args[0]
        self.assertEqual(req.full_url, "https://api.sand.ai/v2/generations")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.get_header("Authorization"), "Bearer test-key")
        self.assertEqual(json.loads(req.data), dict(
            model="magi-2", duration=30, resolution="1080p", generateAudio=False,
            aspectRatio="9:16", enhancePrompt=False, parts=[
                {"type": "text", "text": "第2张参考图 第1段参考音频 第1张参考图"},
                {"type": "reference_image", "image": {"url": "asset://42"}},
                {"type": "reference_audio", "audio": {"url": "https://example.org/ref.wav"}},
                {"type": "reference_image", "image": {"url": "asset://101"}}]))

    def test_refs_control_order_and_only_used_urls_required(self):
        refs, urls = self.root / "refs.json", self.root / "urls.json"
        a = magi.parse(self.args + ["--refs", str(refs), "--urls", str(urls)])
        entries = [dict(role="reference_image", key="board.01", tag="@图片1"),
                   dict(role="reference_audio", key="voice.zhi", tag="@音频1")]
        addresses = {"voice.zhi": "asset://2", "board.02": None, "board.01": "asset://1"}
        refs.write_text(json.dumps(entries), encoding="utf-8")
        urls.write_text(json.dumps(addresses), encoding="utf-8-sig")
        parts = magi.make_body(a)["parts"]
        self.assertEqual(parts[1]["image"]["url"], "asset://1")
        self.assertEqual(parts[2]["audio"]["url"], "asset://2")
        for bad in (entries * 2, [dict(entries[0], tag="@图片3")],
                    [dict(entries[0], key="board.02")], [dict(entries[0], role="first_frame")]):
            refs.write_text(json.dumps(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                magi.make_body(a)

    def test_invalid_values_never_sent(self):
        items = [["--image", url] for url in (
            "asset://0", "asset://01", "asset://9223372036854775808", "asset://23/a",
            "file:///C:/x.jpg", "http://example.org/x", "https://example.org/x#y",
            "https://127.0.0.1/ref", "https://key@example.org/x", "https://example.org/" + "x" * 8192)]
        items.extend([["--seconds", "3"], ["--seconds", "31"], ["--image", "asset://1"] * 11,
                      ["--audio", "asset://1"] * 6])
        for item in items:
            with self.assertRaises(ValueError):
                magi.run(magi.parse(self.args + item + ["--submit"]))
        for prompt in (" ", "@图片1", "@音频0", "@material:100", "伞" * 15001):
            self.prompt.write_text(prompt, encoding="utf-8")
            with self.assertRaises(ValueError):
                magi.run(magi.parse(self.args + ["--submit"]))
        self.http.assert_not_called()

    def test_cli_modes(self):
        for argv in (["--submit"], ["--task-id", "001"], ["--task-id", "../foo"],
                     self.query + ["--submit"], self.args + ["--download", "out.mp4"],
                     self.args + ["--urls", "urls.json"], self.args + ["--sub"],
                     self.args + ["--refs", "refs.json", "--urls", "u.json", "--image", "asset://1"]):
            with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                magi.parse(argv)
        self.http.assert_not_called()

    def test_create_error_reports_task_id_without_retry_or_private_message(self):
        detail = response(code="server_error", message="sensitive", details={"generation_id": "123"})
        self.http.side_effect = HTTPError(magi.ENDPOINT, 500, "err", {}, detail)
        with redirect_stderr(io.StringIO()) as stderr:
            self.assertEqual(magi.main(self.args + ["--submit"]), 2)
        self.assertIn("--task-id 123", stderr.getvalue())
        self.assertNotIn("sensitive", stderr.getvalue())
        self.http.assert_called_once()

    def test_download_without_key(self):
        self.http.side_effect = [response(id="123", status="succeeded",
                                         output={"videoUrl": "https://media.example.org/v.mp4?sig=hidden"}),
                                 Response(b"MP4")]
        obj = magi.run(magi.parse(self.query))
        self.assertEqual(self.dest.read_bytes(), b"MP4")
        self.assertNotIn("hidden", str(obj))
        lookup, download = [call.args[0] for call in self.http.call_args_list]
        self.assertEqual(lookup.full_url, magi.ENDPOINT + "/123")
        self.assertEqual(lookup.get_method(), "GET")
        self.assertEqual(lookup.get_header("Authorization"), "Bearer test-key")
        self.assertIsNone(download.get_header("Authorization"))

    def test_missing_or_unsafe_download(self):
        for url in (None, "http://cdn.example.org/unsafe", "https://localhost/x"):
            self.http.side_effect = [response(id="123", status="succeeded", output={"videoUrl": url})]
            with self.assertRaises(ValueError):
                magi.run(magi.parse(self.query))
        self.assertFalse(self.dest.exists())

    def test_pending_and_failed_do_not_download(self):
        for status in ("queued", "processing", "failed", "canceled"):
            self.http.side_effect = [response(id="123", status=status, output=None)]
            result = magi.run(magi.parse(self.query))
            self.assertEqual(result.get("failed", False), status in ("failed", "canceled"))
        self.assertFalse(self.dest.exists())


if __name__ == "__main__":
    unittest.main()
