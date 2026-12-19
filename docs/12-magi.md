# 用 Sand AI 原生 API 生成 MAGI-2 短片

在项目根目录运行，Python 3.9+，无需安装依赖。脚本复用同目录的 `direct_video.py`。每次只处理一段，**默认离线预览，只有明确加上 `--submit` 才会付费创建任务**。本地预览不读密钥、不联网、不上传文件，隐藏媒体地址和素材 ID，但会显示完整提示词。

## 先用示例验证

已有 `build/rain` 时，可先跑纯文本版核对时长和镜头。

```sh
python scripts/magi_video.py --prompt-file build/rain/part-01/plain.txt --seconds 12 --ratio 16:9
```

要一起传分镜、场景、人物、道具和音色，复制 `build/rain/ids.template.json` 为私有的 `build/rain/urls.json`。保留键名，将本段使用的值改成公网 HTTPS 文件直链或同一 Sand AI 组织已上传的 `asset://数字ID`。其他段未用的值可留空。下列地址仅演示格式，真实提交前全部换成自己的素材。

```json
{
  "board.01": "asset://101",
  "shop": "asset://102",
  "lu": "asset://103",
  "umbrella": "asset://104",
  "zhi": "asset://105",
  "voice.zhi": "https://media.example.org/zhi.wav",
  "voice.lu": "https://media.example.org/lu.mp3",
  "board.02": null,
  "stop": null,
  "basket": null
}
```

```sh
python scripts/magi_video.py --prompt-file build/rain/part-01/video.txt --seconds 12 --ratio 16:9 --refs build/rain/part-01/refs.json --urls build/rain/urls.json
```

脚本按当段 `refs.json` 数组顺序组装 `parts`，图片和音频各自从 1 编号。换第二段时同步换掉 `video.txt`、`refs.json` 的目录并按剧本填写该段秒数，仍可共用同一份 `urls.json`。缺地址、编号错位或引用越界会在本地报错。Sand AI 的素材 ID 须完整保留，不可把其他服务的资产编号直接填进来。签名链接和密钥不要放入公开仓库。

## 自己写单镜头

例如在 UTF-8 文本 `shot.txt` 中写下这一镜，只用一张人物图与一段音色。

> 16:9，12 秒。阿枝 @图片1 站在修伞铺门口，保持参考图中的短发和蓝外套。0–4 秒，隔着柜台拍中景，她抬头听雨。4–8 秒，切脸部近景，阿枝 @音频1 轻声说「今天还回来吗？」。8–12 秒，镜头停在她等回答时的表情，只有雨声。

```sh
python scripts/magi_video.py --prompt-file shot.txt --seconds 12 --ratio 16:9 --image asset://105 --audio https://media.example.org/zhi.wav
```

可重复传 `--image` 和 `--audio`，按命令行次序加入数组。手动引用与 `--refs` / `--urls` 二选一。

[原生创建接口](https://platform.sand.ai/docs/create-generation/)按 `parts` 接收一段文本及有序媒体。[官方 FAQ](https://platform.sand.ai/docs/faq/) 将 `@` 选素材的操作用于 Playground。本脚本把工程里的 `@图片1`、`@音频1` 转写为「第1张参考图」「第1段参考音频」。这是给模型读的描述，无法强制锁脸、锁声或锁定首尾帧。明确写出参考图的用途、人物特征、每句说话人、对白和时间。脚本关闭提示词增强，保留分镜安排。

## 参数和素材要求

- [MAGI-2 模型指南](https://sand.ai/resource/magi-2-prompt-guide/)支持 4–30 整秒、1080p。本脚本默认 12 秒、16:9，可选 21:9、16:9、4:3、1:1、3:4、9:16 或 `adaptive`。提示词以[原生 v2 字段上限](https://platform.sand.ai/docs/create-generation/)为准，转写后至多 15,000 个 Unicode 码点。
- [素材限制](https://platform.sand.ai/docs/upload-asset/)包括最多 10 张图，每张小于 30 MB。音频最多 5 段，WAV 或 MP3，每段 2–30 秒、至多 15 MB，合计不超过 30 秒。脚本只检查数量和地址，不下载预检。HTTPS 地址应允许匿名直接下载，无需 Cookie 或自定义请求头，签名有效期需覆盖平台取件。
- 仅用获授权的影像和音色。默认生成有声视频。`--no-audio` 关闭输出音轨，仍会把指定的声音素材交给平台。要完全不发送音频，用纯文本版或自行去掉音频参数及对应文字引用。
- 此脚本支持纯文本、图片和音频参考。原生 v2 不接受 `role`，首尾帧约束另见 [Sand AI 的 Ark 兼容接口](https://platform.sand.ai/docs/ark-generations/)。

## 付费提交、查单和下载

1. 先核对[官方实时定价](https://platform.sand.ai/docs/model-pricing/)和本段时长。在本地环境中配置 `SAND_API_KEY`。得到费用确认后，在上面核对过的预览命令末尾加一次 `--submit`。脚本只向 `https://api.sand.ai/v2/generations` 提交一次，保留返回的 `task_id` 字符串。
2. 用实际 ID 替换下方示例。每次命令只查询一次。排队或处理中不会创建下载文件。同一任务建议间隔至少 10 秒再查。

```sh
python scripts/magi_video.py --task-id 123456789
python scripts/magi_video.py --task-id 123456789 --download build/rain/part-01/out.mp4
```

3. [查询接口](https://platform.sand.ai/docs/get-generation/)返回 `succeeded` 且有链接时才下载。下载请求不带平台密钥，不跟随重定向，不覆盖已有文件。链接约 60 分钟有效，过期可按 ID 重新查询。退出码 0 表示本次调用正常，仍需看 `status` 和 `saved` 判断是否已保存。任务失败或取消返回 1，参数、网络或文件错误返回 2。
4. **创建超时或响应丢失时不要直接重发**。官方创建接口不保证幂等。[错误信息](https://platform.sand.ai/docs/errors/)带 `details.generation_id` 时脚本会提示查询该 ID，未拿到 ID 时先到平台核对记录。
