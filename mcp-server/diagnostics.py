"""Read-only MCP adapters for the diagnostic engines shipped in this bundle."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
import sys

import kb


@lru_cache(maxsize=1)
def _engines():
    # The standalone tools also run as flat scripts. Keep their import path local
    # to this one-time load, including the deferred AI checks used by the linter.
    path = Path(__file__).resolve().parents[1] / "platform/codex/hoi4-modding/scripts"
    if not (path / "hoi4_lint.py").is_file():
        raise RuntimeError("缺少随包发布的 platform/codex/hoi4-modding/scripts，请安装完整工具包")
    original = sys.path[:]
    try:
        sys.path.insert(0, str(path))
        import ai_checks
        import errorlog_triage
        import font_audit
        import game_log
        import hoi4_lint
        import map_audit
        import script_lookup
        return SimpleNamespace(triage=errorlog_triage, game=game_log, fonts=font_audit,
                               lint=hoi4_lint, maps=map_audit, lookup=script_lookup)
    finally:
        sys.path[:] = original


def _directory(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("目录路径不能为空")
    path = Path(value).expanduser().resolve()
    if not path.is_dir():
        raise ValueError(f"找不到目录 {path}")
    return path


def _file(value):
    path = Path(value).expanduser().resolve()
    if not path.is_file():
        raise ValueError(f"找不到日志 {path}")
    return path


def _strings(value, label):
    if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
        raise ValueError(f"{label} 需要非空字符串组成的数组")
    return value


def limit(value, maximum=100):
    if type(value) is not int or not 1 <= value <= maximum:
        raise ValueError(f"数量必须是 1 到 {maximum} 之间的整数")
    return value


def _cap(data, keys, n):
    """Keep full counts even when the MCP client requests short lists."""
    for key in keys:
        items = data.get(key)
        if isinstance(items, (list, dict)) and len(items) > n:
            data.setdefault("omitted", {})[key] = len(items) - n
            data[key] = items[:n] if isinstance(items, list) else dict(list(items.items())[:n])


def log_details(path, args, n):
    engines = _engines()
    timeline = {} if args.get("game_log_path") else None
    baseline = _file(args["baseline_path"]) if args.get("baseline_path") else None
    game_log = _file(args["game_log_path"]) if timeline is not None else None
    user = args.get("user_dir") or kb.find_user_dir()
    data = engines.triage.get_report(
        _file(path), baseline=baseline, until=args.get("until"), keyword=args.get("keyword"),
        user=_directory(user) if user else None,
        game=_directory(args["game_dir"]) if args.get("game_dir") else None,
        changed=_strings(args.get("changed_paths", []), "changed_paths"), timeline=timeline,
    )
    if baseline:
        # A new low-frequency failure can be hidden behind noisy historical groups.
        data["new_groups"] = [g for g in data["groups"] if not g["baseline_count"]]
    if game_log:
        game = engines.game.inspect(game_log, timeline=timeline)
        for session in game["sessions"]:
            _cap(session, ["matches", "signal_examples"], n)
        if len(game["sessions"]) > n:
            game["older_sessions_omitted"] = len(game["sessions"]) - n
            game["sessions"] = game["sessions"][-n:]
        data["game_log"] = game
    for report in (data, data.get("baseline", {})):
        _cap(report, ["groups", "new_groups", "files", "sources", "debug_sources", "commands"], n)
        session = report.get("session", {})
        for entry in session.get("resolved", []):
            _cap(entry, ["loaded_ai", "replace"], n)
        _cap(session, ["loaded_ai_files", "resolved", "unresolved", "configured_entries", "mods", "dlcs"], n)
    return data


def audit_mod(args):
    mod = _directory(args["mod_path"])
    game = _directory(args["game_dir"]) if args.get("game_dir") else None
    deps = [_directory(v) for v in _strings(args.get("dependencies", []), "dependencies")]
    layers = ([game] if game else []) + deps + [mod]
    if len(set(layers)) != len(layers):
        raise ValueError("游戏、各项依赖和模组必须指向不同目录")
    selected = _strings(args.get("checks", ["scripts"]), "checks")
    if not selected or set(selected) - {"scripts", "map", "fonts"}:
        raise ValueError("checks 需要从 scripts、map、fonts 中至少选择一项")
    if args.get("vanilla_index") and "scripts" not in selected:
        raise ValueError("vanilla_index 需要选择 scripts")
    if args.get("bitmap") and "map" not in selected:
        raise ValueError("bitmap 需要选择 map")
    if args.get("sample") and "fonts" not in selected:
        raise ValueError("sample 需要选择 fonts")
    n = limit(args.get("limit", 20))
    engines = _engines()
    result = {"layers": list(map(str, layers)), "game_supplied": bool(game)}
    if "scripts" in selected:
        index = None
        if args.get("vanilla_index"):
            if not game or not (game / "common").is_dir():
                raise ValueError("vanilla_index 需要含 common 的 game_dir")
            index = engines.lint.build_vanilla_index(game, persist=False)
        report = engines.lint.Linter(mod, game, index, target=args.get("target_version"),
                                     dependencies=deps).run().summary()
        _cap(report, ["issues"], n)
        _cap(report.get("resource_layers", {}), ["gui_partial"], n)
        result["scripts"] = report
    if "map" in selected:
        try:
            report = engines.maps.audit(game, mod, deps, bitmap=args.get("bitmap", False))
        except ModuleNotFoundError as exc:
            if exc.name != "PIL":
                raise
            report = engines.maps.audit(game, mod, deps)
            report["unchecked"].append("省份位图检查需要 Pillow")
        report["issue_count"] = len(report["issues"])
        _cap(report, ["issues", "unchecked"], n)
        result["map"] = report
    if "fonts" in selected:
        report = engines.fonts.audit(mod, game, deps, sample=args.get("sample", ""))
        # Avoid returning the full glyph inventory over stdio.
        report["chain_count"] = len(report.pop("chains"))
        report["supported_count"] = len(report.pop("supported"))
        _cap(report, ["references", "unsupported", "metric_issues", "unchecked", "missing_sample",
                      "warnings", "page_issues", "unresolved_textures"], n)
        result["fonts"] = report
    return result


def lookup_script(args):
    game = args.get("game_dir") or kb.find_game_dir()
    if not game:
        raise ValueError("未找到游戏，请提供 game_dir")
    result = _engines().lookup.lookup(_directory(game), args["token"], args.get("folder"),
                                      limit(args.get("limit", 4), 20))
    _cap(result, ["skipped"], 20)
    return result
