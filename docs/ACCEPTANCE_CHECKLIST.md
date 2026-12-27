# 最终验收清单

代码和自动化检查已完成；以下项目需要数据所有者或真实部署环境确认，未完成前不要宣称推荐质量已验证或项目已完成部署验收。

## 1. 审核阶段一评测用例

可阅读 [评测审核清单](eval_case_review.md)，其中按条展示 44 个用例的输入、fixture、库存和约束；也可查看源文件 `eval/cases/core.yaml`。重点确认约束是否可客观判断、场景是否符合实际。审核材料由 `.venv\Scripts\python.exe scripts\render_eval_case_review.py` 生成；若清单已有人工修改，脚本会拒绝覆盖，只有明确添加 `--force` 才会丢弃审核意见。阶段一技术审核已完成，原始基线保留不覆盖。

人工填写后先用 `.venv\Scripts\python.exe scripts\check_eval_case_review.py` 核对审核状态和用例 ID；该命令只读且不会生成评测结果。审核人确认全部通过后，再运行 `.venv\Scripts\python.exe scripts\check_eval_case_review.py --require-approved`，作为进入评测器实现阶段的门槛。

现已完成授权技术审核并实现本地评测器。原始基线保留在 `eval/reports/baseline.json` 和同名 Markdown；新增用例后用例哈希已变化，不能直接与旧基线比较。运行 `.venv\\Scripts\\python.exe -m eval.run_eval` 生成独立报告；相同用例版本、种子和规划日期可用 `--compare <报告.json>` 比较。旧基线使用专用的 `eval.compare_legacy_baseline`。模型与真实部署验收仍需单独验证。

## 2. 复核标签抽样

现有 50 条记录的食材和步骤见 [抽检证据](tag_audit_evidence.md)，与 CSV 按菜名对应。重新生成时运行 `python scripts/tag_audit_evidence.py --output <新文件路径>`；脚本拒绝覆盖已有文件，遇到重名会提示人工定位。

历史模型试跑检查点可先只读核对：

```powershell
.venv\Scripts\python.exe -X utf8 scripts\migrate_verified_labels.py --historical-ref '402e2b2^' --current data/recipes_tagged.json --checkpoint data/recipes_quality_bailian_pilot.json.checkpoint.json
```

在当前版本中，136 条历史记录仅有 38 条的菜名、食材和步骤完全一致；其余 98 条不可复用。可加 `--output <新文件路径>` 导出已核实的子集，不会覆盖已有文件，也不会自动切换运行数据。此核对仅验证输入及标注规范一致，不证明标签正确或替代人工抽检。全量标注仍需对当前输入单独执行。

也可用 `--seed-checkpoint data/recipes_quality_current.json.checkpoint.json` 创建新的续跑检查点。续跑会再次校验模型与端点身份；当前配置若不同会拒绝续跑。不同模型应使用新的输出路径重新标注，不得改写身份以绕过校验。

另有 [公开来源技术复核](TECHNICAL_TAG_REVIEW.md) 和 [技术建议](technical_tag_review.csv)，用于辅助判断，不是人工签收。运行 `python -m scripts.check_technical_review` 可检查样本与来源索引并汇总建议差异；同源镜像不算独立证据。请结合本地原始步骤核对变体，不要直接将建议复制为人工真值。

打开 `docs/label_audit.md` 或 `eval/tag_audit.csv`。CSV 固定种子抽取 50 条；自动标签仅供对照，不要复制进人工栏。

- 辣度：`0` 无辣、`1` 微辣、`2` 中辣、`3` 重辣；无法判断写 `未知`。
- 餐次：用 `breakfast`、`lunch`、`dinner`、`snack`，多个值用英文逗号分隔。
- 荤素：`meat`、`vegetarian`、`mixed` 或 `unknown`。
- 角色：`main`、`side`、`staple`、`soup`、`snack` 或 `unknown`，多个值用英文逗号分隔。
- 难度：整数 1–5；`人工时间分钟`：分钟整数。无法核实的字段留空并写明原因。

填写 CSV 后先检查，再运行：

```powershell
.venv\Scripts\python.exe scripts\score_tag_audit.py
```

脚本只读统计；空白字段不进入分母，并报告已审核/未审核字段数。状态区分待审核、部分审核、需修正和所有评分字段已填写；最后一种仅表示字段均有值，不替代数据所有者对结果的审核。非法枚举/范围值会单独计数并从分母排除；修正 CSV 后重跑。需人工复核异常/未知映射后，才将结果写进阶段报告。

## 3. MCP 客户端手动验收

按 `docs/DEPLOY.md` 配置受信任本机 Claude Desktop 或 Codex MCP 客户端，并在本机完成登录。用自然语言验证公开菜谱查询和个人菜单规划；尝试库存修改但不提供确认令牌，确认数据库库存不变。不要把会话令牌或确认令牌发到聊天中。

自动 stdio 子进程冒烟已由 Linux CI 覆盖；GUI 自然语言体验仍需人工验收。

本机安装并登录 Codex CLI 后，可运行 `python -m scripts.check_codex_mcp`，用临时合成账号发起一次真实自然语言调用，并检查七天三餐工具结果。仅在本次 CLI 配置中启用并批准只读 `plan_menu`，不修改全局配置；会消耗 Codex 用量，需联网。该验证不代替 GUI 人工体验审核。Codex 配置说明见 [官方参考](https://developers.openai.com/ja-JP/docs/config-file/config-reference)。

## 4. Linux 服务器演练

在目标服务器按 `docs/DEPLOY.md` 首次部署，确认 HTTPS、来源白名单、文件权限和服务健康检查。部署升级前备份 SQLite、用户菜谱和需要保留的输出；按部署文档停服务、保留旧数据库、从备份恢复并启动，检查 SQLite 完整性、API 健康和账号数据，再演练升级与回滚。若启用 Open-Meteo 天气，检查结果旁署名/许可链接，并确认免费 API 只用于非商业场景；商业服务必须换用获许可的计划或供应商。记录系统发行版、Python/Node 版本、备份位置、恢复耗时和结果；不要把生产数据或密钥放进仓库。

CI 的 Linux API 冒烟不等于用户服务器的备份恢复验收。
