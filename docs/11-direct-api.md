# 11 · 直连方舟 Seedance 与 MiniMax 海螺

`scripts/direct_video.py` 使用 Python 3.9+ 标准库。每次执行只处理一个任务。默认只在本机校验参数、打印请求预览。**添加 `--submit` 才会创建付费任务**。查询和下载使用 `--task-id`，不会再次生成。

## 选择路线

| 需求 | 传给 `--model` 的官方 ID | 本脚本支持的输出 | 参考输入上限 |
| --- | --- | --- | --- |
| 以定妆图、场景和音色生成整段 | `doubao-seedance-2-5-flash-261115` | 4–30 秒，480p、720p | 10 图、5 音频 |
| 同一段需要更多参考图 | `doubao-seedance-2-5-260628` | 4–30 秒，480p、720p、1080p | 30 图、10 音频 |
| 方舟 2.0 短镜头 | `doubao-seedance-2-0-260128` | 4–15 秒，480p、720p | 9 图、3 音频，有音频时必须同时传图 |
| 海螺单镜头，文生或首帧图生 | `MiniMax-Hailuo-2.3` | 6 秒可选 768p、1080p，10 秒只用 768p | 最多 1 张首帧 |
| 海螺快速首帧图生 | `MiniMax-Hailuo-2.3-Fast` | 与海螺 2.3 相同 | 必须有 1 张首帧 |

