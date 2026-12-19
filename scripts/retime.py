"""把计划对白对齐到按段直拼版，只平移每段起点，不拉伸声音。"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

if __package__:
    from . import dub, drama
else:
    import dub
    import drama


def duration(path, video=False):
    if not path.is_file():
        raise ValueError(f"文件不存在 {path}")
    entry = "stream=duration" if video else "format=duration"
    raw = subprocess.check_output(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                                   "-select_streams", "v:0", "-show_entries", entry, "-of", "json",
                                   str(path.resolve())])
    data = json.loads(raw)
    info = data["streams"][0] if video else data["format"]
    return dub.millis(float(info["duration"]), str(path))


def conform(manifest, cues, lengths, final):
    """All measured lengths are in ms. Only for the untouched chronological join."""
    planned, lines = dub.timeline(cues)
    parts = manifest["parts"]
    if len(lengths) != len(parts) or any(x <= 0 for x in lengths):
        raise ValueError("分段文件数量或时长有误")
    if abs(sum(lengths)-final) > 100:
        raise ValueError("直拼版片长与分段时长合计相差超过 0.1 秒，请核对剪辑")
    updated = deepcopy(cues)
    rows = {v["id"]: v for v in updated["lines"]}
    offsets = []
    cursor = actual = 0
    changed = set()
    for no,(part,length) in enumerate(zip(parts,lengths),1):
        if cursor != drama.millis(part["start"]):
            raise ValueError("计划段落起点不连续")
        end = cursor + drama.millis(part["duration"])
        shift = actual - cursor
        offsets.append(shift)
        for line in lines:
            if not cursor <= line["start"] < end:
                continue
            lid = line["id"]
            stop = line["end"] + shift
            if line["end"] > end or stop > min(actual+length, final):
                raise ValueError(f"第{no}段 {lid} 超出片段，先人工检查切点，不自动截尾")
            changed.add(lid)
            rows[lid].update(start=(line["start"]+shift)/1000, end=stop/1000)
        cursor, actual = end, actual + length
    if len(changed) != len(rows) or cursor != planned:
        raise ValueError("请使用相同版本的计划表和对白文件")
    updated["duration"] = final / 1000
    dub.timeline(updated)
    return updated, offsets


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path, help="drama.py 的输出目录")
    parser.add_argument("--video", type=Path, required=True, help="compile.py copy 的直拼结果")
    parser.add_argument("--parts", type=Path, nargs="+", required=True, help="按直拼顺序列出每个片段")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        result, offsets = conform(drama.read(args.project/"manifest.json"),
                                  drama.read(args.project/"cues.json"),
                                  [duration(p) for p in args.parts], duration(args.video, True))
        with args.out.open("x", encoding="utf-8") as fp:
            json.dump(result, fp, ensure_ascii=False, indent=2)
            fp.write("\n")
        print("各段对白平移毫秒", offsets)
        print("已保存", args.out, "请逐句校正段内口型。未改变原文件。")
    except (ValueError, KeyError, OSError, TypeError, IndexError, subprocess.CalledProcessError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
