# 逐句配音与换轨

没有 MCP 也可以完成配音。准备 Python 3.9+、FFmpeg 和 ffprobe，在仓库根目录运行。只用自己的录音时无需任何账号、密钥或额外 Python 包。

## 先锁定说话人和时间

先粗剪画面，再从**整片开头**量出每句话的起止秒数。跨镜头的一句话保留为一行。每个角色沿用一个 `speaker`，同一人换衣服、进回忆或说画外音时都沿用原来的音色。选角时先听一句平静对白和一句情绪强的对白，确认后再做全片。

例如把下面内容保存为 UTF-8 编码的 `cues.json`。这是一个 6 秒的原创试音例子。

```json
{
  "duration": 6,
  "voices": {
    "ran": {"name": "阿然", "voice_id": "male-qn-qingse"},
    "mo": {"name": "小沫", "voice_id": "female-shaonv"}
  },
  "lines": [
    {"id": "L01", "start": 0.5, "end": 2.3, "speaker": "ran", "text": "下雨了？"},
    {"id": "L02", "start": 2.6, "end": 5.5, "speaker": "mo", "text": "我带了两把伞。"}
  ]
}
```

- `duration` 是全片秒数。起止时间精确到毫秒，包含气口和尾音。脚本会按开始时间排序，拒绝时间重叠、越界或重复编号。需要同时听见两个人时，先在剪辑软件中混成一条，再给它单独的时间窗。
- `id` 用字母、数字、下划线或连字符，忽略大小写。每个编号对应一份录音。纯本地配音可删去 `voice_id`，保留角色对象和名字即可。
- `text` 是实际念出的内容，也会写进字幕。表演提示、镜头指令与角色名请留在分镜表里。
- **每集使用独立录音目录**。已有音频按文件名复用。改了台词或音色后，先把对应的旧录音移到备份目录，再补缺句。

## 对齐直拼版

如果分段实际片长略有差异，直接用厂商返回的片段和 `copy` 输出的文件校正段落起点。以下以两段示例为例。

```sh
python scripts/compile.py copy raw.mp4 01.mp4 02.mp4
python scripts/retime.py build/rain --parts 01.mp4 02.mp4 --video raw.mp4 --out build/rain/cues-cut.json
python scripts/dub.py build/rain/cues-cut.json
```

`retime.py` 读取原始 `manifest.json` 和 `cues.json`，按前面各段的片长偏差平移后续对白，保留每句自身长度。它假设片段未裁剪、没有转场重叠且顺序与清单一致。若一段实际变短导致某句超界，会先报错。确认段内嘴型、停顿和情绪，再用校正过的文件替代下文所写的 `cues.json`。已精剪或使用首帧逐镜剪辑的片子请直接手填实际时间。

## 方案一　用本地录音

在 `clips/` 中放入 `L01.wav` 和 `L02.wav`。也接受 FLAC、MP3、M4A、AAC、OGG、Opus，同一编号只留一份。每个文件从要播放的第一声开始，去掉多余的开头空白。没有录音时，可在空目录里用两声提示音走通这个例子。

```sh
python -c "from pathlib import Path; Path('clips').mkdir(exist_ok=True)"
ffmpeg -n -f lavfi -i "sine=frequency=440:duration=1" clips/L01.wav
ffmpeg -n -f lavfi -i "sine=frequency=660:duration=1.5" clips/L02.wav
python scripts/dub.py cues.json --clips clips
python scripts/dub.py cues.json --clips clips --out dub --render
```

第一条配音命令只检查并列出每句时间、缺少的录音与已录时长，不写文件。第二条生成 `dub/dialogue.wav` 和 `dub/dialogue.srt`。前者为 48 kHz 单声道 16 位 PCM，后者按台词窗口写入 UTF-8 字幕。未指定目录时，默认使用与 JSON 同级的 `clips/` 和 `dub/`。

