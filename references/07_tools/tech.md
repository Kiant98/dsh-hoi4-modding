---
title: "tech：科技树 folder / 页签 / 小图标 / 标签可用性"
domain: 07_tools
scope: technology_folders 注册、页面/页签/网格/科技是否接上，technology_tags 的 has_country_flag 修正，科技小图标 sprite 尺寸
verified_on: 1.20.2.1 静态检查
verified_at: 2026-12-29
sources:
  - platform/codex/hoi4-modding/scripts/tech_tree_audit.py
  - platform/codex/hoi4-modding/scripts/tech_folder_available.py
  - platform/codex/hoi4-modding/scripts/item_sprite_check.py
---

# 科技树检查

从[独立技能根目录](../../platform/codex/hoi4-modding/)运行。游戏路径也可用 `HOI4_GAME` 设置。

```powershell
python scripts/tech_tree_audit.py "$Mod"
python scripts/tech_folder_available.py "$Mod" --check
python scripts/item_sprite_check.py "$Mod"
```

## `tech audit`：科技树挂载

对着这三处比：

- `common/technology_tags/**.txt`：`technology_folders = { ... }` 注册的 folder；
- `common/technologies/**.txt`：每个 tech 的 `folder = { name = X }`；
- `interface/countrytechtreeview.gui`：`containerWindowType`（页面）、`buttonType`（页签）、`techtree_*_item` 模板、网格。

会报：folder 没注册进 `technology_folders`、folder 找不到页面、找不到页签、找不到 item 模板、找不到网格、folder 里没有科技、孤儿 folder（注册了但没有任何科技）。

普通科技页会结合原版和模组文件检查，并跳过 `doctrine = yes` 的学说页。

**典型症状**：科技树页面有方框但拉不出线、点不开 → 先看这里报的「无页签 / 无网格」。

## 科技页条件检查

旧 CLI 说明仅作历史记录。独立技能使用 `scripts/tech_folder_available.py`，默认只读。不要按命名猜测国家，显式映射和备份方式见 [案例](../90_case-studies/tech-tree-gridbox.md)。

## 小图标与模板尺寸

`item_sprite_check.py` 可用 `--folder` 限定具体目录。结合贴图与模板尺寸复核，最后在游戏中检查网格、前置关系与连线是否正确。
