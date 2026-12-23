# 阶段 1：评测基线设计

## 问题

现有测试主要验证流程可运行，缺少可重复的菜单质量指标；若直接写评测器，容易把输入覆盖不全或误把模拟数据当真实质量。

## 方案

先维护一份 YAML 用例集，每个 case 包含唯一 ID、真实 `UserPrefs` 输入、可选库存和明确约束。矩阵覆盖人数、天数、预算、忌口、口味、健康目标、库存及餐次结构，并加入购物清单污染/重复和营养异常回归案例。此阶段只提交用例供人工审核；审核通过后再实现解析器、指标计算和 `make eval`。

## 验收方法

人工确认用例数量、字段、约束语义和预期失败样例；确认后补 YAML schema 校验和评测器测试，再真实运行生成 baseline 报告。任何指标只采信评测脚本输出。

## 审核材料生成补充

为便于人工逐条审核，提供一个只读 YAML 转 Markdown 脚本，完整呈现每条用例的输入、库存、fixture 和硬约束，并预留审核勾选与问题记录。它不生成菜单、不调用模型、不计算指标；`make eval` 及 baseline 仍必须等用例获批后再实现。

验收：生成的清单用例数与 YAML 一致，ID 唯一，输入/fixture/pantry/must 内容均完整可见，默认状态均为待审核。已有清单若被人工修改，重新生成必须拒绝覆盖，除非显式指定 `--force`。

## 指标边界与参考

- 本项目评测以确定性硬约束为主：忌口违规、餐次结构、购物清单非食材/重复项、无效营养数据。定义分母为实际检查对象数；无适用对象时输出 `null`，不伪装为 0% 或 100%。
- 预算按仓库模拟参考价计算，不能表述为真实门店价格达成率；若价格数据缺失则标记不可评估。
- 营养偏差只对份量和单位均可解析的记录计算；数据不足单独报告，不把未知当零或按 100g 猜测。
- 口味、早餐适配、偏好与推荐理由等语义指标需明确菜谱级标签及判定规则；不以离线规则指标推断用户满意度或真实采纳率。
- 固定随机种子、输入用例、数据版本与指标分母，报告需记录运行配置；离线结果只能作为回归信号，不等于线上用户效果。

参考资料：

- [Quality Metrics in Recommender Systems: Do We Calculate Metrics Consistently?](https://arxiv.org/abs/2206.12858)：同名指标可能因定义/实现差异而不可比，需公开公式与协议。
- [Offline recommender system evaluation: Challenges and new directions](https://onlinelibrary.wiley.com/doi/full/10.1002/aaai.12051)：离线评测是比较手段之一，仍需线上实验或用户研究补足外部效度。
- [Eating healthier: Exploring nutrition information for healthier recipe recommendation](https://www.sciencedirect.com/science/article/pii/S030645731930161X)：食谱营养评估依赖食材及其用量，单看食材类别不足以准确推断健康程度。
