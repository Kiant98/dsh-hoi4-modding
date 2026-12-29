# Scripted GUI 与顶栏按钮：窗口、绑定、遮罩、字体坑（HOI4 1.19.3 实战）

> 来源：一次“在军官团右侧新增独立军械部门窗口、复制完整军官团 UI、加顶栏按钮”的真实改造。
> 结论覆盖 scripted GUI 的窗口类型、点击绑定、父窗口、原生窗口自动关闭限制、顶栏补图与中文乱码。

## 1. 最小可用结构

一个 scripted GUI 面板通常需要：

| 文件 | 作用 |
|---|---|
| `interface/NS_panel.gui` | `guiTypes = { containerWindowType = { ... } }` 与按钮/入口 |
| `common/scripted_guis/NS_panel_gui.txt` | `scripted_gui = { NS_main = { ... } }`：visible/effects |
| `common/scripted_effects/NS_effects.txt` | 打开/关闭/解锁/创建装备等 effect |
| `common/scripted_triggers/NS_triggers.txt` | 按钮可见/可点的 `has_tech`、`has_army_experience` 等 |
| `interface/NS.gfx` | 自定义图标/DDS 的 sprite 注册 |
| `localisation/*/NS_l_*.yml` | 所有界面文字；UTF-8 BOM |

```pdx
scripted_gui = {
    NS_main = {
        context_type = player_context
        window_name = "NS_main_window"
        parent_window_token = top_bar
        dirty = ui_NS
        visible = { has_country_flag = NS_open }
        effects = {
            close_button_click = {
                clr_country_flag = NS_open
                add_to_variable = { var = ui_NS value = 1 }
            }
        }
    }
}
```

## 2. 确认脚本与窗口容器绑定

1.20.2.1 中核对的 20 个脚本窗口名都能在原版 `interface/` 下找到同名 `containerWindowType`。生成新窗口优先使用这个结构。
写错时常见报错：

```text
Failed to create containerWindowType for NS_main_window
```

`containerWindowType` 的正确字段：

```pdx
containerWindowType = {
    name = "NS_main_window"
    position = { x = 0 y = 0 }
    size = { width = 100%% height = 100%% }
    clipping = yes
    background = { name = "Background" quadTextureSprite = "GFX_tiled_window_2b_border" }
}
```

- 原版 `interface/advisorroleselectionview.gui` 使用 `100%`，`interface/acesview.gui` 使用 `100%%`。跟随同类型父容器的现有写法，避免全局替换。对照实际尺寸、裁剪和点击热区。
- 子控件用 `containerWindowType`/`buttonType`/`iconType`/`instantTextBoxType`；**不要**在 scripted GUI 窗口下塞 `windowType`。
- `position` 可以是固定值或屏幕相对；`parent_window_token = top_bar` 时 0,0 覆盖全屏，`production_tab` 只覆盖生产页半屏。

## 3. 按钮点击绑定：effect 名必须是 `<button名>_click`

这是最容易静默失败的一条。

```pdx
# interface/NS.gui
buttonType = {
    name = "NS_open"
    ...
}
```

```pdx
# common/scripted_guis/NS_gui.txt
scripted_gui = {
    NS_buttons = {
        context_type = player_context
        window_name = "NS_buttons_window"
        parent_window_token = top_bar
        effects = {
            NS_open_click = { set_country_flag = NS_open add_to_variable = { var = ui_NS value = 1 } } # 必须正好是按钮名 + _click
        }
    }
}
```

如果按钮叫 `NS_open_click`，引擎会去找 `NS_open_click_click`，点击完全无反应；`error.log` 也通常不报。
关闭按钮同理：`name = "close_button"` → `close_button_click`。

常用显示互斥：

```pdx
# 主窗
visible = { has_country_flag = NS_open }
# 入口按钮：常驻
# 不要写 visible = { NOT = { has_country_flag = NS_open } }
# 否则隐藏后无法再点开；关闭依靠 close_button_click 清 flag
```

## 4. 顶栏新增按钮：补底板，不要用 generic 黑块

原版顶栏底图 `GFX_topbar_background_extended` 是固定 2346×87；左侧按钮底板只到军官团附近。
新增按钮放在 `x=680 y=36` 时，按钮会悬在地图/生产页上。不要用 `GFX_tiled_generic_bg_1` 直接补一块——
色差和边缘会像黑框。

推荐做法：

1. 从原版 `background_extended.dds` 裁 **底板主体 + 右端斜角/铆钉**；
2. 生成一张独立 `gfx/interface/topbar/NS_patch.dds`（例：230×62），用 `iconType` 叠在
   `topbar` 的 `x=560 y=22`；
3. 同时右移信息栏，避免新按钮压住指挥点/经验：

```text
cp    732 -> 792
land  796 -> 856
navy  854 -> 914
air   912 -> 972
nukes 970 -> 1030
```

