#!/usr/bin/env python3
"""Sand AI MAGI-2 原生 v2。默认仅本地预览，--submit 才付费创建一次。"""
import argparse
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError

if __package__:
    from . import direct_video as transport
else:
    import direct_video as transport

ENDPOINT = "https://api.sand.ai/v2/generations"
RATIOS = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive")
MEDIA = {"reference_image": ("image", "图片", 10), "reference_audio": ("audio", "音频", 5)}


def valid_id(value):
    return (isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,18}", value)
            and int(value) < 2**63)


def source(value):
    if isinstance(value, str):
        if value.startswith("asset://") and valid_id(value[8:]):
            return value
        if len(value) <= 8192 and value.startswith("https://") and "#" not in value:
            return transport.https(value)
    raise ValueError("请使用公网 HTTPS 直链或同一 Sand AI 组织的 asset://数字ID")


class AddMedia(argparse.Action):
    """保留命令行中图片和音频的交错顺序。"""
    def __call__(self, parser, namespace, values, option_string=None):
        namespace.media.append(("reference_" + option_string[2:], values, None))


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("--prompt-file", type=Path, help="UTF-8 提示词")
    p.add_argument("--seconds", type=int, help="4–30 秒，默认 12")
    p.add_argument("--ratio", choices=RATIOS, help="默认 16:9")
    p.set_defaults(media=[])
    for name in ("--image", "--audio"):
        p.add_argument(name, dest="media", action=AddMedia, metavar="URL", help="可重复，支持 asset://")
    p.add_argument("--refs", type=Path, help="当段 refs.json")
    p.add_argument("--urls", type=Path, help="素材 key 到直链或 asset:// 的 JSON 字典")
    p.add_argument("--no-audio", action="store_true", help="关闭输出音轨，仍发送所列参考音频")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--submit", action="store_true", help="付费创建一次")
    modes.add_argument("--task-id", help="查询已有任务一次")
    p.add_argument("--download", type=Path, help="与 --task-id 同用，成功时保存到新文件")
    a = p.parse_args(argv)
    if a.task_id is not None:
        if not valid_id(a.task_id):
            p.error("任务 ID 应为无前导零的十进制正 int64")
        if (a.prompt_file or a.media or a.refs or a.urls or a.no_audio
                or a.seconds is not None or a.ratio):
            p.error("查询与创建请分开调用")
    elif a.download or not a.prompt_file:
        p.error("预览或创建需要 --prompt-file，下载需要 --task-id")
    elif bool(a.refs) != bool(a.urls) or (a.refs and a.media):
        p.error("--refs 和 --urls 须配对，且不能混用 --image、--audio")
    return a


def bindings(a):
    if not a.refs:
        yield from a.media
        return
    refs = json.loads(a.refs.read_text(encoding="utf-8-sig"))
    urls = json.loads(a.urls.read_text(encoding="utf-8-sig"))
    if not isinstance(refs, list) or not isinstance(urls, dict):
        raise ValueError("refs 应为数组，urls 应为字典")
    seen = set()
    for index, entry in enumerate(refs, 1):
        key = entry.get("key") if isinstance(entry, dict) else None
        if not isinstance(key, str) or not key or key in seen:
            raise ValueError("refs 第 %d 条素材 key 缺失或重复" % index)
        seen.add(key)
        url = urls.get(key)
        if not isinstance(url, str) or not url:
            raise ValueError("请在 urls 中为 %s 指定 Sand AI 素材地址" % key)
        yield entry.get("role"), url, entry.get("tag")


