"""Offline writer's room. One story -> image briefs, storyboards, prompts, cues and optional MCP payloads."""
import argparse
import json
import math
import re
import sys
from pathlib import Path

TOKEN = re.compile(r"\[([A-Za-z][A-Za-z0-9_-]*)\]")
SECTIONS = {"cast": "角色", "scenes": "场景", "props": "道具"}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def read(path):
    def unique(pairs):
        data = {}
        for k, v in pairs:
            check(k not in data, f"重复字段 {k}")
            data[k] = v
        return data
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)


def emit(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, indent=2)
    path.write_text(raw.rstrip() + "\n", encoding="utf-8")


def millis(x):
    check(type(x) in (float, int) and math.isfinite(x) and x >= 0, f"不合法的时间 {x}")
    return round(1000*x)


def sec(t):
    return f"{t / 1000:.3f}".rstrip("0").rstrip(".") or "0"


def span(a, b):
    return f"{sec(a)}–{sec(b)}秒"


def sheets(s, catalog):
    results = {}
    for key, (group, item) in catalog.items():
        look = item["name"] + "，" + item["look"]
        if group == "cast":
            expressions = item.get("expressions") or ["自然", "掩饰", "惊愕", "犹豫", "释然", "强忍眼泪"]
            brief = ("16:9 角色设定图。左侧同一人正、侧、背全身等高，头脚完整，手自然垂下。"
                     "右侧同一张脸的表情小像，依次为" + "、".join(expressions) +
                     "。中性灰背景与柔和均匀光，锁定左右配饰、脸型和衣物比例。")
        elif group == "scenes":
            brief = (s["ratio"] + " 空景。固定镜头轴线、光源和地标，交代入口、前中后景。"
                     "保留人物走位和反打的空间。无人，不预放剧情道具。")
        else:
            brief = "单件道具设定，浅灰底，正侧面和关键细节并置，统一尺寸材质与使用痕迹。"
        results[f"sheets/{key}.txt"] = (s["style"] + "\n" + look + "\n" + brief +
                                        item.get("sheet","") + "图内无编号、标签或水印。")
    return results


