"""vlm CLI — 本地视觉理解、封面质检与 UI 截图审查。

用法：
    vlm                                          # 交互式 TUI 启动台（探测 Agent + 接入 Skill）
    vlm connect [--all | --agent claude,codex]   # 自动探测本地 AI Agent 并写入 SKILL.md
    vlm agents [--json]                          # 查看本机 Agent 探测与 Skill 接入状态
    vlm describe <图片>                          # 描述主体与色调
    vlm ask <图片> --q "这个问题怎么回答"         # 任意提问
    vlm cover-check <图片|目录> [--batch]        # 音乐封面质检
    vlm ui-review <截图> [--context 页面说明]     # UI 截图审查
    vlm reverse-prompt <图片> [--lang en|zh]     # 反推出图 prompt
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

from . import __version__
from .agents import detect_local_agents, install_skill, model_cache_status, uninstall_skill
from .core import ask, collect_images, cleanup_temp_image, upscaled_for_review, is_supported_image, VisionError
from .tui import (
    _color_enabled,
    render_connect_results,
    render_dashboard_frame,
    run_interactive_tui,
)

PROMPTS = {
    "describe": "用两句话描述这张图片：画面主体、色调氛围。",
    "cover_check": (
        "这是一张音乐单曲封面。检查：1)是否有文字/标题 2)主体是什么 3)色调 "
        "4)作为音乐封面是否合格。简洁回答。"
    ),
    "reverse_prompt_en": (
        "You are an AI image-prompt expert. Reverse-engineer the drawing prompt "
        "of this image, covering: subject, style, lighting, color palette, "
        "composition. Output the prompt itself, no explanation."
    ),
    "reverse_prompt_zh": (
        "你是 AI 出图提示词专家。反推这张图片的绘画提示词，包含：主体、风格、"
        "光线、色调、构图。直接输出中文提示词本身，不要解释。"
    ),
}

UI_REVIEW_PROMPT = """你是 UI 视觉审查助手。根据截图中实际可见的像素，审查页面的布局与视觉缺陷。
{context}
{criteria}

仅检查此截图能证明的事项：文字或控件被裁切、遮挡或溢出；对齐与间距明显不一致；层级不清；文字难以辨认；可见的视觉状态与页面用途冲突。
不要推断按钮是否可点击、表单是否能提交、响应式断点是否正常、键盘/屏幕阅读器可访问性、截图以外的设计规范或用户行为。缺少设计要求时，只报告明确可见且可复现的视觉问题。
若截图不足以判断，使用 NOT_DETERMINED。不要为了给出问题而编造问题。

只输出一个 JSON 对象，不要 Markdown 代码围栏，格式必须为：
{{"status":"PASS|ISSUES_FOUND|NOT_DETERMINED","summary":"一句话结论","findings":[{{"severity":"high|medium|low","issue":"具体问题","evidence":"截图中的位置和可见证据","suggestion":"可执行的修改建议"}}],"limits":["此截图无法证明的事项"]}}
PASS 表示在本截图和以上范围内没有发现明确问题；不是整个页面或交互已通过验收。ISSUES_FOUND 至少有一条带截图证据的问题。NOT_DETERMINED 表示图像信息不足。"""

_REVIEW_STATUSES = {"PASS", "ISSUES_FOUND", "NOT_DETERMINED"}
_REVIEW_SEVERITIES = {"high", "medium", "low"}

UI_RECHECK_PROMPT = """这张放大的页面截图里，是否存在文字被裁切、溢出容器、被其他元素遮挡，或者元素之间明显不齐（例如按钮大小不一、间距不一致）的地方？
如果有，逐条说明：问题是什么、在截图的什么位置、看到什么现象。

只列最重要的 {max_findings} 条，每条必须引用图中实际存在的文字或控件名称作为定位。

