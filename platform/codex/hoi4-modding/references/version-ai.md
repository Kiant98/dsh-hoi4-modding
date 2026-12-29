# 版本、建设与生产策略

基线为 1.20.2.1 原版文件和静态检查。下文路径相对游戏目录。进入其他版本时重新查看 `launcher-settings.json`、`common/ai_strategy/_documentation.md` 和策略实例。原版 AI 文档的目录日期可能滞后，优先检查具体词条与实际文件。

## 按改动核对

- [1.19.4](https://steamcommunity.com/games/394360/announcements/detail/684142629662760620) 引入 `stockpile_fuel`，亦支持 `scaled_by_reliability`、`module_add_stats_multiplier`、`module_multiply_stats_multiplier`。查 `common/units/equipment/tank_chassis.txt` 的可靠性与模块属性块。避免让可靠性、可靠性系数、载机量、生产成本本身随可靠性缩放。
- [1.20](https://steamcommunity.com/games/394360/announcements/detail/684145170657051627) 新增国家触发器 `any_war_participation`。比较比例使用 `any_war_participation > 0.2`，参见 `documentation/triggers_documentation.md` 1774–1787 与 `common/decisions/ROM.txt` 7919。
- [1.20.2](https://steamcommunity.com/games/394360/announcements/detail/719049969795859609) 新增 `building_level_target`，也调整了州动态修正的目标范围。对照指定国家与所有进攻方两种应用场景。
- 当前文档还列出 `is_deployed`（CHARACTER，检查将领总部部署）和 `is_fighting_in_strategic_region`（COMBATANT，检查交战战略区），参见 `triggers_documentation.md` 5511、5625。用 `scripts/build_reference.py` 刷新当前版本参考资料。

## AI 策略与 Defines

下例放在 `common/ai_strategy/NS_build.txt`。只为测试国设定固定建设目标，实际项目应另核对领土控制、战争状态及生效日期。

```pdx
NS_test_build = {
    allowed = { original_tag = LUX }
    enable = { controls_state = 8 }
    abort_when_not_enabled = yes
    ai_strategy = {
        type = building_level_target
        id = infrastructure
        target = 8
        value = 5
    }
}
```

1. `building_level_target` 指定地点和最低等级。所有差额等级会一起进一条建设队列，排在其他建设之前。同一建筑、同一地点的多个生效目标会相加。核对所有同时生效的块，包括原版与依赖，避免重复叠加。参见 `common/ai_strategy/_documentation.md` 465–475 和 `GER.txt` 2597–2620。
2. `common/buildings/00_buildings.txt` 7–8 行说明 `level_cap.province_max` 表示省级建筑，`target` 取 `map/definition.csv` 省 ID。州级建筑按 `history/states/*.txt` 内部 ID 查找。`building_target` 则设定某种建筑的数量目标，例见说明 477–485。
3. 生产策略按具体词条核对 `id` 使用的装备种类、设备组或生产线。用 `common/script_enums.txt` 核对 `equipment_production_factor` 的装备类别。结合产线工厂数、库存缺口、资源短缺和交付量评估，策略权重不能直接当配厂百分比。
4. `stockpile_fuel` 可给 `start_below = 30 stop_above = 80`，相对于 AI 期望最大燃油的百分比。可只给 `stop_above`。如指定 `start_below`，必须同时给出更高的 `stop_above`。同类生效策略各阈值取严格值。正在作战或移动的陆军仍会耗油。参见原版说明 729–780。
5. `common/defines/*.lua` 采用 `NDefines.<组>.<键> = <值>`，对照当前原版表和其他模组的赋值。用同开局、DLC、播放集和观察日期做多次对照，记录排队、完成、资源与燃油。区分脚本生效和 AI 行为是否改善。

## 检查边界

`hoi4_lint.py` 检查常规 `ai_strategy` 块、字面量建设目标、同一策略块的重复目标、燃油阈值和直接 Lua 赋值。不会执行 Lua、推演跨策略时序、展开所有宏、模拟产线分配或加载完整播放集。依赖模组、动态值、等级修正和覆盖目录可能需要人工复核。`--no-vanilla` 可做结构检查，跳过依赖原版的数据比对。
