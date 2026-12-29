#!/usr/bin/env python3
"""HOI4 error.log 分诊、对照与来源定位。只读原始日志。"""
from __future__ import annotations

import argparse
import re
from collections import Counter
from pathlib import Path

import _paths
import playset
from _reports import configure, save_report, version

# The second field is a game date, never a filename. Debug builds may add a third field.
LINE_RE = re.compile(r"\[([^\]]+)\]\[([^\]]+)\](?:\[([^\]]+)\])?:[ \t]*")
SOURCE = re.compile(r"""((?:common|events|history|map|interface|localisation|gfx|music|sound|portraits|decisions)/[^:"\r\n]+?\.(?:txt|lua|gui|gfx|asset|yml|csv|json))["']?(?::\s*|\s+(?:near\s+)?line:\s*)(\d+)\b""", re.I)
DESCRIPTOR = re.compile(r'''(?:in\s+)?file:\s*["']?(mod/[^"'\n]+?\.mod)["']?\s+(?:near\s+)?line:\s*(\d+)''', re.I)
FONT = re.compile(r"""(?:lineHeight|base) \(\d+\) in ['"]([^'"]+\.fnt)['"]""", re.I)
RULES = [
    ("入口版本", "Invalid supported_version"),
    ("入口字段", r"Unexpected token:\s*thumbnail"),
    ("字体度量", "does not match previous fontfiles"),
    ("AI 无效命令", "AI tried to post an invalid command"),
    ("事件目标", "invalid event target|undefined saved event target"),
    ("动态修正", "remove_dynamic_modifier.*does not exist"),
    ("角色或组织缺失", "tried to use (?:character|mio).*as scope|character does not exist"),
    ("随机池无候选", "all entries in random_list have 0 chance"),
    ("事件选项", "No valid option for event"),
    ("单位创建", "create_unit|has no division template set|Malformed token: .*Division"),
    ("编制", "add_units_to_division_template"),
    ("外交关系", "diplomatic_relation:.*already exists|end_exile invalid"),
    ("角色职位", "country leader role"),
    ("情报人员", "operative state in an illegal way"),
    ("政治设置", "set_politics effect without specifying"),
    ("铁路路径", "could not find a valid path:.*build_railway"),
    ("装备设计", "equipment variant|create_equipment_variant|Thrust is lower than weight"),
    ("抵抗与顺从", "does not have resistance"),
    ("科技树-网格", "Found no grid box for tech|Found multiple potential grid boxes"),
    ("科技树-连线", "Trying to draw a path in Folder|Trying to draw exclusive line segment"),
    ("科技树-坐标", "has no coordinates in folder"),
    ("科技树-其它", r"countrytechtreeview\.cpp"),
    ("图标缺失", r"\b(?:unknown|missing|invalid)\s+sprite(?:type)?\b|\bsprite(?:type)?\b[^\n]*(?:not found|does not exist)"),
    ("贴图缺失", r"texture(?:file)?.*(?:not found|missing|Could not find)|Could not find texture"),
    ("scope 错误", "Invalid Scope"),
    ("未知 effect/trigger/modifier", "Unknown effect-type|Unknown trigger-type|Unknown modifier|Not a valid value"),
    ("括号/token", "Malformed token|Unexpected token|Unbalanced|unexpected end"),
    ("动态 token / OOS", r"dynamic token|\bOOS\b"),
    ("本地化缺失", r"Missing locali[sz]ation|Locali[sz]ation.*not found"),
]
CATEGORIES = [(name, re.compile(pattern, re.I)) for name, pattern in RULES]


def classify(msg):
    return next((name for name, pattern in CATEGORIES if pattern.search(msg)), "其它")


def date_key(raw):
    if not re.fullmatch(r"\d{4}\.\d{1,2}\.\d{1,2}(?:\.\d{1,2})?", raw):
        return None
    parts = tuple(map(int, raw.split(".")))
    if not (1 <= parts[1] <= 12 and 1 <= parts[2] <= 31 and (len(parts) == 3 or parts[3] <= 24)):
        return None
    return parts + (24,) if len(parts) == 3 else parts


def header(line):
    first = LINE_RE.match(line)
    if not first:
        return None
    second = LINE_RE.match(line, first.end())
    match = second or first
    return match[1], match[2], match[3] or first[3] or "", line[match.end():].strip()


def records(path, stats):
    pending = None
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for n, raw in enumerate(stream, 1):
            stats["lines"] = n
            line = raw.rstrip("\r\n")
            h = header(line)
            if h:
                if pending:
                    yield pending
                pending = (n, *h)
            elif not line.strip():
                stats["blank_lines"] += 1
            elif pending:
                stats["continuations"] += 1
                pending = (*pending[:-1], pending[-1] + "\n" + line.strip())
            else:
                stats["orphan_lines"] += 1
                yield n, "", "", "", line.strip()
    if pending:
        yield pending


