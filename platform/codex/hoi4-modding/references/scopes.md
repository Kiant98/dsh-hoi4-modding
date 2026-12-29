# 作用域、集合与计算

## 先建立调用链

记录入口和当前对象，再记 `ROOT`、`FROM`、`FROM.FROM`、`PREV`。`THIS` 表示当前对象，`PREV` 随进入下一层作用域而移动。`FROM` 的来源由调用入口决定。脚本效果、触发器或本地化被复用时，从每个调用点分别追踪。判断某个对象是否存在、是否为所需类型、是否已被招募或创建。可用 `script_lookup.py has_character_flag` 查询引擎列出的支持类型。

示例位置按 1.20.2.1 标注。未特别注明的钩子均在 `common/on_actions/00_on_actions.txt`。版本变化后搜索钩子名并阅读前后注释。下面是各入口的起始含义，进入嵌套作用域后重新计算当前对象。

| 入口 | 关键对象与常见误用 |
|---|---|
| `on_startup`，日、周、月钩子 | 启动逻辑显式指定目标，另测新局和读取存档。通用周期钩子按国家处理，固定一国可先查带 TAG 的版本。先筛选再做昂贵遍历，避免每个国家再遍历所有国家。 |
| `on_declare_war`、`on_war`、`on_war_relation_added` | 710、4964、4989 行。宣战时 FROM 指目标。进入战争状态只描述参战国。按交战国对处理时检查最后一个钩子，ROOT 为进攻方，FROM 为防守方。区分参战、首次开战及新增敌对关系。 |
| `on_capitulation`、`on_civil_war_end`、`on_annex` | 924、1411、1629 行。投降入口是投降国与胜方。内战结束及吞并入口是胜方与被吞并方。同一内战可能触发两次逻辑，按结算对象防止重复加成。 |
| `on_join_faction` | 650 行。加入请求中 FROM 为领袖。调用 `add_to_faction` 的情形另查 `on_offer_join_faction`。分别测邀请、请求和脚本加入。 |
| `on_state_control_changed` | 5206 行。ROOT 新控制国，FROM 原控制国，FROM.FROM 发生变化的州。所有权和控制权分开核实。 |
| `on_naval_invasion` | 5828 行。ROOT 为入侵国，当前为登陆州，FROM 为出发州。国家效果需转到国家对象。 |
| `on_justifying_wargoal_pulse` | 352 行。FROM 为目标国。核对每日重复机会、随机池是否存在候选及不触发分支。 |
| `on_unit_leader_level_up` | `07_nsb_on_actions.txt` 1000 行。ROOT 为将领，FROM 为所属国。流亡将领还要核对原所属国。 |
| `on_mio_size_increased` | `09_aat_on_actions.txt` 6 行。ROOT 为军工组织。执行前核对组织确实可用，不能把普通国家当成组织。 |
| 州目标决议 | `common/decisions/BRA.txt` 17 行。`target_root_trigger` 在行动国做预筛选。`target_trigger` 的当前对象仍为行动国，FROM 为候选州。国家目标时 FROM 为候选国。 |
| 特殊项目与角色 | 项目可见和可用条件中 FROM 指国家。将领角色的 `visible` 要按实际调用日志核实。若 `has_character_flag` 收到 Country，先确定目标角色及标记是谁设置的，再调整作用域。 |

其他入口按 `common/on_actions/_documentation.md` 的类别查找。政权更替与执政党变化可能相邻触发。自治、流亡政府、空战王牌、特工被捕、行动完成、和平会议都需要区分发起方、目标、拥有者和处理时间。缺少实例时只列出待测对象，不能从相近名称推定方向。手查 `effect` 与 `random_events` 所在层级。记录 DLC 条件，检查同名钩子的其他处理块。

## 保存对象与事件链

