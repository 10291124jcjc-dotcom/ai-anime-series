#!/usr/bin/env python3
"""单次直连。默认仅在本地构造请求，--submit 才创建，--task-id 只查询。"""
import argparse
from http.client import HTTPException
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __package__:
    from . import ordered_refs
else:
    import ordered_refs

ARK = "https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks"
MINIMAX = {"cn": "https://api.minimax.cn/v1", "global": "https://api.minimax.io/v1"}
FLASH = "doubao-seedance-2-5-flash-261115"
STANDARD = "doubao-seedance-2-5-260628"
SEED2 = "doubao-seedance-2-0-260128"
HAILUO = "MiniMax-Hailuo-2.3"
FAST = HAILUO + "-Fast"
# 最大秒数、参考图数、参考音频数和本客户端支持的分辨率
PROFILES = {
    FLASH: (30, 10, 5, ("480p", "720p")),
    STANDARD: (30, 30, 10, ("480p", "720p", "1080p")),
    SEED2: (15, 9, 3, ("480p", "720p")),
}


def parse(argv=None):
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument("provider", choices=("seedance", "minimax"))
    p.add_argument("--region", choices=MINIMAX, default="cn", help="MiniMax 密钥所属平台")
    p.add_argument("--model")
    p.add_argument("--prompt-file", type=Path)
    ordered_refs.add_args(p)
    p.add_argument("--seconds", type=int, default=6)
    p.add_argument("--resolution", type=str.lower, help="默认方舟 720p，海螺 768p")
    p.add_argument("--ratio", choices=("16:9", "9:16", "4:3", "3:4", "1:1", "21:9", "adaptive"))
    p.add_argument("--first-frame", metavar="URL")
    p.add_argument("--image", action="append", default=[], metavar="URL", help="方舟，依次重复")
    p.add_argument("--audio", action="append", default=[], metavar="URL", help="方舟，依次重复")
    p.add_argument("--silent", action="store_true", help="关闭方舟原生声音")
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--submit", action="store_true", help="向所选平台创建一次付费任务")
    modes.add_argument("--task-id", help="查询已有任务一次")
    p.add_argument("--download", type=Path, help="与 --task-id 同用，成功时保存到新文件")
    a = p.parse_args(argv)
    if a.provider == "seedance" and a.region != "cn":
        p.error("方舟仅支持国内站")
    if a.task_id is not None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,160}", a.task_id):
            p.error("任务 ID 格式错误")
        if a.prompt_file or a.model or a.first_frame or a.image or a.audio or a.refs or a.urls:
            p.error("查询与创建请分开调用")
    elif a.download:
        p.error("--download 需要 --task-id")
    elif not a.model or not a.prompt_file:
        p.error("创建或预览需要 --model 和 --prompt-file")
    return a


def https(url):
    u = urlsplit(url)
    host = (u.hostname or "").rstrip(".").lower()
    if (u.scheme != "https" or not host or u.username is not None or u.fragment
            or u.port not in (None, 443) or re.search(r"[\s\\\x00-\x1f]", url)
            or host == "localhost" or host.endswith((".localhost", ".local"))):
        raise ValueError("请使用无账号信息的公网 HTTPS 直链")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host or not re.fullmatch(r"[a-z0-9.-]+\.[a-z][a-z0-9-]*", host):
            raise ValueError("请使用公网域名")
    else:
        if not addr.is_global:
            raise ValueError("请使用公网地址")
    return url


def make_body(a):
    text = a.prompt_file.read_text(encoding="utf-8-sig").strip()
    if not text or "@material:" in text.lower():
        raise ValueError("请提供非空的直连提示词，Renoise 素材 ID 无法跨平台使用")
    images, voices = a.image, a.audio
    if a.refs or a.urls:
        if a.provider != "seedance":
            raise ValueError("海螺请用单镜 --first-frame，不能传 --refs 或 --urls")
        if a.image or a.audio or a.first_frame is not None:
            raise ValueError("--refs/--urls 不能混用 --image、--audio 或 --first-frame")
        images, voices = ordered_refs.resolve(a.refs, a.urls, text)
    if a.first_frame is not None:
        https(a.first_frame)
    if a.provider == "minimax":
        if a.model not in (HAILUO, FAST) or (a.model == FAST and not a.first_frame):
            raise ValueError("使用 MiniMax-Hailuo-2.3 或携带首帧的 MiniMax-Hailuo-2.3-Fast")
        if a.audio or a.image or a.silent:
            raise ValueError("海螺 2.3 路线只接收文本和可选的 --first-frame")
        if len(text) > 2000:
            raise ValueError("海螺 prompt 最多 2000 字符，请按镜头拆开")
        res = (a.resolution or "768p").upper()
        if not (res == "768P" and a.seconds in (6, 10) or res == "1080P" and a.seconds == 6):
            raise ValueError("海螺 2.3 支持 768p 的 6/10 秒或 1080p 的 6 秒")
        if a.ratio:
            print("提示：海螺 2.3 无 ratio 参数，首帧请预先按目标画幅制作。", file=sys.stderr)
        body = dict(model=a.model, prompt=text, duration=a.seconds,
                    resolution=res, prompt_optimizer=False)
        if a.first_frame:
            body["first_frame_image"] = a.first_frame
        return body

    if a.model not in PROFILES:
        raise ValueError("请使用方舟官方模型 ID，可选 " + ", ".join(PROFILES))
    seconds, nimg, naud, resolutions = PROFILES[a.model]
    res = a.resolution or "720p"
    if not 4 <= a.seconds <= seconds or res not in resolutions:
        raise ValueError("此模型可选 4–%d 秒，%s" % (seconds, ", ".join(resolutions)))
    if len(images) > nimg or len(voices) > naud:
        raise ValueError("此模型最多 %d 张参考图、%d 段参考音频" % (nimg, naud))
    if a.first_frame and (images or voices):
        raise ValueError("首帧模式和多参考模式互斥")
    if voices and (a.silent or (a.model == SEED2 and not images)):
        raise ValueError("音色参考请开启有声模式，Seedance 2.0 还需至少一张参考图")
    ratio = a.ratio or "16:9"
    if a.first_frame and a.model in (FLASH, STANDARD):
        if a.ratio and a.ratio != "adaptive":
            print("提示：方舟 2.5 首帧模式按图片比例输出，已改为 adaptive。", file=sys.stderr)
        ratio = "adaptive"
    content = [{"type": "text", "text": text}]
    for urls, kind, role in (([a.first_frame] if a.first_frame else [], "image_url", "first_frame"),
                             (images, "image_url", "reference_image"),
                             (voices, "audio_url", "reference_audio")):
        content.extend({"type": kind, kind: {"url": https(u)}, "role": role} for u in urls)
    return dict(model=a.model, content=content, ratio=ratio, resolution=res,
                duration=a.seconds, generate_audio=not a.silent)