def origin(msg):
    text = msg.replace("\\", "/")
    match = SOURCE.search(text) or DESCRIPTOR.search(text)
    if match:
        return match[1], int(match[2])
    match = FONT.search(text)
    return (match[1], None) if match else ("", None)


def analyze(path, keyword=None, until=None, timeline=None):
    stats = dict(log=str(path), lines=0, continuations=0, blank_lines=0, orphan_lines=0,
                 total_records=0, records=0, excluded_by_date=0, excluded_by_keyword=0)
    counts, stages, files, debug, commands = (Counter() for _ in range(5))
    groups = {}
    for n, wall, date, debug_src, msg in records(path, stats):
        stats["total_records"] += 1
        if until and (stamp := date_key(date)) and stamp > until:
            stats["excluded_by_date"] += 1
            continue
        if keyword and keyword.casefold() not in f"{wall} {date} {debug_src} {msg}".casefold():
            stats["excluded_by_keyword"] += 1
            continue
        stats["records"] += 1
        phase = "startup" if date == "no_game_date" else ("runtime" if date else "unknown")
        # Keep literal IDs, file lines and numeric arguments intact, even for long messages.
        key = phase, debug_src, msg
        if key not in groups:
            filename, source_line = origin(msg)
            groups[key] = dict(phase=phase, category=classify(msg + " " + debug_src),
                               message=msg, source=filename, source_line=source_line, debug_source=debug_src,
                               first_line=n, first_date=date, first_time=wall, count=0)
        item = groups[key]
        item["count"] += 1
        item.update(last_line=n, last_date=date, last_time=wall)
        counts[item["category"]] += 1
        if timeline is not None and phase == "runtime":
            time_key = (wall, date)
            timeline.setdefault(time_key, Counter())[item["category"]] += 1
        stages[phase] += 1
        if item["source"]:
            files[item["source"]] += 1
        if debug_src:
            debug[debug_src] += 1
        if item["category"] == "AI 无效命令":
            commands[msg.rsplit(":", 1)[-1].strip()] += 1
    stats.update(counts=dict(counts.most_common()), phases=dict(stages), group_count=len(groups),
                 files=dict(files.most_common()), debug_sources=dict(debug.most_common()),
                 commands=dict(commands.most_common()))
    return stats, groups


def compare(groups, other):
    added = Counter()
    for key, group in groups.items():
        old = other.get(key, {}).get("count", 0)
        group.update(baseline_count=old, delta=group["count"] - old)
        if not old:
            added[group["phase"]] += group["count"]
    return {"new_groups": len(groups.keys() - other.keys()), "new_records": sum(added.values()),
            "new_by_phase": dict(added), "baseline_only_groups": len(other.keys() - groups.keys())}


def changed_summary(groups, changed):
    """Annotate complete paths only, never filter records or infer ownership."""
    lookup = {}
    for item in changed:
        raw = str(item).strip().replace("\\", "/")
        if not playset.safe_rel(raw) or "/" not in raw.strip("./") or ":" in raw:
            raise ValueError("--changed 需要模组根目录下的完整相对路径，例如 common/ideas/demo.txt")
        rel = Path(raw).as_posix()
        lookup.setdefault(rel.casefold(), rel)
    hits = Counter()
    for group in groups:
        source = group.get("source") or ""
        key = Path(source.replace("\\", "/")).as_posix().casefold()
        if key in lookup:
            group["changed_path"] = lookup[key]
            hits[lookup[key]] += group["count"]
    return {"matched_records": sum(hits.values()), "by_path": dict(hits),
            "unmatched": [p for p in lookup.values() if p not in hits]}


def get_report(path, *, baseline=None, until=None, keyword=None, user=None, game=None, timeline=None,
               changed=()):
    if until and not date_key(until):
        raise ValueError("截止日期请使用 YYYY.MM.DD 或 YYYY.MM.DD.HH")
    cutoff = date_key(until) if until else None
    data, groups = analyze(path, keyword, cutoff, timeline)
    session = playset.summarize(path.parent, user, game)
    data.update(skill_version=version(), session=session, until=until, keyword=keyword,
                sources={name: playset.source_info(name, session) for name in data["files"]})
    if baseline:
        base, prior = analyze(baseline, keyword, cutoff)
        base_info = playset.session_info(baseline.parent)
        base["session"] = base_info
        data["baseline"] = base
        comparison = compare(groups, prior)
        for k in ("version", "dlcs", "mods"):
            left, right = session[k], base_info[k]
            comparison[k + "_match"] = None if not left or not right else (
                set(left) == set(right) if k == "dlcs" else left == right)
        left, right = session["mods"], base_info["mods"]
        comparison["mod_names_match"] = set(left) == set(right) if left and right else None
        comparison["mod_order_match"] = (left == right) if comparison["mod_names_match"] else None
        data["comparison"] = comparison
    data["groups"] = sorted(groups.values(), key=lambda v: (-v["count"], v["first_line"]))
    if changed:
        data["changed"] = changed_summary(data["groups"], changed)
    return data


