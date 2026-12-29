---
title: AI 辅助模组开发工具调研
domain: 93_ecosystem
scope: tooling
verified_on: 历史样本，使用前核对项目当前版本
verified_at: 2026-11-07
source: Fostanico/hoi4-ai-modding-skills 等同类项目
---

# AI 辅助模组开发工具调研

下列星数和功能记录保留调研当天的状态。选用工具前先确认它支持的游戏版本、检查范围和数据来源。

## 1. Fostanico/hoi4-ai-modding-skills（12★，活跃）

三技能按任务分道（content-builder / pdx-modding / review-debug），每技能
SKILL.md 写明互相路由边界。**Mod Doctor** 最扎实：

- **confirmed（静态实见）vs lead（需运行时证据）两级置信**——可直接用于
  我们校验器输出的分级文案；
- **稳定指纹（code+归一化文件+消息）baseline 对比**：只报新增问题，
  行号漂移不算新债；**带过期日的抑制策略文件**（过期自动失效并报
  EXPIRED_SUPPRESSION）——错题本「已知问题不再重复报」机制的正解；
- 「车道路由」：按症状选最便宜的只读车道，「小改不跑全量校验」——
  AI 配额比例原则，可写进我们的 agent 规范；
- 解读边界明言「孤儿定义可能是公开 API；静态引用 ≠ 运行时证明」。

## 2. 低星快评（独家点提取）

| 仓库 | 独家价值 | 处置 |
|---|---|---|
| RohrReich/hoi4-claude-modding-template | script_docs.py 直读游戏 `documentation/`（与本插件 DOC_KINDS 同思路——已实现） | 收录其「版本精确权威」提法 |
| postigodev/hoi4-agent-skill | `examples/broken-cases/`（带失败机理的反例回归用例）+ `evals/trigger-evals.json` | 收录：反例集可进错题本冷启动 |
| npc-han/hoi4-skills | 「CTD/error.log/静默失败」三失败模式判定表 + 中文社区 MIO 译文语料 | 借鉴判定表 |
| cyberlieflife/hoi4-modding | 原版数据速查表 + 改前备份规则 | 借鉴 |
| bjafl/hoi4-claude-skill | description eval 调优方法论（技能触发准确率优化） | 借鉴方法论，主体不收录（玩法问答错位） |
| frostbite4575/hoi4-scenario-generator | 存档编辑领域，8 个月未更新 | **舍弃**（领域错位 + 不活跃） |
