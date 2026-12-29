---
name: hoi4-modding
metadata:
  version: "1.6.0"
description: 创建、修订、校验与排查 Hearts of Iron IV（钢铁雄心4）模组。涵盖 Clausewitz 脚本、AI 建设生产、Defines、国策事件决议、科技、角色、装备、地图、scripted GUI、本地化及 DDS。可对照 error.log 与 game.log、识别播放集、查询原版用例，并检查文件覆盖、条件图标、翻译变量和字体分页。
---

# HOI4 模组开发与检查

先分清用户要审查、修改、安装、启用还是发布。只做请求范围内的操作，保留工作区、存档、模组 ID、依赖、启动器设置与在运行的采集。游戏安装目录只读。运行脚本时以本文件所在目录为技能根目录。

独立技能版号见文件头 `metadata.version`，也可运行 `python scripts/hoi4_lint.py --version`。游戏版本、模组版本与技能版本分别记录。

## 确认目标

- 用 `python scripts/_paths.py` 查找游戏和玩家目录。可分别用 `HOI4_GAME`、`HOI4_USER_DIR` 指定。核对 `launcher-settings.json` 的 `rawVersion`、实际 DLC、目标模组和播放集。Proton 等多前缀环境需明确玩家目录。
- 目标版本以用户要求和实际游戏为准。1.20.2.1 的核对范围是文件与工具。历史 1.19 案例保留原始版本，涉及运行时机制时重新验证。不要把版本号替换当成兼容性测试。
- 先读目标位置的 `common/**/_documentation.md`、`documentation/*.md` 和现用原版实例。查阅[版本与 AI 指南](references/version-ai.md)和[资料位置](references/deep-dive.md)。示例中的国家、ID 和数值需按项目替换。

## 操作和校验

以下命令在技能根目录执行。示例采用 PowerShell，`$Mod` 指工作副本。Python 3.10+，图片转换另需 Pillow。

```powershell
python scripts/new_mod.py "$Mod" --name "My Mod" --prefix MY --tag LUX --focus
python scripts/hoi4_lint.py "$Mod" --game "$env:HOI4_GAME" --json
python scripts/script_lookup.py has_character_flag --folder common/characters
python scripts/build_reference.py --game "$env:HOI4_GAME" --out "$RefDir"
```

- 已有模组跳过新建。未设置环境变量时可省略 `--game`。生成器按实际主次版本生成双描述文件。离线或有意维护旧版时可指定 `--target-version 1.19`，校验用同一参数。原版对比仍以所给目录为准。
- `--no-vanilla` 跳过原版索引，不能确认外部资源是否存在。同版本文件变化时用 `--refresh-cache`。只读核查可用 `python -B scripts/hoi4_lint.py "$Mod" --no-cache` 在内存中建立原版索引。检查报告中的扫描数量、未检查项和错误路径。AI、Lua、触发器作用域和运行时顺序均有静态分析边界。
- 引用来自依赖时，用 `--dependency "$Pack1" --dependency "$Pack2"` 按低到高优先级补充目录。覆盖分析包含图标、贴图、事件和本地化，详见[跨文件与作用域检查](references/validation.md)。检查器只提供静态证据。保留原有注释、重复键和顺序，定位到多个同名目标时先核对父块。
- 按内容选用[配方](references/cheatsheet.md)。同相对路径文件会替换原文件。跨文件同 ID 的处理因系统而异，使用独立前缀和事件命名空间。`on_actions` 可以有多个处理块。国策同一 `prerequisite` 块内为 OR，各块间为 AND。开局选择比较候选树分数，避免与原树同分。
- 检查现有项目时，先用玩家目录中的入口路径确认加载的是哪份模组。工坊目录名或同名工作副本不能证明实际加载。可用 `--user-dir` 指定玩家目录。
- 本地化按语言目录和 `*_l_<语言>.yml` 文件名匹配根键，UTF-8 BOM。默认检查中英对齐。纯 `replace` 翻译包默认仅比对已提供的语言，`--language` 可重复指定目标。纯脚本项目没有本地化目录时，仍检查明确引用的本地化键。贴图检查会提示已安装且解包的 DLC 来源，仍需确认启用状态及其他依赖。
- 只有用户要求安装时才用 `python scripts/install_mod.py "$Mod" --dry-run` 核对实际路径。`--yes` 执行复制，`--link` 仅建入口，`--enable` 同时改 `dlc_load.json`，并不维护持久播放集。`--uninstall` 接原始源路径，必须有本工具创建的匹配记录。更新同源副本用 `--force --yes`。保留 `<玩家目录>/.hoi4-modding/` 中的记录和备份。
- 需要实机验证时用 `-debug_mode`、干净播放集和新档，另测旧档兼容。对照同局日志、实际播放集和同版本基线，保留没有前缀的错误。区分已通过静态检查、已实测和未验证的项目。

