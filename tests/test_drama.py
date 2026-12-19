"""Script-to-board and voice handoff regressions. No network calls."""
import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import drama
import dub
import retime

EXAMPLE = ROOT / "examples" / "rain-stop" / "story.json"


class DramaTest(unittest.TestCase):
    def setUp(self):
        self.story = drama.read(EXAMPLE)
        self.part = self.story["parts"][0]

    def test_timeline_and_voice_handoff(self):
        pack = drama.build(self.story)
        total, rows = dub.timeline(pack["cues.json"])
        self.assertEqual((total,len(rows)),(24000,5))
        self.assertEqual(rows[3]["start"],12550)
        self.assertEqual(rows[4]["end"],21750)
        self.assertEqual([e["shots"] for e in pack["manifest.json"]["parts"]],[4,4])
        self.assertEqual(pack["timeline.md"].count("→ 续"),3)
        self.assertIn("0.35–2.4秒",pack["part-01/motion-01.txt"])
        self.assertIn("闭口",pack["part-01/motion-02.txt"])
        self.assertIn("画左是米白工装",pack["part-01/frame-01.txt"])
        self.assertIn("墨绿夹克",pack["part-01/motion-01.txt"])
        self.assertNotIn("展开正面",pack["part-01/frame-01.txt"])
        self.assertIn("展开正面",pack["sheets/umbrella.txt"])

    def test_cutaway_and_numbering(self):
        pack = drama.build(self.story)
        prompt = pack["part-01/video.txt"]
        self.assertEqual(prompt.count("七回了"),1)
        second = prompt.split("第2镜")[1].split("第3镜")[0]
        self.assertIn("续上句",second)
        self.assertIn("阿枝 @音频1",second)
        self.assertNotIn("@图片3",second)
        self.assertNotIn("七回了",second)
        self.assertIn("老陆 @音频2",prompt)
        self.assertIn("老陆 @音频1",pack["part-02/video.txt"])
        self.assertIn("第1张图",pack["part-01/ordered.txt"])
        self.assertNotIn("@",pack["part-01/plain.txt"])
        self.assertNotIn("basket",[r["key"] for r in pack["part-01/refs.json"]])

    def test_model_audio_without_samples(self):
        pack = drama.build(self.story, no_samples=True, max_audio=0)
        self.assertIn("七回了",pack["part-01/video.txt"])
        self.assertNotIn("音频",pack["part-01/ordered.txt"])
        self.assertNotIn("voice.zhi",pack["ids.template.json"])

    def test_external_dub_keeps_dialogue_out_of_video(self):
        base = drama.build(self.story)
        kit = drama.build(self.story, external=True, max_audio=0)
        self.assertEqual(kit["cues.json"],base["cues.json"])
        self.assertFalse(any(k.startswith("voice.") for k in kit["ids.template.json"]))
        for name in ("plain.txt","video.txt","ordered.txt"):
            prompt = kit["part-01/"+name]
            self.assertNotIn("七回了",prompt)
            self.assertNotIn("音频",prompt)
            self.assertIn("对口型",prompt)

    def test_real_material_references_reused_across_parts(self):
        template = drama.build(self.story)["ids.template.json"]
        values = {k:i+1 for i,k in enumerate(template)}
        tasks = drama.build(self.story, values, model="test-only")["renoise.json"]["tasks"]
        self.assertEqual(len(tasks),2)
        for task in tasks:
            mapped = set(map(int,re.findall(r"@material:(\d+)",task["prompt"])))
            self.assertEqual(mapped,{r["materialId"] for r in task["references"]})
            self.assertIn(values["voice.lu"],mapped)
            self.assertNotIn("@图片",task["prompt"])
            self.assertTrue(task["audioGeneration"])
        values["lu"] = values["voice.lu"]
        with self.assertRaisesRegex(ValueError, "相同 ID"):
            drama.build(self.story, values, model="test-only")
        del values["lu"]
        with self.assertRaisesRegex(ValueError, "缺少有效"):
            drama.build(self.story, values, model="test-only")

    def test_limits(self):
        with self.assertRaisesRegex(ValueError,"图片"):
            drama.build(self.story,max_images=4)
        with self.assertRaisesRegex(ValueError,"音频"):
            drama.build(self.story,max_audio=1)
        self.part["grid"]=[1,3]
        with self.assertRaisesRegex(ValueError,"宫格"):
            drama.build(self.story)

    def test_no_dangling_refs(self):
        for field, value in (("scene","undefined"),("action","[ghost]"),("camera","[a"),
                             ("action","@图片1"),("lip","shop"),("frame","[basket]"),("dur",-1)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                s = copy.deepcopy(self.story)
                s["parts"][0]["shots"][0][field] = value
                drama.build(s)

    def test_readthrough(self):
        self.part["lines"][0]["end"]=0.54
        self.assertIn("字/秒",drama.build(self.story)["report.txt"])
        self.part["lines"][0]["end"]=5.8
        with self.assertRaisesRegex(ValueError,"重叠"):
            drama.build(self.story)
        self.part["duration"]=15
        with self.assertRaisesRegex(ValueError,"镜头总长"):
            drama.build(self.story)

    def test_grid_sizes_and_ref_capacity_for_five_parts(self):
        self.story["parts"]=[]
        for length,cells,shape in [(30,12,[3,4]),(20,9,[3,3]),(28,12,[3,4]),
                                   (30,16,[4,4]),(22,9,[3,3])]:
            ms = length*1000//cells
            shots = [dict(scene="shop", dur=ms/1000, camera="中景", action="[zhi]转头。")
                     for _ in range(cells)]
            shots[-1]["dur"] = (length*1000 - ms*(cells-1))/1000
            self.story["parts"].append(dict(title="测试", duration=length, shots=shots,grid=shape))
        pack = drama.build(self.story)
        self.assertEqual(sum(v["shots"] for v in pack["manifest.json"]["parts"]),58)
        self.assertEqual(pack["cues.json"]["duration"],130)
        self.assertIn("第16格",pack["part-04/board.txt"])

    def test_offscreen_character(self):
        self.part["lines"][0]["speaker"]="off"
        self.story["cast"]["off"]={"name":"路人","look":"穿雨衣","voice":"低声"}
        self.part["shots"][0].pop("lip")
        pack = drama.build(self.story)
        keys = [r["key"] for r in pack["part-01/refs.json"]]
        self.assertIn("voice.off",keys)
        self.assertNotIn("off",keys)

    def test_conform_never_stretches_or_truncates(self):
        pack = drama.build(self.story)
        manifest,cues=pack["manifest.json"],pack["cues.json"]
        new,offsets=retime.conform(manifest,cues,[12080,12040],24120)
        self.assertEqual(offsets,[0,80])
        self.assertEqual(new["lines"][3]["start"],12.63)
        self.assertEqual(new["lines"][3]["end"],15.18)
        self.assertEqual(cues["duration"],24)
        with self.assertRaisesRegex(ValueError,"超出片段"):
            retime.conform(manifest,cues,[10000,12000],22000)
        with self.assertRaises(ValueError):
            retime.conform(manifest,cues,[12000,12000],26000)

    def test_cli_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            cmd=[sys.executable,str(ROOT/"scripts"/"drama.py"),str(EXAMPLE),"--out",directory]
            subprocess.run(cmd,capture_output=True,check=True)
            self.assertEqual(drama.read(Path(directory)/"cues.json")["duration"],24)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            file=Path(directory)/"duplicate.json"
            file.write_text('{"a":1,"a":2}',encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"重复字段"):
                drama.read(file)


if __name__ == "__main__":
    unittest.main()