4. 覆盖 `interface/alerts.gui`：`alerticon_startposition 662 -> 735`、
   `alerticon_extended_startposition 718 -> 791`，否则警报层会压住新按钮。
5. 补块右侧保留原版斜角，否则用户会看到“底图边缘不圆滑”。

不要直接拉伸整张 2346×87 底图：顶部信息条、左右圆角和斜边都会变形。

## 5. 原生窗口和脚本窗口的关系

先区分关闭原生页面、隐藏脚本容器和遮罩覆盖。原生页面有自身的管理逻辑，脚本窗口通常由上下文、父容器和 `visible` 条件控制。1.20.2.1 的原版触发器和钩子文档未查到通用的 `is_window_open` 或 `on_window_open`。如需关闭相关面板，先在目标上下文试验父窗口联动、关闭按钮和 ESC，再决定是否有必要覆盖原生窗口。

复制 `countryofficercorpview.gui` 的结构不保证引擎会填充新窗口的顾问和司令官。需要独立列表时，逐项核对数据数组、容器与点击效果。保留未修改原版情况下的测试记录。

## 6. 遮罩/全屏的取舍

| 方案 | 效果 | 代价 |
|---|---|---|
| `parent_window_token = production_tab` + 100%% | 页面嵌在生产页左半屏 | production_tab 只有半屏，页面很小 |
| `parent_window_token = top_bar` + 100%% | 真正全屏，可盖住生产页 | 需要 `clipping=yes`；顶栏/国旗可能被盖，需下移或单独处理 |
| top_bar 全屏 + `HTE_overlay` | 视觉上让生产页消失 | 遮罩盖国旗/顶栏；不是真关闭；ESC 仍需自己处理 |
| 原生窗口 | 自动关闭、数据完整 | mod 不能新增原生窗口 |

如果用户要求“打开后生产页消失”，优先做 **top_bar 全屏页面**，不要把 windowType 当全屏子窗。

## 7. 中文字体与显示异常

先确认本地化编码和实际启用的字体包，再检查控件 `font` 或 `buttonFont`。同一字体名可以按语言覆盖，模组也可以替换字体文件。用 `python scripts/font_audit.py "$Mod" --sample "中文示例"` 核实文件里的字形与度量，最后在实际分辨率测试换行和裁切。详见[字体检查](fonts-and-cjk.md)。

## 8. 本地化多行：必须转义换行

HOI4 yml 的 `"..."` 内不能直接换行；多行描述必须写成 `\n`：

```python
def loc_escape(s: str) -> str:
    return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
```

否则典型坏行：

```yaml
NS_TECH_TOOLTIP:0 "第一行
第二行"
```

未闭合引号可能影响后续键的加载。检查 `loc.quote`、游戏日志和实际文本，换行写成 `\n`。

## 9. 历史字段示例（1.19）

先查本机 `common/scripted_guis/_documentation.md`。下面列出旧版案例中的字段，需用现用原版脚本校正。

```pdx
scripted_gui = {
    NS_panel = {
        context_type = player_context
        window_name = "NS_panel_window"
        parent_window_token = top_bar
        # 可选挂载方式见下文，按当前容器选一种
        # parent_scripted_gui = "NS_other"
        map_mode = ...                           # 只在特定地图模式显示
        dirty = ui_NS
        visible = { has_country_flag = NS_open }
        effects = {
            NS_open_click = { set_country_flag = NS_open }
            entry_right_click = { ... }
            entry_shift_click = { ... }
            entry_alt_right_click = { ... }
        }
        triggers = {
            buy_button_click_enabled = { has_army_experience > 99 }
            panel_visible = { ... }
        }
        properties = { image = ... frame = ... x = ... y = ... }
        dynamic_lists = { ... }
        ai_enabled = { always = no }
    }
}
```

1.20.2.1 的 `_documentation.md` 列出以下 `parent_window_token` 候选。按窗口上下文选用。文档还列出 `parent_window_window` 作为按容器名搜索的尝试，并提示可能无效。先检查同类原版实例和实际挂载，再决定是否使用。

```
top_bar  decision_tab  technology_tab  trade_tab  construction_tab  production_tab
deployment_tab  logistics_tab  diplomacy_tab  national_focus  politics_tab
selected_country_view  selected_state_view  selected_country_view_info
selected_country_view_diplomacy
army_ledger  navy_ledger  civilian_ledger  air_ledger
tech_infantry_folder  tech_support_folder  tech_armor_folder  tech_artillery_folder
tech_land_doctrine_folder  tech_naval_folder  tech_naval_doctrine_folder
tech_air_techs_folder  tech_air_doctrine_folder  tech_electronics_folder  tech_industry_folder
```

> 查不到面板时核对 token 的拼写、父窗口生命周期、可见条件和容器名。历史调查未找到 `tech_*_folder` 的实测例子，仍需在目标科技页测试。

