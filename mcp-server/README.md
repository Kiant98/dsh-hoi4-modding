# MCP 服务

零依赖的 stdio MCP 服务器。纯 Python 标准库，不需要 `pip install`。

## 运行

```bash
python server.py          # MCP stdio 模式，等待客户端发 JSON-RPC
python server.py --list   # 列出全部 22 个工具
python server.py --call kiant_hoi4_validate_mod '{"mod_path": "<你的 mod 目录>"}'
```

## 专项检查

下列参数可直接作为 MCP 工具的 `arguments`。使用 `python server.py --call 工具名 'JSON'` 也可调用。先把路径换成本机目录。核心工具需要 Python 3.9+，建议使用 3.10+。专项检查复用包内 `platform/codex/hoi4-modding/scripts/`，安装时保留完整目录。

### 测试日志

`kiant_hoi4_analyze_error_log` 保留顶层模板统计。传 `details=true` 或以下任一对比选项可额外获得完整记录统计。

```json
{"log_path":"after/error.log","baseline_path":"before/error.log","game_log_path":"after/game.log","changed_paths":["common/ideas/demo.txt"],"top_n":15}
```

先检查 `details.comparison` 的版本、DLC、模组名称与顺序。未知值说明没有足够依据。游戏日期 `until` 与 `keyword` 只过滤两轮明细。`details.groups` 按出现次数排序，`details.new_groups` 单列新增记录组。`changed_paths` 只标注完整相对路径。时间重合与文件命中都需要进一步验证。`system.log` 与 `setup.log` 取自对应日志目录。可用 `user_dir` 指定玩家目录。

### 资源、地图和字体

`kiant_hoi4_audit_mod` 默认只运行 `scripts`。可组合多个检查，也可逐项调用。

```json
{"mod_path":"mods/demo","game_dir":"HOI4","dependencies":["mods/shared"],"checks":["scripts","map","fonts"],"sample":"测试","limit":20}
```

- `dependencies` 填已解包目录，优先级从低到高，目标模组最后生效。`scripts` 如需比对原版引用，增加 `vanilla_index=true`，仅在内存中建索引。未安装的示例启动器入口可能报告目标路径不存在。
- `map` 检查省份定义、州归属、战略区域和相邻关系。`bitmap=true` 另查颜色，缺少 Pillow 时保留文本结果并列出未检查项。
- `fonts` 核对字体链、字形、行高、基线与分页贴图。`sample` 传需要验证的字符。`unchecked` 表示没有完成的检查，`omitted` 记录被条数限制省略的明细数量。
- `limit` 和详细日志的 `top_n` 取 1 到 100。查看实际统计后再决定是否提高上限。

### 本机原版用例

`kiant_hoi4_script_lookup` 不写索引。`folder` 仅限制脚本用例，文档仍查游戏目录。`limit` 每类最多 20 条。

```json
{"token":"has_character_flag","folder":"common/characters","limit":4}
```

保留 `game_version`、`revision`、文件路径和行号，结合相邻作用域判断用法。没有命中时检查 `skipped` 和 `searched`。

## 模块

| 文件 | 职责 |
|---|---|
| `server.py` | JSON-RPC 循环、工具注册与 schema、错误处理 |
| `diagnostics.py` | 复用随包脚本，限制明细数量并保留总数 |
| `cw.py` | Clausewitz 词法/语法分析，输出带行号的 AST |
| `checks.py` | 结构校验：描述文件、本地化、重复 id、缺失键、日志分析、覆盖比对 |
| `validators.py` | 按内容类型可插拔的校验器（科技/资产/图标/界面/钩子/历史/defines/音乐/国策树/本地化命令） |
| `kb.py` | 知识库：索引构建、全文检索、范例查找、符号溯源、笔记 |
| `playbook.py` | 错题本与方案库：按症状定向检索、条目完整性检查 |
| `preview.py` | 离线 HTML 预览渲染（游戏皮肤、贴图内联、按 `.gui` 几何拼事件窗） |
| `gui.py` | 只读 `.gui` 窗口树，抽控件几何给预览摆位；读不到退回内置原版数值 |
| `assets.py` | 贴图管线：`.gfx` 索引、DDS/TGA 解码、PNG data URI（含原尺寸接口） |
| `planner.py` | 分阶段计划与 ROADMAP 同步 |
| `remote.py` | 远端知识库同步与缓存回退 |
| `scaffolder.py` | 代码生成与本地化修复 |
| `selftest.py` | 369 项自检，改完就跑 |
| `bench.py` | 在真实模组上量耗时与假阳性 |

依赖方向是单向的：`server → checks/validators/kb/playbook/preview/planner/scaffolder → cw`，`preview → gui → cw`，`preview → assets`（assets 只依赖标准库）。下层不知道上层存在。`playbook.py` 只读 `references/` 下的 md，连 `cw` 都不依赖。

## 自检

```bash
python selftest.py                  # 369 项断言，约 10 秒
python bench.py <模组路径>          # 真实模组压力测试，看索引/校验耗时与 error 数量
python bench.py                     # 不带参数则列出检测到的模组
```

`selftest.py` 里断言了 `../examples/broken_mod/` 上 12 处注入缺陷全部命中且等级正确。改动 `checks.py` / `validators.py` 之后务必跑一遍。校验逻辑的回归用眼睛看不出来。

## 协议

实现 MCP `2024-11-05`，newline-delimited JSON-RPC over stdio。支持 `initialize`、`tools/list`、`tools/call`、`ping`，以及批量请求（JSON 数组）。

`tools/call` 里任何异常都会被捕获并转成 `isError: true` 的响应，进程不退出。客户端不会因为一次工具失败就断线。

协议层测试：

```bash
printf '%s\n' \
 '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"t","version":"1"}}}' \
 '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
 | python server.py
```

## 加一个工具

1. 在对应模块里写实现函数
2. 在 `server.py` 加一个 `tool_xxx` 包装
3. 在 `TOOLS` 字典注册，写 `description` 和 `inputSchema`

`description` 决定模型什么时候会调它。写清「什么场景用」比写清「参数是什么」重要得多。

## 性能实测

| 操作 | 规模 | 耗时 |
|---|---|---|
| 索引小型模组 | 287 文件 / 899 符号 | 0.7s |
| 索引原版 vanilla | 6167 文件 / 26 万词条 / 库 131MB | 16s |
| 深度校验小型模组 | 271 文件 / 7 校验器 | 0.5s |
| 深度校验示例模组 | 9 文件 / 9 校验器 | < 0.1s |
| 生成预览 HTML | 6 国策 | 2ms |
| 中文全文检索 | 12.5 万词条 | < 50ms |

索引构建期用 `synchronous=OFF` 换速度，崩溃最多重跑一次（增量会跳过已完成的文件）。`.yml` 不进 trigram 索引，12.5 万条逐条建索引会让总耗时翻三倍；本地化检索改走 `loc` 表的 `LIKE`，够用且快。

## 已知限制

- `kiant_hoi4_parse_script` 对超大文件（>5 万行）明显变慢（纯 Python 递归下降）
- 事件/决议的语义校验只到结构层，不验证 effect 名是否真实存在。那需要原版完整语义表
- 本地化的 `[?var]` / `[Root.GetName]` 动态语法只做透传，不解析
- 索引的符号抽取依赖目录约定，自造目录名的定义可能抽不到，用 `kiant_hoi4_kb_search` 兜底
