"""Zero-dependency 24-bit TrueColor TUI & branded renderer for mlx-vlm-kit.

Features:
- Instant startup (<30ms, pure stdlib: termios/tty/unicodedata/shutil).
- Distinct per-agent brand styling (24-bit RGB foreground, tinted card surface,
  signature glyph, border accent, CLI chip, and agent-specific usage preview)
  for Claude Code, Codex CLI, Antigravity, Cursor, Gemini CLI, OpenCode,
  DeepSeek Harness, Magpie, and Hermes.
- Interactive keyboard launcher when running in a TTY (`↑/↓`/`j/k`, `Space`,
  `a`, `Enter`, `u`, `r`, `q`) with guaranteed terminal state restoration.
- Clean static ANSI (or NO_COLOR) summary when piped or `--no-tui`.
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import unicodedata
from typing import Optional

from . import __version__
from .agents import detect_local_agents, install_skill, model_cache_status, uninstall_skill
from .skill_template import SKILL_NAME

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
_RESET = "\x1b[0m"
_BOLD = "\x1b[1m"
_DIM = "\x1b[2m"


def _color_enabled(stream=None, force_color: Optional[bool] = None) -> bool:
    if force_color is not None:
        return force_color
    if os.environ.get("NO_COLOR") is not None:
        return False
    if os.environ.get("FORCE_COLOR"):
        return True
    target = stream or sys.stdout
    return bool(getattr(target, "isatty", lambda: False)())


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.lstrip("#")
    if len(cleaned) != 6:
        return (180, 180, 190)
    return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))


def fg(hex_color: str, enabled: bool = True) -> str:
    if not enabled:
        return ""
    r, g, b = hex_to_rgb(hex_color)
    return f"\x1b[38;2;{r};{g};{b}m"


def bg(hex_color: str, enabled: bool = True) -> str:
    if not enabled:
        return ""
    r, g, b = hex_to_rgb(hex_color)
    return f"\x1b[48;2;{r};{g};{b}m"


def style(
    text: str,
    *,
    color: Optional[str] = None,
    background: Optional[str] = None,
    bold: bool = False,
    dim: bool = False,
    enabled: bool = True,
) -> str:
    if not enabled:
        return text
    parts: list[str] = []
    if bold:
        parts.append(_BOLD)
    if dim:
        parts.append(_DIM)
    if color:
        parts.append(fg(color, True))
    if background:
        parts.append(bg(background, True))
    if not parts:
        return text
    return f"{''.join(parts)}{text}{_RESET}"


def visible_width(text: str) -> int:
    """Display cell width accounting for ANSI escapes and CJK wide chars."""
    plain = _ANSI_RE.sub("", text)
    width = 0
    for ch in plain:
        if unicodedata.combining(ch):
            continue
        ea = unicodedata.east_asian_width(ch)
        width += 2 if ea in ("W", "F") else 1
    return width


def truncate_visible(text: str, max_width: int) -> str:
    """Truncate plain text cleanly to fit `max_width` terminal cells."""
    if max_width <= 0:
        return ""
    if visible_width(text) <= max_width:
        return text
    out: list[str] = []
    used = 0
    limit = max(1, max_width - 1)
    for ch in text:
        w = 0 if unicodedata.combining(ch) else (2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1)
        if used + w > limit:
            break
        out.append(ch)
        used += w
    return "".join(out) + "…"


def pad_visible(text: str, target_width: int) -> str:
    w = visible_width(text)
    if w >= target_width:
        return text
    return text + (" " * (target_width - w))


def _shorten_path(path: str) -> str:
    home = str(os.path.expanduser("~"))
    if path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def render_agent_badge(agent: dict, *, color: bool = True, selected: bool = False) -> str:
    """Render an agent's distinct branded badge using its own TrueColor palette."""
    label = f"{agent['glyph']} {agent['name']}"
    if selected:
        return style(label, color=agent["color"], background=agent["surface_bg"], bold=True, enabled=color)
    return style(label, color=agent["color"], bold=True, enabled=color)