def build(s, materials=None, external=False, max_images=None, max_audio=None, model=None,
          resolution="480p", no_samples=False):
    check(bool(s["style"].strip()) and s["parts"], "请先写画风与分段")
    check(not re.search(r"@(?:material:|音频|图片)", json.dumps(s, ensure_ascii=False), re.I),
          "剧本不能写死平台引用，请改用 [素材键]，由脚本按段分配")
    ratio = s.get("ratio", "16:9")
    check(re.fullmatch(r"[1-9]\d*:[1-9]\d*", ratio), "ratio 格式应为宽:高")
    s = dict(s, ratio=ratio)
    catalog = {}
    for group in SECTIONS:
        for k, v in s.get(group, {}).items():
            check(not re.fullmatch("CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", k, re.I),
                  f"{k} 是保留文件名，请改键名")
            check(TOKEN.fullmatch(f"[{k}]") and k.casefold() not in {x.casefold() for x in catalog},
                  f"素材键须全局唯一，使用英文字母开头的文件短名 {k}")
            check(v["name"].strip() and v["look"].strip(), f"{k} 缺名或外观")
            catalog[k] = (group, v)
    pack = sheets(s, catalog)
    notes, tasks, ids, cues, voices, manifest = [], [], {}, [], {}, []
    total = 0
    table = ["# "+s["title"], "", "全片时间为计划剪辑点。箭头表示跨切点延续同一次发声。", ""]
    if materials is not None:
        check(model and model.strip(), "使用素材 ID 需要指定 --model，先核对当前 MCP 模型")
    for number, p in enumerate(s["parts"], 1):
        slot, base = f"part-{number:02d}", f"board.{number:02d}"
        loc = f"第{number}段"
        shots = p["shots"]
        n = len(shots)
        check(n, loc+" 没有镜头")
        rows, cols = p.get("grid", [math.ceil(n / math.ceil(math.sqrt(n))), math.ceil(math.sqrt(n))])
        check(all(type(x) is int and x > 0 for x in (rows, cols)) and (rows-1)*cols < n <= rows*cols,
              loc+" 宫格行列无法容纳镜头或存在整行空白")
        start, timed, assets = 0, [], []
        for j, shot in enumerate(shots, 1):
            length = millis(shot["dur"])
            check(length > 0, f"{loc}第{j}格时长须为正")
            scene = shot["scene"]
            check(scene in s.get("scenes", {}), f"{loc}第{j}格场景未定义 {scene}")
            text = shot["camera"]+"。"+shot.get("anchor","")+shot["action"]
            check(not re.search(r"[\[\]]", TOKEN.sub("", text)), loc+" 素材括号错误")
            present = list(dict.fromkeys([scene] + TOKEN.findall(text)))
            check("@" not in text, f"{loc}第{j}格使用 [素材键] 标记出镜素材，无需手写 @ 编号")
            for k in present:
                check(k in catalog, f"{loc}第{j}格引用未定义素材 {k}")
                check(k == scene or catalog[k][0]!="scenes", f"{loc}第{j}格出现第二场景，请拆镜")
                if k not in assets:
                    assets.append(k)
            for k, (group, who) in catalog.items():
                if group != "scenes" and len(who["name"]) > 1 and who["name"] in text and k not in present:
                    notes.append(f"{loc}第{j}格写到{who['name']}，如需入画请改用 [{k}]。")
            lip = shot.get("lip")
            if lip:
                check(lip in present and lip in s["cast"], f"{loc}第{j}格对口型者必须入画")
            timed.append((start, start+length, present, text, lip, shot.get("sfx", "")))
            start += length
        dur = millis(p["duration"])
        check(start == dur, f"{loc}镜头总长 {sec(start)} 与段长 {sec(dur)} 不同")
        table += ["## "+loc+"　"+p["title"]+"　"+span(total,total+dur), "", p.get("continuity",""), "",
                  "|格|全片|段内|场景、摄影与动作|口型|对白与音效|","|---|---|---|---|---|---|"]
        lines, audio, previous = [], [], 0
        for line in p.get("lines", []):
            a, b = millis(line["start"]), millis(line["end"])
            k, text = line["speaker"], line["text"].strip()
            check(k in s.get("cast", {}), f"{loc}未知说话者 {k}")
            check(previous <= a < b <= dur, f"{loc}对白乱序、重叠或越界 {text}")
            check(text and not re.search("[「」\\n]", text), loc+" 台词留纯文本，不加引号或换行")
            previous = b
            who = s["cast"][k]
            if k not in voices:
                voices[k] = {"name": who["name"], "voice_id": who.get("voice_id",""), "direction": who.get("voice","")}
            if not (external or no_samples) and k not in audio:
                audio.append(k)
            lid = f"L{len(cues)+1:02d}"
            acting = line.get("acting", "")
            cues.append(dict(id=lid, speaker=k, text=text, start=(total+a)/1000, end=(total+b)/1000, acting=acting))
            lines.append((a,b,k,text,acting,lid))
            rate = len(re.sub(r"[\W_]", "", text))*1000/(b-a)
            if rate > 5.5:
                notes.append(f"{loc} {lid} 约 {rate:.1f} 字/秒，先试读，必要时缩句或借反应镜头。")
            if dur-b < 180:
                notes.append(f"{loc} {lid} 段尾只剩 {dur-b}ms，请听尾字。")
        for k in p.get("breaths", []):
            check(k in s["cast"], f"{loc} 未知呼吸角色 {k}")
            if not (external or no_samples) and k not in audio:
                audio.append(k)
        image_keys = [base]+assets
        audio_keys = ["voice."+k for k in audio]
        for kind, count, cap in [("图片",len(image_keys),max_images),("音频",len(audio_keys),max_audio)]:
            if cap is not None:
                check(count <= cap, f"{loc}{kind} {count} 超过 {cap}，拆段、改用单镜或独立配音，不能静默丢素材")
        bindings = []
        for kind, keys in [("image",image_keys),("audio",audio_keys)]:
            for idx, k in enumerate(keys, 1):
                label = ("图片" if kind=="image" else "音频")+str(idx)
                name = p["title"]+"分镜" if k==base else catalog[k.split(".")[-1]][1]["name"]
                bindings.append(dict(key=k,role="reference_"+kind,name=name,tag="@"+label))
                ids[k] = None
        tags = {v["key"]:v["tag"] for v in bindings}
        if materials is not None:
            for k in tags:
                check(type(materials.get(k)) is int and materials[k]>0, f"缺少有效素材 ID {k}")
            check(len({materials[k] for k in tags})==len(tags),loc+" 不同素材误用相同 ID")
        def display(k, mode):
            name = catalog[k][1]["name"]
            if mode=="plain":
                return name
            if mode=="sheet":
                return f"{name}〔{k}〕"
            if mode=="ordered":
                return name+"（第"+str(image_keys.index(k)+1)+"张图）"
            return name+" "+(f"@material:{materials[k]}" if mode=="mcp" else tags[k])+" "
        def describe(refs, text, mode):
            return display(refs[0], mode)+"，"+TOKEN.sub(lambda m:display(m[1],mode), text)
        continuity = p.get("continuity","")
        style = s["style"]
        brief = [style,continuity, f"一张{rows}行{cols}列的彩色分镜板，每格都是{ratio}构图，从左到右逐行共{n}镜。"
                 "每格取一个明确动作瞬间，人物手势、遮挡、目光、光向连贯，格子等大，不绘文字或序号。"]
        if n < rows*cols:
            brief.append(f"末尾{rows*cols-n}格保持空白，绝不新增剧情。")
        brief.append("只挂下列参考图，方括号索引仅用于识别素材。")
        brief += [f"〔{k}〕{catalog[k][1]['name']}，{catalog[k][1]['look']}" for k in assets]
        for j,(a,b,keys,text,lip,sfx) in enumerate(timed,1):
            brief.append(f"第{j}格 "+describe(keys,text,"sheet"))
            spoken, mouth = [], []
            for x,y,k,words,acting,lid in lines:
                if x < b and y > a:
                    name = s["cast"][k]["name"]
                    spoken.append(f"{lid} {name} "+("→ 续" if x<a else words))
                    if k == lip:
                        mouth.append(name+" "+span(max(a,x)-a,min(b,y)-a))
            if lip and not mouth:
                notes.append(f"{loc}第{j}格 {lip} 标了口型，但此时无该角色对白。")
            panel = describe(keys,text,"plain")
            sound = " / ".join(spoken+([sfx] if sfx else []))
            lips = "、".join(mouth) or "闭口"
            table.append("|"+"|".join(str(v).replace("|","／").replace("\n"," ") for v in
                         [j,span(total+a,total+b),span(a,b),panel,lips,sound])+"|")
            looks = "\n".join(f"{catalog[k][1]['name']}，{catalog[k][1]['look']}" for k in keys)
            one = p["shots"][j-1]
            initial = one.get("frame")
            anchor = one.get("anchor", continuity)
            if one.get("anchor"):
                anchor = TOKEN.sub(lambda m:display(m[1],"plain"), anchor)
            opening = panel if not initial else catalog[keys[0]][1]["name"]+"，"+TOKEN.sub(
                lambda m:display(m[1],"plain"),one["camera"]+"。"+initial)
            if initial:
                check(set(TOKEN.findall(initial)).issubset(keys) and not re.search(r"[\[\]]", opening),
                      f"{loc}第{j}格首帧引用了镜头之外的素材")
            space = ("空间参考，仅画本镜列出的主体。"+anchor+"\n") if anchor else ""
            ids_on_screen = "，".join(catalog[k][1]["name"]+"（"+catalog[k][1]["look"]+"）"
                                    for k in keys if catalog[k][0]=="cast")
            identity = "人物识别，保持原取景范围。"+ids_on_screen+"\n" if ids_on_screen else ""
            pack[f"{slot}/frame-{j:02d}.txt"] = (f"{style}\n{ratio}单幅首帧，动作刚要开始，无宫格无文字。\n"
                +looks+"\n"+space+opening)
            pack[f"{slot}/motion-{j:02d}.txt"] = (f"{style}\n沿用首帧身份和光线。\n"+identity+
                ("" if one.get("anchor") else space)+f"前{sec(b-a)}秒，"+panel+
                " 本镜口型（自本镜起算）"+lips+"。其余人闭口。完成动作后保持余态，画面无字。声音单独后配。")
        table.append("")
        pack[slot+"/board.txt"]="\n".join(brief)

        pack[slot+"/refs.json"] = bindings
        manifest.append(dict(folder=slot, title=p["title"], start=total/1000, duration=dur/1000,
                             shots=n, grid=[rows,cols], images=len(image_keys), voices=len(audio)))
        def render(mode):
            out = [f"{ratio}，{sec(dur)}秒，{style}", continuity]
            if mode != "plain":
                board = f"@material:{materials[base]}" if mode=="mcp" else tags[base]
                if mode=="ordered":
                    board = "第1张图"
                out.append(f"{board} 只作镜头顺序与机位参考。按行读取前{n}格。"
                           "第一帧即全屏动画，禁止出现拼图、边框、字幕、设定页或推拉静帧。")
            else:
                out.append("全屏连贯动画，不显示宫格、标签或字幕。")
                out.extend(f"{catalog[k][1]['name']}，{catalog[k][1]['look']}" for k in assets)
            def speaker(k):
                if no_samples:
                    v = s["cast"][k]
                    return v["name"]+" "+v.get("voice","")
                ref = "" if mode in ("plain","ordered") else (f"@material:{materials['voice.'+k]}" if mode=="mcp"
                                                 else tags["voice."+k])
                if mode=="ordered":
                    ref = "第"+str(audio.index(k)+1)+"段音频"
                v = s["cast"][k]
                return v["name"]+" "+ref+" "+v.get("voice","")
            if external:
                out.append("仅无声表演，按时间留足气口与口型，后期单配人声。")
            else:
                out.append("仅念「」里的台词，各一次。切镜不断句，其他人闭口反应。无需旁白和配乐。")
                for k in p.get("breaths", []):
                    out.append(speaker(k)+"，只在动作标明处给呼吸声。")
            for j,(a,b,keys,text,lip,sfx) in enumerate(timed,1):
                out.append(f"第{j}镜 {span(a,b)} "+describe(keys,text,mode))
                if sfx and not external:
                    out.append("环境与音效 "+sfx)
                active = False
                for x,y,k,words,acting,lid in lines:
                    if x >= b or y <= a:
                        continue
                    active = True
                    visible = k == lip
                    who = s["cast"][k]["name"] if external else speaker(k)
                    if x < a:
                        voice = f"续上句至{sec(min(b,y))}秒，不重新起句"
                    else:
                        voice = span(x,y)
                        if y>b:
                            voice += "，跨切点连续"
                    performance = "对口型" if visible else "画外，画内人物闭口"
                    cue = (f"{voice}，{who}，{performance}，{acting}" if acting else
                           f"{voice}，{who}，{performance}")
                    if x >= a and not external:
                        cue += "「"+words+"」"
                    out.append(cue)
                if not active:
                    out.append("无对白。")
            return "\n".join(filter(None,out))
        pack[slot+"/video.txt"] = render("numbered")
        if len(pack[slot+"/video.txt"]) > 3000:
            notes.append(f"{loc}提示词较长，请核对平台字数上限。先压缩重复描述，保留台词和编号。")
        pack[slot+"/plain.txt"] = render("plain")
        pack[slot+"/ordered.txt"] = render("ordered")
        if materials is not None:
            check(dur%1000==0,loc+" MCP 需要整秒段长")
            tasks.append(dict(kind="video", model=model, skillId="director", duration=dur//1000,
                              ratio=ratio, resolution=resolution, audioGeneration=not external,
                              prompt=render("mcp"),references=[dict(materialId=materials[v["key"]],role=v["role"])
                                                               for v in bindings]))
        total += dur
    if materials is not None:
        check(len({materials[k] for k in ids}) == len(ids), "跨段不同素材重复 ID，请核对")
        for i in range(0,len(tasks),10):
            filename = "renoise.json" if i==0 else f"renoise-{i//10+1:02d}.json"
            pack[filename] = {"tasks":tasks[i:i+10]}
    assigned = [v["voice_id"] for v in voices.values() if v["voice_id"]]
    check(len(set(assigned))==len(assigned), "不同说话人重复使用 voice_id")
    pack["ids.template.json"] = ids
    pack["cues.json"] = dict(duration=total/1000,voices=voices,lines=cues)
    pack["manifest.json"] = dict(title=s["title"],ratio=ratio,parts=manifest)
    pack["timeline.md"] = "\n".join(table).replace("|口型|","|口型（镜内秒）|")
    pack["report.txt"] = "\n".join([f"{s['title']} | {sec(total)}秒 | {len(manifest)}段 | {len(cues)}句",
        "以上为计划时码。配音前按剪成的视频校正 cues.json。"] + notes)
    return pack


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("story", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="新建或空目录，避免覆盖现有录音及人工改稿")
    parser.add_argument("--materials", type=Path, help="Renoise 已上传的素材 ID 映射")
    parser.add_argument("--model", help="已核验的 Renoise 模型 ID")
    parser.add_argument("--resolution", default="480p")
    parser.add_argument("--max-images", type=int, help="整段多参考的图片上限，首帧逐镜路线请省略")
    parser.add_argument("--max-audio", type=int)
    audio = parser.add_mutually_exclusive_group()
    audio.add_argument("--external-voice", action="store_true", help="去掉视频生成中的音色绑定和可朗读文本，仍导出对白表")
    audio.add_argument("--no-samples", action="store_true", help="保留原生对白与音色描述，不上传声音参考")
    args = parser.parse_args()
    try:
        pack = build(read(args.story),read(args.materials) if args.materials else None,
                     args.external_voice, args.max_images, args.max_audio, args.model, args.resolution, args.no_samples)
        if args.out.exists() and (not args.out.is_dir() or any(args.out.iterdir())):
            parser.error("--out 需要一个空目录或新目录")
        for name,contents in pack.items():
            emit(args.out/name, contents)
    except (OSError, ValueError, KeyError, AttributeError, TypeError, IndexError) as exc:
        parser.error(f"请核对文件、字段和时长 {exc}")
    print(pack["report.txt"])
    print(f"已写入 {args.out}。仅本地导出，未提交生成任务。")


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    main()