def display(result, show):
    print(f"日志 {result['log']}")
    print(f"{result['lines']} 行，筛选后 {result['records']} 条，{result['group_count']} 组，"
          f"续行 {result['continuations']}，日期排除 {result['excluded_by_date']}")
    session = result["session"]
    print("游戏版本", session["version"] or "未知", "已确认模组名", len(session["mods"]),
          "已解析目录", len(session["resolved"]), "DLC 记录", len(session["dlcs"]))
    for x in session["resolved"]:
        print(f"  {x['name']}  {x['entry']}  加载清单中同路径 AI 文件 {len(x['loaded_ai'])}")
    if session["unresolved"]:
        print("未能唯一定位", "、".join(session["unresolved"]))
    if "changed" in result:
        change = result["changed"]
        print("改动路径命中记录", change["matched_records"], "，仅作定位线索")
        for rel, count in change["by_path"].items():
            print(" ", rel, count)
        for rel in change["unmatched"]:
            print("  未直接命中", rel)
    print("按记录统计")
    for name, count in result["counts"].items():
        print(f"  {count:7}  {name}")
    if "comparison" in result:
        c = result["comparison"]
        print("与对照相比，未见过的正文", c["new_groups"], "组，共", c["new_records"], "条")
        for key in ("version", "dlcs", "mods"):
            print(" ", key, {True: "相同", False: "不同", None: "未知"}[c[key + "_match"]])
        if c["mod_order_match"] is False:
            print("模组名称集合相同，系统日志中的列出顺序不同，请核对实际覆盖顺序。")
        print("对照差异仅作排查线索，请核对相同观察期和游戏条件。")
    for item in result["groups"][:show]:
        diff = f"  对照 {item['baseline_count']}" if "baseline_count" in item else ""
        print(f"  {item['count']} 次{diff}  L{item['first_line']}–{item['last_line']}  "
              f"{item['first_date']}–{item['last_date']}  {item['message'][:190]}")
    if "comparison" in result and show:
        for item in [x for x in result["groups"] if not x["baseline_count"]][:show]:
            print(f"  对照未见  L{item['first_line']}  {item['count']} 次  {item['message'][:160]}")
    if any(name.startswith("科技树") for name in result["counts"]):
        print("科技树记录需结合网格、页面条件和初始化顺序核实，见 references/tech-tree-ui.md。")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    configure(ap)
    ap.add_argument("log", nargs="?", type=Path)
    ap.add_argument("--baseline", type=Path, help="对照局 error.log")
    ap.add_argument("--until", help="两局共同截止游戏日期，包含该日或该小时")
    ap.add_argument("--user-dir", type=Path, help="供查找入口的玩家目录")
    ap.add_argument("--game", type=Path, default=_paths.find_game_dir())
    ap.add_argument("--game-log", type=Path, help="同时按局分析指定的 game.log")
    ap.add_argument("--axt1", action="store_true", help="解析可选 AXT1 遥测")
    ap.add_argument("--changed", action="append", default=[], help="改动文件的完整模组相对路径，可重复，不筛除其它记录")
    ap.add_argument("--keyword")
    ap.add_argument("--show", type=int, default=5, help="仅限制屏幕明细条数")
    ap.add_argument("--json", type=Path, help="完整报告，指定新文件")
    args = ap.parse_args(argv)
    user = args.user_dir or _paths.find_user_dir()
    if args.show < 0 or (args.axt1 and not args.game_log):
        ap.error("--show 不能为负数，--axt1 需配合 --game-log")
    if not args.log and not user:
        ap.error("请指定 error.log")
    path = args.log or user / "logs/error.log"
    if any(f and re.fullmatch(r"game(?:\.\d+)?\.log", f.name, re.I) for f in (path, args.baseline)):
        ap.error("请将 game.log 传给 --game-log，或单独运行 game_log.py")
    # An archived session must not silently inherit the current playset.
    if not args.user_dir and (not user or path.parent.resolve() != (user / "logs").resolve()):
        user = None
    if user:
        user = user.expanduser().resolve()
    try:
        timeline = {} if args.game_log else None
        result = get_report(path, baseline=args.baseline, until=args.until, keyword=args.keyword,
                            user=user, game=args.game, timeline=timeline, changed=args.changed)
        display(result, args.show)
        if args.game_log:
            if args.game_log.parent.resolve() != path.parent.resolve():
                print("两份日志位于不同目录，请确认来自同一运行会话。")
            import game_log
            result["game_log"] = game_log.inspect(args.game_log, args.axt1, timeline)
            game_log.display(result["game_log"])
        if args.json:
            save_report(args.json, result, args.game)
            print("JSON", args.json)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
