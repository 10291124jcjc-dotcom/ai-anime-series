"""逐句配音。默认只做本地检查。用法见 docs/09-voice.md。"""
import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib import request, error
import wave

RATE = 48000
SAMPLES_PER_MS = RATE // 1000
SUFFIXES = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"}
ENDPOINTS = {"cn": "https://api.minimax.cn/v1/t2a_v2",
             "global": "https://api.minimax.io/v1/t2a_v2"}


def millis(value, field):
    if (type(value) not in (float, int) or not math.isfinite(value)
            or value < 0 or value > 43200):
        raise ValueError(f"{field} 需要 0–43200 秒之间的数字")
    return round(value * 1000)


def timeline(data):
    if not isinstance(data, dict):
        raise ValueError("需要 JSON 对象")
    duration = millis(data.get("duration"), "duration")
    voices, lines = data.get("voices"), data.get("lines")
    if not isinstance(voices, dict) or not isinstance(lines, list) or not lines:
        raise ValueError("需要 voices 对象及非空 lines 数组")
    voice_ids, ids, cues = {}, set(), []
    for index, line in enumerate(lines, 1):
        if not isinstance(line, dict):
            raise ValueError(f"第 {index} 行格式不正确")
        key, speaker, text = (line.get(k) for k in ("id", "speaker", "text"))
        if (not isinstance(key, str) or not re.fullmatch(r"[\w-]+", key)
                or key.casefold() in ids or re.fullmatch(r"CON|PRN|AUX|NUL|COM\d|LPT\d", key, re.I)):
            raise ValueError(f"第 {index} 行 id 非法或重复")
        ids.add(key.casefold())
        if not isinstance(speaker, str) or not speaker.strip() or not isinstance(voices.get(speaker), dict):
            raise ValueError(f"{key} 未定义角色 {speaker}")
        vid = voices[speaker].get("voice_id", "")
        if not isinstance(vid, str):
            raise ValueError(f"{speaker} 的 voice_id 需要字符串")
        vid = vid.strip()
        if vid and voice_ids.setdefault(vid, speaker) != speaker:
            raise ValueError(f"{speaker} 与 {voice_ids[vid]} 共用 voice_id，请分开设置")
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f"{key} 台词不能为空")
        start, end = [millis(line.get(k), f"{key}.{k}") for k in ("start", "end")]
        if not start < end <= duration:
            raise ValueError(f"{key} 时间无效或超出全片")
        cues.append(dict(id=key, speaker=speaker, voice_id=vid, text=text.strip(),
                         start=start, end=end))
    cues.sort(key=lambda line: line["start"])
    for a, b in zip(cues, cues[1:]):
        if a["end"] > b["start"]:
            raise ValueError(f"时间冲突 {a['id']} 与 {b['id']} 重叠，请调整台词窗口")
    return duration, cues


def run(args):
    result = subprocess.run(args, capture_output=True)
    if result.returncode:
        raise ValueError(f"{args[0]} 失败 " + result.stderr.decode("utf-8", "replace")[-500:])
    return result.stdout


def check_video(video, duration):
    if not video.is_file():
        raise ValueError(f"找不到视频 {video}")
    raw = run(["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
               "-select_streams", "v:0", "-show_entries", "stream=duration",
               "-of", "json", str(video.resolve())])
    streams = json.loads(raw).get("streams", [])
    if not streams or streams[0].get("duration") in (None, "N/A"):
        raise ValueError("无法确定第一路画面时长，请用有时长信息的 MP4")
    actual = float(streams[0]["duration"])
    if abs(actual * 1000 - duration) > 50:
        raise ValueError(f"视频长 {actual:.3f}s，时间轴长 {duration/1000:.3f}s，请先对齐")


def decode(path, cue, gap=0):
    pcm = run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist",
               "file,pipe", "-i", str(path.resolve()), "-map", "0:a:0",
               "-af", f"aresample={RATE},adelay={gap}S:all=1", "-ac", "1",
               "-f", "s16le", "pipe:1"])
    count = len(pcm) // 2 - gap
    window = cue["end"] - cue["start"]
    if count <= 0:
        raise ValueError(f"{cue['id']} 音频为空")
    if count > window * SAMPLES_PER_MS:
        raise ValueError(f"{cue['id']} 时长冲突，录音 {count/RATE:.5f}s，"
                         f"可用 {window/1000:.3f}s，请重录或延长窗口。未截断。")
    return pcm, count


