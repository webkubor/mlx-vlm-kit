"""Tests for AI Agent detection, automatic Skill onboarding, and branded TUI rendering."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from vlmkit.agents import (  # noqa: E402
    AGENT_SPECS,
    detect_local_agents,
    install_skill,
    model_cache_status,
    uninstall_skill,
)
from vlmkit.skill_template import SKILL_NAME, render_skill_markdown  # noqa: E402
from vlmkit.tui import (  # noqa: E402
    hex_to_rgb,
    render_agent_detail_card,
    render_connect_results,
    render_dashboard_frame,
    visible_width,
)


def _create_fake_bin(bin_dir: Path, name: str) -> Path:
    bin_dir.mkdir(parents=True, exist_ok=True)
    exe = bin_dir / name
    exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    return exe


class TestAgentDetectionAndSkillInstall(unittest.TestCase):
    def test_detects_cli_config_and_hermes_profiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            fake_bin = Path(tmp) / "bin"
            home.mkdir()

            _create_fake_bin(fake_bin, "claude")
            (home / ".codex").mkdir(parents=True)
            (home / ".hermes" / "profiles" / "work").mkdir(parents=True)
            (home / ".hermes" / "profiles" / "personal").mkdir(parents=True)

            detected = {a["id"]: a for a in detect_local_agents(home_dir=home, path_env=str(fake_bin))}
            self.assertEqual(len(detected), len(AGENT_SPECS))

            self.assertTrue(detected["claude"]["cli_found"])
            self.assertTrue(detected["claude"]["installed"])
            self.assertFalse(detected["claude"]["skill_installed"])

            self.assertFalse(detected["codex"]["cli_found"])
            self.assertTrue(detected["codex"]["config_exists"])
            self.assertTrue(detected["codex"]["installed"])

            self.assertFalse(detected["cursor"]["installed"])

            self.assertTrue(detected["hermes"]["installed"])
            prof_names = [p["name"] for p in detected["hermes"]["profiles"]]
            self.assertEqual(prof_names, ["personal", "work"])

    def test_install_update_and_uninstall_skill_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            fake_bin = Path(tmp) / "bin"
            (home / ".claude" / "skills" / "other-skill").mkdir(parents=True)
            (home / ".claude" / "skills" / "other-skill" / "SKILL.md").write_text("keep me", encoding="utf-8")
            (home / ".codex").mkdir(parents=True)
            (home / ".hermes" / "profiles" / "ops").mkdir(parents=True)

            # Dry-run writes nothing
            dry = install_skill(home_dir=home, path_env=str(fake_bin), dry_run=True)
            self.assertTrue(dry["ok"])
            self.assertEqual(len(dry["actions"]), 4)  # claude, codex, hermes root + hermes/profiles/ops
            self.assertFalse((home / ".claude" / "skills" / SKILL_NAME / "SKILL.md").exists())

            # Real install
            res = install_skill(home_dir=home, path_env=str(fake_bin))
            self.assertTrue(res["ok"])
            self.assertTrue(all(a["action"] == "installed" for a in res["actions"]))

            claude_skill = home / ".claude" / "skills" / SKILL_NAME / "SKILL.md"
            codex_skill = home / ".codex" / "skills" / SKILL_NAME / "SKILL.md"
            hermes_profile_skill = home / ".hermes" / "profiles" / "ops" / "skills" / SKILL_NAME / "SKILL.md"
            self.assertTrue(claude_skill.is_file())
            self.assertTrue(codex_skill.is_file())
            self.assertTrue(hermes_profile_skill.is_file())
            self.assertIn("Claude Code", claude_skill.read_text(encoding="utf-8"))
            self.assertIn("Codex CLI", codex_skill.read_text(encoding="utf-8"))

            # Re-install marks updated
            res2 = install_skill(["claude"], home_dir=home, path_env=str(fake_bin))
            self.assertEqual(res2["actions"][0]["action"], "updated")

            # Detection sees skill_installed=True
            after = {a["id"]: a for a in detect_local_agents(home_dir=home, path_env=str(fake_bin))}
            self.assertTrue(after["claude"]["skill_installed"])
            self.assertTrue(after["codex"]["skill_installed"])
            self.assertTrue(after["hermes"]["skill_installed"])

            # Uninstall removes only mlx-vlm-kit and keeps other skills untouched
            removed = uninstall_skill(["claude"], home_dir=home, path_env=str(fake_bin))
            self.assertTrue(removed["ok"])
            self.assertFalse(claude_skill.exists())
            self.assertEqual(
                (home / ".claude" / "skills" / "other-skill" / "SKILL.md").read_text(encoding="utf-8"),
                "keep me",
            )

    def test_unknown_agent_returns_not_ok(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = install_skill(["nonexistent-agent"], home_dir=tmp, path_env="")
            self.assertFalse(res["ok"])
            self.assertEqual(res["unknown_agents"], ["nonexistent-agent"])

    def test_model_cache_status_detects_safetensors(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = model_cache_status(tmp)
            self.assertFalse(empty["ready"])
            (Path(tmp) / "model.safetensors").write_bytes(b"0" * 1024)
            ready = model_cache_status(tmp)
            self.assertTrue(ready["ready"])


class TestBrandedTuiRendering(unittest.TestCase):
    def test_each_agent_has_distinct_brand_rgb_style(self):
        with tempfile.TemporaryDirectory() as tmp:
            agents = detect_local_agents(home_dir=tmp, path_env="")
            by_id = {a["id"]: a for a in agents}

            # Every agent card uses its own 24-bit TrueColor RGB escape sequence
            claude_card = "\n".join(render_agent_detail_card(by_id["claude"], color=True))
            codex_card = "\n".join(render_agent_detail_card(by_id["codex"], color=True))
            agy_card = "\n".join(render_agent_detail_card(by_id["antigravity"], color=True))

            cr, cg, cb = hex_to_rgb(by_id["claude"]["color"])
            xr, xg, xb = hex_to_rgb(by_id["codex"]["color"])
            ar, ag, ab = hex_to_rgb(by_id["antigravity"]["color"])

            self.assertIn(f"\x1b[38;2;{cr};{cg};{cb}m", claude_card)
            self.assertIn("Warm Terracotta", claude_card)
            self.assertIn(f"\x1b[38;2;{xr};{xg};{xb}m", codex_card)
            self.assertIn("Emerald Terminal", codex_card)
            self.assertIn(f"\x1b[38;2;{ar};{ag};{ab}m", agy_card)
            self.assertIn("Orbital Blue", agy_card)

            # Distinct brand colors and glyphs across agents
            self.assertNotEqual(by_id["claude"]["color"], by_id["codex"]["color"])
            self.assertNotEqual(by_id["claude"]["glyph"], by_id["codex"]["glyph"])

    def test_visible_width_handles_ansi_and_cjk(self):
        self.assertEqual(visible_width("\x1b[38;2;217;119;87mClaude\x1b[0m"), 6)
        self.assertEqual(visible_width("已接入"), 6)

    def test_dashboard_and_connect_results_render_cleanly_without_color(self):
        with tempfile.TemporaryDirectory() as tmp:
            agents = detect_local_agents(home_dir=tmp, path_env="")
            model = model_cache_status(tmp)
            frame = render_dashboard_frame(agents, model, width=80, color=False, interactive=False)
            self.assertNotIn("\x1b[", frame)
            self.assertIn("mlx-vlm-kit", frame)
            self.assertIn("Claude Code", frame)
            self.assertIn("Codex CLI", frame)

            res = install_skill(["claude", "codex"], home_dir=tmp, path_env="", dry_run=True)
            out = render_connect_results(res, color=False)
            self.assertIn("Claude Code", out)
            self.assertIn("Codex CLI", out)


class TestCliConnectAndLauncher(unittest.TestCase):
    def test_no_args_non_tty_renders_dashboard(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "HOME": tmp, "NO_COLOR": "1"}
            proc = subprocess.run(
                [sys.executable, "-m", "vlmkit.cli"],
                capture_output=True,
                text=True,
                env=env,
                cwd=str(Path(__file__).resolve().parents[1]),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("mlx-vlm-kit", proc.stdout)
            self.assertIn("Claude Code", proc.stdout)
            self.assertIn("Codex CLI", proc.stdout)

    def test_connect_list_and_dry_run_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".claude").mkdir()
            (home / ".codex").mkdir()

            proc = subprocess.run(
                [sys.executable, "-m", "vlmkit.cli", "agents", "--home", str(home), "--json"],
                capture_output=True,
                text=True,
                cwd=str(Path(__file__).resolve().parents[1]),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            by_id = {a["id"]: a for a in payload["agents"]}
            self.assertTrue(by_id["claude"]["installed"])
            self.assertTrue(by_id["codex"]["installed"])

            proc2 = subprocess.run(
                [
                    sys.executable, "-m", "vlmkit.cli",
                    "connect", "--agent", "claude,codex", "--dry-run", "--home", str(home), "--json",
                ],
                capture_output=True,
                text=True,
                cwd=str(Path(__file__).resolve().parents[1]),
            )
            self.assertEqual(proc2.returncode, 0, proc2.stderr)
            res = json.loads(proc2.stdout)
            self.assertTrue(res["ok"])
            self.assertEqual([a["agent_id"] for a in res["actions"]], ["claude", "codex"])


if __name__ == "__main__":
    unittest.main()
