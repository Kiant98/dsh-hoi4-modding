# 安装独立版 hoi4-modding

从仓库 `platform/codex/hoi4-modding/` 复制整个目录到客户端技能目录，如 `~/.agents/skills/hoi4-modding/`。先备份已有自定义技能，避免再多套一层同名子目录。重新加载技能列表。此目录可以独立运行，不需要 DSH 或 MCP 服务。

复制时保留 `SKILL.md` 和整个 `scripts/`，命令会从文件头读取技能版本。Python 3.10+。图片转换需要 Pillow。游戏目录探测失败时设置 `HOI4_GAME`，玩家数据目录用 `HOI4_USER_DIR`。从技能根目录运行下列命令。

```powershell
python scripts/hoi4_lint.py --version
python scripts/_paths.py
python scripts/new_mod.py "$env:TEMP/HOI4_Sample_New" --name Sample --prefix NS --focus --target-version 1.20
python scripts/hoi4_lint.py "$env:TEMP/HOI4_Sample_New" --no-vanilla --target-version 1.20
```

使用不存在的示例目录与入口文件。目标版本以实际需求为准。完整索引按路径、版本、修订号和格式失效，强制刷新可加 `--refresh-cache`。临时只读检查可用 `python -B scripts/hoi4_lint.py "$Mod" --no-cache`。分享时排除 `.cache`、`__pycache__`、本机生成的数据和备份。

用 `python -B -m unittest discover -s tests -v` 复查资源覆盖、作用域、本地化、字体、地图和日志。测试使用临时样本。查看[日志排查说明](references/runtime-logs.md)了解常用命令。

安装模组与安装技能是独立操作。详见 [SKILL.md](SKILL.md)。旧版本无安装记录的模组不会被自动覆盖或卸载。