def stamp(ms):
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_outputs(out, cues, duration, sources, video):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as staging:
        folder = Path(staging)
        wav = folder / "dialogue.wav"
        with wave.open(str(wav), "wb") as track:
            track.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            for cue in cues:
                # 长空白按秒写入，剩余采样点由 FFmpeg adelay 补齐。
                gap = cue["start"] * SAMPLES_PER_MS - track.tell()
                seconds, remainder = divmod(gap, RATE)
                for _ in range(seconds):
                    track.writeframesraw(b"\0\0" * RATE)
                pcm, _ = decode(sources[cue["id"]], cue, remainder)
                track.writeframesraw(pcm)
            tail = duration * SAMPLES_PER_MS - track.tell()
            while tail > 0:
                block = min(tail, RATE)
                track.writeframesraw(b"\0\0" * block)
                tail -= block
        subtitles = "".join(
            f"{i}\n{stamp(c['start'])} --> {stamp(c['end'])}\n"
            + " ".join(c["text"].splitlines()) + "\n\n"
            for i, c in enumerate(cues, 1))
        (folder / "dialogue.srt").write_text(subtitles, encoding="utf-8")
        if video:
            run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-protocol_whitelist", "file,pipe",
                 "-i", str(video.resolve()), "-i", str(wav.resolve()), "-map", "0:v:0",
                 "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                 "-movflags", "+faststart", str((folder / "dubbed.mp4").resolve())])
        for product in folder.iterdir():
            product.rename(out / product.name)
            print(out / product.name)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def synthesize(cue, region, model, api_key):
    payload = {"model": model, "text": cue["text"], "stream": False, "output_format": "hex",
               "voice_setting": {"voice_id": cue["voice_id"], "speed": 1, "vol": 1, "pitch": 0},
               "audio_setting": {"sample_rate": 32000, "format": "mp3", "bitrate": 128000, "channel": 1}}
    req = request.Request(ENDPOINTS[region], data=json.dumps(payload).encode("utf-8"),
                          headers={"Content-Type": "application/json", "Authorization": "Bearer " + api_key})
    try:
        with request.build_opener(NoRedirect()).open(req, timeout=90) as response:
            result = json.load(response)
        code = result["base_resp"]["status_code"]
        if code != 0:
            raise ValueError(f"MiniMax 状态码 {code}")
        data = result["data"]
        if data.get("status") != 2 or not data.get("audio"):
            raise ValueError("未返回完整音频")
        return bytes.fromhex(data["audio"])
    except (KeyError, AttributeError, TypeError, ValueError, error.URLError, OSError) as exc:
        detail = str(exc) if str(exc).startswith("MiniMax 状态码") else type(exc).__name__
        raise ValueError(f"{cue['id']} 请求失败（{detail}），未自动重试，请核对用量") from None


def execute(args):
    if args.generate_missing != args.allow_paid:
        raise ValueError("补音必须同时指定 --generate-missing 和 --allow-paid")
    duration, cues = timeline(json.loads(args.cues.read_text(encoding="utf-8-sig")))
    clips = args.clips or args.cues.parent / "clips"
    out = args.out or args.cues.parent / "dub"
    if args.video:
        check_video(args.video, duration)
    if args.render:
        targets = ["dialogue.wav", "dialogue.srt"] + (["dubbed.mp4"] if args.video else [])
        for name in targets:
            if (out / name).exists() or (out / name).is_symlink():
                raise ValueError(f"{out/name} 已存在，请换一个 --out 目录")
    available = {}
    if clips.exists():
        for f in clips.iterdir():
            if f.is_file() and f.suffix.lower() in SUFFIXES:
                available.setdefault(f.stem.casefold(), []).append(f)
    missing, sources = [], {}
    for c in cues:
        files = available.get(c["id"].casefold(), [])
        if len(files) > 1:
            raise ValueError(f"{c['id']} 对应多个录音，请只保留一个")
        if files:
            _, count = decode(files[0], c)
            sources[c["id"]] = files[0]
            state = f"{files[0].name} {count/RATE:.3f}s"
        else:
            missing.append(c)
            state = "缺录音"
        print(f"{c['id']} {c['speaker']} {stamp(c['start'])}–{stamp(c['end'])} {state} {c['text']}")
    print(f"共 {len(cues)} 句，缺 {len(missing)} 句，缺句原文字数 {sum(len(c['text']) for c in missing)}")
    if missing and args.generate_missing:
        if not shutil.which("ffmpeg"):
            raise ValueError("请先安装 FFmpeg，补音后需要检查音频时长")
        for c in missing:
            if not c["voice_id"] or len(c["text"]) >= 10000:
                raise ValueError(f"{c['id']} 需设置有效 voice_id，台词须少于 10000 字符")
        api_key = os.getenv("MINIMAX_API_KEY", "").strip()
        if not api_key:
            raise ValueError("请设置环境变量 MINIMAX_API_KEY")
        clips.mkdir(parents=True, exist_ok=True)
        for c in missing:
            f = clips / (c["id"] + ".mp3")
            if f.exists() or f.is_symlink():
                raise ValueError(f"目标文件已存在 {f}，停止补音")
            audio = synthesize(c, args.region, args.model, api_key)
            with f.open("xb") as target:
                target.write(audio)
            print("已保存", f)
            decode(f, c)
            sources[c["id"]] = f
    if args.render:
        if len(sources) != len(cues):
            raise ValueError("缺少录音，无法合成。请按 id 放入录音。")
        write_outputs(out, cues, duration, sources, args.video)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("cues", type=Path)
    p.add_argument("--clips", type=Path, help="逐句录音目录，默认与 cues 同级的 clips/")
    p.add_argument("--out", type=Path, help="输出目录，默认与 cues 同级的 dub/")
    p.add_argument("--render", action="store_true", help="合成 WAV 和 SRT")
    p.add_argument("--video", type=Path, help="与 --render 同用时另存换轨 MP4")
    p.add_argument("--generate-missing", action="store_true", help="用 MiniMax 补缺句")
    p.add_argument("--allow-paid", action="store_true", help="明确允许本次补音产生费用")
    p.add_argument("--region", choices=ENDPOINTS, default="cn")
    p.add_argument("--model", default="speech-2.8-hd", choices=["speech-2.8-hd", "speech-2.8-turbo"])
    try:
        execute(p.parse_args(argv))
    except (OSError, ValueError, OverflowError, wave.Error) as exc:
        print(f"出错：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
