#!/usr/bin/env python3
"""按标识符查询本机游戏文档及实际用例。不写索引，不下载外部规则。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

import _paths
from _reports import configure, version


def lookup(game, token, folder=None, limit=4):
    if not re.fullmatch(r"[\w.:@-]+", token) or limit < 1:
        raise ValueError("请输入单个标识符，条数需为正整数")
    if not game or not (game / "common").is_dir():
        raise ValueError("需要游戏根目录，请指定 --game")
    game = game.resolve()
    if folder:
        target = (game / folder).resolve()
        if not target.is_relative_to(game) or not target.is_dir():
            raise ValueError("--folder 需要游戏根目录内的脚本目录")
        roots = [target]
    else:
        roots = [game / k for k in ("common", "events", "history", "interface")]
    pattern = re.compile(r"(?<![\w])" + re.escape(token) + r"(?![\w])", re.I)
    heading = re.compile(r"^\s*#{1,6}\s+`?" + re.escape(token) + r"`?(?:\s|$)", re.I)
    match_bytes = re.compile(rb"(?<!\w)" + re.escape(token.encode()) + rb"(?!\w)", re.I)
    result = {"skill_version": version(), "game": str(game), "game_version": _paths.game_version(game),
              "revision": _paths.revision(game), "query": token, "docs": [], "examples": [],
              "skipped": [], "searched": [p.relative_to(game).as_posix() for p in roots]}
    docs = sorted((game / "documentation").glob("*.md")) + sorted((game / "common").rglob("*.md"))
    matches = []
    for path in docs:
        try:
            lines = path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            result["skipped"].append(str(path))
            continue
        candidates = [(0 if heading.match(line) else 1, i) for i, line in enumerate(lines) if pattern.search(line)]
        if candidates:
            rank, i = min(candidates)
            matches.append((rank, {"file": path.relative_to(game).as_posix(), "line": i + 1,
                                   "text": "\n".join(lines[i:i+6])[:500]}))
    result["docs"] = [row for _, row in sorted(matches, key=lambda a: a[0])[:limit]]
    for root in roots:
        for path in sorted(root.rglob("*")):
            if path.suffix.lower() not in {".txt", ".gfx", ".gui", ".lua", ".asset"} or not path.is_file():
                continue
            try:
                raw = path.read_bytes()
            except OSError:
                result["skipped"].append(str(path))
                continue
            if not match_bytes.search(raw):
                continue
            lines = raw.decode("utf-8-sig", errors="replace").splitlines()
            for i, line in enumerate(lines):
                code = line.partition("--" if path.suffix == ".lua" else "#")[0]
                if pattern.search(code):
                    result["examples"].append({"file": path.relative_to(game).as_posix(),
                                               "line": i + 1, "text": line.strip()[:260]})
                    break
            if len(result["examples"]) >= limit:
                return result
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    configure(ap)
    ap.add_argument("token")
    ap.add_argument("--game", type=Path, default=_paths.find_game_dir())
    ap.add_argument("--folder", help="只在指定相对目录找实例，文档始终全查")
    ap.add_argument("--limit", type=int, default=4, help="各列最多返回的文件数")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    try:
        data = lookup(args.game, args.token, args.folder, args.limit)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(data["game_version"], data["query"], "跳过", len(data["skipped"]))
        for key, title in (("docs", "文档"), ("examples", "脚本")):
            print(title, "命中文件", len(data[key]))
            for entry in data[key]:
                print(f"{entry['file']}:{entry['line']}  {entry['text']}")
    return int(not (data["docs"] or data["examples"]))


if __name__ == "__main__":
    raise SystemExit(main())