def render_agent_detail_card(agent: dict, width: int = 72, *, color: bool = True) -> list[str]:
    """Render a branded per-agent preview card in that agent's signature theme."""
    inner = max(44, width - 4)
    accent = agent["color"]
    surface = agent["surface_bg"]
    soft = agent["accent_fg"]
    border = agent["border_char"]

    top_title = f" {agent['glyph']} {agent['name']}  ·  {agent['style_tag']} "
    top_fill = max(0, inner + 1 - visible_width(top_title))
    top_bar = (
        style("╭─", color=accent, enabled=color)
        + style(top_title, color="#FFFFFF", background=surface, bold=True, enabled=color)
        + style("─" * top_fill + "╮", color=accent, enabled=color)
    )

    cli_status = (
        style(f"$ {agent['cli']}", color=accent, bold=True, enabled=color)
        + style(" (CLI 已就绪)", color="#34D399", enabled=color)
        if agent["cli_found"]
        else style(f"$ {agent['cli']}", color="#94A3B8", enabled=color)
        + style(" (目录探测)" if agent["installed"] else " (未安装)", color="#94A3B8", dim=True, enabled=color)
    )

    if agent["skill_installed"]:
        skill_state = style(f"● 已接入 {SKILL_NAME} Skill", color="#34D399", bold=True, enabled=color)
    elif agent["installed"]:
        skill_state = style("○ 已探测到 Agent，按 Enter 一键接入 Skill", color=soft, bold=True, enabled=color)
    else:
        skill_state = style("· 本机未检测到该 Agent（仍可勾选预装 Skill）", color="#94A3B8", dim=True, enabled=color)

    target_path = _shorten_path(os.path.join(agent["skills_dir"], SKILL_NAME, "SKILL.md"))
    if agent.get("profiles"):
        prof_names = ", ".join(p["name"] for p in agent["profiles"])
        target_path = f"{target_path} (+{len(agent['profiles'])} profiles: {prof_names})"

    def box_line(content: str, tinted: bool = False) -> str:
        vis = visible_width(content)
        pad = max(0, inner - vis)
        body = content + (" " * pad)
        if tinted and color:
            body = f"{bg(surface, True)}{body}{_RESET}"
        return (
            style(f"{border} ", color=accent, bold=True, enabled=color)
            + body
            + style(" │", color=accent, enabled=color)
        )

    lines = [
        top_bar,
        box_line(f"状态  {skill_state}    {cli_status}", tinted=True),
        box_line(
            style("目标  ", color="#94A3B8", enabled=color)
            + style(truncate_visible(target_path, inner - 6), color=soft, enabled=color)
        ),
        box_line(
            style("用法  ", color="#94A3B8", enabled=color)
            + style(truncate_visible(agent["cli_preview"], inner - 6), color="#F8FAFC", enabled=color)
        ),
        style("╰" + "─" * (inner + 2) + "╯", color=accent, enabled=color),
    ]
    return lines


def render_connect_results(result: dict, *, color: bool = True) -> str:
    """Render per-agent branded install/uninstall confirmation lines."""
    lines: list[str] = []
    actions = result.get("actions", [])
    if not actions and not result.get("unknown_agents"):
        lines.append(style("未匹配到可操作的本地 Agent。", color="#F59E0B", enabled=color))
        return "\n".join(lines)

    action_labels = {
        "installed": ("✓ 已接入", "#34D399"),
        "updated": ("↻ 已更新", "#38BDF8"),
        "dry_run": ("◌ 预演写入", "#F59E0B"),
        "removed": ("✕ 已卸载", "#FB7185"),
        "dry_run_remove": ("◌ 预演卸载", "#F59E0B"),
    }
    for item in actions:
        label, state_color = action_labels.get(item["action"], (item["action"], "#94A3B8"))
        badge = style(
            f" {item['glyph']} {item['agent_name']} ",
            color="#FFFFFF",
            background=item["color"],
            bold=True,
            enabled=color,
        )
        lines.append(
            f"  {badge}  "
            + style(label, color=state_color, bold=True, enabled=color)
            + "  "
            + style(_shorten_path(item["path"]), color="#94A3B8", enabled=color)
        )
    for bad in result.get("unknown_agents", []):
        lines.append(style(f"  ✗ 未知 Agent: {bad}", color="#FB7185", bold=True, enabled=color))
    return "\n".join(lines)


