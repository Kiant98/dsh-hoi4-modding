---
title: "EB-003 科技页方框都在但连线一条没有（静默失败）"
id: EB-003
domain: 91_error-book
symptom_class: 界面显示
severity: 严重
verified_on: 1.19.x
verified_at: 2026-11-06
first_seen: hist_tech_trees（2900 科技多国科技页）
related: [02_content/technologies.md, 90_case-studies/tech-tree-gridbox.md]
---

# EB-003 科技页方框都在但连线一条没有

## 症状

科技树页面打开，**所有科技方框正常显示、图标正常、名称正常**，但**一条前置连线都没有**。`error.log` 干净，没有任何相关报错。

这个症状极具欺骗性：内容都在，看起来只是"线没画出来"，很容易怀疑是 GUI 或贴图问题。

## 错误做法（我试过的）

1. 以为是连线贴图（`GFX_technology_...line`）缺失 → 补齐贴图，无效
2. 以为是 `gridbox` 尺寸不够，调大 `position` 和 `slots` → 无效
3. 以为是坐标超出页面，逐个挪科技位置 → 无效，且挪到哪都没线
4. 以为是 GUI 文件的 `containerWindowType` 问题 → 无效

## 标准化方案

检查 `technology_folders` 中的 `available`，逐项隔离条件。保留原文件，先在测试副本中做单变量对照。

1.19 的单个项目中，建页时旗帜未及时设置。1.20.2.1 原版 `common/technology_tags/00_technology.txt` 150–163 也用 `has_dlc` 做条件。先检查网格、路径两端、条件和初始化顺序，仅在标识恒等于国家身份时才用 `original_tag`。保留动态玩法条件，避免按旗帜前缀批量替换。

对比新档和旧档，分别核对连线、可见国家与解锁条件。详见 [科技页案例](../90_case-studies/tech-tree-gridbox.md)。
