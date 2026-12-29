---
title: "SOL-007 批量修补 tech_folder 的 available 条件"
id: SOL-007
domain: 92_solutions
status: upstream-only
source: platform/codex/hoi4-modding/scripts/tech_folder_available.py
verified_on: 独立脚本临时目录测试
verified_at: 2026-12-29
---

# SOL-007 批量修补 tech_folder 的 available 条件

## 当前工具

可在[独立技能](../../platform/codex/hoi4-modding/SKILL.md)根目录执行。MCP 校验不会改写条件。

```powershell
python scripts/tech_folder_available.py "$Mod" --check
python scripts/tech_folder_available.py "$Mod" --map GER_air=GER --check
python scripts/tech_folder_available.py "$Mod" --map GER_air=GER --apply
python scripts/tech_folder_available.py "$Mod" --revert
```

## 适用条件

[EB-003](../91_error-book/EB-003-tech-lines-silently-gone.md) 记录了一个建页时序案例。旗帜也可以表示动态解锁。上例只适用于已确认 `GER_air` 与德国初始身份等价的项目。脚本只替换已指定的直接条件，保留注释、嵌套及未知旗帜。自动备份位于模组同级目录，改写后如有新编辑，回滚会中止。

## 验证

核对差异，分别检查新档、旧档、其他国家的页面可见性、前置和连线。文件改写、保护与回滚有独立回归测试，具体游戏行为按项目验证。
