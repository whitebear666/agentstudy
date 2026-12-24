# 阶段一技术预审意见

本页仅为审核辅助，不代表数据所有者批准。原始审核状态见 [审核清单](eval_case_review.md)。

- `p1-d1-budget-tight` 等预算用例：预算为模拟参考价；建议确认预算按整餐计划总额计算，缺价时不得判为达标。
- `pantry-expiring-tofu`、`pantry-expiring-eggs`：库存可能不足以覆盖整套菜单。建议明确优先使用的判定条件，并允许购买不足部分。
- `pantry-only-stock`：名称暗示只用库存，但输入未明确禁止购买；请确认是否允许补购。
- `health-weight-loss`、`health-muscle-gain`、`health-maintenance`：目标热量区间和蛋白质口径尚需确认；未知用量不能按零计算。
- `taste-light-known-spicy-regression` 与购物清单 fixture：请确认使用独立注入数据验证拒绝或清洗，而非强制真实菜单生成坏结果。
- 荤素结构用例：请确认主食、汤和混合荤素菜是否计入数量；同一菜不得重复计数。

确认这些口径后，再逐条批准或提出修改。未批准前不生成基线、不实现评测器。
