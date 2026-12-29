"""HOI4 Mod 静态校验器。

检查项
  结构   : descriptor.mod / 同级 .mod / path / supported_version / picture
  语法   : .txt/.gfx/.gui 解析（括号、引号、key=value）、UTF-8、BOM
  本地化 : .yml BOM、首行 l_<lang>:、重复 key、key 缺失（国策/事件/理念/决议/角色/科技）
  资源   : GFX 精灵引用是否存在（Mod + 原版）、texturefile 路径是否存在
  冲突   : Mod 内重复 ID、与原版 ID 冲突（国策/理念/决议/科技/角色/事件）
  其它   : replace_path、tags、thumbnail

用法
  python scripts/hoi4_lint.py example_mods/hello_hoi4
  python scripts/hoi4_lint.py example_mods/hello_hoi4 --json
  python scripts/hoi4_lint.py example_mods/hello_hoi4 --no-vanilla   # 跳过原版对比（快）
  python scripts/hoi4_lint.py <mod> --refresh-cache                        # 重建原版索引

退出码：0 = 无 error；1 = 有 error。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pdx_parser as pdx  # noqa: E402

from _paths import find_game_dir, find_user_dir, dlc_graphics, graphics_key
from _reports import configure, version
from playset import matching_entry, target_path

DEFAULT_GAME = find_game_dir()
CACHE_PATH = Path(__file__).resolve().parent / ".cache" / "vanilla_index.json"
from _paths import game_version as _read_version, version_family, revision
from resource_layers import ResourceView, sprite_names
import semantic_checks

INDEX_FORMAT = 5

SCRIPT_EXTS = {".txt", ".gfx", ".gui"}
TEXT_EXTS = {".txt", ".gfx", ".gui", ".yml", ".asset", ".csv", ".md", ".json"}
LOC_LINE_RE = re.compile(r'^\s*([A-Za-z0-9_@.\-]+):\d*\s+(.*)$')


@dataclass
class Issue:
    severity: str  # error | warning | info
    code: str
    path: str
    line: int
    message: str

    def sort_key(self):
        return (self.path, self.line, self.severity)

    def as_dict(self):
        return {
            "severity": self.severity,
            "code": self.code,
            "path": self.path,
            "line": self.line,
            "message": self.message,
        }


@dataclass
class Report:
    mod: str
    issues: list[Issue] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    def add(self, severity: str, code: str, path: str, line: int, message: str):
        self.issues.append(Issue(severity, code, path, line, message))

    def errors(self):
        return [i for i in self.issues if i.severity == "error"]

    def warnings(self):
        return [i for i in self.issues if i.severity == "warning"]

    def summary(self) -> dict:
        data = {
            "mod": self.mod,
            "errors": len(self.errors()),
            "warnings": len(self.warnings()),
            "issues": [i.as_dict() for i in sorted(self.issues, key=lambda x: x.sort_key())],
        }
        data.update(self.stats)
        return data


# ---------------------------------------------------------------------------
# 原版索引（一次性缓存）
# ---------------------------------------------------------------------------

def _parse_dir_ids(game: Path, subdir: str, container: str | None) -> set[str]:
    ids: set[str] = set()
    root = game / subdir
    if not root.exists():
        return ids
    for path in root.rglob("*.txt"):
        try:
            tree, _ = pdx.parse_file(path)
        except Exception:
            continue
        if container:
            for block in tree.find_blocks(container):
                for e in block.pairs():
                    if isinstance(e.value, pdx.Block):
                        ids.add(e.key)
        else:
            for e in tree.pairs():
                if isinstance(e.value, pdx.Block) and not e.key.startswith("@"):
                    ids.add(e.key)
    return ids


def build_vanilla_index(game: Path, *, persist=True) -> dict:
    print(f"[cache] 构建原版索引（{game}）…", file=sys.stderr)
    idx: dict[str, list[str]] = {}

    origins = {key: {} for key in ("sprites", "events", "loc")}
    sprites: set[str] = set()
    texfiles: set[str] = set()
    for path in (game / "interface").rglob("*.gfx"):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="ignore")
        except OSError:
            continue
        ids = sorted(sprite_names(text))
        origins["sprites"][path.relative_to(game).as_posix()] = ids
        sprites.update(ids)
        texfiles.update(re.findall(r'texturefile\s*=\s*"([^"]+)"', text))
    for path in (game / "gfx").rglob("*.gfx"):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="ignore")
        except OSError:
            continue
        ids = sorted(sprite_names(text))
        origins["sprites"][path.relative_to(game).as_posix()] = ids
        sprites.update(ids)

    loc_keys: set[str] = set()
    for path in (game / "localisation" / "english").rglob("*.yml"):
        try:
            file_keys = []
            for line in path.read_text(encoding="utf-8-sig", errors="ignore").splitlines():
                m = LOC_LINE_RE.match(line)
                if m:
                    loc_keys.add(m.group(1))
                    file_keys.append(m.group(1))
            origins["loc"][path.relative_to(game).as_posix()] = file_keys
        except OSError:
            continue

    focus_ids: set[str] = set()
    for path in (game / "common" / "national_focus").rglob("*.txt"):
        try:
            tree, _ = pdx.parse_file(path)
        except Exception:
            continue
        for block in focus_blocks(tree):
            val = block.first_scalar("id")
            if val:
                focus_ids.add(val)

    idea_ids: set[str] = set()
    for path in (game / "common" / "ideas").rglob("*.txt"):
        try:
            tree, _ = pdx.parse_file(path)
        except Exception:
            continue
        for ideas_block in tree.find_blocks("ideas"):
            for container in ideas_block.pairs():
                if isinstance(container.value, pdx.Block):
                    for e in container.value.pairs():
                        if isinstance(e.value, pdx.Block):
                            idea_ids.add(e.key)

    decision_ids, category_ids = extract_decision_ids(game / "common" / "decisions")

    tech_ids: set[str] = set()
    for path in (game / "common" / "technologies").rglob("*.txt"):
        try:
            tree, _ = pdx.parse_file(path)
        except Exception:
            continue
        for block in tree.find_blocks("technologies"):
            for e in block.pairs():
                if isinstance(e.value, pdx.Block):
                    tech_ids.add(e.key)

    char_ids: set[str] = set()
    for path in (game / "common" / "characters").rglob("*.txt"):
        try:
            tree, _ = pdx.parse_file(path)
        except Exception:
            continue
        for block in tree.find_blocks("characters"):
            for e in block.pairs():
                if isinstance(e.value, pdx.Block):
                    char_ids.add(e.key)

    event_ids: set[str] = set()
    for path in (game / "events").rglob("*.txt"):
        try:
            text = path.read_text(encoding="utf-8-sig", errors="ignore")
        except OSError:
            continue
        tree, _ = pdx.parse_text(text)
        ids = [ev["id"] for ev in extract_events(tree)]
        origins["events"][path.relative_to(game).as_posix()] = ids
        event_ids.update(ids)

    scripted_effect_names: set[str] = set()
    for path in (game / "common" / "scripted_effects").rglob("*.txt"):
        try:
            tree, _ = pdx.parse_file(path)
        except Exception:
            continue
        for e in tree.pairs():
            if isinstance(e.value, pdx.Block) and not e.key.startswith("@"):
                scripted_effect_names.add(e.key)

    on_action_names: set[str] = set()
    for path in (game / "common" / "on_actions").rglob("*.txt"):
        try:
            tree, _ = pdx.parse_file(path)
        except Exception:
            continue
        for holder in tree.get_all("on_actions"):
            if holder.block:
                on_action_names.update(e.key for e in holder.block.pairs() if e.block)

    mio_ids = _parse_dir_ids(game, "common/military_industrial_organization/organizations", None)
    sp_ids = _parse_dir_ids(game, "common/special_projects/projects", None)

    idx = {
        "game": str(game.resolve()), "format": INDEX_FORMAT, "revision": revision(game),
        "version": _read_version(game),
        "origins": origins,
        "sprites": sorted(sprites),
        "dlc_graphics": dlc_graphics(game),
        "texturefiles": sorted(texfiles),
        "loc": sorted(loc_keys),
        "focus": sorted(focus_ids),
        "ideas": sorted(idea_ids),
        "decisions": sorted(decision_ids),
        "decision_categories": sorted(category_ids),
        "technologies": sorted(tech_ids),
        "characters": sorted(char_ids),
        "events": sorted(event_ids),
        "scripted_effects": sorted(scripted_effect_names),
        "on_actions": sorted(on_action_names),
        "mios": sorted(mio_ids),
        "special_projects": sorted(sp_ids),
    }
    if persist:
        try:
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            CACHE_PATH.write_text(json.dumps(idx, ensure_ascii=False, indent=0), encoding="utf-8")
        except OSError as exc:
            print(f"[cache] 缓存不可写，使用内存索引 {exc}", file=sys.stderr)
    print(
        f"[cache] sprites={len(sprites)} loc={len(loc_keys)} focus={len(focus_ids)} "
        f"ideas={len(idea_ids)} decisions={len(decision_ids)} techs={len(tech_ids)} "
        f"chars={len(char_ids)} events={len(event_ids)}",
        file=sys.stderr,
    )
    return idx


def load_vanilla_index(game: Path, refresh: bool = False) -> dict:
    if not refresh and CACHE_PATH.exists():
        try:
            data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            if (data.get("game") == str(game.resolve()) and data.get("format") == INDEX_FORMAT
                    and data.get("revision") == revision(game)
                    and data.get("version") == _read_version(game) != "unknown"):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return build_vanilla_index(game)


# ---------------------------------------------------------------------------
# 提取器
# ---------------------------------------------------------------------------

def extract_decision_ids(decisions_dir: Path) -> tuple[set[str], set[str]]:
    decision_ids: set[str] = set()
    category_ids: set[str] = set()
    for path in decisions_dir.rglob("*.txt"):
        tree, _ = pdx.parse_file(path)
        cats, decs = extract_decisions(tree, path.relative_to(decisions_dir).parts[0] == "categories")
        category_ids.update(cat[0] for cat in cats)
        decision_ids.update(dec["id"] for dec in decs)
    return decision_ids, category_ids


def focus_blocks(tree):
    for entry in tree.pairs():
        if not entry.block:
            continue
        if entry.key in {"shared_focus", "joint_focus", "focus"}:
            yield entry.block
        elif entry.key in {"focus_tree", "joint_focus_tree"}:
            for st in entry.block.pairs():
                if st.block and st.key in {"focus", "shared_focus", "joint_focus"}:
                    yield st.block


def extract_focuses(tree: pdx.Block) -> list[tuple[str, str | None, str | None, int]]:
    """-> [(id, loc_key_hint, icon, line)]"""
    out = []
    for block in focus_blocks(tree):
        id_entry = block.get("id")
        if not id_entry or id_entry.scalar is None:
            continue
        loc_hint = None
        text_entry = block.get("text")
        if text_entry and text_entry.scalar:
            loc_hint = text_entry.scalar
        icon = block.first_scalar("icon")
        out.append((id_entry.scalar, loc_hint, icon, id_entry.line))
    return out


def extract_events(tree: pdx.Block) -> list[dict]:
    out = []
    for kind in ("country_event", "news_event", "state_event", "unit_leader_event", "operative_leader_event"):
        for item in tree.get_all(kind):
            block = item.block
            if block is None:
                continue
            id_entry = block.get("id")
            if not id_entry or id_entry.scalar is None:
                continue
            out.append(
                {
                    "id": id_entry.scalar,
                    "line": id_entry.line,
                    "loc_keys": [v for v in [block.first_scalar("title"), block.first_scalar("desc"),
                                 *(o.block.first_scalar("name") for o in block.get_all("option") if o.block)]
                                 if v and re.fullmatch(r"[\w.-]+", v)],
                    "hidden": block.first_scalar("hidden") == "yes",
                    "has_title": block.get("title") is not None,
                    "has_desc": block.get("desc") is not None,
                    "picture": block.first_scalar("picture"),
                    "kind": kind,
                }
            )
    return out


def extract_ideas(tree: pdx.Block) -> list[tuple[str, str | None, int]]:
    out = []
    for ideas_block in tree.find_blocks("ideas"):
        for container in ideas_block.pairs():
            if not isinstance(container.value, pdx.Block):
                continue
            for e in container.value.pairs():
                if isinstance(e.value, pdx.Block):
                    out.append((e.key, e.value.first_scalar("picture"), e.line))
    return out


def extract_decisions(tree: pdx.Block, categories=False):
    cats, decs = [], []
    for e in tree.pairs():
        if not e.block:
            continue
        if categories:
            cats.append((e.key, e.block.first_scalar("icon"), e.line))
            continue
        for c in e.block.pairs():
            if c.block and c.key not in {"allowed", "visible", "available", "icon", "priority", "scripted_gui"}:
                decs.append({"id": c.key, "line": c.line, "icon": c.block.first_scalar("icon"),
                             "has_desc": c.block.get("desc") is not None})
    return cats, decs


def extract_characters(tree: pdx.Block) -> list[dict]:
    out = []
    for block in tree.find_blocks("characters"):
        for e in block.pairs():
            if not isinstance(e.value, pdx.Block):
                continue
            char = e.value
            info = {
                "id": e.key,
                "line": e.line,
                "name": char.first_scalar("name"),
                "portraits": [],
                "advisor_tokens": [],
            }
            for p in char.find_blocks("portraits"):
                for pe in p.pairs():
                    if pe.scalar and str(pe.scalar).startswith("GFX_"):
                        info["portraits"].append((pe.scalar, pe.line))
                    elif isinstance(pe.value, pdx.Block):
                        for sub in pe.value.pairs():
                            if sub.scalar and str(sub.scalar).startswith("GFX_"):
                                info["portraits"].append((sub.scalar, sub.line))
            for adv in char.find_blocks("advisor"):
                tok = adv.first_scalar("idea_token")
                if tok:
                    info["advisor_tokens"].append((tok, adv.line))
            out.append(info)
    return out


def extract_technologies(tree: pdx.Block) -> list[tuple[str, int]]:
    out = []
    for block in tree.find_blocks("technologies"):
        for e in block.pairs():
            if isinstance(e.value, pdx.Block) and not e.key.startswith("@"):
                out.append((e.key, e.line))
    return out


def extract_named_blocks(tree: pdx.Block, container: str | None = None) -> list[tuple[str, int]]:
    out = []
    if container:
        found = False
        for block in tree.find_blocks(container):
            found = True
            for e in block.pairs():
                if isinstance(e.value, pdx.Block):
                    out.append((e.key, e.line))
        if found:
            return out
    for e in tree.pairs():
        if isinstance(e.value, pdx.Block) and not e.key.startswith("@"):
            out.append((e.key, e.line))
    return out


# ---------------------------------------------------------------------------
# 校验主逻辑
# ---------------------------------------------------------------------------

class Linter:
    def __init__(self, mod_dir: Path, game: Path | None, vanilla: dict | None, strict: bool = False, target: str | None = None,
                 user_dir: Path | None = None, languages=None, dependencies=()):
        self.mod = mod_dir.resolve()
        self.game = game
        self.vanilla = vanilla or {}
        self.dependencies = tuple(dependencies or ())
        self.loc_values = {}
        self.strict = strict
        raw = target or _read_version(game)
        self.family = version_family(raw) if raw != "unknown" else None
        self.languages = {}
        self.user_dir = (user_dir or find_user_dir())
        if self.user_dir:
            self.user_dir = self.user_dir.expanduser().resolve()
        self.expected_languages = set(languages) if languages is not None else {"english", "simp_chinese"}
        self.explicit_languages = languages is not None
        self.report = Report(mod=str(self.mod))
        self.report.stats.update(game_version=raw, vanilla_references=bool(vanilla), skill_version=version(),
                                 index_version=self.vanilla.get("version"), index_revision=self.vanilla.get("revision"))
        self.mod_sprites: set[str] = set()
        self.mod_loc: dict[str, tuple[str, int]] = {}
        self.mod_loc_dups: list[tuple[str, str, int]] = []

    # ---- 工具 ----
    def rel(self, path: Path) -> str:
        try:
            return str(path.relative_to(self.mod)).replace("\\", "/")
        except ValueError:
            return str(path)

    def add(self, severity: str, code: str, path: Path | str, line: int, message: str):
        self.report.add(severity, code, self.rel(Path(path)) if isinstance(path, Path) else str(path), line, message)

    def err(self, code: str, path, line: int, message: str):
        self.add("error", code, path, line, message)

    def warn(self, code: str, path, line: int, message: str):
        self.add("warning", code, path, line, message)

    # ---- 1. 结构 ----
    def check_structure(self):
        mod = self.mod
        descriptor = mod / "descriptor.mod"
        if not descriptor.exists():
            self.err("mod.descriptor_missing", mod / "descriptor.mod", 1, "缺少 descriptor.mod（Mod 根目录必需）")
        else:
            self._check_descriptor(descriptor, is_mod_file=False)
        sibling = mod.parent / f"{mod.name}.mod"
        entry = matching_entry(mod, self.user_dir)
        if not entry and sibling.is_file():
            entry = sibling
        if entry:
            self.report.stats["launcher_entry"] = str(entry)
            self._check_descriptor(entry, is_mod_file=True)
        else:
            self.warn("mod.sibling_mod_missing", sibling, 1, "未在玩家目录或工作副本旁找到可核对的启动器入口")

        if not any((mod / d).exists() for d in ("common", "events", "history", "interface", "gfx", "localisation", "map")):
            self.warn("mod.empty", mod, 1, "未发现任何内容目录（common/events/history/interface/gfx/localisation/map）")

    def _check_descriptor(self, path: Path, is_mod_file: bool):
        tree, errors = pdx.parse_file(path)
        for e in errors:
            self.err("mod.descriptor_parse", path, e.line, f"descriptor 解析失败：{e.message}")
        name = tree.first_scalar("name")
        if not name:
            self.err("mod.descriptor_name", path, 1, "descriptor 缺少 name")
        sv = tree.first_scalar("supported_version")
        sv_line = tree.get("supported_version").line if tree.get("supported_version") else 1
        if not sv:
            self.err("mod.descriptor_version", path, 1, "descriptor 缺少 supported_version")
        elif not re.fullmatch(r"\d+\.\d+(?:\.\*|(?:\.\d+){1,2})", sv):
            self.err("mod.version_format", path, sv_line, f"supported_version 格式无效 {sv!r}")
        elif self.family and version_family(sv) != self.family:
            self.warn("mod.version_mismatch", path, sv_line, f"{sv!r} 与目标 {self.family}.* 不一致")
        for thumbnail in tree.get_all("thumbnail"):
            self.warn("mod.thumbnail_field", path, thumbnail.line, "预览图字段应使用 picture，请核对实际图片路径")
        picture = tree.first_scalar("picture")
        if picture:
            candidates = [self.mod / picture, path.parent / picture]
            if not any(c.exists() for c in candidates):
                self.warn("mod.thumbnail_missing", path, 1, f"picture={picture!r} 文件不存在（应在 Mod 根目录）")
        if is_mod_file:
            p = tree.first_scalar("path")
            if not p:
                self.err("mod.path_missing", path, 1, ".mod 文件缺少 path（启动器靠它定位内容）")
            else:
                at_entry = self.user_dir and path.parent.resolve() == (self.user_dir / "mod").resolve()
                try:
                    target = target_path(p, self.user_dir if at_entry else path.parent.parent)
                except (ValueError, RuntimeError, OSError) as exc:
                    self.err("mod.path_invalid", path, tree.get("path").line, f"入口路径无法解析 {exc}")
                    return
                if not target.exists():
                    self.err("mod.path_not_found", path, 1, f"path 指向的目录不存在：{p}")
                elif target.resolve() != self.mod:
                    self.warn("mod.path_mismatch", path, 1, f"path 指向 {target}，与当前校验目录 {self.mod} 不一致")
        for entry in tree.find_entries("replace_path"):
            if entry.scalar:
                paths = self.report.stats.setdefault("replace_paths", [])
                if entry.scalar not in paths:
                    paths.append(entry.scalar)
        tags = tree.get_all("tags")
        for t in tags:
            if isinstance(t.value, pdx.Block):
                vals = [e.key for e in t.value.pairs()]
                if not vals:
                    self.warn("mod.tags_empty", path, t.line, "tags 为空")

    # ---- 2. 脚本解析 ----
    def check_scripts(self) -> dict[Path, pdx.Block]:
        trees: dict[Path, pdx.Block] = {}
        count = 0
        for path in self.mod.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in SCRIPT_EXTS:
                continue
            if {".verified", ".git", ".dsh_techfolder_backup", ".modkit"}.intersection(path.parts):
                continue
            count += 1
            try:
                raw = path.read_bytes()
            except OSError as exc:
                self.err("io.read", path, 1, f"无法读取：{exc}")
                continue
            if raw.startswith(b"\xef\xbb\xbf") and path.suffix.lower() in (".txt", ".gfx", ".gui"):
                self.warn("enc.bom_script", path, 1, "脚本文件带 UTF-8 BOM；建议去掉（游戏虽能读，但部分工具会异常）")
            tree, errors = pdx.parse_text(raw.decode("utf-8-sig", errors="replace"), str(path))
            for e in errors:
                self.err("syntax.parse", path, e.line, e.message)
            if path.suffix.lower() == ".txt":
                trees[path] = tree
        self.report.stats["script_files"] = count
        return trees

    # ---- 3. 本地化 ----
    def check_localisation(self):
        loc_dir = self.mod / "localisation"
        if not loc_dir.is_dir():
            # Concrete missing focus/event/etc. keys are checked in check_content.
            self.report.stats["localisation"] = "no_directory"
            return
        files = sorted(loc_dir.rglob("*.yml"))
        for path in files:
            self._check_loc_file(path)
        if files and not self.explicit_languages and all(
                "replace" in file.relative_to(loc_dir).parts[:-1] for file in files):
            self.expected_languages = set(self.languages)
        self.report.stats["translation_languages"] = sorted(self.expected_languages)
        for lang in sorted(self.expected_languages):
            present = self.languages.get(lang, {})
            for key, (rel, line) in self.mod_loc.items():
                if key not in present:
                    self.warn("loc.translation_missing", rel, line, f"{lang} 缺少 {key}")
        semantic_checks.translations(self.loc_values, self.expected_languages, self.warn)
        for key, rel, line in self.mod_loc_dups:
            self.err("loc.duplicate_key", self.mod / rel, line, f"本地化 key 重复：{key}")

    def _check_loc_file(self, path: Path):
        raw = path.read_bytes()
        lang_dir = path.parent.name
        expected = f"l_{lang_dir}"
        text = raw.decode("utf-8-sig", errors="replace")
        suffix = re.search(r"_l_([a-z_]+)\.yml$", path.name)
        if not suffix:
            self.warn("loc.filename", path, 1, "文件名缺少 _l_<language>.yml 后缀")
        elif lang_dir in ("replace", "localisation"):
            expected = "l_" + suffix[1]
        has_bom = raw.startswith(b"\xef\xbb\xbf")
        if not has_bom:
            self.err("loc.no_bom", path, 1, "本地化缺少 UTF-8 BOM")
        first = next((l for l in text.splitlines() if l.strip()), "")
        if not re.match(r"^\s*l_[a-z_]+:\s*$", first):
            self.warn("loc.first_line", path, 1, f"首行应为 l_<lang>:（当前 {first[:40]!r}）")
        else:
            declared = first.strip().rstrip(":")
            if declared != expected:
                self.warn("loc.lang_mismatch", path, 1, f"目录是 {lang_dir}，但文件声明 {declared}")
            if suffix and "l_" + suffix[1] != declared:
                self.warn("loc.filename", path, 1, "文件名与声明的语言不同")
            expected = declared
        seen = self.languages.setdefault(expected.removeprefix("l_"), {})
        rel = self.rel(path)
        for lineno, line in enumerate(text.splitlines(), 1):
            m = LOC_LINE_RE.match(line)
            if not m:
                continue
            key = m.group(1)
            if not m.group(2).strip().startswith('"'):
                self.warn("loc.format", path, lineno, f"key {key} 的值未以双引号开始")
            elif not semantic_checks.QUOTED.match(m.group(2)):
                self.warn("loc.quote", path, lineno, f"{key} 的值没有闭合双引号，请检查跨行文本及转义")
            if key in seen:
                self.mod_loc_dups.append((key, rel, lineno))
            else:
                seen[key] = lineno
                self.loc_values.setdefault(expected.removeprefix("l_"), {})[key] = (m.group(2), path, lineno)
                self.mod_loc.setdefault(key, (rel, lineno))

    def has_loc(self, key: str) -> bool:
        if key in self.mod_loc:
            return True
        if key in self.resources.external["loc"]:
            return True
        return False

    # ---- 4. 内容语义 ----
    def check_content(self, trees: dict[Path, pdx.Block]):
        self._defined: dict[str, list[tuple[str, str, int]]] = {}

        for path, tree in trees.items():
            rel = self.rel(path)
            semantic_checks.script(rel, tree, self.warn)
            if "/national_focus/" in f"/{rel}" or rel.startswith("common/national_focus/"):
                for fid, loc_hint, icon, line in extract_focuses(tree):
                    self._add_def("focus", fid, rel, line)
                    if not loc_hint and not self.has_loc(fid):
                        self.err("loc.missing_focus", path, line, f"国策 {fid} 缺少本地化 key（默认用 id 作为 key）")
                    if loc_hint and not self.has_loc(loc_hint):
                        self.err("loc.missing_focus_text", path, line, f"国策 {fid} 的 text={loc_hint} 缺少本地化")
                for block in focus_blocks(tree):
                    for icon, line, conditional in semantic_checks.focus_icons(block):
                        if conditional:
                            self.report.stats["conditional_icons"] += 1
                        self._check_icon(path, line, icon, "focus")
            elif rel.startswith("events/") or "/events/" in f"/{rel}":
                for ev in extract_events(tree):
                    self._add_def("event", ev["id"], rel, ev["line"])
                    if ev["hidden"]:
                        continue
                    for key in ev["loc_keys"]:
                        if not self.has_loc(key):
                            self.warn("loc.missing_event_key", path, ev["line"], f"缺少事件文本 {key}")
                    if not ev["has_title"] and not self.has_loc(f"{ev['id']}.t"):
                        self.warn("loc.missing_event_title", path, ev["line"], f"事件 {ev['id']} 无 title，默认 key {ev['id']}.t 不存在")
                    if not ev["has_desc"] and not self.has_loc(f"{ev['id']}.d"):
                        self.warn("loc.missing_event_desc", path, ev["line"], f"事件 {ev['id']} 无 desc，默认 key {ev['id']}.d 不存在")
                    self._check_icon(path, ev["line"], ev["picture"], "event")
            elif rel.startswith("common/decisions/"):
                cats, decs = extract_decisions(tree, rel.startswith("common/decisions/categories/"))
                if not cats:
                    for st in tree.pairs():
                        if st.block and any(st.block.get(k) for k in ("icon", "priority", "scripted_gui")):
                            self.warn("decision.category_fields", path, st.line, "类别字段应放在 common/decisions/categories/")
                for cid, icon, line in cats:
                    self._add_def("decision_category", cid, rel, line)
                    if not self.has_loc(cid):
                        self.warn("loc.missing_decision_category", path, line, f"决议类别 {cid} 缺少本地化 key")
                    self._check_icon(path, line, icon, "decision_category")
                for dec in decs:
                    self._add_def("decision", dec["id"], rel, dec["line"])
                    if not self.has_loc(dec["id"]):
                        self.err("loc.missing_decision", path, dec["line"], f"决议 {dec['id']} 缺少本地化 key")
                    if not dec["has_desc"] and not self.has_loc(f"{dec['id']}_desc"):
                        self.warn("loc.missing_decision_desc", path, dec["line"], f"决议 {dec['id']} 缺少 {dec['id']}_desc")
                    self._check_icon(path, dec["line"], dec["icon"], "decision")
            elif rel.startswith("common/ideas/"):
                for iid, picture, line in extract_ideas(tree):
                    self._add_def("idea", iid, rel, line)
                    if not self.has_loc(iid):
                        self.err("loc.missing_idea", path, line, f"理念 {iid} 缺少本地化 key")
                    if not self.has_loc(f"{iid}_desc"):
                        self.warn("loc.missing_idea_desc", path, line, f"理念 {iid} 缺少 {iid}_desc")
                    self._check_icon(path, line, picture, "idea")
            elif rel.startswith("common/characters/"):
                for ch in extract_characters(tree):
                    self._add_def("character", ch["id"], rel, ch["line"])
                    if ch["name"] and not self.has_loc(ch["name"]):
                        self.err("loc.missing_character_name", path, ch["line"], f"角色 {ch['id']} 的 name={ch['name']} 缺少本地化")
                    for tok, line in ch["advisor_tokens"]:
                        self._add_def("advisor_idea", tok, rel, line)
                        if not self.has_loc(tok):
                            self.err("loc.missing_advisor", path, line, f"顾问 idea_token={tok} 缺少本地化 key")
                    for gfx, line in ch["portraits"]:
                        if not self.has_sprite(gfx):
                            self.err("gfx.missing_portrait", path, line, f"肖像 sprite 不存在：{gfx}")
            elif rel.startswith("common/technologies/"):
                for tid, line in extract_technologies(tree):
                    self._add_def("technology", tid, rel, line)
                    if not self.has_loc(tid):
                        self.warn("loc.missing_tech", path, line, f"科技 {tid} 缺少本地化 key")
            elif rel.startswith("common/scripted_effects/"):
                for name, line in extract_named_blocks(tree, "scripted_effects"):
                    self._add_def("scripted_effect", name, rel, line)
            elif rel.startswith("common/scripted_triggers/"):
                for name, line in extract_named_blocks(tree, "scripted_triggers"):
                    self._add_def("scripted_trigger", name, rel, line)
            elif rel.startswith("common/on_actions/"):
                for name, line in extract_named_blocks(tree, "on_actions"):
                    self._add_def("on_action", name, rel, line)
            elif rel.startswith("common/military_industrial_organization/organizations/"):
                for name, line in extract_named_blocks(tree, "organizations"):
                    self._add_def("mio", name, rel, line)
            elif rel.startswith("common/special_projects/projects/"):
                for name, line in extract_named_blocks(tree, "special_projects"):
                    self._add_def("special_project", name, rel, line)

    def check_gui_windows(self, trees):
        requests = []
        for path, tree in trees.items():
            if not self.rel(path).lower().startswith("common/scripted_guis/"):
                continue
            for root in tree.get_all("scripted_gui"):
                if not root.block:
                    continue
                for panel in root.block.pairs():
                    if not panel.block:
                        continue
                    for window in panel.block.get_all("window_name"):
                        if window.scalar and not semantic_checks.dynamic(window.scalar):
                            requests.append((path, window.line, window.scalar))
        self.report.stats["gui_window_references"] = len(requests)
        if not requests or not self.vanilla:
            return
        known = self.resources.gui_containers({name for _, _, name in requests})
        for path, line, name in requests:
            if name not in known:
                self.warn("gui.window", path, line, f"在有效 interface/*.gui 中未定位到容器 {name}。"
                          "核对大小写、加载顺序、DLC 和未完整解析的文件")

    def _add_def(self, kind: str, name: str, rel: str, line: int):
        self._defined.setdefault(kind, []).append((name, rel, line))

    # ---- 5. 资源 ----
    def collect_sprites(self):
        for path in self.mod.rglob("*.gfx"):
            try:
                text = path.read_text(encoding="utf-8-sig", errors="ignore")
            except OSError:
                continue
            rel = self.rel(path)
            if re.search(r"\bspriteType\d*\s*=\s*\{", text) and not rel.startswith("interface/"):
                self.warn(
                    "gfx.wrong_location",
                    path,
                    1,
                    "2D spriteType 定义应放在 interface/*.gfx；放在 gfx/ 下游戏可能不会加载（原版 2D sprite 全在 interface/）",
                )
            self.mod_sprites.update(sprite_names(text))
            tree, _ = pdx.parse_text(text)
            for e in tree.walk():
                if e.key.lower() != "texturefile" or not e.scalar:
                    continue
                tex = e.scalar
                if semantic_checks.dynamic(tex):
                    continue
                state = self.resources.texture(tex)
                if state == "invalid":
                    self.warn("gfx.texture_path", path, e.line, f"请使用模组内相对路径 {tex}")
                elif state == "masked":
                    self.warn("gfx.texture_masked", path, e.line, f"{tex} 位于被替换目录，检查依赖与覆盖顺序")
                elif state == "unknown" and self.vanilla:
                    pack = self.vanilla.get("dlc_graphics", {}).get(graphics_key(tex))
                    if pack:
                        self.add("info", "gfx.dlc", path, e.line, f"{tex} 位于 {pack}，核对播放集")
                    else:
                        self.err("gfx.texture_missing", path, e.line, f"在已检查的目录与本机已解包 DLC 中未找到 {tex}")

    def has_sprite(self, name: str) -> bool:
        if not name or name.startswith("["):
            return True  # 动态/脚本化名称
        if name in self.mod_sprites:
            return True
        if not self.vanilla or name in self.resources.external["sprites"]:
            return True
        return False

    def _check_icon(self, path: Path, line: int, icon: str | None, kind: str):
        if not icon:
            return
        if semantic_checks.dynamic(icon):
            return
        if not self.has_sprite(icon) and icon in self.resources.hidden:
            mask = self.resources.hidden[icon][0]
            self.warn("gfx.masked", path, line, f"{icon} 原定义 {mask['path']} 已被 {mask['reason']} "
                      f"遮蔽，未在当前层找到替代定义。核对依赖与加载顺序")
            return
        if kind == "decision":
            if icon.startswith("GFX_"):
                ok = self.has_sprite(icon)
                hint = ""
            else:
                ok = self.has_sprite(f"GFX_decision_{icon}") or self.has_sprite(icon)
                hint = f"（尝试 GFX_decision_{icon}）"
            if not ok:
                self.err("gfx.missing_decision_icon", path, line, f"决议图标找不到：{icon}{hint}")
        elif kind == "decision_category":
            if icon.startswith("GFX_"):
                ok = self.has_sprite(icon)
                hint = ""
            else:
                ok = self.has_sprite(f"GFX_decision_category_{icon}") or self.has_sprite(icon)
                hint = f"（尝试 GFX_decision_category_{icon}）"
            if not ok:
                self.err("gfx.missing_category_icon", path, line, f"决议类别图标找不到：{icon}{hint}")
        elif kind == "idea":
            # 理念 picture 通常写 token（不带 GFX_ 前缀），引擎去找 GFX_idea_<token>；
            # 也允许直接写完整 sprite 名。
            if icon.startswith("GFX_"):
                ok = self.has_sprite(icon)
                hint = ""
            else:
                ok = self.has_sprite(f"GFX_idea_{icon}") or self.has_sprite(icon)
                hint = f"（尝试 GFX_idea_{icon}）"
            if not ok:
                self.err("gfx.missing_idea_picture", path, line, f"理念图标找不到：{icon}{hint}")
        else:
            if not icon.startswith("GFX_"):
                self.warn("gfx.no_prefix", path, line, f"{kind} 图标 {icon!r} 不以 GFX_ 开头，可能无法显示")
                return
            if not self.has_sprite(icon):
                self.err("gfx.missing", path, line, f"{kind} 图标 sprite 不存在：{icon}")

    # ---- 6. 冲突 ----
    def check_event_calls(self, trees):
        known = set(self.resources.external["events"])
        known.update(key for key, _, _ in self._defined.get("event", ()))
        local_names = {e.scalar for p, root in trees.items() if self.rel(p).startswith("events/")
                       for e in root.get_all("add_namespace") if e.scalar}
        for path, tree in trees.items():
            definitions = self.rel(path).startswith("events/")
            for entry in tree.walk():
                if entry.key not in {"country_event", "news_event", "state_event",
                                     "unit_leader_event", "operative_leader_event"}:
                    continue
                if definitions and any(entry is x for x in tree.entries):
                    continue
                target = entry.block.first_scalar("id") if entry.block else entry.scalar
                if not target or not re.fullmatch(r"[\w.]+\.\d+", target) or target in known:
                    continue
                if target.rsplit(".", 1)[0] in local_names or self.vanilla:
                    self.warn("event.unresolved", path, entry.line, f"未找到事件定义 {target}，请核对依赖及 ID")

    def check_conflicts(self):
        for kind, defs in self._defined.items():
            if kind == "on_action":
                continue
            seen: dict[str, tuple[str, int]] = {}
            for name, rel, line in defs:
                if name in seen:
                    first_rel, first_line = seen[name]
                    self.err("id.duplicate", self.mod / rel, line, f"{kind} ID 重复：{name}（另一处 {first_rel}:{first_line}）")
                else:
                    seen[name] = (rel, line)
            if self.vanilla:
                vanilla_kind = {
                    "focus": "focus",
                    "idea": "ideas",
                    "decision": "decisions",
                    "decision_category": "decision_categories",
                    "technology": "technologies",
                    "character": "characters",
                    "event": "events",
                    "scripted_effect": "scripted_effects",
                    "on_action": "on_actions",
                    "mio": "mios",
                    "special_project": "special_projects",
                }.get(kind)
                if vanilla_kind:
                    vanilla_set = set(self.vanilla.get(vanilla_kind, []))
                    for name, rel, line in defs:
                        if name in vanilla_set:
                            self.warn("id.overrides_vanilla", self.mod / rel, line, f"{kind} ID {name} 与原版重名：会覆盖/冲突，确认这是有意为之")

    # ---- 运行 ----
    def run(self) -> Report:
        if not self.mod.is_dir():
            self.err("mod.not_found", self.mod, 1, "Mod 目录不存在")
            return self.report
        self.check_structure()
        self.resources = ResourceView(self.game, self.vanilla, self.dependencies, self.mod)
        self.report.stats.update(resource_layers=self.resources.summary, conditional_icons=0)
        trees = self.check_scripts()
        self.collect_sprites()
        self.check_localisation()
        self.check_content(trees)
        self.check_gui_windows(trees)
        self.check_conflicts()
        self.check_event_calls(trees)
        from ai_checks import check_ai, check_defines
        game = self.game if self.vanilla else None
        self.report.stats["ai_strategies"] = check_ai(self.mod, game, self.add)
        self.report.stats["defines_files"] = check_defines(self.mod, game, self.add)
        return self.report


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="HOI4 Mod 静态校验器")
    configure(ap)
    ap.add_argument("--user-dir", type=Path, help="玩家目录，用于匹配实际 .mod 入口")
    ap.add_argument("--dependency", action="append", type=Path, default=[],
                    help="按低到高的优先级指定依赖目录，可重复。查图标、贴图、事件和本地化")
    ap.add_argument("--language", action="append", help="目标本地化语言，可重复指定，例如 simp_chinese")
    ap.add_argument("mod", type=Path, help="Mod 目录")
    ap.add_argument("--game", type=Path, default=DEFAULT_GAME)
    ap.add_argument("--target-version", help="指定目标版本")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--no-vanilla", action="store_true", help="跳过原版对比（不构建缓存）")
    ap.add_argument("--no-cache", action="store_true", help="在内存中构建原版索引，不读写缓存")
    ap.add_argument("--refresh-cache", action="store_true", help="强制重建原版索引缓存")
    args = ap.parse_args(argv)

    vanilla = None
    if not args.no_vanilla:
        if not args.game or not (args.game / "common").is_dir():
            print(f"[warn] 找不到游戏目录 {args.game}，将跳过原版对比", file=sys.stderr)
        else:
            vanilla = (build_vanilla_index(args.game, persist=False) if args.no_cache
                       else load_vanilla_index(args.game, refresh=args.refresh_cache))

    try:
        linter = Linter(args.mod, args.game, vanilla, target=args.target_version,
                        user_dir=args.user_dir, languages=args.language, dependencies=args.dependency)
        report = linter.run()
    except (ValueError, OSError) as exc:
        ap.error(str(exc))
    data = report.summary()
    data["script_files"] = report.stats.get("script_files", 0)
    data["vanilla_index"] = bool(vanilla)

    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"== HOI4 Lint: {data['mod']}")
        print(f"目标 {data.get('game_version', 'unknown')} | AI 策略 {data.get('ai_strategies', 0)} | Lua Defines {data.get('defines_files', 0)}（仅静态）")
        if "resource_layers" in data:
            layers = data["resource_layers"]
            print("依赖", layers["dependencies"], "同路径遮蔽", layers["same_path"],
                  "目录遮蔽", layers["replace_path"], "条件图标引用", data["conditional_icons"])
        if not vanilla:
            print("未比对原版，无法确认外部引用")
        if data["issues"]:
            current = None
            for issue in data["issues"]:
                if issue["path"] != current:
                    current = issue["path"]
                    print(f"\n{current}")
                print(f"  {issue['severity']:<7} {issue['code']:<28} line {issue['line']:<6} {issue['message']}")
        print(f"\n脚本文件: {data['script_files']} | errors: {data['errors']} | warnings: {data['warnings']} | 原版对比: {'on' if data['vanilla_index'] else 'off'}")
    return 1 if data["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