def render_dashboard_frame(
    agents: list[dict],
    model_info: dict,
    *,
    cursor: int = 0,
    checked: Optional[set[str]] = None,
    status_message: str = "",
    width: int = 76,
    color: bool = True,
    interactive: bool = False,
) -> str:
    """Render one complete frame of the branded mlx-vlm-kit launcher."""
    box_w = max(62, min(width, 96))
    inner = box_w - 4
    checked_ids = checked if checked is not None else set()

    installed_count = sum(1 for a in agents if a["installed"])
    connected_count = sum(1 for a in agents if a["skill_installed"])

    lines: list[str] = []

    # ── Top Branded Header ──
    title_chip = style(" ◉ mlx-vlm-kit ", color="#0F172A", background="#38BDF8", bold=True, enabled=color)
    ver_chip = style(f" v{__version__} ", color="#E2E8F0", background="#1E293B", bold=True, enabled=color)
    engine_chip = style("Apple Silicon · MLX Local Vision", color="#94A3B8", enabled=color)

    if model_info["ready"]:
        model_badge = style(
            f"● {model_info['model_name']} ({model_info['size_gb']:.1f} GB 就绪)",
            color="#34D399",
            bold=True,
            enabled=color,
        )
    else:
        model_badge = style(
            f"○ {model_info['model_name']} (首次看图自动下载 ~2.9 GB)",
            color="#F59E0B",
            enabled=color,
        )

    summary_badge = style(
        f"Agent 探测 {installed_count}/{len(agents)} · Skill 已接入 {connected_count}",
        color="#CBD5E1",
        enabled=color,
    )

    lines.append(style("╭" + "─" * (box_w - 2) + "╮", color="#38BDF8", enabled=color))
    hdr1 = f"{title_chip} {ver_chip}  {engine_chip}"
    lines.append(
        style("│ ", color="#38BDF8", enabled=color)
        + pad_visible(hdr1, inner)
        + style(" │", color="#38BDF8", enabled=color)
    )
    hdr2 = f"{model_badge}   {summary_badge}"
    lines.append(
        style("│ ", color="#38BDF8", enabled=color)
        + pad_visible(hdr2, inner)
        + style(" │", color="#38BDF8", enabled=color)
    )
    lines.append(style("╰" + "─" * (box_w - 2) + "╯", color="#38BDF8", enabled=color))
    lines.append("")

    # ── Per-Agent Branded Rows ──
    lines.append(
        style("  本地 AI Agent 探测与 Skill 自动接入", color="#F8FAFC", bold=True, enabled=color)
        + style("  （每个 Agent 按专属配色与 CLI 风格渲染）", color="#64748B", enabled=color)
    )

    for idx, agent in enumerate(agents):
        is_focus = interactive and idx == cursor
        is_checked = agent["id"] in checked_ids
        accent = agent["color"]
        surface = agent["surface_bg"]

        pointer = style("❯", color=accent, bold=True, enabled=color) if is_focus else " "
        if interactive:
            check_box = (
                style("[✓]", color=accent, bold=True, enabled=color)
                if is_checked
                else style("[ ]", color="#64748B", enabled=color)
            )
        else:
            check_box = style(agent["border_char"], color=accent, bold=True, enabled=color)

        badge = pad_visible(render_agent_badge(agent, color=color, selected=is_focus), 20)
        cli_chip = pad_visible(
            style(f"$ {agent['cli']}", color=agent["accent_fg"] if agent["installed"] else "#64748B", enabled=color),
            12,
        )

        if agent["skill_installed"]:
            state = style("✓ 已接入 Skill", color="#34D399", bold=True, enabled=color)
        elif agent["installed"]:
            state = style("○ 已探测 · 待接入", color=accent, bold=True, enabled=color)
        else:
            state = style("· 未检测到", color="#64748B", dim=True, enabled=color)

        style_hint = style(
            truncate_visible(agent["style_tag"], max(12, box_w - 58)),
            color="#94A3B8" if agent["installed"] else "#475569",
            dim=not agent["installed"],
            enabled=color,
        )

        row_body = f" {pointer} {check_box} {badge} {cli_chip} {pad_visible(state, 16)} {style_hint}"
        if is_focus and color:
            row_body = f"{bg(surface, True)}{pad_visible(row_body, box_w)}{_RESET}"
        lines.append(row_body)

    lines.append("")

    # ── Focused Agent Branded Card ──
    if agents:
        focus_idx = max(0, min(cursor, len(agents) - 1))
        if not interactive:
            # Non-interactive: spotlight the first detected agent (or Claude Code)
            installed_indices = [i for i, a in enumerate(agents) if a["installed"]]
            if installed_indices:
                focus_idx = installed_indices[0]
        lines.extend(render_agent_detail_card(agents[focus_idx], width=box_w, color=color))

    if status_message:
        lines.append("")
        lines.append("  " + status_message)

    lines.append("")
    if interactive:
        controls = (
            style("↑/↓", color="#38BDF8", bold=True, enabled=color) + " 切换样式  "
            + style("Space", color="#38BDF8", bold=True, enabled=color) + " 勾选  "
            + style("a", color="#38BDF8", bold=True, enabled=color) + " 全选已装  "
            + style("Enter", color="#34D399", bold=True, enabled=color) + " 一键接入 Skill  "
            + style("u", color="#FB7185", bold=True, enabled=color) + " 卸载所选  "
            + style("r", color="#F59E0B", bold=True, enabled=color) + " 重扫  "
            + style("q", color="#94A3B8", bold=True, enabled=color) + " 退出"
        )
        lines.append("  " + controls)
    else:
        lines.append(
            "  "
            + style("快捷命令：", color="#F8FAFC", bold=True, enabled=color)
            + style("vlm connect --all", color="#34D399", enabled=color)
            + style("  |  ", color="#475569", enabled=color)
            + style("vlm connect --agent claude,codex", color="#38BDF8", enabled=color)
            + style("  |  ", color="#475569", enabled=color)
            + style("vlm ui-review shot.png --fast", color="#F59E0B", enabled=color)
        )
    return "\n".join(lines)


