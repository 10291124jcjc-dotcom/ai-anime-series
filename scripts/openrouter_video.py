#!/usr/bin/env python3
"""Small OpenRouter video client. Offline preview by default. Python 3.9+."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

if __package__:
    from . import ordered_refs
else:
    import ordered_refs


class NoRedirect(HTTPRedirectHandler):
    # Never replay a generation or forward authorization to a storage host.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


HTTP = build_opener(NoRedirect)
JOBS = Path.home() / ".ai-anime-series" / "openrouter"
ORIGINS = ("https://openrouter.ai", "https://eu.openrouter.ai", "https://us.openrouter.ai")
TERMINAL = ("completed", "failed", "cancelled", "expired")


def api():
    origin = os.getenv("OPENROUTER_API_ORIGIN", ORIGINS[0]).rstrip("/")
    if origin not in ORIGINS:
        raise ValueError("Unknown OPENROUTER_API_ORIGIN")
    return origin + "/api/v1/videos"


def key():
    token = os.getenv("OPENROUTER_API_KEY", "").strip()
    if not token:
        raise ValueError("Set OPENROUTER_API_KEY")
    return token


def check_api(url):
    if not isinstance(url, str) or not (url == api() or url.startswith(api() + "/")):
        raise ValueError("Refusing non-OpenRouter or cross-region URL")
    if "\\" in url or any(c.isspace() for c in url):
        raise ValueError("Malformed API URL")


def request(url, payload=None, public=False):
    check_api(url)
    headers = {} if public else {"Authorization": "Bearer " + key()}
    data = None
    if payload is not None:
        if url != api() or public:
            raise ValueError("Invalid submit endpoint")
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = Request(url, data=data, headers=headers)
    try:
        return HTTP.open(req, timeout=90)
    except HTTPError as exc:
        exc.close()
        raise RuntimeError("HTTP %s (no redirects or automatic retries)" % exc.code) from None
    except (URLError, OSError) as exc:
        raise RuntimeError("OpenRouter network error: " + type(exc).__name__) from None


def fetch(*args, **kwargs):
    with request(*args, **kwargs) as response:
        result = json.load(response)
    if not isinstance(result, dict):
        raise ValueError("Unexpected API response")
    return result


def catalog():
    rows = fetch(api() + "/models", public=True).get("data")
    if not isinstance(rows, list) or not rows:
        raise ValueError("No video models returned")
    return {row["id"]: row for row in rows}


def image(url):
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if (parsed.scheme != "https" or not host or parsed.username is not None
            or "\\" in url or any(c.isspace() for c in url)
            or host.endswith((".local", ".localhost")) or "." not in host):
        raise ValueError("Use a public HTTPS image URL without user credentials")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and not literal.is_global:
        raise ValueError("Non-public IP address")
    return {"type": "image_url", "image_url": {"url": url}}


def payload(args):
    if not args.model or not args.prompt_file or args.seconds < 1:
        raise ValueError("Need --model, --prompt-file and a positive duration")
    prompt = args.prompt_file.read_text(encoding="utf-8-sig").strip()
    if not prompt:
        raise ValueError("Empty prompt")
    body = dict(model=args.model, prompt=prompt, duration=args.seconds,
                aspect_ratio=args.ratio, resolution=args.resolution)
    if args.audio is not None:
        body["generate_audio"] = args.audio == "on"
    images = args.image
    if args.refs or args.urls:
        if args.image or args.first_frame is not None or args.last_frame is not None:
            raise ValueError("--refs/--urls cannot be mixed with manual image or frame inputs")
        images, _ = ordered_refs.resolve(args.refs, args.urls, prompt, external=True)
    if images and (args.first_frame or args.last_frame):
        raise ValueError("Choose image references OR frame control for this client")
    if images:
        body["input_references"] = [image(url) for url in images]
    if args.last_frame and not args.first_frame:
        raise ValueError("Use --first-frame together with --last-frame")
    for name in ("first_frame", "last_frame"):
        url = getattr(args, name)
        if url:
            body.setdefault("frame_images", []).append(dict(image(url), frame_type=name))
    return body


def validate(body, row):
    tasks = row.get("supported_tasks")
    if tasks and "generate" not in tasks:
        raise ValueError("Use a generation model, not an editing/upscaling model")
    for name, field in [("duration", "supported_durations"),
                        ("aspect_ratio", "supported_aspect_ratios"),
                        ("resolution", "supported_resolutions")]:
        options = row.get(field)
        if options and body[name] not in options:
            raise ValueError("Unsupported %s. Choose from %s" % (name, options))
    if body.get("generate_audio") and not row.get("generate_audio"):
        raise ValueError("Generated audio not advertised for this model")
    if row.get("generate_audio") is False:
        body.pop("generate_audio", None)  # silent models may reject even false
    for frame in body.get("frame_images", []):
        if frame["frame_type"] not in (row.get("supported_frame_images") or []):
            raise ValueError("Frame control not advertised: " + frame["frame_type"])
    modes = {m if isinstance(m, str) else m.get("type")
             for m in row.get("input_modalities") or []}
    inputs = {"text"}
    if "frame_images" in body or "input_references" in body:
        inputs.add("image")
    if modes and not inputs.issubset(modes):
        raise ValueError("Inputs not listed by the model: " + str(inputs - modes))
    missing = set(row.get("required_input_modalities") or []) - inputs
    if missing:
        raise ValueError("Required inputs missing: " + str(missing))


def job_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]+", value):
        raise ValueError("Invalid job ID")
    return value


def poll_url(value):
    if value.startswith("https://"):
        check_api(value)
        job_id(urlsplit(value).path.rsplit("/", 1)[-1])
        return value
    return api() + "/" + job_id(value)


def submit(body):
    key()  # fail before reserving if credentials are missing
    fingerprint = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    JOBS.mkdir(mode=0o700, parents=True, exist_ok=True)
    receipt = JOBS / (fingerprint + ".json")
    try:
        with receipt.open("x", encoding="utf-8") as handle:
            json.dump({"state": "unknown", "origin": api()}, handle)
    except FileExistsError:
        raise ValueError("Duplicate blocked. Check receipt %s and account activity" % receipt)
    print("Receipt:", receipt, file=sys.stderr, flush=True)
    try:
        result = fetch(api(), body)
        ident = job_id(result.get("id"))
        print("Job:", ident, file=sys.stderr, flush=True)
        url = poll_url(result.get("polling_url") or ident)
        done = receipt.with_suffix(".tmp")
        done.write_text(json.dumps({"id": ident, "polling_url": url}), encoding="utf-8")
        done.replace(receipt)
        return url
    except Exception:
        print("Submission outcome may be unknown. Check account before retrying.", file=sys.stderr)
        raise


def download(job, target):
    if job.get("status") != "completed" or not job.get("unsigned_urls"):
        raise ValueError("No completed unsigned_urls output available")
    url = job["unsigned_urls"][0]  # preserve the server's origin, path and index
    check_api(url)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise ValueError("Output already exists")
    with request(url) as response, tempfile.TemporaryFile(dir=target.parent) as buffer:
        mime = response.headers.get_content_type()
        if not (mime.startswith("video/") or mime == "application/octet-stream"):
            raise ValueError("Unexpected video MIME type")
        shutil.copyfileobj(response, buffer)
        size = buffer.tell()
        if not size or size != int(response.headers.get("Content-Length", size)):
            raise ValueError("Incomplete video download")
        buffer.seek(0)
        with target.open("xb") as out:
            shutil.copyfileobj(buffer, out)


def show(value):
    print(json.dumps(value, ensure_ascii=False, indent=2), flush=True)


def preview(body):
    # Signed links may grant access even without the API key.
    result = dict(body)
    for field in ("frame_images", "input_references"):
        if field in body:
            result[field] = []
            for item in body[field]:
                link = item["image_url"]["url"]
                if "?" in link or "#" in link:
                    link = link.split("#", 1)[0].split("?", 1)[0] + "?[redacted]"
                result[field].append(dict(item, image_url={"url": link}))
    return result


def follow(url, args):
    deadline = time.monotonic() + args.timeout
    while True:
        job = fetch(url)
        state = job.get("status")
        show({k: job[k] for k in ("id", "status", "usage") if k in job})
        if state in TERMINAL:
            if state != "completed":
                raise RuntimeError("Job ended: %s. Inspect activity for details" % state)
            if args.download:
                download(job, args.download)
            return
        if state not in ("pending", "in_progress", "queued", "processing"):
            raise ValueError("Unexpected status. Resume using --status")
        if not args.wait and not args.download:
            return
        if time.monotonic() >= deadline:
            raise TimeoutError("Polling timeout. Resume with --status, never --submit")
        time.sleep(10)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list-models", action="store_true")
    mode.add_argument("--check", action="store_true", help="validate with the free catalog")
    mode.add_argument("--submit", action="store_true", help="PAID: create exactly one job")
    mode.add_argument("--status", "--task-id", help="existing ID or OpenRouter polling_url")
    mode.add_argument("--dry-run", action="store_true", help="offline preview (default)")
    parser.add_argument("--model")
    parser.add_argument("--prompt-file", type=Path)
    ordered_refs.add_args(parser)
    parser.add_argument("--seconds", type=int, default=6)
    parser.add_argument("--ratio", default="16:9")
    parser.add_argument("--resolution", default="720p")
    parser.add_argument("--image", action="append", help="HTTPS content/style ref, repeatable")
    parser.add_argument("--first-frame")
    parser.add_argument("--last-frame")
    parser.add_argument("--audio", choices=("on", "off"))
    parser.add_argument("--wait", action="store_true")
    parser.add_argument("--download", type=Path, help="save first result, implies --wait")
    parser.add_argument("--timeout", type=int, default=1800)
    args = parser.parse_args(argv)
    if (args.status or args.list_models) and (args.refs or args.urls):
        parser.error("--refs/--urls cannot be used when querying jobs or listing models")
    if (args.wait or args.download) and not (args.status or args.submit):
        parser.error("--wait/--download requires --status or --submit")
    if args.download and args.download.exists():
        parser.error("Output already exists")
    if args.status:
        return follow(poll_url(args.status), args)
    if args.list_models:
        rows = catalog()
        if args.model:
            return show(rows[args.model])
        return show([{k: row.get(k) for k in ("id", "supported_durations", "supported_resolutions",
                     "supported_aspect_ratios", "supported_frame_images", "generate_audio")}
                     for row in rows.values()])
    body = payload(args)
    if args.check or args.submit:
        validate(body, catalog()[args.model])
    if "input_references" in body:
        print("Reference support/count is model-specific. Frame roles do not establish it.",
              file=sys.stderr)
    if not args.submit:
        return show({"dry_run": True, "checked_catalog": args.check, "request": preview(body)})
    url = submit(body)
    if args.wait or args.download:
        follow(url, args)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, KeyError, RuntimeError, OSError) as err:
        sys.exit("Error: " + str(err))
