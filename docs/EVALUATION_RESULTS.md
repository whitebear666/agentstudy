# 评测结果

以下来自原始 `eval/reports/baseline.json` 与当前代码本地评测的共同 41 个用例，种子 42。原始用例前缀哈希经脚本校验；新增天气/时间用例不混入对比。

| 指标 | 基线分子/分母 | 当前分子/分母 | 基线比率 | 当前比率 |
|---|---:|---:|---:|---:|
| breakfast_appropriate | 170/170 | 170/170 | 1.0 | 1.0 |
| shopping_pollution | 160/4147 | 0/2911 | 0.0386 | 0.0 |
| shopping_duplicates | 81/4147 | 0/2911 | 0.0195 | 0.0 |
| avoid_menus | 0/5 | 0/5 | 0.0 | 0.0 |
| structure | 0/6 | 6/6 | 0.0 | 1.0 |

复现：运行 `python -m eval.run_eval`，再运行 `python -m eval.compare_legacy_baseline <生成的 JSON 路径>`。评测器修正过未知辣度、餐次与结构统计，分母可能改变，不能将全部差异归因于算法。原始基线未记录的指标不补造。

预算依赖模拟价格和明确用量；缺失时仅报告已知费用下界，不将未知当零。当前完整用例评测中预算达成率无有效分母。营养也会报告未知食材，不能据估算作医疗判断。真实模型调用与生产部署尚需独立验收。

应用预算报告中的 `price_estimate_complete` 表示价格和用量是否均可换算；不完整时 `known_cost_subtotal` 仅为已知部分，`estimated_over_budget` 为 null 表示无法判定。若已知小计已超预算则可判定超支。参考总价仍含粗略估算，不等同实际采购金额。

## 最新完整本地评测

固定种子 42、规划起始日期 2026-12-21，运行 `python -m eval.run_eval --start-date 2026-12-21`。本次 44 个用例的实际输出如下（含新增场景，不与原始 41 例混算）：

| 指标 | 分子/分母 |
|---|---:|
| avoid_menus | 0/5 |
| light_spicy | 0/12 |
| breakfast_appropriate | 176/176 |
| structure | 6/6 |
| shopping_pollution | 0/2883 |
| shopping_duplicates | 0/2883 |
| budget_met | 0/0（不可评估） |

逐约束核验 57 项通过、32 项不可核验；44 例预算均因数据不足无法完整估价。未知辣度菜品 8 道，营养数据不足 88 天。此轮未调用模型，不能据此评价模型质量。