class NoRedirect(HTTPRedirectHandler):
    """API 和下载端点均只接受直连，不把密钥或签名随跳转发往其他域。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_once(request):
    return build_opener(NoRedirect()).open(request, timeout=90)


def api(url, key, body=None):
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = Request(url, data=data, headers={"Content-Type": "application/json"})
    req.add_unredirected_header("Authorization", "Bearer " + key)
    with open_once(req) as response:
        obj = json.load(response)
    if not isinstance(obj, dict):
        raise ValueError("平台返回了无法识别的数据")
    code = (obj.get("base_resp") or {}).get("status_code", 0)
    if code or obj.get("error") and not obj.get("status"):
        raise ValueError("接口错误，请查平台记录，错误码 " + str(code or obj["error"].get("code")))
    return obj


def download(url, dest):
    # 用全新、无 Authorization 的请求访问平台返回的 HTTPS CDN URL。
    req = Request(https(url))
    with open_once(req) as response:
        size = response.headers.get("Content-Length")
        with dest.open("xb") as out:
            try:
                count = 0
                while True:
                    chunk = response.read(1024 * 256)
                    if not chunk:
                        break
                    out.write(chunk)
                    count += len(chunk)
                out.flush()
                if not count or size is not None and count != int(size):
                    raise ValueError("文件下载不完整")
            except BaseException:
                out.close()
                dest.unlink(missing_ok=True)
                raise


def run(a):
    ark = a.provider == "seedance"
    base = ARK if ark else MINIMAX[a.region]
    endpoint = base if ark else base + "/video_generation"
    if not a.task_id:
        body = make_body(a)
        if not a.submit:
            # 保留参数和素材顺序，但不把有签名的 URL 打到日志里。
            for item in body.get("content", [])[1:]:
                item[item["type"]]["url"] = "<HTTPS>"
            if "first_frame_image" in body:
                body["first_frame_image"] = "<HTTPS>"
            return {"dry_run": True, "endpoint": endpoint, "body": body}
    env = "ARK_API_KEY" if ark else "MINIMAX_API_KEY"
    key = os.getenv(env, "").strip()
    if not key:
        raise ValueError("请在环境中设置 " + env)
    if a.submit:
        obj = api(endpoint, key, body)
        task_id = obj.get("id" if ark else "task_id")
        if not task_id:
            raise ValueError("未收到任务 ID，请先在平台查单")
        return {"provider": a.provider, "task_id": str(task_id)}

    query = (base + "/" + a.task_id if ark else
             base + "/query/video_generation?" + urlencode({"task_id": a.task_id}))
    obj = api(query, key)
    status = obj.get("status")
    if not status:
        raise ValueError("平台未返回任务状态")
    result = {"task_id": a.task_id, "status": status}
    if status.lower() in ("failed", "fail", "cancelled", "expired"):
        result["failed"] = True
    if a.download and status.lower() == ("succeeded" if ark else "success"):
        if ark:
            url = (obj.get("content") or {}).get("video_url")
        else:
            if not obj.get("file_id"):
                raise ValueError("成功任务缺少 file_id")
            file_info = api(base + "/files/retrieve?" + urlencode({"file_id": obj["file_id"]}), key)
            url = (file_info.get("file") or {}).get("download_url")
        if not url:
            raise ValueError("任务没有可用的下载链接")
        download(url, a.download)
        result["saved"] = str(a.download)
    return result


def main(argv=None):
    args = parse(argv)
    try:
        result = run(args)
    except (OSError, ValueError, HTTPException) as exc:
        if isinstance(exc, HTTPError):
            msg = "HTTP %d，检查密钥、模型权限、参数及任务状态" % exc.code
        elif isinstance(exc, FileExistsError):
            msg = "目标文件已存在，请改用新路径"
        elif isinstance(exc, FileNotFoundError):
            msg = "请检查提示词文件或输出目录是否存在"
        elif isinstance(exc, ValueError) and not isinstance(exc, UnicodeError):
            msg = str(exc)
        else:
            msg = "请求或读写失败，请检查网络、UTF-8 文件及目录权限"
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
