"""Local AI Agent detection and Skill onboarding for mlx-vlm-kit.

Registry paths and primary brand colors stay aligned with
`@webkubor/agent-kit/registry/runtimes.json` while giving each agent its own
distinct terminal visual identity (RGB palette, tinted surface, badge glyph,
CLI prompt chip, and frame accent).
"""
from __future__ import annotations

import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from . import DEFAULT_MODEL_DIR_NAME, default_model_dir
from .skill_template import SKILL_ALIASES, SKILL_NAME, render_skill_markdown


@dataclass(frozen=True)
class AgentSpec:
    id: str
    name: str
    cli: str
    color: str           # Primary brand hex color (24-bit TrueColor)
    surface_bg: str      # Subtle tinted card background hex
    accent_fg: str       # Secondary highlight hex
    glyph: str           # Signature brand symbol
    border_char: str     # Signature left accent bar
    style_tag: str       # Short visual/platform identity
    cli_preview: str     # Agent-specific usage preview
    config_dir: str
    skills_dir: str
    supports_profiles: bool = False


AGENT_SPECS: tuple[AgentSpec, ...] = (
    AgentSpec(
        id="claude",
        name="Claude Code",
        cli="claude",
        color="#D97757",
        surface_bg="#2B1B16",
        accent_fg="#F4B393",
        glyph="✺",
        border_char="┃",
        style_tag="Anthropic · Warm Terracotta",
        cli_preview='claude> 用 mlx-vlm-kit 审一下 dist/shot.png',
        config_dir="~/.claude",
        skills_dir="~/.claude/skills",
    ),
    AgentSpec(
        id="codex",
        name="Codex CLI",
        cli="codex",
        color="#10A37F",
        surface_bg="#102721",
        accent_fg="#6EE7B7",
        glyph="◈",
        border_char="▎",
        style_tag="OpenAI · Emerald Terminal",
        cli_preview='$ codex exec "vlm ui-review shot.png --fast --json"',
        config_dir="~/.codex",
        skills_dir="~/.codex/skills",
    ),
    AgentSpec(
        id="antigravity",
        name="Antigravity",
        cli="agy",
        color="#4285F4",
        surface_bg="#121F36",
        accent_fg="#93C5FD",
        glyph="✦",
        border_char="▍",
        style_tag="DeepMind · Orbital Blue",
        cli_preview='agy> 调用 mlx-vlm-kit 技能做本地批量看图',
        config_dir="~/.gemini/antigravity",
        skills_dir="~/.gemini/antigravity/skills",
    ),
    AgentSpec(
        id="cursor",
        name="Cursor",
        cli="cursor",
        color="#E4E4E7",
        surface_bg="#1E1E24",
        accent_fg="#A1A1AA",
        glyph="⌘",
        border_char="▌",
        style_tag="Cursor · Monolith Slate",
        cli_preview='⌘K / Agent> vlm ui-review light.png dark.png --fast',
        config_dir="~/.cursor",
        skills_dir="~/.cursor/skills",
    ),
    AgentSpec(
        id="gemini",
        name="Gemini CLI",
        cli="gemini",
        color="#3B82F6",
        surface_bg="#122138",
        accent_fg="#7DD3FC",
        glyph="✧",
        border_char="┃",
        style_tag="Google · Prism Sapphire",
        cli_preview='$ gemini -p "使用 mlx-vlm-kit 检查封面图"',
        config_dir="~/.gemini",
        skills_dir="~/.gemini/config/skills",
    ),
    AgentSpec(
        id="opencode",
        name="OpenCode",
        cli="opencode",
        color="#38BDF8",
        surface_bg="#13232C",
        accent_fg="#BAE6FD",
        glyph="▸",
        border_char="▎",
        style_tag="OpenCode · Crisp Cyan TTY",
        cli_preview='$ opencode run "vlm ask error.png --q 报错原因"',
        config_dir="~/.config/opencode",
        skills_dir="~/.config/opencode/skills",
    ),
    AgentSpec(
        id="dsh",
        name="DeepSeek Harness",
        cli="dsh",
        color="#4D6BFE",
        surface_bg="#151C3A",
        accent_fg="#A5B4FC",
        glyph="⬡",
        border_char="▍",
        style_tag="DeepSeek · Cobalt Hex",
        cli_preview='$ dsh "调用 vlm describe 识别截图内容"',
        config_dir="~/.dsh",
        skills_dir="~/.dsh/skills",
    ),
    AgentSpec(
        id="magpie",
        name="Magpie",
        cli="magpie",
        color="#8B5CF6",
        surface_bg="#211738",
        accent_fg="#C4B5FD",
        glyph="◉",
        border_char="┃",
        style_tag="Magpie · Violet Library",
        cli_preview='magpie> 同步 mlx-vlm-kit 到统一技能库',
        config_dir="~/.config/magpie",
        skills_dir="~/.config/magpie/library/skills",
    ),
    AgentSpec(
        id="hermes",
        name="Hermes",
        cli="hermes",
        color="#F59E0B",
        surface_bg="#2C200E",
        accent_fg="#FCD34D",
        glyph="❖",
        border_char="▌",
        style_tag="Hermes · Amber Multi-Profile",
        cli_preview='$ hermes> 多 Profile 共享本地 mlx-vlm-kit 技能',
        config_dir="~/.hermes",
        skills_dir="~/.hermes/skills",
        supports_profiles=True,
    ),
)