- 事件 A 排队调用 B 时记录发送方、接收方和目标对象。确认延迟后对象仍存在，避免把上一层的 `FROM` 直接套入下一层。对局部与全局事件目标区分寿命和同名覆盖，按需要使用 `has_event_target` 守卫。先核对哪处保存、哪条分支跳过了保存、哪处已清理，再看读取处。
- 一次性行为在排队阶段设置防重复状态，成功、取消、超时和目标消失分别处理。反复加入或删除动态修正时追踪同一持有者、来源和条件。`enable` 控制启用，`remove_trigger` 另管移除。对州战斗修正检查攻击方适用范围。
- 自定义触发器只做条件。脚本效果写明要求作用域、参数、读写的标记和重复执行结果。元效果和动态键先在最小用例中展开，静态检查不能证明运行时生成的文本正确。

## 数组、集合和动态列表

- 数值、对象引用和作用域分开存。标记表示状态，计数与权重用变量。先标注持有者、临时或持久、重建与清理时间。重算前清理自己负责的数组。动态后缀避免跨国、跨保存目标重名。
- `for_each_loop` 将当前值和索引写入临时变量，参见 `common/scripted_effects/SOV_scripted_effects.txt` 7308 行。`for_each_scope_loop` 转入当前元素，参见 `CHI_scripted_effects.txt` 878 行。嵌套循环单独命名索引、值和 break 变量。测试空数组、一个元素、重复元素和中途退出。遍历中需要删除项目时先收集待删除值。
- `common/collections/` 保存具名集合。`game:all_countries` 是现存国家，`game:all_possible_countries` 还含可能存在的国家，`game:scope` 取调用处当前对象。`input` 指定来源，`operators` 可以改变元素类型。对照 `collections.txt` 206–228 行和 `common/decisions/USA.txt` 1907 行，从国家追到其控制州。再核对 `limit` 所见的当前元素与先前作用域。
- 触发器和效果接受的参数名可能不同。分别查询 `collection_contains`、`collection_size`、`every_collection_element`。`documentation/triggers_documentation.md` 提醒集合大小比较可能包含边界。用 N−1、N、N+1 验证，避免只按运算符字面推断。
- GUI 列表按 `array`、`change_scope`、条目容器、按钮和 `dirty` 的顺序追。刷新时检查数组是否重复积累，点击时核对目标与显示项是否一致。只对低成本条件做频繁刷新。

## 计算与文本

`common/mtth/mtth_variables.txt` 给出以 `mtth:名称` 取值的示例。分开核对数值表达式与事件的触发等待时间。先算 base，再逐一切换条件查看 add、factor 和叠加结果。`documentation/script_math_functions.md` 按累积值与操作顺序给出算例。运算前确认字段支持表达式。测试零分母、非正对数输入、上下界与舍入。临时变量显示时核对显示阶段能否访问及格式化是否重复乘百分比。

脚本本地化在 `common/scripted_localisation/`。给缺失目标和条件全不满足的路径提供回退。将实际修正、提示文字和脚本读取的数值一起对照。颜色、图标和换行在目标字体、分辨率和两种语言下检查。

## 逆向 AI 策略

用 `script_lookup.py reversed --folder common/ai_strategy` 查原版。`SOV.txt` 1070–1096 行将 `allowed` 与苏联身份关联，在 `enable` 中筛选候选国并明确切回苏联检查自身条件。`USA.txt` 1006–1059 行另有 `enable_reverse` 且显式写出 USA。`JAP.txt` 1924 行的逆向策略没有 `enable_reverse`。这些结构支持把发起国、候选国和每条策略的 `id` 分栏核对。不同策略的 `id` 也可能是建筑或资源，不能统一当成目标国。

调试时只改变一项，分别检查可入选、正在启用、退出以及恢复状态。记录观察国、策略持有国和实际目标。没有实测依据时，保留求值频率、热重载延迟与省略作用域的默认对象为未知。建设、生产和燃油见[版本与 AI](version-ai.md)。