录音比窗口短时自动留白，超长时报告编号、实际长度和可用时间并停止。先检查片头静音，再选择重录、精简台词或延长时间窗。脚本不截尾、不拉速。试听时核对首字、句尾、情绪、角色音色及跨镜头衔接。时间检查不能发现念错字。

## 方案二　可选 MiniMax 补音

在 [MiniMax 音色库](https://platform.minimax.cn/audio/text-to-speech) 试听，再从[官方系统音色列表](https://platform.minimax.cn/docs/guides/speech-voice-management) 复制 ID，保留大小写和内部空格。国际站请查[国际站列表](https://platform.minimax.io/docs/guides/speech-voice-management)。示例只提供候选音色，提交前按账号区域试听两句，按角色年龄、情绪和性别选定。每个出声角色使用不同的 `voice_id`。同一角色每句都引用同一个 ID。示例中的名字用于人工识别，实际选音依据 ID。

先用普通检查命令核对缺句，再按所属平台查[计费规则](https://platform.minimax.cn/docs/pricing/overview)。屏幕显示的原文字数只供核对，实际收费以服务商记录为准。将对应区域的密钥设在当前终端的 `MINIMAX_API_KEY` 环境变量中，勿放进 JSON、代码或公开仓库。

**下面第二条命令会付费。** 示例使用独立目录，避免沿用前面的提示音。可以先放好部分人工录音，仅为剩下的句子付费。

```sh
python scripts/dub.py cues.json --clips voices-ep01
python scripts/dub.py cues.json --clips voices-ep01 --generate-missing --allow-paid --region cn
python scripts/dub.py cues.json --clips voices-ep01 --out dub-ep01 --render
```

只有同时写出 `--generate-missing` 和 `--allow-paid` 才会发起合成。按句提交缺少的文本、音色 ID 和合成参数。不会上传视频或本地录音。默认模型为 `speech-2.8-hd`，可指定 `--model speech-2.8-turbo`。也可在补音命令中追加 `--render`。每句保存为 `编号.mp3`，失败不自动重试。超长时已生成的文件仍在，检查该句后再继续。网络超时也可能已经计费，请先核对后台用量。

剧本里的 `acting`、`direction` 是表演提示，本脚本仅把 `text` 传作台词，采用选定 `voice_id` 和默认语速。对哭腔、叹息或口型要求高的个别句子可用人工录音。接口按 MiniMax 官方同步语音合成文档实现，采用 Bearer 鉴权、非流式 HTTP POST，读取 `base_resp.status_code` 和十六进制 `data.audio`。

| 账号区域 | 参数 | 官方文档与地址 |
| --- | --- | --- |
| 中国站 | `--region cn`（默认） | [同步语音合成](https://platform.minimax.cn/docs/api-reference/speech-t2a-http) · `https://api.minimax.cn/v1/t2a_v2` |
| 国际站 | `--region global` | [Synchronous Text to Speech](https://platform.minimax.io/docs/api-reference/speech-t2a-http) · `https://api.minimax.io/v1/t2a_v2` |

## 将新对白换进画面

准备与时间轴等长、首路视频可封装进 MP4 的 `cut.mp4`，按实际录音目录运行。

```sh
python scripts/dub.py cues.json --clips clips --out final-dub --video cut.mp4 --render
```

输出目录会多一份 `dubbed.mp4`。FFmpeg 只复制第一路画面并加入新的 AAC 对白，输入视频和原声保持原样。**成片不带原音轨中的环境声、音乐和旧对白。** 如需音乐或环境音，另用干净的独立音轨混音。字幕是独立 SRT，换轨不会修改口型，也不会去除画面里已有的硬字幕。

画面与时间轴相差超过 50 毫秒时会停止，请检查帧率或剪辑点。已有同名输出时换一个 `--out`。在根目录运行 `python -m unittest discover -s tests -p "test_dub.py" -v` 可做离线自检，测试使用临时音视频和模拟服务响应。