AGENT_SPEC_MAP: dict[str, AgentSpec] = {spec.id: spec for spec in AGENT_SPECS}


def _expand_home(raw_path: str, home: Path) -> Path:
    if raw_path == "~":
        return home
    if raw_path.startswith("~/"):
        return home / raw_path[2:]
    return Path(raw_path)


def _discover_hermes_profiles(config_path: Path) -> list[dict]:
    profiles_root = config_path / "profiles"
    if not profiles_root.is_dir():
        return []
    profiles: list[dict] = []
    for entry in sorted(profiles_root.iterdir()):
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        skills_dir = entry / "skills"
        installed_files = _find_installed_skills(skills_dir)
        profiles.append({
            "name": entry.name,
            "skills_dir": str(skills_dir),
            "skill_installed": bool(installed_files),
            "skill_paths": installed_files,
        })
    return profiles


def _find_installed_skills(skills_dir: Path) -> list[str]:
    found: list[str] = []
    if not skills_dir.is_dir():
        return found
    for alias in SKILL_ALIASES:
        candidate = skills_dir / alias / "SKILL.md"
        if candidate.is_file():
            found.append(str(candidate))
    return found


def detect_local_agents(
    home_dir: Optional[str | Path] = None,
    path_env: Optional[str] = None,
) -> list[dict]:
    """Detect all supported AI agents and their mlx-vlm-kit skill status."""
    home = Path(home_dir).expanduser() if home_dir is not None else Path.home()
    search_path = os.environ.get("PATH", "") if path_env is None else path_env

    results: list[dict] = []
    for spec in AGENT_SPECS:
        cli_path = shutil.which(spec.cli, path=search_path) if spec.cli else None
        config_path = _expand_home(spec.config_dir, home)
        skills_path = _expand_home(spec.skills_dir, home)
        config_exists = config_path.exists()
        skills_exists = skills_path.exists()

        skill_paths = _find_installed_skills(skills_path)
        profiles = _discover_hermes_profiles(config_path) if spec.supports_profiles else []
        profile_skill_paths = [p for prof in profiles for p in prof["skill_paths"]]
        all_skill_paths = [*skill_paths, *profile_skill_paths]

        installed = bool(cli_path or config_exists or skills_exists)
        results.append({
            "id": spec.id,
            "name": spec.name,
            "cli": spec.cli,
            "color": spec.color,
            "surface_bg": spec.surface_bg,
            "accent_fg": spec.accent_fg,
            "glyph": spec.glyph,
            "border_char": spec.border_char,
            "style_tag": spec.style_tag,
            "cli_preview": spec.cli_preview,
            "cli_found": bool(cli_path),
            "cli_path": cli_path,
            "config_dir": str(config_path),
            "config_exists": config_exists,
            "skills_dir": str(skills_path),
            "skills_exists": skills_exists,
            "installed": installed,
            "skill_installed": bool(all_skill_paths),
            "skill_paths": all_skill_paths,
            "profiles": profiles,
        })
    return results


