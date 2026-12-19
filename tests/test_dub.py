"""离线测试，不使用真实密钥或私人媒体。"""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import dub  # noqa: E402


class DubTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.cues = self.home / "cues.json"
        self.clips = self.home / "录音"
        self.out = self.home / "结果"
        self.data = {"duration": 2,
                     "voices": {"ran": {"voice_id": "A"}, "mo": {"voice_id": "B"}},
                     "lines": [
                         {"id": "L01", "speaker": "ran", "text": "到了？", "start": .15, "end": .55},
                         {"id": "L02", "speaker": "mo", "text": "到了。", "start": .8, "end": 1.1}]}
        opener = mock.patch.object(dub.request, "build_opener")
        self.open_http = opener.start()
        self.addCleanup(opener.stop)
        env = mock.patch.dict(dub.os.environ, MINIMAX_API_KEY="test-only")
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, *args, fail=False):
        self.cues.write_text(json.dumps(self.data), encoding="utf-8")
        log = io.StringIO()
        with redirect_stderr(log), redirect_stdout(log):
            result = dub.main([str(self.cues), "--clips", str(self.clips), "--out", str(self.out), *args])
        self.assertEqual(result, int(fail), log.getvalue())
        return log.getvalue()

    def clip(self, key, length=200):
        self.clips.mkdir(exist_ok=True)
        with wave.open(str(self.clips / (key + ".wav")), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
            f.writeframes(b"\x01\x03" * (length * 48))

    def test_plan_and_paid_guard(self):
        self.assertIn("缺 2 句", self.invoke())
        for flag in ("--generate-missing", "--allow-paid", "--render"):
            self.invoke(flag, fail=True)
        self.assertFalse(self.clips.exists() or self.out.exists())
        self.open_http.assert_not_called()

    def test_bad_cues_before_payment(self):
        cases = (("start", .5), ("id", "../L"), ("id", "l01"), ("end", 2.1),
                 ("speaker", "unknown"), ("text", ""), ("start", float("nan")))
        for field, value in cases:
            with mock.patch.dict(self.data["lines"][1], {field: value}):
                self.invoke("--generate-missing", "--allow-paid", fail=True)
        self.data["voices"]["mo"]["voice_id"] = "A"
        self.assertIn("共用", self.invoke("--generate-missing", "--allow-paid", fail=True))
        self.open_http.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 FFmpeg")
    def test_local_timing(self):
        self.clip("L01")
        self.clip("L02", 300)
        self.data["lines"].reverse()
        self.data["voices"] = {"mo": {}, "ran": {}}
        self.invoke("--render")
        with wave.open(str(self.out / "dialogue.wav"), "rb") as f:
            self.assertEqual(f.getnframes(), 96000)
            for at, active in ((149, False), (150, True), (350, False), (799, False),
                               (800, True), (1099, True), (1100, False)):
                f.setpos(at * 48)
                self.assertEqual(any(f.readframes(48)), active)
        srt = (self.out / "dialogue.srt").read_text(encoding="utf-8")
        self.assertIn("00:00:00,150 --> 00:00:00,550\n到了？", srt)
        self.assertIn("已存在", self.invoke("--render", fail=True))
        self.open_http.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 FFmpeg")
    def test_overrun_blocks_payment(self):
        self.clip("L02", 301)
        msg = self.invoke("--generate-missing", "--allow-paid", "--render", fail=True)
        self.assertIn("L02 时长冲突", msg)
        self.assertFalse(self.out.exists())
        self.open_http.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg"), "需要 FFmpeg")
    def test_mock_t2a_missing_only(self):
        self.clip("L01")
        encoded = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(self.clips / "L01.wav"),
                                           "-f", "mp3", "pipe:1"])
        send = self.open_http.return_value.open
        response = {"data": {"audio": encoded.hex(), "status": 2}, "base_resp": {"status_code": 0}}
        send.return_value = io.BytesIO(json.dumps(response).encode())
        self.invoke("--generate-missing", "--allow-paid", "--render", "--region", "global")
        self.invoke("--generate-missing", "--allow-paid")
        send.assert_called_once()
        req = send.call_args[0][0]
        self.assertEqual(req.full_url, dub.ENDPOINTS["global"])
        self.assertEqual(json.loads(req.data)["voice_setting"]["voice_id"], "B")
        self.assertEqual((self.clips / "L02.mp3").read_bytes(), encoded)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 FFmpeg 与 ffprobe")
    def test_mux_no_original_audio(self):
        src = self.home / "cut.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=96x64:r=25:d=2",
                        "-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-c:v", "mpeg4",
                        "-c:a", "aac", str(src)], check=True)
        original = src.read_bytes()
        self.clip("L01")
        self.clip("L02")
        self.invoke("--render", "--video", str(src))
        dst = str(self.out / "dubbed.mp4")
        self.assertEqual(original, src.read_bytes())
        streams = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                           "stream=codec_name", "-of", "csv=p=0", dst])
        self.assertEqual(streams.split(), [b"mpeg4", b"aac"])
        tail = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", "1.5", "-i", dst,
                                        "-map", "0:a:0", "-f", "s16le", "pipe:1"])
        self.assertTrue(tail)
        self.assertFalse(any(tail))


if __name__ == "__main__":
    unittest.main()
