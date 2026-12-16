# mlx-vlm-kit

> [English](README.en.md) | 中文


<p align="center">
  <a href="https://github.com/webkubor/mlx-vlm-kit#-安装"><img src="https://img.shields.io/badge/pipx-install-2ea043?style=flat-square" alt="安装方式"></a>
  <a href="https://github.com/webkubor/mlx-vlm-kit/releases"><img src="https://img.shields.io/github/v/release/webkubor/mlx-vlm-kit?style=for-the-badge&color=coral" alt="版本"></a>
  <a href="https://github.com/webkubor/mlx-vlm-kit/releases/latest"><img src="https://img.shields.io/github/downloads/webkubor/mlx-vlm-kit/total?style=for-the-badge&color=orange" alt="下载"></a>
  <a href="https://github.com/webkubor/mlx-vlm-kit/blob/main/LICENSE"><img src="https://img.shields.io/github/license/webkubor/mlx-vlm-kit?style=for-the-badge&color=gold" alt="License"></a>
  <a href="https://github.com/webkubor/mlx-vlm-kit"><img src="https://img.shields.io/github/stars/webkubor/mlx-vlm-kit?style=for-the-badge&color=coral" alt="Stars"></a>
  <a href="https://github.com/webkubor/mlx-vlm-kit"><img src="https://img.shields.io/badge/Python-333333?style=for-the-badge" alt="技术栈"></a>
</p>

**Mac 本地看图理解引擎** —— 让你的 Mac 看懂图片、回答关于图片的任何问题。
Qwen3-VL-4B（Apple MLX 原生），免费、离线、可被任何项目调用。


## 为什么

| | 云端 VLM API | **mlx-vlm-kit（本地）** |
|---|---|---|
| 单次调用 | ¥0.01~0.05/张 | **¥0** |
| 月度成本 | 用量越大越贵 | **固定零成本** |
| 隐私 | 图片上传 | **不出机** |
| 调用方式 | 每家 SDK 不同 | **一个 CLI，所有项目 shell 调用** |

定位一句话：

> **mlx-vlm-kit = Mac 的「看图理解引擎」——任何项目、任何 agent，对任何图片提问。**

不只是「眼睛」——四层能力：

| 层 | 是什么 | 例子 |
|---|---|---|
| 👁 **看见** | 图片里有什么 | 截图读字、封面有无标题 |
| ⚖️ **判断** | 拿图片做评估 | 封面质检合不合格、缩略图够不够抓人 |
| 🔍 **挑刺** | UI 截图像素级审查 | 标题被截断、按钮不齐、间距失控 |
| 🔄 **反推** | 从图片倒推生成 prompt | 好封面 → 反推 → 出图模型复刻变体 |
| 💬 **问答** | `--ask` 任意问题 | 「这张图适合投小红书吗」 |