def make_body(a):
    seconds = 12 if a.seconds is None else a.seconds
    if not 4 <= seconds <= 30:
        raise ValueError("MAGI-2 时长应为 4–30 整秒")
    text = a.prompt_file.read_text(encoding="utf-8-sig").strip()
    if not text or "@material:" in text.lower():
        raise ValueError("请提供非空的直连提示词，不能使用 Renoise 素材 ID")
    parts = []
    tags = {}
    counts = dict.fromkeys(MEDIA, 0)
    for role, url, tag in bindings(a):
        if not isinstance(role, str) or role not in MEDIA:
            raise ValueError("仅支持 reference_image 和 reference_audio")
        kind, label, limit = MEDIA[role]
        counts[role] += 1
        n = counts[role]
        if n > limit:
            raise ValueError("参考%s不能超过 %d 个" % (label, limit))
        expected = "@%s%d" % (label, n)
        if a.refs and tag != expected:
            raise ValueError("refs 编号与顺序不符，此处应为 " + expected)
        tags[expected] = ("第%d张参考图" if kind == "image" else "第%d段参考音频") % n
        parts.append({"type": role, kind: {"url": source(url)}})

    def expand(match):
        tag = match[0]
        if tag not in tags:
            raise ValueError("没有匹配的参考素材 " + tag)
        return tags[tag]

    text = re.sub(r"@(?:图片|音频)[0-9]+", expand, text)
    if len(text) > 15000:
        raise ValueError("转写后提示词超过原生 v2 的 15,000 字符上限，请拆段")
    parts.insert(0, {"type": "text", "text": text})
    return dict(model="magi-2", parts=parts, duration=seconds, aspectRatio=a.ratio or "16:9",
                resolution="1080p", enhancePrompt=False, generateAudio=not a.no_audio)


def run(a):
    if not a.task_id:
        body = make_body(a)
        if not a.submit:
            for item in body["parts"][1:]:
                kind = MEDIA[item["type"]][0]
                url = item[kind]["url"]
                item[kind]["url"] = "<asset>" if url.startswith("asset://") else "<HTTPS>"
            return dict(dry_run=True, endpoint=ENDPOINT, body=body)

    key = os.getenv("SAND_API_KEY", "").strip()
    if not key:
        raise ValueError("请在环境中设置 SAND_API_KEY")
    if a.submit:
        task_id = transport.api(ENDPOINT, key, body).get("id")
        if not valid_id(task_id):
            raise ValueError("未收到有效任务 ID")
        return {"provider": "magi-2", "task_id": task_id}

    obj = transport.api(ENDPOINT + "/" + a.task_id, key)
    status = obj.get("status")
    if obj.get("id") != a.task_id or status not in (
            "queued", "processing", "succeeded", "failed", "canceled"):
        raise ValueError("平台返回的任务 ID 或状态异常")
    result = dict(task_id=a.task_id, status=status)
    if status in ("failed", "canceled"):
        result["failed"] = True
        err = obj.get("error")
        if (isinstance(err, dict) and isinstance(err.get("code"), str)
                and re.fullmatch(r"[a-z0-9_]{1,100}", err["code"])):
            result["error_code"] = err["code"]
    if a.download and status == "succeeded":
        output = obj.get("output")
        url = output.get("videoUrl") if isinstance(output, dict) else None
        if not isinstance(url, str) or not url:
            raise ValueError("本次查询未返回可用的下载链接")
        transport.download(url, a.download)
        result["saved"] = str(a.download)
    return result


def http_message(exc):
    msg = "HTTP %d" % exc.code
    try:
        with exc:
            data = json.loads(exc.read(65536))
    except (OSError, ValueError, HTTPException):
        return msg
    if isinstance(data, dict):
        if isinstance(data.get("code"), str) and re.fullmatch(r"[a-z0-9_]{1,100}", data["code"]):
            msg += " " + data["code"]
        details = data.get("details")
        if isinstance(details, dict) and valid_id(details.get("generation_id")):
            msg += "，请用 --task-id " + details["generation_id"] + " 查询"
    return msg


def main(argv=None):
    args = parse(argv)
    try:
        result = run(args)
    except (OSError, ValueError, HTTPException) as exc:
        if isinstance(exc, HTTPError):
            msg = http_message(exc)
        elif isinstance(exc, FileExistsError):
            msg = "目标文件已存在，请换新路径"
        elif isinstance(exc, ValueError) and not isinstance(exc, UnicodeError):
            msg = str(exc)
        else:
            msg = "请检查网络、UTF-8 文件或目录权限"
        if args.submit:
            msg += "。若请求已发出，请先在平台查单，避免重复计费"
        print(msg, file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get("failed") else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
