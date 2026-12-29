---
title: "SOL-006 Mod 安装到玩家目录"
id: SOL-006
domain: 92_solutions
status: upstream-only
source: platform/codex/hoi4-modding/scripts/install_mod.py
verified_on: 独立脚本临时目录测试
verified_at: 2026-12-29
---

# SOL-006 Mod 安装到玩家目录

## 独立版安装

在[独立技能](../../platform/codex/hoi4-modding/SKILL.md)根目录执行。MCP 工具不执行这些写入操作。

```powershell
python scripts/install_mod.py "$Mod" --dry-run
python scripts/install_mod.py "$Mod" --yes
python scripts/install_mod.py "$Mod" --force --yes
python scripts/install_mod.py "$Mod" --uninstall --yes
```

以上依次为预览、复制安装、同源更新和卸载。只选所需步骤。仅创建描述文件入口时安装和更新都要带 `--link`，卸载会读取先前的记录。工具不接管未登记的同名模组。备份位于玩家目录的 `.hoi4-modding` 下。

`--enable` 仅改动 `dlc_load.json`，请在启动器核对实际播放集。测试时指定隔离的 `--user-dir`。
