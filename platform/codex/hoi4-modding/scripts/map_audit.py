#!/usr/bin/env python3
"""只读核对 HOI4 省份、州、胜利点、省级建筑、战略区域及邻接表。"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import _paths
import pdx_parser as pdx
from _reports import configure, version
from resource_layers import covers, normal, replacements
from playset import safe_rel


def audit(game=None, mod=None, dependencies=(), bitmap=False):
    roots = [Path(r).resolve() for r in (game, *dependencies, mod) if r]
    if not roots or any(not root.is_dir() for root in roots) or len(set(roots)) != len(roots):
        raise ValueError("需要不同且可读的游戏、依赖或模组目录")
    layers = [(root, replacements(root)) for root in roots]
    issues, skipped = [], []
    result = {"skill_version": version(), "game_version": _paths.game_version(game) if game else "unknown",
              "roots": list(map(str, roots)), "issues": issues, "unchecked": skipped}

    def report(code, path, line, msg):
        issues.append({"code": code, "path": str(path), "line": line, "message": msg})

    def single(rel):
        for base, masks in reversed(layers):
            if (base / rel).is_file():
                return base / rel
            if any(covers(mask, normal(rel)) for mask in masks):
                break
        return None

    def merged(folder):
        files = {}
        for base, masks in layers:
            files = {k: v for k, v in files.items() if not any(covers(m, k) for m in masks)}
            for p in sorted((base / folder).rglob("*.txt")):
                files[normal(p.relative_to(base).as_posix())] = p
        return files.values()

    default = single("map/default.map")
    layout, errors = pdx.parse_file(default) if default else (pdx.Block(), [])
    for error in errors:
        report("parse", default, error.line, error.message)

    def map_file(key, fallback):
        filename = (layout.first_scalar(key) or fallback).replace("\\", "/")
        if not safe_rel(filename) or ":" in filename:
            raise ValueError(f"default.map 包含异常路径 {filename}")
        path = single("map/" + filename)
        if not path:
            skipped.append("map/" + filename)
        return path

    def rows(path):
        if path:
            with path.open(encoding="utf-8-sig", errors="replace", newline="") as stream:
                for n, cols in enumerate(csv.reader(stream, delimiter=";"), 1):
                    if cols and cols[0].strip() and not cols[0].lstrip().startswith("#"):
                        yield n, [c.strip() for c in cols]

    provinces, colours = set(), {}
    definition = map_file("definitions", "definition.csv")
    for n, cols in rows(definition):
        try:
            pid = int(cols[0])
            rgb = tuple(map(int, cols[1:4]))
            if pid < 0 or len(rgb) != 3 or any(i < 0 or i > 255 for i in rgb):
                raise ValueError
        except ValueError:
            report("province.row", definition, n, "核对省份 ID 和 RGB")
            continue
        if pid in provinces:
            report("province.duplicate", definition, n, f"重复省份 {pid}")
        if rgb in colours:
            report("province.rgb", definition, n, f"{pid} 与 {colours[rgb]} 颜色相同")
        provinces.add(pid)
        colours[rgb] = pid
    if not provinces:
        skipped.append("无有效省份表，跳过省份 ID 存在性检查")

    def check_id(value, path, line):
        if provinces and value not in provinces:
            report("province.unknown", path, line, f"省份表中没有 {value}")

    for folder, kind in (("history/states", "state"), ("map/strategicregions", "strategic_region")):
        ids, members = {}, {}
        for path in merged(folder):
            tree, errors = pdx.parse_file(path)
            for e in errors:
                report("parse", path, e.line, e.message)
            for entry in tree.get_all(kind):
                block = entry.block
                if not block:
                    continue
                obj = block.first_scalar("id")
                if not obj or not obj.isdecimal():
                    report(kind + ".id", path, entry.line, "缺少数值 ID")
                    continue
                obj = int(obj)
                if obj in ids:
                    report(kind + ".duplicate", path, entry.line, f"重复 ID {obj}，另见 {ids[obj]}")
                ids[obj] = str(path)
                own = set()
                for group in block.get_all("provinces"):
                    if not group.block:
                        continue
                    for atom in group.block.pairs():
                        if atom.op or not atom.key.isdecimal():
                            report(kind + ".list", path, atom.line, f"请核对省份列表项 {atom.key}")
                            continue
                        pid = int(atom.key)
                        check_id(pid, path, atom.line)
                        if pid in members:
                            report(kind + ".overlap", path, atom.line, f"省份 {pid} 重复分配给 {members[pid]} 和 {obj}")
                        members[pid] = obj
                        own.add(pid)
                if kind != "state":
                    continue
                for history in block.get_all("history"):
                    if not history.block:
                        continue
                    for e in history.block.walk():
                        if not e.block:
                            continue
                        if e.key == "victory_points":
                            fields = [a for a in e.block.pairs() if not a.op]
                            if len(fields) != 2 or not fields[0].key.isdecimal():
                                report("state.vp_format", path, e.line, "核对胜利点的省份和分值")
                            elif int(fields[0].key) not in own:
                                report("state.vp", path, e.line, f"胜利点 {fields[0].key} 不在州 {obj} 内")
                        elif e.key == "buildings":
                            for site in e.block.pairs():
                                if site.block and site.key.isdecimal() and int(site.key) not in own:
                                    report("state.building", path, site.line, f"省级建筑 {site.key} 不在州 {obj} 内")
        result[kind] = {"ids": len(ids), "members": len(members)}
        if not ids:
            skipped.append(folder)
    adjacency = map_file("adjacencies", "adjacencies.csv")
    for n, cols in rows(adjacency):
        if cols[0].casefold() in {"from", "-1"}:
            continue
        if len(cols) < 4:
            report("adjacency.row", adjacency, n, "缺少端点或经过省份列")
            continue
        for i in (0, 1, 3):
            if i == 3 and cols[i] in {"", "-1"}:
                continue
            if cols[i].isdecimal():
                check_id(int(cols[i]), adjacency, n)
            else:
                report("adjacency.id", adjacency, n, f"核对省份列 {i + 1}")
    result["provinces"] = len(provinces)
    result["bitmap"] = False
    if bitmap and provinces:
        from PIL import Image
        path = map_file("provinces", "provinces.bmp")
        if path:
            with Image.open(path) as im:
                palette = im.convert("RGB").getcolors(maxcolors=len(colours) + 10000)
            if palette is None:
                report("bitmap.palette", path, 1, "颜色数异常，请排查抗锯齿或有损转换")
            else:
                result["bitmap"] = True
                used = {rgb for _, rgb in palette}
                for rgb in sorted(used - colours.keys()):
                    report("bitmap.unknown", path, 1, f"未登记颜色 {rgb}")
                for rgb in sorted(colours.keys() - used):
                    if colours[rgb] != 0:
                        report("bitmap.unused", path, 1, f"位图未检出省份 {colours[rgb]} 的颜色 {rgb}")
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    configure(ap)
    ap.add_argument("mod", nargs="?", type=Path)
    ap.add_argument("--game", type=Path, default=_paths.find_game_dir())
    ap.add_argument("--dependency", type=Path, action="append", default=[])
    ap.add_argument("--bitmap", action="store_true", help="另查省份位图 RGB，需要 Pillow")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        data = audit(args.game, args.mod, args.dependency, args.bitmap)
    except (ImportError, ValueError, OSError, csv.Error) as exc:
        ap.error(str(exc))
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print("省份记录", data["provinces"], "州", data["state"]["ids"],
              "战略区", data["strategic_region"]["ids"], "待复核", len(data["issues"]))
        for issue in data["issues"][:25]:
            print(f"{issue['path']}:{issue['line']} {issue['code']} {issue['message']}")
        for skipped in data["unchecked"]:
            print("未检查", skipped)
    return int(bool(data["issues"] or data["unchecked"]))


if __name__ == "__main__":
    raise SystemExit(main())
