"""Built-in SKILL.md template bundled with mlx-vlm-kit.

Each installed agent receives a clean, self-contained SKILL.md inside its own
skills directory (`<skills_dir>/mlx-vlm-kit/SKILL.md`), optionally annotated
with agent-specific CLI hints so Claude Code, Codex CLI, Antigravity, Cursor,
Gemini CLI, Hermes, etc. invoke `vlm` idiomatically.
"""
from __future__ import annotations

from typing import Optional

SKILL_NAME = "mlx-vlm-kit"
SKILL_ALIASES = ("mlx-vlm-kit", "mlx-vision")

_AGENT_HINTS: dict[str, str] = {
    "claude": (
        "### Claude Code 使用提示\n"
        "- 直接通过 Bash 工具运行 `vlm ... --json`，拿到结构化文本后继续判断，避免把大图原样塞进上下文。\n"
        "- 做前端改版验收时，优先串联 `vlm ui-review <截图...> --fast --zoom 0 --json`。\n"
    ),
    "codex": (
        "### Codex CLI 使用提示\n"
        "- 在非交互 shell 中统一加 `--json` 并检查退出码（`ui-review --fail-on-issues` 发现缺陷返回 `1`）。\n"
        "- 批量验收多张截图时一次传入多个路径，同进程复用 2.9 GB 模型权重，提速 3–4 倍。\n"
    ),
    "antigravity": (
        "### Antigravity 使用提示\n"
        "- 需要批量审图、OCR 或 UI 回归检查时，优先用 `run_command` 跑 `vlm ... --json` 返回纯文本结论，避免在长会话直接读多张大图触发缓存失效。\n"
    ),
    "cursor": (
        "### Cursor 使用提示\n"
        "- 在 Agent 终端运行 `vlm ui-review <shot.png> --fast --zoom 0 --json`，快速定位文字裁切、按钮不齐和对比度问题。\n"
    ),
    "gemini": (
        "### Gemini CLI 使用提示\n"
        "- 离线隐私图片或高频批量看图优先走本地 `vlm`（零 API 费用、图片不出机）。\n"
    ),
    "opencode": (
        "### OpenCode 使用提示\n"
        "- 管道友好：默认 stdout 输出结论，耗时走 stderr，`--json` 可直接接 `jq`。\n"
    ),
    "dsh": (
        "### DeepSeek Harness 使用提示\n"
        "- 配合终端工具调用 `vlm ask <img.png> --q \"...\" --json` 补齐本地离线视觉能力。\n"
    ),
    "magpie": (
        "### Magpie 使用提示\n"
        "- 可在工作流中作为零成本本地看图节点调用，`vlm ui-review --fail-on-issues --json` 直接做门禁。\n"
    ),
    "hermes": (
        "### Hermes 使用提示\n"
        "- 多 Profile 共享同一份本地模型缓存（`~/.cache/mlx-vlm-kit/`），不会重复下载权重。\n"
    ),
}


def render_skill_markdown(agent_id: Optional[str] = None, agent_name: Optional[str] = None) -> str:
    """Render the SKILL.md content for an AI agent."""
    hint = _AGENT_HINTS.get(agent_id or "", "")
    if hint:
        hint = f"\n{hint}"
    target_note = f"（已为 {agent_name} 接入）" if agent_name else ""

    return f"""---
name: {SKILL_NAME}
description: Mac 本地离线看图与 UI 截图审查引擎（Qwen3-VL-4B · Apple Silicon MLX）。零 API 费用、图片不出机。用于描述图片、回答截图问题、批量音乐封面质检、UI 截图视觉缺陷审查（支持 --fast 多图同进程批处理）以及反推出图 prompt。触发词：看图、审图、UI 截图检查、封面质检、反推 prompt、vlm、mlx-vlm-kit。
---

# mlx-vlm-kit{target_note}

本机已安装 `vlm` CLI（Apple Silicon MLX 原生运行 `Qwen3-VL-4B-Instruct-4bit`，图片不出机、零调用成本）。

## 常用命令

```bash
# 1. 描述图片主体与色调
vlm describe <image> --json

# 2. 对图片提出任意问题（报错截图、图表读数、内容判断）
vlm ask <screenshot.png> --q "这个报错的原因是什么？" --json

# 3. UI 截图视觉审查（快速单轮 + 多图同进程复用模型，推荐给 CI / 改版自查）
vlm ui-review light.png dark.png --fast --zoom 0 --fail-on-issues --json

# 4. 严格 UI 截图审查（放大 6 倍 + 两轮复核，适合终验单张细查）
vlm ui-review shot.png --context "设置页操作区" --criteria "按钮对齐且无文字截断" --fail-on-issues --json

# 5. 封面质检（支持目录批量递归）
vlm cover-check <cover_or_dir> --batch --json

# 6. 从参考图反推出图 prompt（en / zh）
vlm reverse-prompt <ref.jpg> --lang en --json
```

## 输出与退出码约定

- `--json` 输出严格 JSON，可直接被脚本或 Agent 解析；非 JSON 模式下耗时打印在 `stderr`。
- `vlm ui-review` 返回三态：`PASS` / `ISSUES_FOUND` / `NOT_DETERMINED`。
  - 传入 `--fail-on-issues` 时，仅 `PASS` 返回退出码 `0`，发现问题返回 `1`，无法判定返回 `2`。
- 图片格式按文件内容识别（JPEG / PNG / WebP），无后缀截图文件可直接传入。
- 模型权重默认缓存在 `~/.cache/mlx-vlm-kit/models/qwen3-vl-4b-4bit`（可通过 `MLX_VLM_MODEL_DIR` 覆盖）。
{hint}"""
