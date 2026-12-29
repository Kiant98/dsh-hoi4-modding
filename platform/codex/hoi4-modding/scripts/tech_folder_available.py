"""Report folder flags. Only explicitly mapped, simple available conditions may be rewritten."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

import pdx_parser as pdx
from _paths import find_game_dir


def scan(data, mapping):
    text = data.decode("utf-8-sig")
    tokens, errors = pdx.tokenize(text)
    if errors or pdx.parse_text(text)[1]:
        raise ValueError("脚本有语法错误，拒绝改写")
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    stack, edits = [], []
    for i, token in enumerate(tokens):
        if token.kind == "{":
            key = tokens[i - 2].value if i >= 2 and tokens[i-1].value == "=" else None
            stack.append(key)
        elif token.kind == "}":
            stack.pop()
        elif (len(stack) == 3 and stack[0] == "technology_folders" and stack[2] == "available"
              and token.kind == "id" and token.value == "has_country_flag" and i+2 < len(tokens)
              and tokens[i+1].value == "=" and tokens[i+2].kind == "id"):
            value = tokens[i+2]
            flag = value.value
            print(token.line, stack[1], flag, "→", mapping.get(flag, "保留"))
            if flag in mapping:
                for t, replacement in [(token, "original_tag"), (value, mapping[flag])]:
                    pos = offsets[t.line-1] + t.col-1
                    if text[pos:pos+len(t.value)] != t.value:
                        raise ValueError("无法定位原始字符")
                    edits.append((pos, len(t.value), replacement))
    for pos, n, replacement in reversed(edits):
        text = text[:pos] + replacement + text[pos+n:]
    return text.encode("utf-8-sig" if data.startswith(b"\xef\xbb\xbf") else "utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mod", type=Path)
    ap.add_argument("--map", action="append", default=[], metavar="FLAG=TAG")
    mode = ap.add_mutually_exclusive_group()
    for name in ("check", "apply", "revert"):
        mode.add_argument("--"+name, action="store_true")
    args = ap.parse_args(argv)
    root = args.mod.resolve()
    tags = root / "common/technology_tags"
    game = find_game_dir()
    if not tags.is_dir() or (game and root.is_relative_to(game.resolve())):
        ap.error("需要模组的 common/technology_tags 目录")
    backups = root.parent / ("." + root.name + "-tech-backups")
    if backups.resolve() != backups or tags.resolve() != tags:
        ap.error("不支持链接目录")
    mapping = {}
    for pair in args.map:
        if not re.fullmatch(r"[a-zA-Z0-9_]+=[A-Z][A-Z0-9]{2}", pair):
            ap.error("请用 --map FLAG=TAG 给出准确映射")
        flag, tag = pair.split("=")
        if flag in mapping:
            ap.error("重复映射")
        mapping[flag] = tag
    if args.apply and not mapping:
        ap.error("--apply 需要显式 --map FLAG=TAG，不能从名称猜测")
    changes = {}
    if args.revert:
        records = sorted(backups.glob("*/changes.json"), key=lambda p: p.stat().st_mtime_ns)
        if not records:
            ap.error("无备份")
        record = records[-1]
        for name, expected in json.loads(record.read_text(encoding="utf8")).items():
            if not re.fullmatch(r'[^:/\\]+\.txt', name, re.I):
                ap.error("备份路径异常")
            path = tags / name
            if path.resolve() != path or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                ap.error("改写后文件有变动，保留当前版本")
            changes[path] = (record.parent / name).read_bytes()
    else:
        for path in sorted(tags.glob("*.txt")):
            if path.resolve() != path:
                ap.error("拒绝链接文件")
            print(path.name)
            raw = path.read_bytes()
            new = scan(raw, mapping)
            if raw != new:
                changes[path] = new
        if not args.apply or not changes:
            print("未写入，待改文件", len(changes))
            return 0
        backups.mkdir(exist_ok=True)
        folder = Path(tempfile.mkdtemp(dir=backups))
        print("备份", folder)
        for path in changes:
            (folder / path.name).write_bytes(path.read_bytes())
        record = folder / "changes.json"
        record.write_text(json.dumps({p.name: hashlib.sha256(v).hexdigest()
                                      for p, v in changes.items()}), encoding="utf8")
    originals = {}
    try:
        for path, new in changes.items():
            originals[path] = path.read_bytes()
            with tempfile.NamedTemporaryFile(dir=tags, delete=False) as tmp:
                tmp.write(new)
            os.replace(tmp.name, path)
        if args.revert:
            record.rename(record.with_suffix(".restored"))
    except OSError:
        for path, data in originals.items():
            path.write_bytes(data)
        raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
