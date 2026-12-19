"""直拼的离线回归测试。所有视频均在系统临时目录现做。"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "compile.py"


def invoke(*args, fail=False):
    r = subprocess.run([sys.executable, "-B", str(SCRIPT), "copy", *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8")
    if bool(r.returncode) != fail:
        raise AssertionError(r.stdout + r.stderr)
    return r.stderr if fail else r.stdout


def make_clip(path, color="red", fps=25, rate=48000):
    cmd = ["ffmpeg", "-nostdin", "-n", "-v", "error", "-f", "lavfi", "-i",
           f"color={color}:s=96x64:r={fps}:d=0.32"]
    if rate:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration=0.32:sample_rate={rate}",
                "-c:a", "aac"]
    subprocess.run(cmd + ["-c:v", "mpeg4", str(path)], check=True)
    return path


def probe(path):
    result = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_data_hash", "sha256", "-show_entries",
        "packet=stream_index,data_hash,flags,pts:packet_side_data=skip_samples:"
        "stream=start_time:format=duration", "-of", "json", str(path)])
    return json.loads(result)


def hashes(info, stream, skip_preroll=False):
    return [p["data_hash"] for p in info["packets"] if p["stream_index"] == stream
            and not (skip_preroll and p["pts"] < 0 and "D" in p["flags"]
                     and any(d.get("skip_samples") for d in p.get("side_data_list", [])))]


class CopyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "新文件.mp4"

    def test_no_overwrite_or_newlines(self):
        self.out.write_bytes(b"existing")
        self.assertIn("拒绝覆盖", invoke(self.out, self.out, self.out, fail=True))
        self.assertEqual(self.out.read_bytes(), b"existing")
        for ch in ("\n", "\r"):
            self.assertIn("换行", invoke(self.root / "out.mp4", "a" + ch + "b", "c", fail=True))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 FFmpeg 与 ffprobe")
    def test_packets_and_timing(self):
        a = make_clip(self.root / "第一幕 ' day.mp4")
        b = make_clip(self.root / "第二幕.mp4", color="blue")
        inputs = [probe(a), probe(b)]
        self.assertIn("未转码", invoke(self.out, a, b))
        actual = probe(self.out)
        self.assertEqual(len(actual["streams"]), 2)
        self.assertAlmostEqual(float(actual["format"]["duration"]), .64, places=3)
        for i in (0, 1):
            self.assertAlmostEqual(float(actual["streams"][i]["start_time"]), 0, places=3)
            self.assertEqual(hashes(actual, i), hashes(inputs[0], i) + hashes(inputs[1], i, i == 1))
        subprocess.run(["ffmpeg", "-v", "error", "-xerror", "-i", str(self.out),
                        "-map", "0", "-f", "null", "-"], check=True)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "需要 FFmpeg 与 ffprobe")
    def test_mismatches_and_silent_inputs(self):
        a = make_clip(self.root / "a.mp4")
        b = make_clip(self.root / "b.mp4", rate=None)
        c = make_clip(self.root / "c.mp4", fps=50)
        d = make_clip(self.root / "d.mp4", rate=32000)
        for other in (b, c, d):
            self.assertIn("不一致", invoke(self.out, a, other, fail=True))
            self.assertFalse(self.out.exists())
        invoke(self.out, b, b)
        self.assertEqual(len(probe(self.out)["streams"]), 1)


if __name__ == "__main__":
    unittest.main()
