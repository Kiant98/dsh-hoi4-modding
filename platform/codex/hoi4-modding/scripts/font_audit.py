#!/usr/bin/env python3
"""核对简体中文字体链、字形和 BMFont 行高基线。只读原始文件。"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import _paths
import pdx_parser as pdx
from _reports import configure, save_report, version
from playset import safe_rel

FONT_RE = re.compile(r'\b(?:button)?font\s*=\s*"?([\w.-]+)', re.I)

METRIC = re.compile(rb"\b(lineHeight|base)\s*=\s*(-?\d+)")


def scan(mod):
    hits = []
    for root in (mod / "interface", mod / "gfx"):
        for path in sorted(root.rglob("*.gui")):
            with path.open(encoding="utf-8-sig", errors="replace") as stream:
                for lineno, line in enumerate(stream, 1):
                    for m in FONT_RE.finditer(line.split("#", 1)[0]):
                        hits.append({"file": path.relative_to(mod).as_posix(), "line": lineno, "font": m[1]})
    return hits


def file_layers(roots):
    """Resolve files in caller-provided load order, including directory replacements."""
    layers = []
    for root in roots:
        folders = []
        desc = root / "descriptor.mod"
        if desc.is_file():
            tree, _ = pdx.parse_file(desc)
            folders = [value.strip("/").replace("\\", "/") for value in tree.all_scalars("replace_path")]
        layers.append((root, folders))
    return layers


def resolve(rel, layers):
    if not safe_rel(rel):
        return None
    for root, folders in reversed(layers):
        path = root / rel
        if path.is_file():
            return path
        if any(rel == folder or rel.startswith(folder + "/") for folder in folders):
            break
    return None


def font_data(path, required):
    if not path:
        return {"status": "missing"}
    data = path.read_bytes()
    if data.startswith(b"BMF"):
        return {"status": "binary_unchecked"}
    metrics = {k.decode(): int(n) for k, n in METRIC.findall(data[:4096])}
    ids, page_map, rows, issues = set(), {}, [], []
    declared_pages = declared_count = None
    for line in data.decode("utf-8-sig", errors="replace").splitlines():
        fields = line.split(None, 1)
        if len(fields) < 2 or fields[0] not in {"page", "common", "chars", "char"}:
            continue
        kind, body = fields
        attrs = {k: v.strip('"') for k, v in re.findall(r'(\w+)\s*=\s*("[^"]*"|\S+)', body)}
        def number(key):
            val = attrs.get(key, "")
            return int(val) if re.fullmatch(r"-?\d{1,10}", val, re.ASCII) else None
        if kind == "common":
            declared_pages = number("pages")
        elif kind == "chars":
            declared_count = number("count")
        elif kind == "page":
            index = number("id")
            if index is None or index < 0 or index in page_map:
                issues.append(f"页号缺失、为负或重复 {index}")
            else:
                page_map[index] = attrs.get("file", "").replace("\\", "/")
        elif kind == "char" and number("id") is not None:
            rows.append((number("id"), number("page")))
    if not rows and not metrics:
        return {"status": "unreadable"}
    if declared_count is not None and declared_count != len(rows):
        issues.append(f"声明字符数 {declared_count}，读到 {len(rows)} 行字形")
    if page_map and declared_pages is not None and len(page_map) != declared_pages:
        issues.append(f"声明页数 {declared_pages}，页记录 {len(page_map)}")
    invalid, by_page = {}, {}
    for glyph, page in rows:
        if page is None:
            if len(page_map) > 1 or (declared_pages or 0) > 1:
                invalid["未指定"] = invalid.get("未指定", 0) + 1
                continue
            page = 0
        if page < 0 or (page_map and page not in page_map) or (
                declared_pages is not None and page >= declared_pages):
            invalid[str(page)] = invalid.get(str(page), 0) + 1
            continue
        ids.add(glyph)
        if glyph in required:
            by_page.setdefault(str(page), []).append(chr(glyph))
    for index, count in invalid.items():
        issues.append(f"{count} 个字形引用未声明或越界页 {index}")
    return {"status": "read" if rows and len(metrics) == 2 else "partial",
            **metrics, "basic_cjk": sum(0x4E00 <= i <= 0x9FFF for i in ids),
            "page_files": {str(k): v for k, v in page_map.items()}, "page_issues": issues,
            "sample_by_page": by_page, "glyph_rows": len(rows),
            "present": sorted(chr(i) for i in required & ids)}


def page_textures(part, layers):
    """Old exports can omit page records or carry the source atlas filename."""
    rel = Path(part["name"])
    pages = part.get("page_files") or {"0": ""}
    textures = {}
    for index, name in pages.items():
        candidates = []
        if name and safe_rel(name) and ":" not in name:
            candidates.append((rel.parent / name).as_posix())
        if len(pages) == 1:
            candidates.extend(rel.with_suffix(ext).as_posix() for ext in (".dds", ".tga"))
        else:
            candidates.append((rel.parent / f"{rel.stem}_{index}.dds").as_posix())
        hit = next((p for key in candidates if (p := resolve(key, layers))), None)
        textures[index] = str(hit) if hit else None
    return textures


def chains(layers, warnings):
    files = {p.relative_to(root).as_posix() for root, _ in layers
             for p in (root / "interface").rglob("*.gfx")}
    for rel in sorted(files):
        path = resolve(rel, layers)
        if not path:
            continue
        raw = path.read_bytes()
        if b"bitmapfont" not in raw.lower():
            continue
        tree, errors = pdx.parse_text(raw.decode("utf-8-sig", errors="replace"), str(path))
        if errors:
            warnings.append(f"{path} 有语法异常，部分定义可能无法读取")
        for entry in tree.walk():
            key = entry.key.lower()
            block = entry.block
            if key not in {"bitmapfont", "bitmapfont_override"} or not block:
                continue
            languages = block.first_block("languages")
            if languages and "l_simp_chinese" not in [v.scalar for v in languages.pairs()]:
                continue
            name = block.first_scalar("name")
            group = block.first_block("fontfiles")
            items = [e.scalar for e in group.pairs()] if group else [block.first_scalar("path")]
            items = [x.replace("\\", "/") for x in items if x]
            if name and items:
                yield {"font": name, "file": str(path), "line": entry.line,
                       "override": key == "bitmapfont_override", "files": items}


def audit(mod, game=None, dependencies=(), sample=""):
    roots = list(dict.fromkeys(p.resolve() for p in (game, *dependencies, mod) if p))
    layers = file_layers(roots)
    hits = scan(mod) if mod else []
    needed = {item["font"] for item in hits}
    required = {ord(v) for v in sample if not v.isspace()}
    cache, definitions, warnings = {}, {}, []
    for chain in chains(layers, warnings):
        name = chain["font"]
        previous = definitions.get(name)
        if previous and previous["override"] and not chain["override"]:
            continue
        if previous and previous["override"] == chain["override"]:
            warnings.append(f"{name} 有多个候选定义，请核对加载顺序与语言条件")
            # Prefer a later supplied mod when relative filenames differ.
            priority = lambda row: max(i for i, root in enumerate(roots)
                                       if Path(row["file"]).is_relative_to(root))
            if priority(previous) > priority(chain):
                continue
        definitions[name] = chain

    metrics, missing, support, details, gaps = [], [], set(), [], {}
    page_issues, texture_gaps = [], []
    for name, chain in sorted(definitions.items()):
        parts = []
        for item in chain["files"]:
            rel = item if item.lower().endswith(".fnt") else item + ".fnt"
            path = resolve(rel, layers)
            if path not in cache:
                cache[path] = font_data(path, required)
            parts.append({"name": rel, "path": str(path) if path else None, **cache[path]})
        touched = not mod or name in needed or Path(chain["file"]).is_relative_to(mod.resolve()) or any(
            f["path"] and Path(f["path"]).is_relative_to(mod.resolve()) for f in parts)
        if any(part.get("basic_cjk", 0) for part in parts):
            support.add(name)
        if not touched:
            continue
        details.append({**chain, "files": parts})
        present = set()
        for part in parts:
            if part["status"] in {"read", "partial"}:
                part["textures"] = page_textures(part, layers)
                for msg in part["page_issues"]:
                    page_issues.append({"font": name, "file": part["name"], "message": msg})
                for index, texture in part["textures"].items():
                    if not texture:
                        texture_gaps.append({"font": name, "file": part["name"], "page": index,
                                             "sample": part["sample_by_page"].get(index, [])})
            present.update(part.get("present", []))
            if part["status"] != "read":
                missing.append({"font": name, "file": part["name"], "status": part["status"]})
            for field in ("lineHeight", "base"):
                if field in part and field in parts[0] and part[field] != parts[0][field]:
                    metrics.append({"font": name, "metric": field, "first": parts[0]["name"],
                                    "expected": parts[0][field], "file": part["name"], "actual": part[field],
                                    "definition": chain["file"], "line": chain["line"]})
        absent = {chr(i) for i in required} - present
        if absent and all(part["status"] == "read" for part in parts):
            gaps[name] = "".join(sorted(absent))
    return {"skill_version": version(), "source": [str(p) for p in roots],
            "references": hits, "supported": sorted(support), "unsupported": sorted(needed - support),
            "chains": details, "metric_issues": metrics, "unchecked": missing,
            "missing_sample": gaps, "warnings": warnings, "page_issues": page_issues,
            "unresolved_textures": texture_gaps}


def load_supported(game):
    report = audit(None, game)
    return set(report["supported"]), str(game) if game else "未指定游戏目录"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    configure(ap)
    ap.add_argument("mod", nargs="?", type=Path)
    ap.add_argument("--game", type=Path, default=_paths.find_game_dir())
    ap.add_argument("--dependency", type=Path, action="append", default=[], help="依加载顺序重复指定依赖目录")
    ap.add_argument("--sample", default="", help="核对指定文本所需字形")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--list-supported", action="store_true", help="列出已读到基本汉字的字体")
    args = ap.parse_args(argv)
    if not args.mod and not args.list_supported:
        ap.error("请给出模组目录，或使用 --list-supported")
    for path in (args.game, *args.dependency, args.mod):
        if path and not path.is_dir():
            ap.error(f"目录不存在 {path}")
    try:
        data = audit(args.mod, args.game, args.dependency, args.sample)
        if args.json:
            save_report(args.json, data, args.game)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    if args.list_supported:
        print("已读到基本汉字的字体", len(data["supported"]))
        print("\n".join(data["supported"]))
        return 0 if data["supported"] else 1
    print("GUI 引用", len(data["references"]), "字体链", len(data["chains"]),
          "度量不一致", len(data["metric_issues"]), "未完整读取", len(data["unchecked"]))
    print("分页待核对", len(data["page_issues"]), "贴图未定位", len(data["unresolved_textures"]))
    for row in data["page_issues"][:5]:
        print(" ", row["font"], row["file"], row["message"])
    for row in data["unresolved_textures"][:5]:
        print("  请核对贴图", row["file"], "页", row["page"])
    for issue in data["metric_issues"][:8]:
        print(f"  {issue['font']}  {issue['file']}  {issue['metric']} "
              f"{issue['actual']}，首文件 {issue['expected']}")
    for item in data["unchecked"][:5]:
        print("  未完整读取", item["font"], item["file"], item["status"])
    if data["unsupported"]:
        print("未确认基本汉字覆盖", "、".join(data["unsupported"]))
    for name, chars in data["missing_sample"].items():
        print("样本文字未找到", name, chars)
    for warning in data["warnings"][:5]:
        print("提示", warning)
    if not data["chains"] and not data["references"]:
        print("没有匹配的字体定义或 GUI 引用")
    return int(any(data[k] for k in ("unsupported", "metric_issues", "unchecked", "missing_sample", "warnings", "page_issues", "unresolved_textures")))


if __name__ == "__main__":
    raise SystemExit(main())
