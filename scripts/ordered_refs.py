"""Read a drama.py reference list and a local key -> HTTPS URL map, offline."""
import json
from pathlib import Path
import re


def add_args(parser):
    parser.add_argument("--refs", type=Path, help="本段的 refs.json，与 --urls 同用")
    parser.add_argument("--urls", type=Path, help="本地素材键到 HTTPS 直链的 JSON 对照表")


def _unique(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError("素材表 JSON 中有重复字段或重复键")
        values[key] = value
    return values


def _read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)


def resolve(refs, urls, prompt, *, external=False):
    """Return (images, voices), sorted numerically within each role.

    The full-episode URL map may also contain unused keys or null placeholders
    from other parts. Only links used here reach the client's HTTPS validators.
    """
    if not refs or not urls:
        raise ValueError("--refs 和 --urls 必须同时提供")
    rows = _read(refs)
    if not isinstance(rows, list) or not rows:
        raise ValueError("refs.json 应为非空数组")
    labels = {"reference_image": "@图片", "reference_audio": "@音频"}
    groups = {role: {} for role in labels}
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("refs.json 含无效条目")
        key, role, tag = row.get("key"), row.get("role"), row.get("tag")
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError("refs.json 素材键缺失或重复")
        seen.add(key)
        if not isinstance(role, str) or role not in groups:
            raise ValueError("未知素材角色 " + key)
        if key.startswith("voice.") and role != "reference_audio":
            raise ValueError("音色不能作为图片 " + key)
        if role == "reference_audio" and external:
            raise ValueError("OpenRouter 此路线只收图片。请用 --external-voice 重新构建，声音另配")
        if not isinstance(tag, str) or not re.fullmatch(labels[role] + "[1-9][0-9]*", tag):
            raise ValueError("素材角色与编号不符 " + key)
        number = int(tag[len(labels[role]):])
        if number in groups[role]:
            raise ValueError("重复素材编号 " + tag)
        groups[role][number] = key
    expected = set()
    for role, items in groups.items():
        if sorted(items) != list(range(1, len(items) + 1)):
            raise ValueError(labels[role] + " 编号应从 1 开始连续")
        expected.update(labels[role] + str(i) for i in items)

    if "@material:" in prompt.lower():
        raise ValueError("API 路线不支持 Renoise 素材 ID")
    if external:
        if re.search(r"@(图片|音频)|第[0-9]+段音频", prompt):
            raise ValueError("OpenRouter 请使用 --external-voice 导出的 ordered.txt")
        used = {"@图片" + n for n in re.findall(r"第([0-9]+)张图", prompt)}
        if used and used != expected:
            raise ValueError("ordered.txt 与 refs.json 的图片编号不一致 " +
                             " ".join(sorted(used ^ expected)))
    else:
        used = set(re.findall(r"@(?:图片|音频)[0-9]*", prompt))
        if used != expected:
            raise ValueError("video.txt 与 refs.json 的素材编号不一致 " +
                             " ".join(sorted(used ^ expected)))

    mapping = _read(urls)
    if not isinstance(mapping, dict):
        raise ValueError("--urls 必须是 key 到 HTTPS 直链的 JSON 对象")
    output = []
    used_urls = set()
    for role in ("reference_image", "reference_audio"):
        ordered = []
        for i, key in sorted(groups[role].items()):
            url = mapping.get(key)
            if not isinstance(url, str) or not url.startswith("https://"):
                raise ValueError(f"{labels[role]}{i} 缺少 HTTPS 素材 {key}")
            if url in used_urls:
                raise ValueError("多份素材使用相同地址，请检查 " + key)
            used_urls.add(url)
            ordered.append(url)
        output.append(ordered)
    return tuple(output)
