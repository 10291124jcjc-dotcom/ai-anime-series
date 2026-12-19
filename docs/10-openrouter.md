# 用 OpenRouter 生成动漫短片

适配器只用 Python 3.9+ 标准库。进入仓库根目录运行。默认离线预览，只有明确加上 `--submit` 才会向 [OpenRouter 视频接口](https://openrouter.ai/docs/guides/overview/multimodal/video-generation) 提交一条可能计费的任务。脚本不会自行上传本地文件、购买额度或更换模型。

## 1. 先查能不能拍

```bash
python scripts/openrouter_video.py --list-models
python scripts/openrouter_video.py --list-models --model bytedance/seedance-2.5-flash
```

两条命令都只读取[公开视频模型目录](https://openrouter.ai/api/v1/videos/models)，不带密钥。第二条会显示完整参数，包括输入类型、首尾帧、时长、尺寸、音频开关和 `pricing_skus`。计价单位依模型而异，提交前看模型页及实际账户报价。

| 模型 | 示例用途 | 目录中列出的可选时长和分辨率 |
|---|---|---|
| [bytedance/seedance-2.5-flash](https://openrouter.ai/bytedance/seedance-2.5-flash) | 连续表演、参考图或首尾帧 | 4–30 秒，480p、720p |
| [google/gemini-omni-1.2-flash](https://openrouter.ai/google/gemini-omni-1.2-flash) | 用首尾帧约束短镜头 | 3–15 秒，360p、720p、1080p、4K |
| [google/veo-3.1](https://openrouter.ai/google/veo-3.1) | 试拍短动作 | 4、6、8 秒，720p、1080p、4K |
| [runway/gen-4.5](https://openrouter.ai/runway/gen-4.5) | 单张首帧驱动，单独配音 | 2–10 秒，720p |

表中为 2026-12-19 查询的各字段选项。某些选项不能同时使用，目录也含编辑和放大模型。具体以实时目录、模型页及供应商路由为准。此脚本只做新片生成。

## 2. 决定传什么

### 整段用表自动排序

先用 `--external-voice` 构建没有音色引用的版本，台词保留在 `cues.json` 供后配。以下命令仅在本地运行。输出目录需要为空或尚未创建，已有构建可直接用第二条命令。

```bash
python scripts/drama.py examples/rain-stop/story.json --out build/rain-external --external-voice
```

复制 `build/rain-external/ids.template.json` 为仓库根目录的 `urls.local.json`，将所需素材的值填成 HTTPS 直链。如果已准备好[方舟示例里的整集地址表](11-direct-api.md)，可以直接复用。仅选取本段 `refs.json` 列出的键，未用到的值可以保留 null。示例第一段需要 `board.01`、`shop`、`lu`、`umbrella`、`zhi` 五张图。

```bash
python scripts/openrouter_video.py --model bytedance/seedance-2.5-flash --prompt-file build/rain-external/part-01/ordered.txt --refs build/rain-external/part-01/refs.json --urls urls.local.json --seconds 12 --ratio 16:9 --resolution 720p --audio off
python -B -m unittest discover -s tests -p test_ordered_refs.py
```

预览中 `input_references` 顺序对应 `ordered.txt` 的“第1张图”“第2张图”等。也接受不写图片编号的 `plain.txt`，此时只能核对表内编号。脚本拒绝带音色条目的 `refs.json`，也拒绝引用“第1段音频”的提示词。不要手动删音频行，改用同一份 `--external-voice` 构建中的提示词和素材表。如果当前模型支持原生对白，也可用 `--no-samples` 重新构建文本和无音频参考表，再按模型能力打开声音。需要保留原生音效时可省略 `--audio off`，另行检查是否混入对白。

使用素材表时不再手填 `--image`、`--first-frame`、`--last-frame`。本地检查不会访问图片。确认模型支持对应数量的参考图后再考虑提交，见[视频生成参数说明](https://openrouter.ai/docs/guides/overview/multimodal/video-generation)。

### 手动指定参考图或单镜首帧

把本镜或本段的纯文本提示词存成 UTF-8 的 `shot.txt`，写清谁在何处、如何运动、哪一刻切镜。不要粘贴其他平台的 `@图片1`、`@音频1`。

**有多张参考图时**，按素材顺序重复 `--image`。例如正文写“第一张图中的少年从第二张图中的站台转身，近景跟拍，停在侧脸”。下方 URL 是占位符，使用前换成有权共享、模型能读取的 HTTPS 图片地址。

```bash
python scripts/openrouter_video.py --model bytedance/seedance-2.5-flash --prompt-file shot.txt --seconds 6 --ratio 16:9 --resolution 720p --image https://example.org/hero.jpg --image https://example.org/station.jpg --audio on
```

- `--image` 依序写入 `input_references`，为人物、场景或风格提供参考。参考图不强制固定某一帧。具体模式见 [Seedance 参考输入说明](https://openrouter.ai/blog/insights/seedance-2-5-review/)。
- `--first-frame` 与可选的 `--last-frame` 写入 `frame_images`。目录的 `supported_frame_images` 仅表示能否固定首尾帧，不能推断多图参考能力。`input_modalities` 中的 image 也不能证明能传多张参考图。目录没有统一公布各模型参考图上限。先看所选型号说明，数量不确定时用单镜首帧。
- 本脚本分开处理两种模式，不混传。不要直接把整张宫格当首帧，先裁出该镜画面。省略所有图片参数可做文生视频。
- `--audio on` 或 `--audio off` 控制原生音轨，省略沿用默认。原生音轨不能保证跨段声线一致。此脚本只接收图像参考。要传入参考音频，可看[直连方舟](11-direct-api.md)的另一套命令。角色音色要求严格时，先按台词时长排镜，生成无声视频，再按角色固定录音和时间点。

**只支持首帧或需要统一音色时**，使用这样的单镜命令。加上 `--check` 只获取公开目录，核对列出的参数，不会提交素材、访问参考图、验证参考图张数或产生样片。

```bash
python scripts/openrouter_video.py --model runway/gen-4.5 --prompt-file shot.txt --seconds 6 --ratio 16:9 --resolution 720p --first-frame https://example.org/shot-01.png --audio off --check
```

## 3. 提交一次，按任务号续查

把 `OPENROUTER_API_KEY` 放入当前进程环境，不写入仓库。默认用全球站。若使用区域服务，设置 `OPENROUTER_API_ORIGIN` 为 `https://eu.openrouter.ai` 或 `https://us.openrouter.ai`，提交、查询和下载保持同一区域。

1. 运行预览，检查特定镜头、参数、引用顺序、公开范围和预算。预览会隐藏图片网址的查询参数，但会显示路径和提示词，原始命令也可能保留在终端历史里，注意保护临时访问凭据。
2. 选定上面的一条预览命令，去掉 `--check` 或 `--dry-run`，只在确认费用后追加 `--submit`。终端显示回执路径和任务 ID。也可在这唯一一次提交时同时加 `--wait --download shot-01.mp4`。
3. 已有任务只用以下命令。把 `JOB_ID` 换成刚才的 ID 或回执中的完整 `polling_url`。查询支持 `--task-id` 别名。

```bash
python scripts/openrouter_video.py --status JOB_ID
python scripts/openrouter_video.py --status JOB_ID --wait --download shot-01.mp4
```

`--download` 会等待完成并下载第一份结果，不覆盖已有文件。每 10 秒查一次，默认轮询时限 1800 秒，可用 `--timeout` 修改。超时后按原任务号续查。脚本仅使用服务返回的同源 `unsigned_urls`，保留原有 index，不跟随跳转，不把密钥交给第三方。

**提交后进程中断怎么办？** 脚本在发出请求前，以完整请求内容的摘要在 `~/.ai-anime-series/openrouter/` 独占创建回执。同机同用户重复提交同一请求会被挡住。回执若仍为 `unknown`，先查 [OpenRouter Activity](https://openrouter.ai/activity) 核实是否已产生任务。找到 ID 就继续查询。只有确认未创建任务，或明确要再次付费，才把对应回执移出该目录后再提交。修改提示词、参数、临时图片 URL 或换机器都会使本地去重失效。

## 4. 配音与核对

按[逐句配音与换轨](09-voice.md)准备单镜录音、对应的 `cues.json` 与 `clips/`，安装 FFmpeg 和 ffprobe 后执行本地换轨。整段配音请先把画面剪到最终时长，再用同一时间轴合成。

```bash
python scripts/dub.py cues.json --clips clips --render --video shot-01.mp4
```

检查切点、口型、声线和句尾，避免同时保留原生对白和后配对白。换轨后按需重铺环境声。

离线测试用 `python -B -m unittest discover -s tests -p test_openrouter.py`。测试模拟创建、续查和下载，不实际扣费。
