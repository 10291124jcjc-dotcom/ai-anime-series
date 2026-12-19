# AI 动画短剧 · AI Anime Series

从一句故事开始，写剧本、定角色、画分镜，再生成动画。先看同一个 Skill 做出的两种短片。

<table>
<tr>
<td width="50%" valign="top">

**有对白的爱情短剧《念念》**

2 分 10 秒　·　四个角色　·　五段原声直拼

https://github.com/user-attachments/assets/e5a676d8-4351-4d53-bd03-b03cda3ba8f8

他又带着玫瑰来看念念了。她笑他爱哭，他却一句也听不见。

[单独播放](https://github.com/user-attachments/assets/e5a676d8-4351-4d53-bd03-b03cda3ba8f8)　·　[看五段怎么接](docs/08-production.md)

</td>
<td width="50%" valign="top">

**无对白的动物喜剧《抢煎饼》**

30 秒　·　九格分镜　·　一次生成

https://github.com/user-attachments/assets/3e79e4f6-5893-4660-870c-5d18d0f3dc05

一群鸽子抢走了煎饼。白仓鼠汤圆和腊肠狗油条，一个滚成球，一个拉成弹弓。

[单独播放](https://github.com/user-attachments/assets/3e79e4f6-5893-4660-870c-5d18d0f3dc05)　·　[看九宫格分镜](examples/tangyuan-youtiao/ep01/故事板.jpg)

</td>
</tr>
</table>

播放《念念》时，点播放器的小喇叭打开声音。两部都是完整样片，均为 480p。

[安装 Skill](#安装)　·　[写剧本和逐镜提示词](examples/rain-stop/preview.md)　·　[本地配音](docs/09-voice.md)　·　[Skill 入口](SKILL.md)　·　[English](#english)

---

## 中文

### 安装

可以沿用同一批原创角色拍下一集，也可以替换演员、地点和剧本。已有定稿时，直接从出图、分镜、配音或拼接环节开始。

在终端中按使用的工具选择一条命令。已安装过的用户先保留自定义内容，再在旧目录运行 `git pull --ff-only`。

```sh
git clone https://github.com/10291124jcjc-dotcom/ai-anime-series.git ~/.codex/skills/ai-anime-series
git clone https://github.com/10291124jcjc-dotcom/ai-anime-series.git ~/.claude/skills/ai-anime-series
```

在 Windows PowerShell 中，第二个参数使用 `"$HOME/.codex/skills/ai-anime-series"` 或 `"$HOME/.claude/skills/ai-anime-series"`。重开会话后，用自己的话提出需求。例如：

> 用 ai-anime-series 给我做一集雨夜修伞铺的动画。修伞师和公交司机，两人各有独立音色。先给三个结尾，选一个写成 24 秒的两段剧本。生成三视图、场景、道具和宫格，逐镜标出引用与台词。先停在分镜审核。

> 沿用上一集的人物和声音。下一集讲一个孩子归还了一把店里从来没有的伞。换剧情，保留修伞铺。先给我镜头表和试读时间，不要生成视频。

### 先试一个有对白的故事

在仓库根目录用 Python 3.9+ 运行，以下命令无需 API 密钥，也不调用生图或视频服务。第二条只检查哪些句子还缺录音。

```sh
python scripts/drama.py examples/rain-stop/story.json --out build/rain
python scripts/dub.py build/rain/cues.json
```

打开 `build/rain/timeline.md` 检查两段、八镜、五句对白。第一句讲到一半就切到伞骨特写，画外音继续。每一段有自己的一张宫格，图片、道具和声音根据本段需要编号。`--out` 选空目录，避免覆盖改过的文件。

| 想解决的问题 | 从哪里开始 |
|---|---|
| 只有一个点子，怎样避免从头到尾都靠旁白 | [开拍单](templates/drama-brief.md) · [写剧本与续集](docs/06-writing.md) · [可修改的完整示例](examples/rain-stop/story.json) |
| 人物换脸、反打穿帮、宫格数不对 | [ImageGen 角色三视图、表情、空景、道具与分镜设计](docs/07-storyboard.md) |
| 如何给眼前的这一镜指定角色、地点、道具与音色 | [Renoise MCP 与分段制作](docs/08-production.md) |
| 只有自己的录音或想用 MiniMax TTS | [逐句配音、时间校正、WAV、SRT、MP4](docs/09-voice.md) |
| 已经有几段，先看模型原声 | `python scripts/compile.py copy raw.mp4 01.mp4 02.mp4`，兼容的 MP4 直接拼接 |

绘图提示词可以交给 ImageGen 等工具，视频任选下面一种接法。原生对白好用就保留。没有声音样本时用 `--no-samples` 保留台词与语气。声线要求严格时用 `--external-voice` 让画面留出口型，再按每个角色固定的音色或自己的录音配音。换轨会同时移除原来混在一起的音乐和环境声，保留原声文件。

### 视频服务任选其一

| 方式 | 环境变量或条件 | 上手 |
|---|---|---|
| Renoise MCP | 已连接的宿主、可用素材 ID | [上传、核价、批量任务与原声直拼](docs/08-production.md) |
| Seedance，火山方舟 | `ARK_API_KEY` | [编号多图、多声音参考或单镜首帧](docs/11-direct-api.md) |
| MiniMax 海螺 | `MINIMAX_API_KEY` | [单镜文生或首帧生成](docs/11-direct-api.md) · [同平台独立配音](docs/09-voice.md) |
| MAGI-2，Sand AI | `SAND_API_KEY` | [原生 v2 有序图像和音频](docs/12-magi.md) |
| OpenRouter | `OPENROUTER_API_KEY` | [实时选型、参数预检和下载](docs/10-openrouter.md)，包括 Seedance、Gemini Omni、Veo、Runway 等，按实时目录为准 |

所有视频脚本默认仅预览，`--submit` 会创建计费任务。MiniMax 语音要求同时传 `--generate-missing --allow-paid`。素材、密钥和任务回执请留在私有目录。直连接口已做离线请求测试，具体模型权限和出片效果请用自己的账户先试一镜。图像处理脚本需 Pillow，媒体检查、配音和合成需 FFmpeg 与 ffprobe。运行 `python -m unittest discover -s tests` 自检。

### 原有无对白单元剧

[即梦单元剧操作步骤](docs/legacy-comedy.md) · [《抢煎饼》原始 MP4](assets/demo.mp4) · 原来的 `series.json` 与 `episode.json` 仍然适用。

**汤圆和油条**：一只圆滚滚的白仓鼠，一条超长的腊肠狗，在公园里跟鸽子帮抢一块煎饼。油条把身子拉长当桥、拉成弹弓，汤圆缩成球当保龄球撞进鸽群，抢回来一看，煎饼只剩一个圈。30 秒，没有一句台词，一次生成。

这部样片用即梦 Seedance 2.5 生成。先固定几位原创角色，以后每集说一句主题就能继续写。

- **Claude Skill**：装进 [Claude Code](https://claude.com/claude-code) 后说「出一集汤圆和油条抢冰淇淋」，它写剧本、出提示词、检查成片
- **提示词自动拼**：出场角色几个、@图 编号就排几个；时长多长、宫格就几格；秒数自动对齐
- **真实用过的例子**：角色设定、故事板、视频提示词、成片
- **脚本**：拼宫格、抽帧检查、1 分钟两段拼接、换掉某一段、拼合集

### 做法：故事板直出

| | 是什么 | 在哪做 |
| --- | --- | --- |
| ① 角色设定图 | 每个角色一张：三视图 + 表情 + 动作 + 剪影 | 即梦画布 · 图片生成 |
| ② 宫格故事板 | 一张黑白素描分镜，30 秒 9 格 | 即梦画布 · 图片生成（框选设定图） |
| ③ 视频 | 设定图 + 故事板 + 按秒写的镜头和音效，一次出 30 秒 | 即梦画布 · Seedance 2.5 全能参考 |

| 汤圆 | 油条 | 故事板 |
| --- | --- | --- |
| ![](examples/tangyuan-youtiao/refs/汤圆.jpg) | ![](examples/tangyuan-youtiao/refs/油条.jpg) | ![](examples/tangyuan-youtiao/ep01/故事板.jpg) |

成片抽帧：

![](assets/ep01-frames.jpg)

提示词：[`examples/tangyuan-youtiao/ep01/prompts/`](examples/tangyuan-youtiao/ep01/prompts/) · 设定：[`series.json`](examples/tangyuan-youtiao/series.json) · 镜头表：[`episode.json`](examples/tangyuan-youtiao/ep01/episode.json)

### 流程

| 步骤 | 做什么 | 谁来做 | 文档 |
|---|---|---|---|
| 1 | 立 IP：剪影差别大、每人一个招牌能力，出设定图 | Claude 写，你在即梦出图 | [01](docs/01-characters.md) |
| 2 | 写一集：开场 → 冲突 → 反转 → 反击 → 结尾笑点，先出镜头表 | Claude 写，你确认 | [02](docs/02-script.md) |
| 3 | 拼提示词：@图 编号、宫格、秒数自动对齐 | 脚本 | [03](docs/03-prompts.md) |
| 4 | 即梦画布：框选节点出故事板，再出视频（先 480p） | 你 | [04](docs/04-jimeng-canvas.md) |
| 5 | 检查成片、改单个情节、记录已拍、拼合集 | 脚本 + Claude | [05](docs/05-pitfalls.md) |

### 时长

| 时长 | 宫格 | 每格平均 |
| --- | --- | --- |
| 15 秒 | 6 格（2 行 3 列） | 2.5 秒 |
| 30 秒（默认） | 9 格（3 行 3 列） | 3.3 秒 |
| 1 分钟 | 上下两段各 9 格，拼起来 | 3.3 秒 |

### 你需要

- 即梦会员（画布 + Seedance 2.5）；海外用 Dreamina，提示词通用
- 跑脚本：Python 3.9+、ffmpeg、`pip install pillow`

### 单元剧示例指令

> 我想做一个 AI 动画号，主角是一只胖猫和一只瘦老鼠，在菜市场

### 只用脚本

旧版 `setup_check.py` 复制的是字段模板，先补齐角色和全部镜头，再跑 `make_prompts.py`。想直接跑通时，请使用 [汤圆和油条的完整样例](examples/tangyuan-youtiao/) 的副本。

```bash
python scripts/setup_check.py my-series ep01            # 检查环境、建文件夹、复制模板
python scripts/make_prompts.py my-series sheets         # 角色 / 场景设定图提示词
python scripts/make_prompts.py my-series ep01           # 故事板 + 视频提示词
python scripts/make_prompts.py my-series ep01 panel 6   # 只重出故事板第 6 格
python scripts/make_prompts.py my-series ep01 patch 5-6 # 只补拍第 5–6 格
python scripts/review_clip.py my-series ep01            # 抽帧检查即梦生成的视频
python scripts/grid.py grid 故事板.png 01.png 02.png ...  # 单格拼回宫格
python scripts/compile.py concat 合集.mp4 ep01.mp4 ep02.mp4 --titles "第1集" "第2集"
```

### 注意

- 只做原创角色：不用真人，不照搬现有动漫或别人账号的角色
- 参考别人的号只学套路，不搬角色、不搬画面
- 配乐用即梦生成的，或者你自己有版权的
- 发布时标注 AI 生成

### 许可与作者

`scripts/` 内代码采用 MIT，文档、示例及其他内容采用 CC BY-NC 4.0，详见 [LICENSE](LICENSE)。

硅基废话（X：[@DDJCXX](https://x.com/DDJCXX)）。做出来的视频欢迎 @ 我。

其他项目：[古人说唱 Battle](https://github.com/10291124jcjc-dotcom/ancient-rap-battle) · [埃及艳后的现代日常](https://github.com/10291124jcjc-dotcom/cleopatra-modern-life)

---

## English

Watch both full films above. [Niannian](https://github.com/user-attachments/assets/e5a676d8-4351-4d53-bd03-b03cda3ba8f8) is a 130-second romantic drama with four characters and five joined clips. [The Pancake Chase](https://github.com/user-attachments/assets/3e79e4f6-5893-4660-870c-5d18d0f3dc05) is a 30-second silent comedy made in one generation. Unmute the first player for the original Mandarin dialogue.

For dialogue-driven series, start with the [two-part example](examples/rain-stop/preview.md). Run `python scripts/drama.py examples/rain-stop/story.json --out build/rain` locally to generate character and set briefs, panel prompts, ordered references, timed dialogue, and separate motion prompts. Use [Renoise MCP](docs/08-production.md), [Seedance or MiniMax](docs/11-direct-api.md), [MAGI-2](docs/12-magi.md), or [OpenRouter](docs/10-openrouter.md). [Dubbing](docs/09-voice.md) works with local recordings or optional MiniMax speech. Generation costs depend on the provider. The original silent comedy workflow follows.

**Tangyuan & Youtiao**: a round white hamster and an extra-long dachshund fight a pigeon gang over a pancake in the park. The dachshund stretches into a bridge and a slingshot, the hamster rolls into the pigeons like a bowling ball, and the pancake they win back is just a ring. 30 seconds, no dialogue, generated in one go.

This repo is the full workflow for a **recurring-character AI animated comedy series**: set up a few original characters once, then each episode starts from one sentence.

- **A Claude Skill**: install it in [Claude Code](https://claude.com/claude-code) and say "make an episode where Tangyuan and Youtiao steal an ice cream"
- **Prompts are assembled, not templated**: reference numbers follow who is in the episode, the grid follows the length, timings are checked
- **The real example**: character sheets, storyboard, prompts, final video
- **Scripts**: rebuild a storyboard grid, sample frames for review, join two halves of a 1-minute episode, swap out one segment, compile a season

**Method (storyboard-first)**: one design sheet per character → one black-and-white sketch storyboard grid (9 panels for 30 s) → Jimeng / Dreamina Seedance 2.5 omni-reference with the sheets + storyboard + a shot list timed to the second with sound cues. Make everything on the Jimeng canvas, render at 480p first.

**Install**

```bash
git clone https://github.com/10291124jcjc-dotcom/ai-anime-series.git ~/.claude/skills/ai-anime-series
```

**Rules**: original characters only (no real people, no existing cartoon or creator IP); generate or license your own music; label videos as AI-generated.

Code in `scripts/` is MIT; everything else is CC BY-NC 4.0. See [LICENSE](LICENSE).