这些 ID 来自[方舟 2.5 系列模型表](https://docs.volcengine.com/docs/ark/seedance-2-5-and-2-6?lang=zh)、[方舟 2.0 文档](https://docs.volcengine.com/docs/ark/seedance-2-0?lang=zh)、[海螺图生视频](https://platform.minimax.cn/docs/api-reference/video-generation-i2v)和[海螺文生视频](https://platform.minimax.cn/docs/api-reference/video-generation-t2v)。表内为客户端实现的子集。请确认账号已开通对应模型。Renoise 的 `seedance-2.5-flash-cn` 和 `@material:…` 只能在原平台使用。未列入表的模型或自建推理接入点 ID 会被拒绝，避免按不匹配的规格提交。

## 方舟按素材表自动排序

在仓库根目录运行。已有 `build/rain` 构建时跳过第一步，避免覆盖已调整的提示词。

```sh
python scripts/drama.py examples/rain-stop/story.json --out build/rain --max-images 10 --max-audio 5
```

将 `build/rain/ids.template.json` 复制为仓库根目录的 `urls.local.json`，保留素材键，将值填成获准使用的公网 HTTPS 直链。示例仅填写第一段，实际提交前请换掉占位网址。地址表含临时凭据时请只保存在本地。

```json
{
  "board.01": "https://cdn.example.org/board-01.png",
  "shop": "https://cdn.example.org/shop.png",
  "lu": "https://cdn.example.org/lu.png",
  "umbrella": "https://cdn.example.org/umbrella.png",
  "zhi": "https://cdn.example.org/zhi.png",
  "voice.zhi": "https://cdn.example.org/zhi.wav",
  "voice.lu": "https://cdn.example.org/lu.wav"
}
```

以下两条命令无需密钥，分别预览本段请求和运行离线验证。

```sh
python scripts/direct_video.py seedance --model doubao-seedance-2-5-flash-261115 --prompt-file build/rain/part-01/video.txt --refs build/rain/part-01/refs.json --urls urls.local.json --seconds 12 --ratio 16:9 --resolution 720p
python -B -m unittest discover -s tests -p test_ordered_refs.py
```

本段应有 5 张参考图和 2 段音频。图、音频分别按 `refs.json` 的 `@图片N` 与 `@音频N` 数字排序，第一张是宫格图，第一段音频属于阿枝，第二段属于老陆。换段时同步更换 `video.txt` 和 `refs.json`，照 `manifest.json` 填段长。整集可共用一份地址表，本段以外的条目可留空。

缺素材、条目重复、编号错位或不连续均会在提交前报错。不要混用 `--image`、`--audio` 或 `--first-frame`。只出无声画面时先用 `--external-voice` 另建一版，再用该版的素材表和提示词，添加 `--silent`。模型的具体输入条件见[方舟创建视频生成任务](https://docs.volcengine.com/docs/ark/create-video-generation-task-api?lang=zh)。海螺 2.3 不读这份多图表。

## 手填素材并在本地预演

在仓库根目录运行。以下 URL 都是示例，提交前换成已获授权、平台服务器能够读取的 HTTPS 直链。优先使用有效期足够长的临时签名链接。脚本不托管文件，也不会自动上传本地图片、音频或原片。预览会隐藏命令行提供的素材 URL，提示词正文仍会打印，注意终端历史和日志。

用 UTF-8 保存 `part.txt`。图与音频各自从 1 开始编号，顺序分别对应重复的 `--image` 和 `--audio`。例如下面的提示词配三张图、一段音色。

```text
@图片1 是女主的定妆图，@图片2 是男主的定妆图，@图片3 是车站空景。@音频1 只提供女主音色。
0–3 秒，从男主肩后看向站台。女主把车票藏到身后，忍住笑。
3–6 秒，切到女主近景。她轻声说{下一班，陪我一起坐吧。}男主侧过头，不说话。
```

```sh
python scripts/direct_video.py seedance --model doubao-seedance-2-5-flash-261115 --prompt-file part.txt --seconds 6 --ratio 16:9 --resolution 720p --image "https://cdn.example.org/lead.png" --image "https://cdn.example.org/partner.png" --image "https://cdn.example.org/station.png" --audio "https://cdn.example.org/lead.mp3"
```

- 整段有宫格时，按提示词顺序再传宫格图，明确它只负责构图与切镜。先核对每个编号实际对应的素材。音色参考可以引导声音，仍需试听跨段的一致性。
- 按[方舟创建任务文档](https://docs.volcengine.com/docs/ark/create-video-generation-task-api?lang=zh)，2.5 参考音频为 WAV 或 MP3，每段 2–30 秒，总长不超过 30 秒。2.0 总长不超过 15 秒。真人素材另有授权流程。脚本不拉取远端素材做时长、像素或人脸验证。
- 方舟默认生成声音。仅出无声画面时可以加 `--silent` 并去掉音频参考。纯文生视频直接传纯文本提示词，省略所有素材参数。

## 使用首帧

把单镜头动作和运镜存为 `shot.txt`，例如「固定中近景，女孩低头折好车票，听见脚步声后抬眼，嘴角微动」。传入单张完整画面，避免把分镜整页当作开头。

```sh
python scripts/direct_video.py seedance --model doubao-seedance-2-5-flash-261115 --prompt-file shot.txt --seconds 6 --resolution 720p --first-frame "https://cdn.example.org/frame.png"
python scripts/direct_video.py minimax --model MiniMax-Hailuo-2.3 --prompt-file shot.txt --seconds 6 --resolution 768p --first-frame "https://cdn.example.org/frame.png"
```

方舟的 `--first-frame` 与 `--image`、`--audio` 互斥。2.5 首帧自动用 `adaptive`，建议先按目标比例构图。

海螺 2.3 使用 `first_frame_image`，关闭提示词自动改写。此接口没有独立的画幅参数，即使传了 `--ratio` 也只会提示并省略。首帧支持 JPG、PNG、WebP，短边大于 300 像素，文件小于 20 MB。单镜头提示词最多 2,000 字符。这条路线请另配对白和声音，参见[声音制作](09-voice.md)。

## 提交、查询、下载

密钥只通过环境变量提供。方舟使用 `ARK_API_KEY`，MiniMax 使用 `MINIMAX_API_KEY`。MiniMax 国内站默认 `--region cn`，国际站在创建、查询和下载时均加 `--region global`，使用该站密钥。请勿把密钥写进剧本、仓库或提示词。

1. 核对本地预览、账号权限和平台价格，确认愿意付费后，在原命令末尾加一次 `--submit`。保存返回的 `task_id`。直连按对应厂商账户计费，Renoise 积分报价不适用。
2. 如遇超时或未收到 ID，先查平台控制台。脚本不自动重试创建，避免重复扣费。
3. 将下面的任务 ID 换成真实返回值。每条命令只查询一次。任务完成后加 `--download`，指定已存在目录内的新文件路径。排队或处理中只显示状态，稍后用同一 ID 再查。

```sh
python scripts/direct_video.py seedance --task-id cgt-example
python scripts/direct_video.py seedance --task-id cgt-example --download scene-01.mp4
python scripts/direct_video.py minimax --task-id 123456789 --download shot-01.mp4
```

[方舟查询](https://docs.volcengine.com/docs/ark/get-video-generation-task-api?lang=zh)成功后读取 `content.video_url`，视频链接有 24 小时有效期。[MiniMax 查询](https://platform.minimax.cn/docs/api-reference/video-generation-query)成功后，脚本拿 `file_id` 调用[文件检索](https://platform.minimax.cn/docs/api-reference/file-management-retrieve)。国际站另见[创建](https://platform.minimax.io/docs/api-reference/video-generation-i2v)、[查询](https://platform.minimax.io/docs/api-reference/video-generation-query)和[文件检索](https://platform.minimax.io/docs/api-reference/file-management-retrieve)。

API 密钥只发往相应平台的固定地址。下载另建无鉴权请求，拒绝 HTTP、自动跳转与覆盖已有文件。请以输出中的 `saved` 判断是否已落盘。退出码 0 表示操作得到正常响应，包含排队状态，1 表示远端任务失败或终止，2 表示本地参数或接口错误。

## 离线验证

```sh
python -B -m unittest discover -s tests -p "test_direct_video.py"
```

测试替换全部网络请求，核对参数、请求顺序、查单下载与密钥隔离。真实生成效果和具体账户可用性需要实际调用验证。