输出 JSON：{{"findings":[{{"issue":"","location":"","evidence":""}}]}}
如果没有发现任何问题，findings 输出空数组。"""




def _extract_json_object(text: str) -> dict:
    """从模型回复里抠出 JSON 对象（容忍围栏、前后废话）。"""
    candidate = text.strip()
    if candidate.startswith("```"):
        lines = candidate.splitlines()
        candidate = "\n".join(lines[1:]) if len(lines) > 1 else ""
        candidate = candidate.rsplit("```", 1)[0].strip()
    try:
        parsed = json.loads(candidate)
        return parsed if isinstance(parsed, dict) else {}
    except (json.JSONDecodeError, TypeError):
        pass
    start = candidate.find("{")
    end = candidate.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(candidate[start:end + 1])
            return parsed if isinstance(parsed, dict) else {}
        except (json.JSONDecodeError, TypeError):
            return {}
    return {}


def parse_ui_review(text: str) -> dict:
    """解析结构化审查；模型没遵守 JSON 契约时绝不假报通过。"""
    review = _extract_json_object(text)
    if not review or review.get("status") not in _REVIEW_STATUSES:
        review = {}
    findings = review.get("findings") if isinstance(review.get("findings"), list) else []
    clean_findings = []
    for finding in findings:
        if not isinstance(finding, dict):
            continue
        clean_findings.append({
            "severity": finding.get("severity") if finding.get("severity") in _REVIEW_SEVERITIES else "low",
            "issue": str(finding.get("issue", "")),
            "evidence": str(finding.get("evidence", "")),
            "suggestion": str(finding.get("suggestion", "")),
        })

    status = review.get("status", "NOT_DETERMINED")
    if status == "PASS" and clean_findings:
        status = "ISSUES_FOUND"
    if status == "ISSUES_FOUND" and not clean_findings:
        status = "NOT_DETERMINED"
    limits = review.get("limits") if isinstance(review.get("limits"), list) else []
    return {
        "status": status,
        "summary": str(review.get("summary", "")),
        "findings": clean_findings,
        "limits": [str(item) for item in limits],
    }


def parse_recheck_findings(text: str) -> list:
    """解析复核阶段的 findings（只有 issue/location/evidence 三项）。"""
    payload = _extract_json_object(text)
    raw = payload.get("findings") if isinstance(payload.get("findings"), list) else []
    findings = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        issue = str(item.get("issue", "")).strip()
        if not issue:
            continue
        findings.append({
            "severity": item.get("severity") if item.get("severity") in _REVIEW_SEVERITIES else "medium",
            "issue": issue,
            "evidence": str(item.get("evidence", "")).strip(),
            "suggestion": str(item.get("suggestion", "")).strip(),
            "location": str(item.get("location", "")).strip(),
        })
    return findings



def _print_result(text: str, elapsed: float, as_json: bool):
    if as_json:
        print(json.dumps(
            {"ok": True, "text": text, "elapsed_secs": elapsed},
            ensure_ascii=False,
        ))
    else:
        print(text)
        print(f"\n⏱ {elapsed:.1f}s", file=sys.stderr)


def cmd_describe(args):
    text = ask(args.image, args.ask or PROMPTS["describe"],
               model_dir=args.model, max_tokens=args.max_tokens,
               verbose=False)
    _print_result(text["text"], text["elapsed_secs"], args.json)
    return 0


def cmd_ask(args):
    if not args.q:
        print("--q 必填（要问图片的问题）", file=sys.stderr)
        return 2
    text = ask(args.image, args.q, model_dir=args.model,
               max_tokens=args.max_tokens)
    _print_result(text["text"], text["elapsed_secs"], args.json)
    return 0


def cmd_cover_check(args):
    target = Path(args.image)
    if target.is_dir() and args.batch:
        paths = collect_images(str(target))
        if not paths:
            print(f"目录里没有图片：{target}", file=sys.stderr)
            return 1
    else:
        paths = [str(target)]

    results = []
    for p in paths:
        if args.json:
            pass
        else:
            print(f"\n📄 {Path(p).name}\n{'-' * 46}")
        try:
            r = ask(p, PROMPTS["cover_check"], model_dir=args.model,
                    max_tokens=args.max_tokens)
        except VisionError as e:
            print(f"✗ {e}", file=sys.stderr)
            continue
        if args.json:
            print(json.dumps({"image": p, **r}, ensure_ascii=False))
        else:
            print(r["text"])
            print(f"  ⏱ {r['elapsed_secs']:.1f}s")
        results.append((p, r))

    if args.batch and not args.json:
        print(f"\n{'=' * 46}")
        bad = [
            Path(p).name for p, r in results
            if any(k in r["text"] for k in ("不合格", "不建议", "存在明显问题"))
        ]
        print(f"批量结果：{len(results) - len(bad)}/{len(results)} 合格", end="")
        if bad:
            print(f"｜需人工复核：{', '.join(bad)}")
        else:
            print()
    return 0


def _review_single_image(original: str, args) -> dict:
    context = f"页面用途：{args.context}" if args.context else "页面用途：未提供。"
    criteria = f"验收要求：{args.criteria}" if args.criteria else "验收要求：未提供；不要臆造规范。"

    zoomed = upscaled_for_review(original, factor=args.zoom) if args.zoom > 0 else original
    fast = bool(getattr(args, "fast", False))
    try:
        elapsed = 0.0
        review = {"status": "PASS", "summary": "", "findings": [], "limits": []}
        max_attempts = 1 if fast else 2
        recheck_tokens = min(args.max_tokens, 220) if fast else args.max_tokens
        for _ in range(max_attempts):
            probe = ask(
                zoomed,
                UI_RECHECK_PROMPT.format(max_findings=args.max_findings),
                model_dir=args.model,
                max_tokens=recheck_tokens,
            )
            elapsed = round(elapsed + probe["elapsed_secs"], 2)
            extra = parse_recheck_findings(probe["text"])
            if extra:
                review["status"] = "ISSUES_FOUND"
                review["findings"] = extra
                review["summary"] = f"发现 {len(extra)} 处可见问题。"
                break
        else:
            if fast:
                review["summary"] = "快速单轮复核未发现可见缺陷。"
            else:
                # ── 两轮复核都没发现：补一轮结构化描述给 summary/limits（无放行权）──
                scan = ask(zoomed, UI_REVIEW_PROMPT.format(context=context, criteria=criteria),
                           model_dir=args.model, max_tokens=args.max_tokens)
                elapsed = round(elapsed + scan["elapsed_secs"], 2)
                scanned = parse_ui_review(scan["text"])
                if scanned["status"] == "ISSUES_FOUND" and scanned["findings"]:
                    # 结构化扫描反而发现了：信它，别吞掉。
                    review = scanned
                else:
                    review["summary"] = scanned["summary"] or "两轮放大复核未发现可见缺陷。"
                    review["limits"] = scanned["limits"]
    finally:
        cleanup_temp_image(zoomed if zoomed != original else "")

    return {
        "ok": review["status"] != "NOT_DETERMINED",
        "image": original,
        **review,
        "elapsed_secs": elapsed,
    }


def cmd_ui_review(args):
    """两段式审查，复核优先；传 --fast 走单轮快速复核；传多张图同进程复用模型权重。"""
    images = args.images if hasattr(args, "images") and args.images else [args.image]
    if len(images) == 1:
        output = _review_single_image(images[0], args)
        if args.json:
            print(json.dumps(output, ensure_ascii=False))
        else:
            print(f"{output['status']}: {output['summary']}")
            for finding in output["findings"]:
                print(f"- [{finding['severity']}] {finding['issue']}")
                if finding["evidence"]:
                    print(f"  证据：{finding['evidence']}")
                if finding["suggestion"]:
                    print(f"  建议：{finding['suggestion']}")
            for limit in output["limits"]:
                print(f"- 范围限制：{limit}")
            if not output["summary"] and output["status"] == "NOT_DETERMINED":
                print("原始回复见 JSON 输出的 raw 字段。")
            print(f"\n⏱ {output['elapsed_secs']:.1f}s", file=sys.stderr)
        if args.fail_on_issues and output["status"] != "PASS":
            return 1
        return 0 if output["status"] != "NOT_DETERMINED" else 2

    results = [_review_single_image(img, args) for img in images]
    total_elapsed = round(sum(r["elapsed_secs"] for r in results), 2)
    any_issues = any(r["status"] == "ISSUES_FOUND" for r in results)
    any_unknown = any(r["status"] == "NOT_DETERMINED" for r in results)
    overall = "ISSUES_FOUND" if any_issues else ("NOT_DETERMINED" if any_unknown else "PASS")
    batch_output = {
        "ok": overall != "NOT_DETERMINED",
        "status": overall,
        "results": results,
        "elapsed_secs": total_elapsed,
    }
    if args.json:
        print(json.dumps(batch_output, ensure_ascii=False))
    else:
        for r in results:
            print(f"[{r['status']}] {Path(r['image']).name}: {r['summary']} ({r['elapsed_secs']:.1f}s)")
            for finding in r["findings"]:
                print(f"  - [{finding['severity']}] {finding['issue']}")
        print(f"\n⏱ total {total_elapsed:.1f}s", file=sys.stderr)
    if args.fail_on_issues and overall != "PASS":
        return 1
    return 0 if overall != "NOT_DETERMINED" else 2


def cmd_reverse_prompt(args):
    key = "reverse_prompt_zh" if args.lang == "zh" else "reverse_prompt_en"
    text = ask(args.image, PROMPTS[key], model_dir=args.model,
               max_tokens=args.max_tokens)
    _print_result(text["text"], text["elapsed_secs"], args.json)
    return 0


def cmd_connect(args):
    """探测本机 AI Agent、启动专属配色 TUI，或批量自动接入/卸载 SKILL.md。"""
    home_dir = getattr(args, "home", None)
    as_json = bool(getattr(args, "json", False))
    list_only = bool(getattr(args, "list", False))
    do_all = bool(getattr(args, "all", False))
    agent_ids = getattr(args, "agent", None) or []
    do_uninstall = bool(getattr(args, "uninstall", False))
    dry_run = bool(getattr(args, "dry_run", False))
    no_tui = bool(getattr(args, "no_tui", False))

    if list_only or (as_json and not do_all and not agent_ids and not do_uninstall):
        agents = detect_local_agents(home_dir=home_dir)
        model_info = model_cache_status(model_dir=args.model)
        if as_json:
            print(json.dumps({
                "ok": True,
                "version": __version__,
                "model": model_info,
                "agents": agents,
            }, ensure_ascii=False))
        else:
            width = shutil.get_terminal_size((82, 24)).columns
            print(render_dashboard_frame(
                agents, model_info, width=width, color=_color_enabled(sys.stdout), interactive=False,
            ))
        return 0

    if do_all or agent_ids or do_uninstall:
        targets = None if (do_all or not agent_ids) else agent_ids
        if do_uninstall:
            result = uninstall_skill(targets, home_dir=home_dir, dry_run=dry_run)
        else:
            result = install_skill(targets, home_dir=home_dir, dry_run=dry_run)
        if as_json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print(render_connect_results(result, color=_color_enabled(sys.stdout)))
        return 0 if result["ok"] else 2

    if no_tui:
        agents = detect_local_agents(home_dir=home_dir)
        model_info = model_cache_status(model_dir=args.model)
        width = shutil.get_terminal_size((82, 24)).columns
        print(render_dashboard_frame(
            agents, model_info, width=width, color=_color_enabled(sys.stdout), interactive=False,
        ))
        return 0

    return run_interactive_tui(home_dir=home_dir, model_dir=args.model)


def cmd_agents(args):
    args.list = True
    args.all = False
    args.agent = []
    args.uninstall = False
    args.dry_run = False
    args.no_tui = True
    return cmd_connect(args)


def _add_subcommand_output_options(parser):
    # 根级与子命令级都能写这些标志：调用方常用 `vlm ask img --q "..." --json`。
    # 用 SUPPRESS 作默认值，子命令没写这个标志时不会覆盖根级解析出的值。
    parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="输出 JSON（供程序调用）")
    parser.add_argument("--max-tokens", type=int, default=argparse.SUPPRESS,
                        help="最大生成 token 数")
    parser.add_argument("--model", default=argparse.SUPPRESS,
                        help="MLX 模型目录（默认 ~/.cache/mlx-vlm-kit/models/qwen3-vl-4b-4bit）")


def main():
    ap = argparse.ArgumentParser(
        prog="vlm",
        description="Mac 本地看图理解引擎（Qwen3-VL · MLX）— 免费、离线、可问任何问题",
    )
    ap.add_argument("--model", default=None,
                    help="MLX 模型目录（默认 ~/.cache/mlx-vlm-kit/models/qwen3-vl-4b-4bit）")
    ap.add_argument("--json", action="store_true",
                    help="输出 JSON（供程序调用）")
    ap.add_argument("--max-tokens", type=int, default=400)
    # 装在机器上的到底是哪版得能问出来：它常被 pipx / MCP 包着跑，出问题第一句话
    # 往往是「你装的哪个版本」，没有这个就只能去翻 site-packages。
    ap.add_argument("--version", action="version",
                    version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=False)

    p = sub.add_parser(
        "connect",
        aliases=["setup", "tui"],
        help="探测本机 AI Agent、打开交互式 TUI 或自动接入 SKILL.md",
    )
    p.add_argument("--all", action="store_true", help="一键接入所有已探测到的本机 Agent")
    p.add_argument("--agent", action="append", default=[],
                   help="指定要接入的 Agent（逗号分隔或重复传入，如 --agent claude,codex）")
    p.add_argument("--uninstall", action="store_true", help="卸载所选 Agent 下的 mlx-vlm-kit Skill")
    p.add_argument("--dry-run", action="store_true", help="仅预览将写入/移除的 SKILL.md 路径，不修改文件")
    p.add_argument("--list", action="store_true", help="仅列出本机 Agent 探测与 Skill 接入状态")
    p.add_argument("--no-tui", action="store_true", help="强制非交互静态输出（即使在 TTY 中）")
    p.add_argument("--home", default=None, help=argparse.SUPPRESS)
    _add_subcommand_output_options(p)
    p.set_defaults(func=cmd_connect)

    p = sub.add_parser("agents", help="查看本机 AI Agent 探测与 Skill 接入状态")
    p.add_argument("--home", default=None, help=argparse.SUPPRESS)
    _add_subcommand_output_options(p)
    p.set_defaults(func=cmd_agents)

    p = sub.add_parser("describe", help="描述图片主体与色调")
    p.add_argument("image")
    p.add_argument("--ask", help="自定义问题（覆盖默认描述）")
    _add_subcommand_output_options(p)
    p.set_defaults(func=cmd_describe)

    p = sub.add_parser("ask", help="对图片任意提问")
    p.add_argument("image")
    p.add_argument("--q", required=True, help="要问的问题")
    _add_subcommand_output_options(p)
    p.set_defaults(func=cmd_ask)

    p = sub.add_parser("cover-check", help="音乐封面质检（--batch 支持目录递归）")
    p.add_argument("image", help="图片路径或目录")
    p.add_argument("--batch", action="store_true")
    _add_subcommand_output_options(p)
    p.set_defaults(func=cmd_cover_check)

    p = sub.add_parser("ui-review", help="审查 UI 截图（只判断图中可见问题）")
    p.add_argument("images", nargs="+", help="UI 截图路径（可传多张，同进程复用已加载模型）")
    p.add_argument("--context", help="页面用途或用户任务")
    p.add_argument("--criteria", help="设计稿、验收标准或必须满足的要求")
    p.add_argument("--fail-on-issues", action="store_true",
                   help="发现问题或无法判断时返回非零，供验收脚本使用")
    p.add_argument("--fast", action="store_true",
                   help="快速单轮复核（跳过二次确认与结构化描述，提速 3-4 倍，适合 CI 流水线）")
    p.add_argument("--zoom", type=float, default=6.0,
                   help="审查前的放大倍数（默认 6；0 表示不放大）")
    p.add_argument("--max-findings", type=int, default=3,
                   help="复核阶段最多报几条问题（默认 3）")
    _add_subcommand_output_options(p)
    p.set_defaults(func=cmd_ui_review)

    p = sub.add_parser("reverse-prompt", help="反推出图 prompt")
    p.add_argument("image")
    p.add_argument("--lang", choices=["en", "zh"], default="en")
    _add_subcommand_output_options(p)
    p.set_defaults(func=cmd_reverse_prompt)

    args = ap.parse_args()
    if not getattr(args, "cmd", None):
        if args.json:
            args.list = True
            args.all = False
            args.agent = []
            args.uninstall = False
            args.dry_run = False
            args.no_tui = True
            sys.exit(cmd_connect(args))
        sys.exit(run_interactive_tui(model_dir=args.model))
    try:
        sys.exit(args.func(args))
    except VisionError as e:
        print(f"✗ {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
