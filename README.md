# Short Film Editing · 剧情短片剪辑与精修

一个从实拍短片多轮返修中整理出来的中文 Codex Skill。适合处理有演员、有同期声、有前后版本的微电影和剧情短片。

**“这里卡了一下”**，可能是镜头末尾多了一帧，也可能是剪口误时把房间声一起切没了。这个 Skill 会先分开查画面和声音，再决定改哪一处。

[阅读 Skill](skills/short-film-editing/SKILL.md) · [剪辑手册](skills/short-film-editing/references/editing.md) · [对白与配乐](skills/short-film-editing/references/sound.md) · [逐帧诊断](skills/short-film-editing/references/finishing.md) · [工具说明](skills/short-film-editing/references/tools.md)

## 拿一场戏试试

```text
用 $short-film-editing 精修这场对话。只用 approved 里的原片。
03:54 像卡了一下，05:01 我不知道该看谁。
保留现有结尾，让音乐在道歉前退下去。先给我带上下文的对照预览。
```

| 反馈 | 剪辑判断 | 怎么验收 |
| --- | --- | --- |
| 开头生硬，结尾像摆拍 | 用同一件物品前后的动作交代人物选择，试声音先入 | 关掉字幕，能否看懂发生了什么变化 |
| 两人对话像轮流念词 | 找到听者真正接住信息的一拍，再分别切画面和声音 | 看嘴型、视线、换气和尾音 |
| 画面没有主体 | 关键句回到说话者，反打留给有独立动作的听众 | 把画面缩小，第一眼看向谁 |
| 想要更有设计感的转场 | 用遮挡、方向、明暗、声桥或有信息差的短分屏 | 逐帧看边缘，再连看下一个表情 |
| 放大后糊、插帧后变形 | 回到原片重裁，按镜头处理运动，保护脸、镜框和文字 | 同一时间同一比例对比，检查动作中的闪烁 |
| 想换配乐 | 按犹豫、决定、承担和结果写音乐进退表 | 单听人声，再听混音，确认关键句和现实声清楚 |

## 安装

把 [skills/short-film-editing](skills/short-film-editing) 整个目录放到 Codex 的 skills 目录中。如果设置了 `CODEX_HOME`，使用其下的 `skills`。保留 `SKILL.md`、`agents`、`references` 和 `scripts` 的相对位置。也可以下载 [独立安装包](https://github.com/sunandsuns/short-film-editing/releases/latest)，解压到同一位置。若已安装旧版，先核对本地修改。

在全新位置安装时可用以下命令。

**Windows PowerShell**

```powershell
git clone https://github.com/sunandsuns/short-film-editing.git
$homeDir = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME ".codex" }
$dest = Join-Path $homeDir "skills/short-film-editing"
if (Test-Path -LiteralPath $dest) { throw "Skill already exists" }
New-Item -ItemType Directory -Force -Path (Split-Path $dest) | Out-Null
Copy-Item -LiteralPath "./short-film-editing/skills/short-film-editing" -Destination $dest -Recurse
```

**macOS / Linux**

```sh
git clone https://github.com/sunandsuns/short-film-editing.git
dest="${CODEX_HOME:-$HOME/.codex}/skills"
mkdir -p "$dest"
test ! -e "$dest/short-film-editing" && cp -R short-film-editing/skills/short-film-editing "$dest/"
```

在新会话里输入 `$short-film-editing`。仅阅读手册、拆解参考片或规划补拍不需要安装 Python 依赖。

## 三个本地工具

从仓库根目录执行。使用 Python 3.10+，建议在虚拟环境中安装。FFmpeg 可从系统 PATH 或 imageio-ffmpeg 获取。命令中的素材和输出路径请换成自己的。

```sh
python -m pip install -r skills/short-film-editing/requirements.txt
python skills/short-film-editing/scripts/sources.py freeze approved inventory.json
python skills/short-film-editing/scripts/sources.py verify approved inventory.json
python skills/short-film-editing/scripts/cutcheck.py master.mp4 --at 03:54 --at 05:01 --decode --out check-v1
python skills/short-film-editing/scripts/review_reel.py master.mp4 --range 03:47-04:00 --range 04:55-05:09 --fps 48 --out review-v1
```

- **sources** 用 SHA-256 识别新增、缺失和被替换的同名原片。
- **cutcheck** 生成带源时间的灰度图和逐帧 JSON，标记低运动、异常时间步长与低音量区间。加 `--decode` 另跑完整解码。
- **review_reel** 输出带时间映射的 H.264 预览。上例中两个重点分别在预览的 00:07 和 00:19。

这些脚本在本地处理媒体。抽帧、预览和素材清单仍可能包含隐私，请留在私有工作区。技术标记需要人工回看，不能自动判定笑场、表演是否可信或转场是否自然。实际重剪、混音、光流补帧和超分依赖运行环境里的剪辑工具或模型。仓库不附带影片、真实聊天、音乐录音、权重或远程上传服务。

## 测试与许可

```sh
python -m unittest discover -s tests -v
```

测试使用 FFmpeg 当场生成测试图案与音频，包含有意插入的停帧、静音和无声竖片。无需下载示例视频。

代码与文档使用 [MIT License](LICENSE)。外部软件、模型和使用者提供的素材各自遵循原许可。
