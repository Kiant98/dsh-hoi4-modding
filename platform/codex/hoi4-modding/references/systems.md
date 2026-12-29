# 按任务核对原版与模组

本页围绕 HOI4 1.20.2.1 的文件位置组织。路径相对游戏根目录。已有示例查[速查手册](cheatsheet.md)。使用 `script_lookup.py 标识符 --folder 相对目录` 找当前版本文档和不同文件中的用例。查版本或符号清单时也可用 `build_reference.py --out 新目录`。命中只能说明文件有该词，未命中也不能证明引擎不支持。比较前先确定 DLC、依赖和所在系统。

## 国家、开局与历史

| 任务 | 从哪里开始 | 连带检查 |
|---|---|---|
| 新国家、外观或动态标签 | `common/country_tags/`、`common/countries/`、`common/countries/cosmetic.txt` | 国家标签与外观标签分开。核对别名、国家颜色、中英文国名、定冠词与形容词、政体和旗帜回退。旗帜查 `gfx/flags/`、`medium/`、`small/`。外观变化不自动创建国家历史。 |
| 书签与历史 | `common/bookmarks/`、`history/countries/`、`history/states/` | 比较开局日期、不同日期块、首都、拥有者、控制者、核心、已招募角色、科技与 OOB。核对可选国家及说明文本。每个受支持的书签独立新开局。 |
| 将领、顾问与特质 | `common/characters/`、`common/country_leader/`、`common/unit_leader/` | 区分角色 ID、角色职责、顾问 token 与特质。核对招募、意识形态、所属国、可见与可用条件，避免同一人由两条路径重复创建。分别核对民用和军用的大小头像及其注册。 |
| 国家精神、法案与权力平衡 | `common/ideas/`、`common/idea_tags/`、`common/bop/` | 检查类别、互斥、花费、解锁、进入和退出效果，按来源追叠加与清除。平衡区间测试边界和左右两端，移除后复核残留修正。 |
| 游戏规则与成就 | `common/game_rules/00_game_rules.txt`、`common/achievements.txt` | 核对默认选项、DLC 不可用时的行为、书签限制和实际读取规则的触发器。成就条件、模组自定义目标与平台解锁分开验证。 |

## 国策、决议与事件

- 国策先查选树条件、默认树、共享与联合国策的定义位置，再核对前置和互斥、跳过、隐藏、完成奖励、AI 选择与历史战略计划。`common/focus_inlay_windows/documentation.md` 用于内嵌窗口。图标与覆盖单独查[校验指南](validation.md)。
- 决议类别定义在 `common/decisions/categories/`。逐层检查类别与条目的 `allowed`、`visible`、`available`。普通决议分别测试看不见、可见但不可用、可点击、持续与移除。任务核查 `activation`、`days_mission_timeout`、成功条件、`complete_effect`、`timeout_effect` 和取消分支。关注同日成功与超时、冷却与重复扣费。目标很多时先用固定列表和低频预筛选，避免把全局遍历放入界面刷新条件。
- 在 `events/` 核对 `add_namespace`、ID、入口、接收国、图片、选项、AI 权重和延迟。仅由脚本调用的事件要找到调用方。自主触发的事件核对触发条件、平均等待时间和重复限制。新闻事件另看旁观国文本。隐藏事件不要求玩家界面。事件链与各类钩子见[作用域与计算](scopes.md)。
- `common/scripted_triggers/` 与 `common/scripted_effects/` 可被多个系统复用。先核对调用所需作用域，再查参数替换。`common/modifier_definitions/`、`common/modifiers/`、`common/dynamic_modifiers/` 和 `common/event_modifiers.txt` 作用不同。核对引擎支持的修正对象和数值单位，不靠本地化名称推导效果。

## 外交、战争与情报

- 宣战理由、宣战与战争关系分步检查。核对发起国、目标、领土条件、理由类型、已在战争中的分支及条约限制。关系修正查 `common/opinion_modifiers/`，自治查 `common/autonomous_states/`，占领和抵抗查 `common/occupation_laws/`、`common/resistance_compliance_modifiers/`。和平会议的 AI 和成本修正在 `common/peace_conference/`。
- 阵营查 `common/factions/_documentation.md`。从模板追到规则组、目标、成员升级和图标，再查目标适用对象、进度、权重与达成后的奖励。加入、被邀请、领袖更替、离开和解散逐一验证。战区 AI 另查 `common/ai_faction_theaters/`。
- 行动查 `common/operations/`、`common/operation_phases/`、`common/operation_tokens/` 和 `common/intelligence_agency_upgrades/` 的目录说明。区分目标、执行者与特工。核对行动阶段、消耗、成功、部分成功、失败和特工失踪后的清理。突袭查 `common/raids/` 和类别定义。验证 DLC 或所需设施缺失的路径。