def model_cache_status(model_dir: Optional[str] = None) -> dict:
    """Inspect local MLX model cache without importing heavy ML libraries."""
    target = Path(model_dir or default_model_dir()).expanduser()
    if not target.is_dir():
        return {
            "ready": False,
            "model_name": DEFAULT_MODEL_DIR_NAME,
            "path": str(target),
            "size_gb": 0.0,
        }
    total_bytes = 0
    has_weights = False
    try:
        for child in target.rglob("*"):
            if child.is_file():
                if child.name.endswith(".safetensors"):
                    has_weights = True
                try:
                    total_bytes += child.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return {
        "ready": has_weights,
        "model_name": target.name or DEFAULT_MODEL_DIR_NAME,
        "path": str(target),
        "size_gb": round(total_bytes / (1024 ** 3), 2) if total_bytes else 0.0,
    }


def _atomic_write_text(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".skill-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _resolve_target_agents(
    agent_ids: Optional[Iterable[str]],
    detected: list[dict],
) -> tuple[list[dict], list[str]]:
    by_id = {item["id"]: item for item in detected}
    if agent_ids is None:
        return [item for item in detected if item["installed"]], []

    selected: list[dict] = []
    unknown: list[str] = []
    seen: set[str] = set()
    for raw in agent_ids:
        for part in str(raw).split(","):
            key = part.strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            if key in by_id:
                selected.append(by_id[key])
            else:
                unknown.append(key)
    return selected, unknown


def _target_skill_dirs(agent: dict, include_profiles: bool = True) -> list[Path]:
    dirs = [Path(agent["skills_dir"])]
    if include_profiles and agent.get("profiles"):
        for prof in agent["profiles"]:
            dirs.append(Path(prof["skills_dir"]))
    return dirs


def install_skill(
    agent_ids: Optional[Iterable[str]] = None,
    *,
    home_dir: Optional[str | Path] = None,
    path_env: Optional[str] = None,
    dry_run: bool = False,
    include_profiles: bool = True,
) -> dict:
    """Install/update mlx-vlm-kit SKILL.md into selected (or all detected) agents."""
    detected = detect_local_agents(home_dir=home_dir, path_env=path_env)
    targets, unknown = _resolve_target_agents(agent_ids, detected)
    actions: list[dict] = []

    for agent in targets:
        content = render_skill_markdown(agent_id=agent["id"], agent_name=agent["name"])
        for skills_root in _target_skill_dirs(agent, include_profiles=include_profiles):
            dest = skills_root / SKILL_NAME / "SKILL.md"
            existed = dest.is_file()
            if not dry_run:
                _atomic_write_text(dest, content)
            actions.append({
                "agent_id": agent["id"],
                "agent_name": agent["name"],
                "color": agent["color"],
                "glyph": agent["glyph"],
                "action": "dry_run" if dry_run else ("updated" if existed else "installed"),
                "path": str(dest),
            })

    return {
        "ok": not unknown,
        "dry_run": dry_run,
        "unknown_agents": unknown,
        "actions": actions,
    }


def uninstall_skill(
    agent_ids: Optional[Iterable[str]] = None,
    *,
    home_dir: Optional[str | Path] = None,
    path_env: Optional[str] = None,
    dry_run: bool = False,
    include_profiles: bool = True,
) -> dict:
    """Remove mlx-vlm-kit SKILL.md from selected (or all detected) agents."""
    detected = detect_local_agents(home_dir=home_dir, path_env=path_env)
    targets, unknown = _resolve_target_agents(agent_ids, detected)
    actions: list[dict] = []

    for agent in targets:
        for skills_root in _target_skill_dirs(agent, include_profiles=include_profiles):
            skill_dir = skills_root / SKILL_NAME
            dest = skill_dir / "SKILL.md"
            if not dest.exists() and not skill_dir.exists():
                continue
            if not dry_run:
                shutil.rmtree(skill_dir, ignore_errors=True)
            actions.append({
                "agent_id": agent["id"],
                "agent_name": agent["name"],
                "color": agent["color"],
                "glyph": agent["glyph"],
                "action": "dry_run_remove" if dry_run else "removed",
                "path": str(dest),
            })

    return {
        "ok": not unknown,
        "dry_run": dry_run,
        "unknown_agents": unknown,
        "actions": actions,
    }
