# Agent 架构

```mermaid
flowchart TD
  UI[Web / 桌面] --> API[控制器与账号隔离]
  API --> G[LangGraph 菜单编排]
  G --> V[请求校验]
  V --> L[可选模型候选排序]
  L --> LOOP[有界工具循环]
  LOOP --> M[模型接口]
  LOOP --> T[工具注册表与权限校验]
  T --> LOOP
  LOOP --> L
  L --> P[本地菜单组合]
  P --> Q{忌口、结构、预算校验}
  Q -->|通过| N[营养与预算分析]
  Q -->|可重试| L
  Q -->|重试耗尽| F[清除模型排序，规则回退]
  F --> P
  Q -->|规则仍失败| E[拒绝保存]
  N --> S[保存菜单与安全轨迹]
  S --> DB[(SQLite)]
  T --> R[公开菜谱 / 账号数据]
  R --> DB
  MCP[MCP stdio 客户端] --> AUTH[认证与审计]
  AUTH --> READ[read：公开或授权查询]
  AUTH --> LOW[write_low：授权反馈]
  AUTH --> CONF[write_confirm：确认令牌校验]
  READ --> R
  LOW --> DB
  CONF -->|确认后| DB
```

模型失败时使用本地排序；规则校验失败不会保存。工具循环限制步数、时间和 token。MCP 的个人数据需要会话认证，确认写入需要独立确认令牌。轨迹记录安全摘要，不保存原始提示词或库存。手写编排与图编排的比较见 [ADR 0004](adr/0004-menu-orchestration.md)。

# 工具编排与回放补充

菜单图默认使用 LangGraph 工具决策路由，手动菜单入口使用手写驱动；两者共享工具权限、预算与输入校验。运行 `python -m eval.benchmark_tool_loops` 可在模拟模型上对照，不消耗供应商额度。安全轨迹默认仅播放；显式提供参数后可验证公开只读工具摘要，不能重现模型决策或账号操作。详见 [ADR 0001](adr/0001-privacy-safe-agent-trace.md)。