def _read_key(fd: int) -> str:
    ch = os.read(fd, 1)
    if not ch:
        return "q"
    if ch == b"\x03":  # Ctrl+C
        return "q"
    if ch in (b"\r", b"\n"):
        return "enter"
    if ch == b" ":
        return "space"
    if ch == b"\x1b":
        # Check if an ANSI escape sequence follows (e.g., arrow keys)
        import select
        ready, _, _ = select.select([fd], [], [], 0.04)
        if not ready:
            return "esc"
        seq = os.read(fd, 2)
        if seq == b"[A":
            return "up"
        if seq == b"[B":
            return "down"
        return "esc"
    try:
        return ch.decode("utf-8", errors="ignore").lower()
    except Exception:
        return ""


def run_interactive_tui(
    *,
    home_dir: Optional[str] = None,
    model_dir: Optional[str] = None,
) -> int:
    """Launch the full-screen branded TUI if attached to a TTY, else static summary."""
    color = _color_enabled(sys.stdout)
    agents = detect_local_agents(home_dir=home_dir)
    model_info = model_cache_status(model_dir=model_dir)
    term_width = shutil.get_terminal_size((82, 24)).columns

    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(render_dashboard_frame(
            agents, model_info, width=term_width, color=color, interactive=False,
        ))
        return 0

    import termios
    import tty

    # Pre-select detected agents that haven't connected the skill yet (or all installed)
    checked = {a["id"] for a in agents if a["installed"] and not a["skill_installed"]}
    if not checked:
        checked = {a["id"] for a in agents if a["installed"]}
    installed_indices = [i for i, a in enumerate(agents) if a["installed"]]
    cursor = installed_indices[0] if installed_indices else 0
    status_message = ""

    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    last_actions: Optional[dict] = None

    try:
        tty.setraw(fd)
        # Enter alternate screen & hide cursor
        sys.stdout.write("\x1b[?1049h\x1b[?25l")
        sys.stdout.flush()

        while True:
            term_width = shutil.get_terminal_size((82, 24)).columns
            frame = render_dashboard_frame(
                agents,
                model_info,
                cursor=cursor,
                checked=checked,
                status_message=status_message,
                width=term_width,
                color=color,
                interactive=True,
            )
            # Clear & move cursor home, convert \n -> \r\n for raw mode
            sys.stdout.write("\x1b[2J\x1b[H" + frame.replace("\n", "\r\n"))
            sys.stdout.flush()

            key = _read_key(fd)
            if key in ("q", "esc"):
                break
            elif key in ("up", "k"):
                cursor = (cursor - 1) % len(agents)
            elif key in ("down", "j"):
                cursor = (cursor + 1) % len(agents)
            elif key == "space":
                aid = agents[cursor]["id"]
                if aid in checked:
                    checked.remove(aid)
                else:
                    checked.add(aid)
            elif key == "a":
                installed_ids = {a["id"] for a in agents if a["installed"]}
                if installed_ids and installed_ids.issubset(checked):
                    checked.clear()
                else:
                    checked = set(installed_ids)
            elif key == "r":
                agents = detect_local_agents(home_dir=home_dir)
                model_info = model_cache_status(model_dir=model_dir)
                status_message = style("↻ 已重新扫描本地 AI Agent 与模型缓存。", color="#38BDF8", enabled=color)
            elif key == "enter":
                targets = sorted(checked) if checked else [agents[cursor]["id"]]
                res = install_skill(targets, home_dir=home_dir)
                last_actions = res
                agents = detect_local_agents(home_dir=home_dir)
                count = len(res["actions"])
                status_message = style(
                    f"✓ 已为 {count} 个技能目录写入 {SKILL_NAME}/SKILL.md（按 q 退出查看明细）",
                    color="#34D399",
                    bold=True,
                    enabled=color,
                )
            elif key == "u":
                targets = sorted(checked) if checked else [agents[cursor]["id"]]
                res = uninstall_skill(targets, home_dir=home_dir)
                last_actions = res
                agents = detect_local_agents(home_dir=home_dir)
                count = len(res["actions"])
                status_message = style(
                    f"✕ 已卸载 {count} 处 {SKILL_NAME} Skill" if count else "所选 Agent 当前未安装 Skill。",
                    color="#FB7185" if count else "#F59E0B",
                    bold=True,
                    enabled=color,
                )
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
        # Restore cursor & leave alternate screen
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()

    if last_actions and last_actions.get("actions"):
        print(render_connect_results(last_actions, color=color))
    return 0
