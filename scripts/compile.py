# -*- coding: utf-8 -*-
"""直拼、制作合集或换掉成片里的一段。需要 ffmpeg 和 ffprobe。

用法：
  python compile.py copy 新文件.mp4 A.mp4 B.mp4 ...           同规格 MP4 原声原画直拼，不转码、不覆盖
  python compile.py concat 输出.mp4 A.mp4 B.mp4 ...            按顺序拼成一条（上下两段、几集拼合集都用它）
  python compile.py concat 输出.mp4 ep01.mp4 ep02.mp4 --titles "第1集 抢煎饼" "第2集 偷冰淇淋"
                                                                合集每集前加 1.5 秒黑底白字小标题
  python compile.py replace 成片.mp4 开始秒 结束秒 补拍.mp4 输出.mp4
                                                                把成片里 [开始, 结束) 这段换成补拍（补拍会裁成同样长度）

concat 和 replace 会先统一成第一条的分辨率、30 帧、立体声再拼。
copy 仅接受相同编码参数的单视频轨、零或一条音轨，规格不一致时停止。
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

for _s in (sys.stdout, sys.stderr):
    if hasattr(_s, "reconfigure"):
        _s.reconfigure(encoding="utf-8")

FONTS = ["C:/Windows/Fonts/msyhbd.ttc", "/System/Library/Fonts/PingFang.ttc",
         "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"]


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        sys.exit("ffmpeg 出错：\n" + r.stderr[-1500:])
    return r


def size(path):
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
             "-of", "json", path])
    s = json.loads(r.stdout)["streams"][0]
    return s["width"], s["height"]


def has_audio(path):
    r = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", path])
    return bool(r.stdout.strip())


def normalize(src, dst, w, h, start=None, dur=None):
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if start is not None:
        cmd += ["-ss", str(start)]
    cmd += ["-i", src]
    if not has_audio(src):
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-shortest"]
    if dur is not None:
        cmd += ["-t", str(dur)]
    cmd += ["-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,fps=30,setsar=1,format=yuv420p",
            "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac", "-ar", "44100", "-ac", "2", dst]
    run(cmd)


def title_card(text, dst, w, h):
    from PIL import Image, ImageDraw, ImageFont
    font = next((ImageFont.truetype(p, h // 12) for p in FONTS if os.path.exists(p)), ImageFont.load_default())
    im = Image.new("RGB", (w, h), "black")
    d = ImageDraw.Draw(im)
    tw = d.textlength(text, font=font)
    d.text(((w - tw) / 2, h / 2 - h // 20), text, fill="white", font=font)
    png = dst + ".png"
    im.save(png)
    run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", "1.5", "-i", png, "-f", "lavfi", "-t", "1.5",
         "-i", "anullsrc=r=44100:cl=stereo", "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-c:a", "aac",
         "-ar", "44100", "-ac", "2", dst])
    os.remove(png)


def concat_files(parts, out):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
        for p in parts:
            f.write("file '%s'\n" % os.path.abspath(p).replace("\\", "/").replace("'", r"'\''"))
        lst = f.name
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", out])
    os.remove(lst)


COPY_FIELDS = (
    "codec_type", "codec_name", "codec_tag_string", "profile", "level", "time_base",
    "width", "height", "pix_fmt", "sample_aspect_ratio", "field_order",
    "color_range", "color_space", "color_transfer", "color_primaries", "chroma_location",
    "r_frame_rate", "avg_frame_rate", "has_b_frames", "nal_length_size",
    "sample_fmt", "sample_rate", "channels", "channel_layout", "initial_padding",
    "extradata_size", "extradata_hash", "side_data_list",
)


def copy_path(raw):
    path = Path(raw).absolute()
    if any(ch in str(path) for ch in ("\n", "\r", "\0")):
        sys.exit("文件名含换行或空字符，无法安全直拼")
    return path


def copy_probe(path):
    result = run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                  "-show_streams", "-show_format", "-show_data_hash", "sha256",
                  "-of", "json", str(path)])
    info = json.loads(result.stdout)
    streams = info.get("streams", [])
    kinds = [s["codec_type"] for s in streams]
    if ("mp4" not in info["format"]["format_name"].split(",") or
            kinds.count("video") != 1 or kinds.count("audio") > 1
            or set(kinds) - {"video", "audio"}):
        sys.exit(f"{path} 请提供单画面、最多一条音轨且没有其他流的 MP4")
    for s in streams:
        if s.get("disposition", {}).get("attached_pic"):
            sys.exit(f"{path} 只有封面，缺少有效画面")
        if s.get("extradata_size") and not s.get("extradata_hash"):
            sys.exit(f"{path} 不能核对 codec extradata，请升级 ffprobe")
    seconds = info["format"].get("duration")
    if not seconds or seconds == "N/A" or float(seconds) <= 0:
        sys.exit(f"{path} 缺少有效时长，无法直拼")
    return streams, float(seconds)


def aac_preroll(path, stream):
    # MP4 的 AAC 编码预卷有时占一整个包。仅忽略明确要求跳过的负时间戳整包。
    if stream["codec_name"] != "aac" or stream["time_base"] != "1/" + stream["sample_rate"]:
        return False
    result = run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-select_streams",
                  "a:0", "-read_intervals", "%+#1", "-show_entries",
                  "packet=pts,duration,flags:packet_side_data=skip_samples", "-of", "json", str(path)])
    packets = json.loads(result.stdout).get("packets", [])
    if not packets:
        sys.exit(f"{path} 音轨为空")
    first = packets[0]
    n = first.get("duration", 0)
    return (n > 0 and first.get("pts") == -n and "D" in first.get("flags", "")
            and any(d.get("skip_samples") == n for d in first.get("side_data_list", [])))


def cmd_copy(args):
    if len(args) < 3:
        sys.exit("用法：python scripts/compile.py copy 新文件.mp4 A.mp4 B.mp4 ...")
    out, *parts = [copy_path(s) for s in args]
    if out.suffix.lower() != ".mp4" or os.path.lexists(out):
        sys.exit("输出须为不存在的 .mp4 文件，拒绝覆盖")
    reference, duration = None, 0
    expected = {}
    skip, packets = [], 0
    for path in parts:
        if not path.is_file():
            sys.exit(f"找不到视频 {path}")
        streams, seconds = copy_probe(path)
        if reference is None:
            reference = streams
        if len(streams) != len(reference):
            sys.exit(f"{path} 音轨数量不一致，请改用 concat")
        for a, b in zip(reference, streams):
            for key in COPY_FIELDS:
                if a.get(key) != b.get(key):
                    sys.exit(f"{path} 的 {key} 不一致，直拼已停止，请改用 concat")
            kind = b["codec_type"]
            count = b.get("nb_frames", "")
            if not str(count).isdigit() or int(count) <= 0:
                sys.exit(f"{path} 无法核对 {kind} 包数，请改用 concat")
            expected[kind] = expected.get(kind, 0) + int(count)
            if b["codec_type"] == "audio" and b["codec_name"] == "aac":
                if packets and aac_preroll(path, b):
                    skip.append(packets)
                    expected[kind] -= 1
                packets += int(count)
        duration += seconds

    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        playlist = Path(tmp) / "parts.ffconcat"
        target = Path(tmp) / "joined.mp4"
        with playlist.open("w", encoding="utf-8", newline="\n") as listing:
            for path in parts:
                listing.write("file '" + path.as_posix().replace("'", r"'\''") + "'\n")
        # 已校验编码参数，禁用自动修改 H.264 码流的转换。保留第一段的 AAC 预卷。
        cmd = ["ffmpeg", "-nostdin", "-n", "-xerror", "-v", "warning", "-protocol_whitelist", "file",
               "-f", "concat", "-safe", "0", "-auto_convert", "0", "-i", str(playlist),
               "-map", "0", "-c", "copy"]
        if skip:
            cmd += ["-bsf:a", "noise=drop='" + "+".join(f"eq(n,{n})" for n in skip) + "'"]
        result = run(cmd + ["-copyts", "-avoid_negative_ts", "disabled", "-movflags", "+faststart", str(target)])
        if result.stderr:
            print(result.stderr.rstrip(), file=sys.stderr)
        joined, actual = copy_probe(target)
        for stream in joined:
            kind = stream["codec_type"]
            if str(expected.get(kind)) != stream.get("nb_frames"):
                sys.exit(f"直拼后 {kind} 包数异常，已停止，请检查输入或改用 concat")
        if len(joined) != len(reference) or abs(actual - duration) > 0.10:
            sys.exit(f"直拼后轨道或时长异常，预期 {duration:.3f}s，实际 {actual:.3f}s")
        # 同一文件系统内发布。目标被其他进程先创建时也不能覆盖。
        if os.name == "nt":
            target.rename(out)
        else:
            os.link(target, out)
    print(f"直拼完成：{out}（{len(parts)} 段，{actual:.3f} 秒，未转码）")


def cmd_concat(args):
    titles = []
    if "--titles" in args:
        i = args.index("--titles")
        titles = args[i + 1:]
        args = args[:i]
    out, files = args[0], args[1:]
    if len(files) < 1:
        sys.exit("至少给一条视频")
    w, h = size(files[0])
    tmp = tempfile.mkdtemp()
    parts = []
    for k, f in enumerate(files):
        if k < len(titles):
            t = os.path.join(tmp, f"t{k}.mp4")
            title_card(titles[k], t, w, h)
            parts.append(t)
        n = os.path.join(tmp, f"{k}.mp4")
        normalize(f, n, w, h)
        parts.append(n)
    concat_files(parts, out)
    print(f"拼好了：{out}（{len(files)} 条，{w}×{h}）")


def cmd_replace(args):
    base, a, b, patch, out = args[0], float(args[1]), float(args[2]), args[3], args[4]
    w, h = size(base)
    tmp = tempfile.mkdtemp()
    p1, p2, p3 = (os.path.join(tmp, f"{i}.mp4") for i in range(3))
    normalize(base, p1, w, h, 0, a)
    normalize(patch, p2, w, h, 0, b - a)
    normalize(base, p3, w, h, b, None)
    concat_files([p1, p2, p3], out)
    print(f"换好了：{out}（{a:g}–{b:g} 秒换成补拍）")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cmd, args = sys.argv[1], sys.argv[2:]
    {"copy": cmd_copy, "concat": cmd_concat, "replace": cmd_replace}.get(cmd, lambda a: sys.exit(__doc__))(args)


if __name__ == "__main__":
    main()