## 10. `dynamic_lists`：列表与点击

```pdx
# 1) 纯展示
dynamic_lists = {
    list = { array = my_array entry_container = "entry_template" }
}

# 2) 带索引/值：effects 里天然可用
dynamic_lists = {
    list = {
        array = my_array
        index = my_index
        value = my_value
        entry_container = "entry_template"
    }
}
effects = {
    entry_click = { set_variable = { selected = my_value } }
}

# 3) 列表套列表（MD 顶栏货币菜单）
dynamic_lists = { list = { array = "topbar_menu@var:topbar_i" entry_container = "..." } }
```

- 用 `add_to_array` 构建数组。若配置了 `dirty`，修改数据时同步改变它指向的刷新变量。
- 模板里的子控件靠 `properties { icon = ... name = ... }` 绑定到数组元素字段。
- 数组存作用域对象且设置 `change_scope = yes` 时，按元素类型核对 `country_scope_entry_container` 或 `state_scope_entry_container`。国家列表见 `MTG_naval_treaty_scripted_gui.txt`，州列表见 `RAJ_GOE_partition_scripted_gui.txt`。两例还用脚本本地化选择容器，返回空名称的行会被过滤。

## 11. 开合与刷新

1. 用玩家标记或变量控制 `visible`，不要从其他模组是否使用某字段推定引擎是否支持。
2. 多个自定义面板互斥时，优先共用一个选中项变量，或在切换时清除上一面板的标记。
3. 原版说明称默认每 tick 更新。选择 `dirty` 后要在所有数据变化路径更新对应变量。

```pdx
add_to_variable = { var = ui_NS value = 1 }   # 数据变了才 bump
# scripted gui 里：dirty = ui_NS
```

本机 `common/scripted_guis/MTG_naval_treaty_scripted_gui.txt` 的全局刷新变量适用于共享列表。只涉及一个国家时按实际上下文选择变量持有者。

## 12. 需要原生页面联动时

**覆盖原生窗口的 `.gui`，在它内部塞自己的内容。** 因为外壳是原生窗口，
关闭/互斥由原生窗口管理器负责。

TNO 的三层 tab 做法：

1. 覆盖 `interface/powerbalanceview.gui`，保留原生容器与关闭按钮；
2. 容器里放 `gridboxtype`，`dynamic_lists` 生成 tab 头：
   `properties tab = { frame = TNO_BoP_Tabs_Frames^Tab_i }`；
3. 点 tab 只改 `set_variable = { TNO_BoP_SelectedTab = Tab_v }`；
4. 每个 tab 内容 `visible = { check_variable = { TNO_BoP_SelectedTab = token:XXX } }`。

省资源变体（TNO 英国面板 `TNO_Britain_GUIs.txt:112-118`）：
`entry_container = "[BRI_Workshop_GetTabGUI]"`——脚本本地化返回容器名，
1×1 gridbox 只实例化当前 tab。

**限制**：只能覆盖**已存在**的原生窗口；不能凭空造新的原生窗口类型；
整份覆盖会在原版更新时冲突。

## 13. 顶栏按钮：三种挂法

| 做法 | 例子 | 适用 |
|---|---|---|
| 独立容器 + `parent_window_token = top_bar` + 负坐标/orientation | TNO `TNO_bottom_gui`（95×95，`-83,-379`，`lower_right`） | 最常用；每按钮独立 `_visible`/`_click` |
| **窗口本身即顶栏元素**（无 parent，固定坐标） | East Showdown `top_bar_scripted_gui.txt:36-39` `energetics`（`x=692 y=2`） | 不随 top_bar 布局漂移，但要自己维护坐标 |
| 挂原生锚点容器 | KR `interface/topbar.gui:871` 的 `after_intel_agency_button` | 多按钮共用锚点，最不易撞车 |

弹窗**不要**挂 `top_bar` 再指望不挡顶栏；TFR 专门写 `#parent_window_token = top_bar` 屏蔽它。

## 14. 验收清单

- [ ] `window_name` 指向 `containerWindowType`，不是 `windowType`；
- [ ] 每个按钮名 + `_click` 能在 scripted GUI `effects` 里找到同名键；
- [ ] `parent_window_token` 与 `size/position` 匹配（top_bar 全屏 / production_tab 半屏）；
- [ ] 顶栏补块使用原版斜角，信息栏与 alerts 已右移；
- [ ] 本地化 yml 有 BOM、无裸换行、无重复 key；
- [ ] 检查字体覆盖、度量警告和目标文字的实际显示；
- [ ] `error.log` 无 `Failed to create containerWindowType`、无按钮找不到；
- [ ] 在目标 UI 比例下测试互斥、ESC、切换国家和重读存档。区分真正关闭与遮罩覆盖。