## 装备、科技与生产

| 对象 | 优先核对 |
|---|---|
| 陆海空单位和战术 | 从 `common/units/` 的兵种追到类别、装备需求与支援限制，查 `common/combat_tactics.txt` 和 `common/terrain/`。检查可用科技、战斗宽度、地形和指挥官条件，单独核对 AI 编制。 |
| 开局编制、舰队与生产线 | `history/units/` 中模板名要与引用完全一致。区分师、营、连和装备变种。部署省份、港口、拥有者、装备设计、工厂分配和资源需在书签日期有效。分别测试有无设计器 DLC 的配置。 |
| 装备与模块 | 从 `common/units/equipment/_documentation.md` 查原型、年份、系列、类型、继承和模块槽。模块在 `modules/`，升级在 `upgrades/`。核对允许种类、互斥、必填槽、默认设计、生产成本、资源和属性缩放。装备组查 `common/equipment_groups/`。 |
| 科技与学说 | 科技分类和页面查 `common/technology_tags/00_technology.txt`。核对文件夹、年份、成本、前后置、解锁对象与[科技界面](tech-tree-ui.md)。学说查 `common/doctrines/` 的 folders、grand_doctrines、tracks、subdoctrines。`rewards` 下的 `mastery` 可覆盖默认门槛，顶层同名块另定精通来源。避免把示例的单项门槛当成必填。 |
| 军工组织 | 查 `common/military_industrial_organization/` 下的 organizations、policies、ai_bonus_weights。核对可用国家和装备组、组织特质树、父节点与互斥、组织规模、研发和生产加成、图标与分配时机。用组织效果前先确认目标组织存在。 |
| 特殊项目 | 从 `common/special_projects/` 的 specialization、project_tags、projects、prototype_rewards 依次检查设施、领域、突破点、前置科技、复杂度、原型时间、资源成本和结果。将科学家特质与项目奖励分开。并测取消重启和没有对应设施时的情况。 |
| 建设与 AI | 州和省份区别见[地图](map.md)。检查 `common/buildings/`、`common/resources/`，再看 `ai_strategy`、`ai_strategy_plans`、`ai_areas`、`ai_templates`、`ai_equipment` 和 `ai_navy`。分开验证建设队列、产线、部队编成与前线分配。见[版本与 AI](version-ai.md)。 |

## 界面、模型与媒体

- `interface/*.gui` 描述窗口和按钮，`common/scripted_guis/*.txt` 绑定行为，`interface/*.gfx` 登记图像。定位 `window_name`、子控件名、点击效果、触发条件和刷新变量。动态列表先确定元素类型。条件本地化检查回退与作用域。参见[GUI](scripted-gui-and-topbar.md)与[字体](fonts-and-cjk.md)。
- GFX 查 sprite、texturefile、帧数、尺寸、透明通道、队列高亮和光效。动图帧数、帧率和渲染载体按原版同类注册核对。着色器查 `gfx/FX/` 的引用链、顶点输入、采样器、混合和裁剪，分辨率和渲染后端分别验收。地图显示色还会受到地形、光照和叠层影响。
- 模型按实体、网格、材质、贴图、骨架、挂点、动画名称逐级排查。检查导出比例、轴向、绑定姿态、法线和权重，核对国家与装备的选择逻辑。详见[模型与实体](tank-models-3d.md)。使用有权处理的素材。
- 声音与电台核对文件路径、资产名、调用名、格式、曲目条件和界面本地化。检查重名和静音设置，分别验证单机与多人环境。只操作用户提供或有权使用的素材。

## 版本迁移

保留旧基线与明确的源版本。先清点同名覆盖、`replace_path`、过时词条和新增目录。比较两版原版及项目差异，把有意偏离原版的内容移植到新的结构中。对重写的州、学说、角色、阵营和特殊项目分别设验收点。仅改 `supported_version` 不能证明兼容。
