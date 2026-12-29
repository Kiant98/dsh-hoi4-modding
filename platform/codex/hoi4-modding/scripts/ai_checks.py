"""Read-only checks for literal AI strategies and Lua define overrides. Never execute Lua."""
from __future__ import annotations

import re
from pathlib import Path

import pdx_parser as pdx


def overlay(mod, game, folder, pattern="*.txt"):
    """Same relative file replaces the base file. Respect directory replacement."""
    files = {}
    desc = mod / "descriptor.mod"
    if game and desc.is_file():
        tree, _ = pdx.parse_file(desc)
        for item in tree.get_all("replace_path"):
            key = (item.scalar or "").replace("\\", "/").strip("/")
            if key and (folder == key or folder.startswith(key + "/")):
                game = None
                break
    for root in (game, mod):
        if root:
            base = root / folder
            for p in sorted(base.rglob(pattern)):
                files[p.relative_to(base)] = p
    return files.values()


def _catalog(mod, game):
    types, buildings, states, provinces = set(), {}, set(), set()
    if game:
        doc = game / "common/ai_strategy/_documentation.md"
        if doc.is_file():
            types.update(re.findall(r"(?m)^(?:- |### )`(\w+)`", doc.read_text(encoding="utf-8-sig")))
        # The per-version manual omits some strategies used by shipped scripts.
        # Collect only vanilla declarations so typos in the mod stay detectable.
        for path in (game / "common/ai_strategy").rglob("*.txt"):
            tree, _ = pdx.parse_file(path)
            for entry in tree.walk():
                if entry.key == "ai_strategy" and entry.block:
                    token = entry.block.first_scalar("type")
                    if token:
                        types.add(token)
    for path in overlay(mod, game, "common/buildings"):
        tree, _ = pdx.parse_file(path)
        for group in tree.find_blocks("buildings"):
            for b in group.pairs():
                if not b.block:
                    continue
                caps = list(b.block.find_blocks("level_cap"))
                cap = caps[0] if caps else b.block
                province = cap.get("province_max") is not None
                maximum = cap.first_scalar("province_max" if province else "state_max") or ""
                buildings[b.key] = (province, int(maximum) if maximum.isdigit() else None)
    for path in overlay(mod, game, "history/states"):
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
        m = re.search(r"\bstate\s*=\s*\{[^{}]*?\bid\s*=\s*(\d+)", re.sub("#.*", "", raw))
        if m:
            states.add(int(m[1]))
    for root in (mod, game):
        if root and (root / "map/definition.csv").is_file():
            raw = (root / "map/definition.csv").read_text(encoding="utf-8-sig", errors="replace")
            provinces.update(map(int, re.findall(r"(?m)^\s*(\d+);", raw)))
            break
    return types, buildings, states, provinces


def literal(value):
    return value and not value.startswith(("@", "var:", "$", "[", "event_target:"))


def check_ai(mod, game, report):
    files = sorted((mod / "common/ai_strategy").rglob("*.txt"))
    if not files:
        return 0
    types, buildings, states, provinces = _catalog(mod, game)
    count = 0
    for path in files:
        tree, _ = pdx.parse_file(path)
        for policy in tree.pairs():
            if not policy.block:
                continue
            targets = set()
            for st in policy.block.get_all("ai_strategy"):
                if not st.block:
                    continue
                count += 1
                field = st.block.first_scalar
                def issue(level, code, msg):
                    report(level, "ai." + code, path, st.line, msg)
                token = field("type")
                if not token:
                    issue("error", "type", "缺少 type")
                elif types and literal(token) and token not in types:
                    issue("warning", "unknown", f"原版 AI 说明与脚本中未找到 {token}，请对照当前版本")
                if token == "stockpile_fuel":
                    start, stop = field("start_below"), field("stop_above")
                    if not stop:
                        issue("error", "fuel_threshold", "stockpile_fuel 至少需要 stop_above")
                    if field("value") is not None:
                        issue("warning", "fuel_value", "stockpile_fuel 使用 start_below / stop_above")
                    if start and stop and all(re.fullmatch(r"-?\d+(?:\.\d+)?", x) for x in (start, stop)):
                        if float(stop) <= float(start):
                            issue("error", "fuel_order", "stop_above 应大于 start_below")
                if token not in {"building_level_target", "building_target"}:
                    continue
                key, target, value = field("id"), field("target"), field("value")
                if not key or value is None or (token == "building_level_target" and not target):
                    issue("error", "missing_field", f"{token} 缺少 id、value 或指定地点所需的 target")
                    continue
                if literal(key) and buildings and key not in buildings:
                    issue("warning", "building", f"建筑目录未找到 {key}")
                if literal(value) and not re.fullmatch(r"-?\d+", value):
                    issue("warning", "level", f"请核实建筑目标值 {value}")
                if token != "building_level_target" or key not in buildings:
                    continue
                province, maximum = buildings[key]
                valid = provinces if province else states
                label = "省" if province else "州"
                if literal(target) and (not target.isdigit() or (valid and int(target) not in valid)):
                    issue("warning", "target", f"{key} 对应的{label} ID 未找到 {target}")
                if maximum and value.isdigit() and int(value) > maximum:
                    issue("warning", "cap", f"{key} 目标 {value} 超过基础上限 {maximum}，核实修正")
                if (key, target) in targets:
                    issue("warning", "stack", f"{policy.key} 内重复指定 {key} / {target}，生效目标会相加")
                targets.add((key, target))
    return count


def lua_lines(path):
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    text = re.sub(r"--\[\[.*?\]\]", lambda m: "\n"*m[0].count("\n"), text, flags=re.S)
    for n, line in enumerate(text.splitlines(), 1):
        strings = r"""'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*\x22"""
        yield n, re.sub(strings, "0", line).split("--", 1)[0].strip()


def check_defines(mod, game, report):
    files = sorted((mod / "common/defines").rglob("*.lua"))
    if not files:
        return 0
    known, seen = set(), set()
    if game:
        for p in (game / "common/defines").glob("*.lua"):
            root, section, depth = "", "", 0
            for _, line in lua_lines(p):
                m = re.match(r"(\w+)\s*=\s*(.*)", line)
                if m:
                    if depth == 0 and m[1].startswith("NDefines"):
                        root = m[1]
                    elif depth == 1:
                        section = m[1]
                    elif depth == 2 and root and section:
                        known.add(f"{root}.{section}.{m[1]}")
                depth += line.count("{") - line.count("}")
    for path in files:
        depth = 0
        for n, line in lua_lines(path):
            m = re.fullmatch(r"(NDefines\w*\.\w+\.\w+)\s*=\s*(.*)", line)
            if m and depth == 0:
                key = m[1]
                if not m[2]:
                    report("warning", "lua.value", path, n, f"核对跨行或缺失赋值 {key}")
                if key in seen:
                    report("warning", "lua.duplicate", path, n, f"重复赋值 {key}")
                if known and key not in known:
                    report("warning", "lua.unknown", path, n, f"原版常量表未找到 {key}")
                seen.add(key)
            elif line and not depth and "=" in line and not re.match(r"NDefines\w*\s*=\s*\{", line):
                report("warning", "lua.unchecked", path, n, "不是常规 NDefines 分组赋值，请人工核实")
            depth += line.count("{") - line.count("}")
        if depth:
            report("error", "lua.braces", path, 1, "Lua 大括号未配平")
    return len(files)
