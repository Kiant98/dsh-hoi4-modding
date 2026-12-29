"""Narrow, source-located HOI4 checks. Unknown scope transitions stop inference."""
from __future__ import annotations

from collections import Counter
import re


def dynamic(text):
    return text.startswith(("@", "var:", "event_target:", "scope:")) or any(c in text for c in "[$")


def focus_icons(block):
    """Yield each original branch, including repeated keys and the default."""
    for item in block.get_all("icon"):
        if item.scalar:
            yield item.scalar, item.line, False
        elif item.block:
            for branch in item.block.pairs():
                if branch.key.startswith("GFX_"):
                    yield branch.key, branch.line, True
                elif branch.key == "value" and branch.scalar and branch.scalar.startswith("GFX_"):
                    yield branch.scalar, branch.line, True


# Omit colour, punctuation and formatting suffixes. A literal $$ is escaped.
PLACEHOLDER = re.compile(r"\$\$|\$([A-Za-z0-9_.@:\-]+)(?:\|[^$\r\n]*)?\$|£([A-Za-z0-9_]+)")
QUOTED = re.compile(r'^\s*"((?:[^"\\]|\\.)*)"')


def markers(value):
    match = QUOTED.match(value)
    if not match:
        return None
    return Counter("$" + token + "$" if token else "£" + icon
                   for token, icon in PLACEHOLDER.findall(match[1]) if token or icon)


def translations(values, target, warn):
    langs = sorted(set(values) & set(target), key=lambda k: (k != "english", k))
    if len(langs) < 2:
        return
    for key, (original, _, _) in values[langs[0]].items():
        expected = markers(original)
        if expected is None:
            continue
        for lang in langs[1:]:
            other = values[lang].get(key)
            if other is None:
                continue
            entry, path, line = other
            actual = markers(entry)
            if actual is None or actual == expected:
                continue
            missing = ", ".join((expected - actual).elements()) or "无"
            extra = ", ".join((actual - expected).elements()) or "无"
            warn("loc.tokens", path, line,
                 f"{key} 的 {lang} 相对 {langs[0]} 缺少 {missing}，多出 {extra}。请确认译文中的变量与图标")


def same_scope(block):
    # Only enter logic wrappers. E.g. FROM, owner, tag, a named character,
    # scripted triggers, iterators and variable scopes are not transparent.
    for entry in block.pairs():
        yield entry
        if entry.block and entry.key.lower() in {
            "not", "and", "or", "nor", "nand", "if", "else_if", "else", "limit",
            "hidden_trigger", "custom_trigger_tooltip",
        }:
            yield from same_scope(entry.block)


def children(block):
    return (e for e in block.pairs() if e.block)


def script(path, tree, warn):
    lower = path.casefold()
    if lower.startswith("common/scripted_gui/"):
        for e in tree.get_all("scripted_gui"):
            if e.block:
                warn("gui.directory", path, e.line, "请核对目录 common/scripted_guis/（复数），顶层块保留 scripted_gui")
    elif lower.startswith("common/scripted_guis/"):
        for holder in tree.get_all("scripted_gui"):
            if not holder.block:
                continue
            for panel in children(holder.block):
                for field in panel.block.get_all("ai_enabled"):
                    if field.scalar in {"yes", "no"}:
                        warn("gui.ai_enabled", path, field.line, "原版 ai_enabled 使用条件块，请核对 always 等条件")
                for effects in panel.block.find_blocks("effects"):
                    for button in children(effects):
                        for field in same_scope(button.block):
                            if field.key == "dirty":
                                warn("gui.dirty", path, field.line,
                                     "dirty 是面板刷新变量的绑定。点击效果中请更新该变量，例如 add_to_variable")
    elif lower.startswith("common/decisions/") and not lower.startswith("common/decisions/categories/"):
        for category in children(tree):
            for decision in children(category.block):
                for field in decision.block.pairs():
                    if field.key in {"state_trigger", "target_state"} and field.scalar and not dynamic(field.scalar):
                        warn("decision.state_target", path, field.line,
                             f"{decision.key} 的 {field.key} 请核对是否应为 state_target。AI 前线策略的 state_trigger 块另有含义")
                    elif field.key == "state_target" and field.block:
                        warn("decision.state_target", path, field.line,
                             "州目标选择器通常使用标量。把州条件放入 target_trigger 的 FROM 中")
    elif lower.startswith("common/special_projects/projects/"):
        for project in children(tree):
            for gate in children(project.block):
                if gate.key not in {"available", "visible"}:
                    continue
                for field in same_scope(gate.block):
                    if field.key == "has_tech":
                        warn("scope.project_country", path, field.line,
                             f"{project.key}.{gate.key} 当前为项目。has_tech 要求国家，请核对 FROM")
    elif lower.startswith("common/characters/"):
        for group in tree.get_all("characters"):
            if not group.block:
                continue
            for character in children(group.block):
                for role in character.block.get_all("corps_commander"):
                    if not role.block:
                        continue
                    for gate in role.block.get_all("visible"):
                        if gate.block:
                            for field in same_scope(gate.block):
                                if field.key == "has_character_flag":
                                    warn("scope.commander_review", path, field.line,
                                         f"{character.key} 的将领可见性检查需要角色。部分入口实测传入国家，"
                                         "对照 Invalid Scope 与角色招募情况，不自动更改标记")
    elif lower.startswith("common/on_actions/"):
        for holder in tree.get_all("on_actions"):
            if not holder.block:
                continue
            for hook in children(holder.block):
                if hook.key not in {"on_daily", "on_weekly", "on_monthly"}:
                    continue
                for effect in hook.block.get_all("effect"):
                    if effect.block:
                        for field in effect.block.pairs():
                            if field.block and field.key in {"every_country", "every_possible_country"}:
                                warn("hook.nested_country", path, field.line,
                                     f"{hook.key} 按国家触发，直接嵌套 {field.key} 可能重复执行，请核对预期次数")
