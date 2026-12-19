"""Offline integration from story.json through both ordered URL clients."""
import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import direct_video as dv
import drama
import openrouter_video as ov
import ordered_refs


class OrderedTests(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        root = Path(stack.enter_context(TemporaryDirectory()))
        self.prompt = root / "prompt.txt"
        self.refs = root / "refs.json"
        self.urls = root / "urls.local.json"
        self.opts = ["--refs", str(self.refs), "--urls", str(self.urls)]
        self.common = ["--prompt-file", str(self.prompt), "--seconds", "12"]
        self.direct = ["seedance", "--model", dv.FLASH] + self.common
        self.router = ["--model", "bytedance/seedance-2.5-flash"] + self.common
        self.story = drama.read(ROOT / "examples/rain-stop/story.json")
        stack.enter_context(patch.object(dv, "open_once", side_effect=AssertionError("network")))
        stack.enter_context(patch.object(ov.HTTP, "open", side_effect=AssertionError("network")))
        stack.enter_context(contextlib.redirect_stderr(io.StringIO()))

    def prepare(self, external=False, name=None):
        bundle = drama.build(self.story, external=external)
        name = name or ("ordered.txt" if external else "video.txt")
        self.text = bundle["part-01/" + name]
        self.prompt.write_text(self.text, encoding="utf-8")
        self.rows = bundle["part-01/refs.json"]
        self.mapping = dict(bundle["ids.template.json"])
        for row in reversed(self.rows):
            k = row["key"]
            self.mapping[k] = "https://static.example.org/" + k
        self.save()

    def save(self):
        self.refs.write_text(json.dumps(self.rows[::-1]), encoding="utf-8-sig")
        self.urls.write_text(json.dumps(dict(reversed(list(self.mapping.items())))), encoding="utf-8-sig")

    def test_seedance_correct_images_and_voices_from_shuffled_files(self):
        self.prepare()
        body = dv.make_body(dv.parse(self.direct + self.opts))
        actual = [x[x["type"]]["url"] for x in body["content"][1:]]
        self.assertEqual(actual, [self.mapping[r["key"]] for r in self.rows])
        self.assertEqual([r["role"] for r in body["content"][1:]],
                         [r["role"] for r in self.rows])
        self.assertEqual(body["content"][0]["text"], self.text.strip())
        self.assertTrue(body["generate_audio"])
        self.assertNotIn("https://static", str(dv.run(dv.parse(self.direct + self.opts))))

    def test_openrouter_external_voice(self):
        for filename in ("ordered.txt", "plain.txt"):
            self.prepare(external=True, name=filename)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                ov.main(self.router + self.opts + ["--audio", "off"])
            req = json.loads(out.getvalue())["request"]
            self.assertFalse(req["generate_audio"])
            self.assertEqual(req["input_references"], [ov.image(self.mapping[r["key"]])
                                                       for r in self.rows])
            self.assertFalse(any("voice." in r["key"] for r in self.rows))

    def test_no_dropped_voice(self):
        self.prepare(name="ordered.txt")
        with self.assertRaisesRegex(ValueError, "external-voice"):
            ov.main(self.router + self.opts + ["--submit"])
        self.rows = [r for r in self.rows if r["role"] == "reference_image"]
        self.save()
        with self.assertRaisesRegex(ValueError, "external-voice"):
            ov.main(self.router + self.opts + ["--submit"])
        self.prepare()
        with self.assertRaises(ValueError):
            dv.run(dv.parse(self.direct + self.opts + ["--silent", "--submit"]))

    def test_bad_prompt_number(self):
        self.prepare()
        self.prompt.write_text(self.text.replace("@音频1", "@音频99"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "编号"):
            dv.run(dv.parse(self.direct + self.opts + ["--submit"]))
        self.prepare(external=True)
        self.prompt.write_text(self.text.replace("第1张图", "第99张图"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "编号"):
            ov.main(self.router + self.opts + ["--submit"])

    def test_invalid_tags_keys_and_roles(self):
        for change in (dict(tag="@图片0"), dict(tag="@图片2"), dict(tag="@音频1"),
                       dict(tag="@图片99"), dict(key="shop"), dict(role="unrecognized")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.prepare()
                self.rows[0].update(change)
                self.save()
                dv.run(dv.parse(self.direct + self.opts + ["--submit"]))

    def test_no_missing_or_duplicate_sources(self):
        for value in (None, 123, "", "http://example.org/f", "https://static.example.org/shop"):
            self.prepare()
            self.mapping["voice.lu"] = value
            self.save()
            with self.subTest(value=value), self.assertRaises(ValueError):
                dv.run(dv.parse(self.direct + self.opts + ["--submit"]))
        self.urls.write_text('{"lu": null, "lu": null}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "重复"):
            ordered_refs.resolve(self.refs, self.urls, self.text)

    def test_mixed_inputs_or_incomplete_pair(self):
        self.prepare()
        for opts in [self.opts[:2], self.opts[2:]] + [
                self.opts + [flag, "https://example.org/img"]
                for flag in ("--first-frame", "--image", "--audio")]:
            with self.assertRaises(ValueError):
                dv.run(dv.parse(self.direct + opts + ["--submit"]))
        with self.assertRaises(ValueError):
            dv.run(dv.parse(["minimax", "--model", dv.HAILUO] + self.common + self.opts))
        self.prepare(external=True)
        for opts in [self.opts[:2], self.opts[2:]] + [
                self.opts + [flag, "https://example.org/img"]
                for flag in ("--first-frame", "--last-frame", "--image")]:
            with self.assertRaises(ValueError):
                ov.main(self.router + opts + ["--submit"])

    def test_numeric_order_past_nine(self):
        numbers = range(1, 12)
        self.rows = [{"key": str(i), "tag": "@图片" + str(i), "role": "reference_image"}
                     for i in numbers]
        self.mapping = {str(i): "https://example.org/" + str(i) for i in numbers}
        self.save()
        images, audio = ordered_refs.resolve(self.refs, self.urls, " ".join(r["tag"] for r in self.rows))
        self.assertEqual(images, list(self.mapping.values()))
        self.assertEqual(audio, [])


if __name__ == "__main__":
    unittest.main()