## 检查游戏日志

处理日志时先读[实测日志排查](references/runtime-logs.md)。保留原始文件，优先分析副本。在技能根目录运行以下命令，`$Run` 和 `$Base` 分别指本局与对照日志目录，`$Out` 指新报告文件。

```powershell
python scripts/errorlog_triage.py "$Run/error.log" --game-log "$Run/game.log" --baseline "$Base/error.log" --json "$Out"
```

可重复加 `--changed "common/ideas/demo.txt"` 关联改动路径，未命中的记录照常保留。缺少对照时省略 `--baseline`。按共同游戏日期对齐可加 `--until YYYY.MM.DD.HH`。读归档时，仅在有配套玩家目录的情况下指定 `--user-dir`。遇到多个开局先分段，按需加 `--axt1` 核对遥测。没有遥测的普通游戏同样可查。报告中分开写明原始行数、消息数、重复组、脚本位置、对照差异和未验证项。同刻回调与频次变化仅供追查。

## 专项资料

| 任务 | 参考与命令 |
|---|---|
| 查脚本、兼容性、国家、历史、事件链、装备、阵营与特殊系统 | [按任务核对](references/systems.md)，按条目查原版位置、依赖和验收条件。 |
| 触发器、变量、集合、循环、on_actions 与逆向 AI | [作用域与计算](references/scopes.md)，按调用入口核对 ROOT、FROM 和当前对象。 |
| 地图与州 | [地图检查](references/map.md)，`map_audit.py "$Mod" --json`，加 `--bitmap` 核对省份颜色。 |
| 科技页、连线、小框 | [科技树 UI](references/tech-tree-ui.md)，`tech_tree_audit.py "$Mod"`、`item_sprite_check.py "$Mod" --folder my_folder`。排查路径、网格、坐标、DLC 和条件时机。`tech_folder_available.py "$Mod" --check` 只报告，只有已确认语义等价才显式映射。 |
| GUI 与字体 | [顶栏与按钮](references/scripted-gui-and-topbar.md)、[中文字体](references/fonts-and-cjk.md)，`font_audit.py "$Mod"` 及 `--list-supported`。即使 GUI 引用为零也检查字体链。可加 `--dependency` 与 `--sample "中文"`，分别查看覆盖、行高、基线、字形与分页贴图。 |
| 坦克窗口及实体 | [设计器](references/tank-designer.md)、[模型](references/tank-models-3d.md)。先运行 `tank_designer_probe.py`，布局用 `tank_designer_layout.py --mod "$Mod" --preset 18-compact --dry-run`。16/18 槽是示例，紧凑布局会叠 4 像素，需实机验证点击与保存。 |
| 图片 | [DDS 与科技卡](references/icon-dds-pipeline.md)，`dds_helper.py check icon.dds`。`tech_icon_import.py` 生成同名 PNG 和 DDS，使用独立空输出目录。 |
| 历史案例 | [工坊观察](references/vanilla-mod-survey.md)仅供寻找用例。[协作参考](references/agent-teams-playbook.md)供已安排分工时使用。 |
