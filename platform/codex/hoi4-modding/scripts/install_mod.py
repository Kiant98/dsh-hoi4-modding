"""Reversible local installs. Only entries created by this tool can be replaced or removed."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from _paths import find_user_dir


def linked(path):
    return path.is_symlink() or (
        path.exists() and getattr(path.lstat(), "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_tree(root):
    for parent, dirs, files in os.walk(root):
        if any(linked(Path(parent) / item) for item in dirs + files):
            raise ValueError("源目录或副本中含链接或联接点，未继续")


def execute(args):
    src = args.mod.expanduser().resolve()
    user = args.user_dir.expanduser().resolve()
    name = src.name
    mods = user / "mod"
    target = mods / name
    outer = mods / (name + ".mod")
    control = user / ".hoi4-modding"
    record = control / (name + ".json")
    config = user / "dlc_load.json"
    if not name or any(linked(p) for p in (mods, target, outer, control, record, config)):
        raise ValueError("安装入口必须为普通路径")
    if src == target or src in target.parents or target in src.parents or src.is_relative_to(control):
        raise ValueError("源与目标路径相同、相互包含或位于备份区")
    if any('"' in str(p) or '\n' in str(p) for p in (target, src)):
        raise ValueError("路径含不支持的字符")
    previous = None
    if record.exists():
        previous = json.loads(record.read_text(encoding="utf-8"))
        if (previous["source"] != str(src) or type(previous["link"]) is not bool
                or not outer.is_file() or previous["entry"] != digest(outer)):
            raise ValueError("来源或入口不匹配，已保留现有文件")
        if not previous["link"]:
            descriptor = target / "descriptor.mod"
            if not descriptor.is_file() or digest(descriptor) != previous["descriptor"]:
                raise ValueError("副本描述文件已变更，已保留")
        if not args.uninstall and (not args.force or previous["link"] != args.link):
            raise ValueError("已安装，仅 --force 可更新同来源、同模式的副本或入口")
    elif args.uninstall or outer.exists() or (not args.link and target.exists()):
        raise ValueError("无可验证的安装记录或目标已被占用，未修改")
    link = previous["link"] if previous else args.link
    if not args.uninstall:
        text = (src / "descriptor.mod").read_text(encoding="utf-8-sig")
        if not re.search(r'(?m)^\s*name\s*=', text):
            raise ValueError("缺少模组名称")
        if not link:
            verify_tree(src)
        text = re.sub(r'(?m)^[ \t]*path\s*=.*$', '', text)
        text = text.rstrip() + f'\npath="{(src if link else target).as_posix()}"\n'

    payload = None
    entry = f"mod/{name}.mod"
    if args.enable or (args.uninstall and config.exists() and previous.get("enabled_here")):
        data = json.loads(config.read_text(encoding="utf-8-sig")) if config.exists() else {}
        if not isinstance(data, dict) or not isinstance(data.get("enabled_mods", []), list):
            raise ValueError("dlc_load.json 格式异常")
        enabled = data.setdefault("enabled_mods", [])
        if args.uninstall and entry in enabled:
            enabled.remove(entry)
        elif args.enable and entry not in enabled:
            enabled.append(entry)
        else:
            data = None
        if data is not None:
            data.setdefault("disabled_dlcs", [])
            payload = json.dumps(data, ensure_ascii=False, indent=2)
    print("卸载" if args.uninstall else "安装", src, "→", outer, "仅入口" if link else target)
    if args.dry_run:
        print("预览，未写入")
        return 0

    mods.mkdir(parents=True, exist_ok=True)
    control.mkdir(exist_ok=True)
    # Use one filesystem for staging and backups. No recursive delete, even on uninstall.
    backup = Path(tempfile.mkdtemp(prefix="backup-", dir=control))
    stage = backup / "stage"
    stage.mkdir()
    writes = []
    old = []
    if previous:
        old.extend([outer, record])
        if not link:
            old.append(target)
    if not args.uninstall:
        if not link:
            copy = stage / name
            shutil.copytree(src, copy, ignore=shutil.ignore_patterns(
                "__pycache__", "*.pyc", ".git", ".dsh_techfolder_backup", ".modkit"))
            if digest(copy / "descriptor.mod") != digest(src / "descriptor.mod"):
                raise ValueError("暂存副本校验失败")
            writes.append((copy, target))
        desc = stage / outer.name
        desc.write_text(text, encoding="utf-8")
        meta = {"source": str(src), "link": link, "entry": digest(desc),
                "descriptor": digest(src / "descriptor.mod"),
                "enabled_here": bool(payload is not None or (previous or {}).get("enabled_here"))}
        state = stage / record.name
        state.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        writes.extend([(desc, outer), (state, record)])
    if payload is not None:
        new_config = backup / "new-config"
        new_config.write_text(payload, encoding="utf-8")
        if config.exists():
            old.append(config)
        writes.append((new_config, config))

    print("备份目录", backup)
    changes = []
    try:
        for a, b in [(path, backup / f"old-{i}-{path.name}") for i, path in enumerate(old)] + writes:
            if b.exists() or linked(b):
                raise FileExistsError(b)
            a.rename(b)
            changes.append((a, b))
    except OSError:
        for a, b in reversed(changes):
            b.rename(a)
        raise
    if payload is not None:
        print("仅更新 dlc_load.json，请在启动器中核对播放集")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mod", type=Path, help="原始源目录")
    ap.add_argument("--user-dir", type=Path, default=find_user_dir())
    for option in ("link", "enable", "uninstall", "dry-run", "yes", "force"):
        ap.add_argument("--" + option, action="store_true")
    args = ap.parse_args(argv)
    if not args.dry_run and not args.yes:
        print("请用 --dry-run 预览，写入操作需 --yes")
        return 2
    if args.uninstall and (args.enable or args.force or args.link):
        print("卸载模式从记录读取安装方式，请勿组合安装选项")
        return 2
    try:
        return execute(args)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("未完成", exc)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
