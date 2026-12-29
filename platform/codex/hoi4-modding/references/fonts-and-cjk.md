# 中文字体、字形与行高度量

同一个控件的字体名可以通过语言覆盖指向不同的 BMFont 文件。先确认玩家使用的语言、已加载模组及实际生效的 `.gfx` 与 `.fnt`。字体文件本身可以包含汉字。原版常用多个中文分片，第三方包也可以把字形放在其他文件里。单看名字、目录或覆盖清单无法断定是否缺字。

## 实际检查

从技能根目录运行。`$Mod` 指要检查的模组。若主模组依赖字体包，可用 `--dependency` 按加载顺序逐个加入。检查顺序为游戏、依赖、目标模组。

```powershell
python scripts/font_audit.py "$Mod" --game "$Game"
python scripts/font_audit.py "$Mod" --dependency "$FontPack" --sample "工业建设" --json "$NewReport"
python scripts/font_audit.py --game "$Game" --list-supported
```

- 解析 `interface/*.gfx` 及子目录中的 `bitmapfont`、`bitmapfont_override`，核对 `fontfiles`、`path` 和简体中文语言条件。按相对路径和 `replace_path` 合并，遇到多个同名候选时要人工复核。`core_chinese.gfx`、`chatfonts.gfx` 和 `load_screen_font.gfx` 都可能影响显示。
- 对照 GUI 的 `font` 和 `buttonFont` 引用。即使目标包只提供字体定义、没有 GUI，也检查它写入或替换的字体链。
- `metric_issues` 将同一链里的文件分别与首个文件比较 `lineHeight` 和 `base`。不一致时检查裁切、行距与基线偏移。度量告警和字符缺失需要分别验证。
- `--list-supported` 列出至少读到一个基本汉字的字体。`basic_cjk` 统计文本 BMFont 中 U+4E00 至 U+9FFF 的不同字符编号。`--sample` 按指定文字逐字检查整条链。无法读完文件时见 `unchecked`，未验证项包括二进制 BMFont。静态结果不涵盖字形图集内容、引擎回退和最终渲染。
- 扫描退出码 0 表示检查范围内未发现需处理项，1 表示有度量、覆盖、未读取或候选冲突需要核实，2 表示输入或输出错误。没有目标引用或定义时请查看扫描范围。

## 分页字体

每个 `char` 的 `page` 按完整整数匹配，页 1 和页 10 分开。检查 `common pages`、每条 `page id/file`、`chars count` 与实际记录。导出分片后要按新文件核对页号和字符数。单页旧字体可能没有显式页记录。报告将越界页和数量差异记为 `page_issues`，不把指向未知页的字符当成已读到的有效字形。

`unresolved_textures` 列出未定位的页贴图和受影响的样本文字。先查声明的页文件，再查同名 DDS、TGA 或编号候选。找到候选不保证引擎使用了它。字形 ID、分页和贴图、行高与实际显示分别核对。未解析的二进制字体仍需使用相应格式的工具复查。贴图缺失或记录计数差异可能来自旧导出方式，先对照同版本原版，避免批量重写。

## 示例与修订

在 1.20.2.1 的一次字体替换测试中，`loadscreen_tip` 使用了 `hoi_24header` 和 `Arial_20`。两者行高为 24 和 23，基线为 19 和 20。后者仍有 6,763 个基本汉字编号。诊断时应分别核对字号、基线和样本文字。

新增覆盖时，先定义或确认基础字体名，准备实际的字体文件与图集，再按本机 `interface/core_chinese.gfx` 的有效定义选择覆盖。以下是结构示意，文件名需替换为项目资源。

```pdx
bitmapfonts = {
    bitmapfont_override = {
        name = "my_ui_font"
        fontfiles = {
            "gfx/fonts/my_ui_font"
            "gfx/fonts/my_ui_font_zh"
        }
        languages = { "l_simp_chinese" }
    }
}
```

遇到问号或方框，先核对本地化键、语言、文件编码与 BOM，再查所用控件、字体链及具体字符。若有效定义与检查结果不符，复查同路径文件、其他模组和覆盖顺序。最后用实际界面缩放、长文本与中英文混排确认。
