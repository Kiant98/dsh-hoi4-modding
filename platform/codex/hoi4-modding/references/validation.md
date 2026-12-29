# 跨文件与作用域检查

## 如何解读检查结果

在技能根目录运行。`$Mod` 指待查目录，`$Base` 和 `$Patch` 是已确认加载的依赖目录。

```powershell
python scripts/hoi4_lint.py "$Mod" --game "$Game" --dependency "$Base" --dependency "$Patch" --json
python scripts/script_lookup.py state_target --folder common/decisions
python scripts/script_lookup.py has_tech --folder common/special_projects/projects --json
```

1. 核对报告中的 `skill_version`、`game_version`、`vanilla_index`、扫描数、`resource_layers.order`。省略 `--dependency` 时不自动加载工坊。顺序为原版、逐个依赖、目标模组。已安装的 DLC 仅是候选，启用情况从同局日志补证。
2. 先查语法和文件遮蔽，再查重复 ID 与引用。相对路径相同，较高层文件取代较低层文件的整份定义。`descriptor.mod` 中的 `replace_path` 作用于低层相应目录及其子目录。上层仍能重新提供同一名称。对照玩家入口与内置描述文件，若两者不同要单独核对。本模型按内置描述文件计算。跨文件同 ID 的实际行为依系统而异。
3. `same_path` 与 `replace_path` 计数只覆盖索引中的精灵、事件和本地化文件。`examples` 最多列 20 条。贴图逐项按路径查找。脚本 GUI 引用静态窗口时另按层扫描界面文件。原版文本索引取英文，依赖补充已给目录内的本地化键。翻译对齐只比较目标模组。其余系统的原版重名提示不代表该定义仍在运行中。依赖文件只提供引用候选，完整检查依赖时以该依赖为检查目标。
4. `--no-vanilla` 适合检查本地语法。没有索引时不判定外部图标缺失，纯脚本项目的缺失文本仍需检查是否由其他包提供。资源和目录扫描不展开压缩包。同版本原版有变化时用 `--refresh-cache`。成功退出代表没有 error，仍要读 warning、info 和未核对项。
5. 定位修改时记录相对路径、父块、ID 和原始行号。若多个同名块都可能命中，先用父级上下文缩小范围。只编辑所需片段，保留注释、重复键、缩进和编码。检查实际差异后再次解析。对改动文件和未改动的调用方一并复查。

## 条件图标与国策

```pdx
icon = {
    GFX_NS_focus_war = { has_war = yes }
    GFX_NS_focus_peace = yes
}
```

上例名称需自行登记。以 `common/national_focus/afghanistan.txt` 中的 `AFG_kajaki_dam` 为结构参考。`baltic_shared.txt` 还展示同一名称多次出现。保留每次出现的位置和条件。`conditional_icons` 统计分支引用次数。`gfx.missing` 指当前索引无该字面量，`gfx.masked` 指找到了被较高层遮住的定义。先查其他有效的 `interface/*.gfx`、DLC 和依赖，再查 `texturefile`、帧数、透明通道与可用态光效。动态表达式需手动展开。贴图存在无法证明所有分支都能显示。

对普通、共享、联合国策分别核查引用与定义。坐标依赖 `relative_position_id` 与前置关系分开处理。多个 `prerequisite` 块之间为 AND，单块内为 OR。测试互斥或条件隐藏后是否仍有可达路径。自动排版的父子关系不能替代这些条件。

## 诊断边界

| 提示 | 先查什么 |
|---|---|
| `decision.state_target` | 决议直接字段的标量选择器与州筛选条件。避免把 AI 前线策略的 `state_trigger` 块一起替换。 |
| `gui.directory` | 路径 `common/scripted_guis/`，顶层块 `scripted_gui`。再查 `window_name`、界面容器、按钮、可见条件、刷新变量与语言覆盖。 |
| `gui.window` | 在有效 `interface/` 目录中按完整窗口名寻找 `containerWindowType`。`gui_partial` 列出有解析问题的候选文件。未加载原版索引时跳过该项。 |
| `scope.project_country` | 项目 `available` 和 `visible` 的 `has_tech` 是否指向国家。在已显式转域的块内停止推断。成本修正另查项目说明。 |
| `scope.commander_review` | 只提示将领可见性中的裸角色条件。核对实测的 supported、provided、角色招募和调用链。不能凭这条提示改成国家标记。 |
| `hook.nested_country` | 按国家触发的日、周、月钩子直接再遍历所有国家，可能重复结算。用两个国家对照计数。 |
| `loc.tokens` | 对已提供的目标语言比较 `$VALUE$` 和 `£icon` 数量，允许调序，忽略格式后缀和转义双美元符号。手动比较颜色闭合、动态文本、翻译特有语法、复数和本地化回退。 |
| `event.unresolved` | 在已知命名空间内，检查事件 ID、起始入口、隐藏事件和被覆盖文件。动态调用仍需实测。 |

静态检查不评估全部脚本、奖励可达性或引擎调用顺序。示例和版本资料见[作用域与计算](scopes.md)、[按任务核对](systems.md)。
