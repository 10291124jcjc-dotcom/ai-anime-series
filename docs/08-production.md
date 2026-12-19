# 多段短剧怎么生成和合成

## 《念念》完整样片

https://github.com/user-attachments/assets/e5a676d8-4351-4d53-bd03-b03cda3ba8f8

[下载《念念》原始 MP4，64.4 MB](https://github.com/10291124jcjc-dotcom/ai-anime-series/raw/refs/heads/main/assets/niannian.mp4)　·　[回首页对比无对白喜剧《抢煎饼》](../README.md)

打开播放器声音，可以听到五段视频各自生成的普通话对白和环境声。成片沿用模型原声，未追加统一配音。

## 五段如何衔接

一部多人对白动画用 4 位原创角色、5 张空景、2 张关键道具、5 张分镜板和 4 份角色声线。Renoise MCP 上选择 Seedance 2.5 Flash，横屏 16∶9、480p。计划 130 秒、58 镜、47 句。原声拼接版长约 130.4 秒。下表按计划切点标出时间，实际接缝有少量偏差。[《雨里那把伞》](../examples/rain-stop/preview.md) 是供改写练习的另一份原创剧本。

| 段与起点 | 叙事作用 | 秒 | 镜头格数 | 实际参考图数（含本段宫格） | 声音参考数 |
|---|---|---:|---:|---:|---:|
| 1 · 00:00 | 意外重遇，建立关系 | 30 | 12 | 6 | 2 |
| 2 · 00:30 | 通过对话埋下误读 | 20 | 9 | 6 | 2 |
| 3 · 00:50 | 新角色改变局面 | 28 | 12 | 8 | 2 |
| 4 · 01:18 | 多人交锋与揭晓 | 30 | 16 | 10 | 4 |
| 5 · 01:48 | 用回忆收尾 | 22 | 9 | 8 | 2 |

长段适合让演员把一段话演完。第 4 段引用最多，分配时先算分镜板占的一张，再加实际使用的人物、地点和物件。每个任务拥有独立的图号、音号。不要把所有设定页塞进所有任务。镜头密集时原声可能吞字、重复、抢拍。先听原声版，决定哪些句子值得修。

## 本地先跑一遍

```sh
python scripts/drama.py examples/rain-stop/story.json --out build/rain --max-images 10 --max-audio 5
python scripts/drama.py examples/rain-stop/story.json --out build/silent --external-voice
```

**三种声音方式**　默认绑定各人参考音频。没有干声又想听模型原声时加 `--no-samples`，保留台词和语气，跨段音色可能漂移。要独立配音时用 `--external-voice`，对白只进入时间表，提交时也关闭平台原生音轨（若支持）。

**首帧模式**　无需提交整段参考表，省略 `--max-images`。例如按 `build/silent/part-01/frame-01.txt` 画一张首帧，再预览下方命令。示例的第一镜规划为 2.4 秒，实际生成的 6 秒需审片裁切。只剪到动作完成之处，再调整下一镜起点和台词。

```sh
python scripts/direct_video.py minimax --model MiniMax-Hailuo-2.3 --prompt-file build/silent/part-01/motion-01.txt --seconds 6 --resolution 768p --first-frame https://example.org/first.png
```

| 产物 | 如何使用 |
|---|---|
| `timeline.md / manifest.json / report.txt` | 看每段全片起点、镜头切点、口型、语速风险及素材数 |
| `sheets/*.txt` | 每位角色、地点和关键物件各一份绘图说明 |
| `part-01/board.txt` | 仅给绘图工具，先附本段设定再生成宫格 |
| `part-01/refs.json` | 有序的实际引用清单。图号与音号分别从 1 开始。第一张图是本段分镜 |
| `video.txt / ordered.txt / plain.txt` | 同一剧本的编号引用、自然语言次序、纯文字版本 |
| `frame-NN.txt / motion-NN.txt` | 仅支持首帧时，先画单幅图再出相应动作。长度比目标镜头长时在动作结束后裁掉余量 |
| `ids.template.json` | 复制一份到私有目录，填 MCP 整数 ID，或另存为 URL 映射供直连接口使用 |
| `cues.json` | 实际要念的台词、整片绝对时间、角色和表演。无声版也保留 |

## 路线一　Renoise MCP

使用有该连接器的宿主。下面针对原创剧本。操作时读取实际工具定义，有差异时以当前服务为准。

1. `get_account` 查账号额度，`skills` 查看入口，`load_skill` 读 `director` 和 `model-routing` 对应视频说明，`list_models` 核对具体模型。确认参考音频、图数、秒数、画幅、像素和可用性。已有生成任务先查号。
2. 使用 `search_media` 查已有素材，或通过宿主支持的 `upload_files` 等流程将选定图和已授权的干声变成可用素材。只上传必要文件。记录每份返回的 materialId。声音用无背景音乐、单人、语气自然的短样本。没有授权音源就用系统音色预制干声，或走独立配音。
3. 将模板复制成 `build/ids.local.json`，填入每张宫格、每个角色、场景、道具和声音的整数 ID。示例中的 `zhi` 是定妆图，`voice.zhi` 是她的声音，`board.01` 是第一段宫格。下面的模型别名仅适用于此连接器，使用前核实。命令只生成本地任务文件。

```sh
python scripts/drama.py examples/rain-stop/story.json --out build/bound --materials build/ids.local.json --model seedance-2.5-flash-cn --resolution 480p --max-images 10 --max-audio 5
```

4. 读 `build/bound/renoise.json`。检查第一镜已明确写出 `@material:数字`，每个镜头的场景、人物、道具、声音与同一任务的 `references` 匹配。只听到画外音的角色不额外挂角色图。每批最多 10 个任务，超出后按数字后缀分文件。将同一批 `tasks` 交给 `estimate_cost`，给用户展示实际提示词、费用和余额，明确确认后才 `create_tasks`。有多批时先算总额，逐批核对。
5. 保存任务号，用 `wait_tasks` 取状态，成功后 `download_results`，按剧本段号命名，切勿按返回先后排列。失败先区分服务报错、额度、输入素材和内容问题。任何可能再次收费的重试先核实授权。

## 路线二　不用 MCP

各模型走本平台接口。新建有访问权限的临时 HTTPS 素材地址，或使用平台本身支持的素材引用。不要把别人平台的素材 ID、账号密钥或个人录音填入公开仓库。将 `ids.template.json` 复制到 `build/urls.local.json`，把每个值换成这一平台能读取的地址。正式发送前核实数据使用范围。

| 需求 | 组合 |
|---|---|
| 按整段拍，使用多张图和多个音色 | [方舟 Seedance](11-direct-api.md) 或 [MAGI-2](12-magi.md)，按本段引用表送入，不沿用 MCP 模型别名、余额或分辨率 |
| 只有一张首帧，用不同镜长 | [MiniMax 海螺](11-direct-api.md) 做单镜，后期切到目标秒数。不能用整张宫格作为首帧 |
| 需要在模型间挑选 | [OpenRouter](10-openrouter.md) 查实时目录，按具体模式选择参考图、首尾帧或纯文字。音色统一优先外配 |
| 没有视频 API 密钥 | 用网页手工选素材，粘贴对应版本的提示词。自己录音即可完成[外配](09-voice.md) |

本仓库的生成命令默认预览。确认可用模型、授权、价格和参数后再显式提交。查询任务沿用最初区域、账号和任务号。终端里的临时链接与任务回执也属于私有信息。

## 原声优先的验收顺序

1. 逐段核对第一帧是否误露宫格、是否换脸、多手、道具失踪、说话人串位。对照 `timeline.md` 逐句听首尾。对每个切点前后约半秒单独复看，核对视线、手势、声音是否连续。
2. 同编码的源片按顺序直拼，保持原有音画。若复制模式报不兼容，先检查素材，确需统一分辨率、30 帧和音轨时才用旧版 `concat` 转码到新的文件名。无损直拼并不修复原本的漂移。
3. 用户只要原声时，到此交付。若另配音，先按最终视频流实际时长校正 `duration` 和每段起点，逐句听、看口型再微调。模型规划的 130 秒与实际 130.37 秒已有差异，不能把整份时间表一律拉长。
4. 保留原声文件。独立配音会替换全部音轨。需要保留环境声时使用独立的干净底轨，在剪辑软件中另混。只补一句前先确认有可拆的对白和背景分轨。

```sh
python scripts/compile.py copy raw.mp4 01.mp4 02.mp4 03.mp4 04.mp4 05.mp4
ffprobe -v error -select_streams v:0 -show_entries stream=width,height,duration -of json raw.mp4
```

换轨、字幕和未录音句子的检查方法见 [声音制作](09-voice.md)。