**不是什么**：不看视频（只吃静态图）、不生成图片（配合 [museav gen](https://github.com/webkubor/museav-cli) 出图）、不是专业 OCR 引擎。

## 安装

```bash
# pipx 装（推荐，隔离环境）
pipx install git+https://github.com/webkubor/mlx-vlm-kit.git

# 首次使用时自动下载模型（约 2.9 GB，一次性）
vlm describe any-image.jpg
```

要求：**macOS + Apple Silicon（M1+）**，Python 3.12+，16 GB 统一内存起步。

## 用法

```bash
# 打开交互式 TUI 启动台（自动探测本机 AI Agent + 专属配色卡片 + 一键接入 Skill）
vlm
vlm connect

# 非交互一键为所有已探测到的本机 Agent 写入 mlx-vlm-kit SKILL.md
vlm connect --all
vlm connect --agent claude,codex          # 仅接入指定 Agent
vlm connect --all --dry-run               # 预演目标路径，不写文件
vlm agents --json                         # 机器可读的 Agent 探测与接入状态

# 描述一张图
vlm describe cover.jpg

# 任意提问
vlm ask screenshot.png --q "这个报错是什么意思？"

# 音乐封面质检（voxflow 用）
vlm cover-check ~/Music/album/cover.jpg

# 批量质检（递归子目录）
vlm cover-check ~/out/待上传 --batch

# UI 截图审查（--fast 单轮 + 多图同进程复用权重，适合 CI / 改版自查）
vlm ui-review light.png dark.png --fast --zoom 0 --fail-on-issues --json

# 严格 UI 截图审查（放大 6 倍 + 两轮复核，适合终验单张细查）
vlm ui-review shot.png --context "设置页卡片操作区" --criteria "按钮尺寸必须一致" --fail-on-issues

# 反推出图 prompt（英文，直接喂出图模型）
vlm reverse-prompt great-cover.jpg --lang en
```

### AI Agent 自动探测与专属样式 TUI

运行 `vlm` 或 `vlm connect` 时（零额外依赖、Pure Python 24-bit TrueColor，启动 <30ms），会自动扫描本机已安装的 9 类 AI Agent（路径与配色与 `@webkubor/agent-kit` 保持一致），并在 TUI 中按各 Agent 专属主题配色、图标与 CLI 用法卡片展示：

- **Claude Code**（`#D97757` Warm Terracotta · `~/.claude/skills`）
- **Codex CLI**（`#10A37F` Emerald Terminal · `~/.codex/skills`）
- **Antigravity**（`#4285F4` Orbital Blue · `~/.gemini/antigravity/skills`）
- **Cursor**（Monolith Slate · `~/.cursor/skills`）
- **Gemini CLI**（Prism Sapphire · `~/.gemini/config/skills`）
- **OpenCode**（Crisp Cyan TTY · `~/.config/opencode/skills`）
- **DeepSeek Harness**（Cobalt Hex · `~/.dsh/skills`）
- **Magpie**（Violet Library · `~/.config/magpie/library/skills`）
- **Hermes**（Amber Multi-Profile · `~/.hermes/skills` 及 `~/.hermes/profiles/*/skills`）

交互快捷键：`↑/↓` 切换 Agent 专属样式预览、`Space` 勾选、`a` 全选已装、`Enter` 一键写入 `mlx-vlm-kit/SKILL.md`、`u` 卸载所选、`q` 退出。非 TTY 环境自动降级为静态着色面板。

输出默认给人看；`--json` 给程序调用（管道友好）：

```bash
vlm ask shot.png --q "几个人？" --json | jq -r .text
```

图片格式按**内容**识别，不依赖文件名扩展名——系统截图、聊天工具导出的无后缀文件直接用，不必先改名。

## ui-review 怎么判

`vlm ui-review` 输出三态：`PASS` / `ISSUES_FOUND` / `NOT_DETERMINED`，每条问题带「位置 + 图中证据 + 建议」，并有明确的范围边界：

- 只看**截图中可见**的问题：文字被裁切/遮挡/溢出、元素不齐、间距失控、对比度不足、层级混乱
- 不判断截图证明不了的事：交互能不能点、表单能不能提交、响应式断点、可访问性——这些在 `limits` 里如实列出
- 模型没按契约回答时返回 `NOT_DETERMINED`，**不会**把「看不懂」当成「没问题」

已知边界（诚实说）：4B 模型看整页截图会把图降采样，像素级小缺陷可能看不清。ui-review 的做法（实测调出来的，见 CHANGELOG）：

1. 先放大 6 倍；
2. **复核段打头**：用「是否存在裁切/遮挡/不齐」的复合提问查一遍——这问法在同一张缺陷图上 10/10 稳定召回，干净页零误报；发现即 ISSUES_FOUND，~30s 出结论；
3. 复核没发现就再查一遍，两轮都空才跑结构化描述补 summary/limits，然后 PASS（~80s，慢是设计代价：放行就该比报问题更费劲）。

实测能稳定抓到「标题被截断」「按钮大小不一」；但小模型偶尔多报存疑项，验收时把 `findings` 里的 evidence 当线索去核对，不要盲信。

## 被谁使用

| 项目 | 用法 |
|---|---|
| [voxflow](https://github.com/webkubor/voxflow) | 封面语义质检（原来只查尺寸，现在连内容一起查） |
| [reel-kit](https://github.com/webkubor/reel-kit) | 分镜帧理解、缩略图吸引力评估 |
| [voiceinput](https://github.com/webkubor/voiceinput) | 截图读字、界面理解（`visionkit` crate 桥接本 CLI） |

## 模型

- 默认：[mlx-community/Qwen3-VL-4B-Instruct-4bit](https://huggingface.co/mlx-community/Qwen3-VL-4B-Instruct-4bit)（2.9 GB）
- 位置：`~/.cache/mlx-vlm-kit/models/`（`MLX_VLM_MODEL_DIR` 可覆盖）
- 懒加载：首次调用才加载进统一内存；同进程内复用

实测（M3 Pro · 18GB）：加载 2-4s（热）、推理 6-28s/张（视输出长度）。

## LICENSE

MIT。模型权重另行遵循 [Qwen3-VL 的模型协议](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct)。
