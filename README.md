# 今天吃点啥

一个本地优先的家庭菜单与买菜规划应用。用户可管理口味、忌口、库存和收藏，生成多日菜单、烹饪安排、营养估算与购物清单。

## 架构

```mermaid
flowchart LR
  U[浏览器 React + Vite] -->|HTTP /api| API[FastAPI]
  API --> C[AgentController]
  C --> G[LangGraph 菜单工作流]
  G --> LP[可选 LLM 候选排序]
  LP -->|搜索失败或未启用| P[本地规则组合]
  LP -->|仅已搜索且本地允许的候选| P
  P --> Q[忌口与结构校验]
  Q --> N[营养估算]
  N --> B[预算估算]
  API --> DB[(SQLite 用户数据与会话)]
  P --> R[JSON 菜谱数据]
  LP --> LOOP[有界模型-工具循环]
  LOOP -->|工具调用| TOOLS[带 JSON Schema 的 Agent 工具]
  TOOLS -->|工具结果| LOOP
  LOOP -->|候选排序| LP
  TOOLS --> R
  TOOLS --> DB
  L[兼容多供应商的大模型 API] -.-> LOOP
  MC[MCP stdio 客户端] --> MCP[MCP 权限层]
  MCP -->|公开 read| R
  MCP -->|登录后 read / write_low| DB
  MCP -->|write_confirm 需确认令牌| DB
```

确定性规则负责忌口过滤、菜单组合和约束校验；模型只影响候选排序。菜单候选排序默认关闭，可在 `.env` 设置 `MEAL_AGENT_LLM_MENU_PROPOSAL=1` 开启；不配置密钥或模型调用失败时仍回退本地规划。

真实模型连通性可运行 `python qwen_smoke_test.py`；该命令会发送一次请求，可能产生费用。仅在确需直连时加 `--direct`，它只影响本次进程。若提示账户欠费，请在供应商控制台核对账单；配置检查脚本不会发起请求。

使用百炼 DeepSeek 时，在本地 `.env` 设置 `AI_PROVIDER=bailian-deepseek`，复用已有 `QWEN_API_KEY`（必须与百炼地域匹配）。默认模型为 `deepseek-v4.1-flash-1017`，可用 `BAILIAN_DEEPSEEK_MODEL` 和 `BAILIAN_DEEPSEEK_BASE_URL` 覆盖。修改后重启服务。不会自动切换到其他付费模型；试用额度耗尽后请检查账单和计费设置。

工具循环、重试与 MCP 权限分级详见 [Agent 架构图](docs/AGENT_ARCHITECTURE.md)。

## 快速启动

前端需要 Node.js `^20.19.0` 或 `>=22.12.0`；CI 使用 Node.js 22。

Windows PowerShell 在项目根目录：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
Set-Location frontend
npm ci
Set-Location ..
.\scripts\start_dev.ps1
```

打开 `http://127.0.0.1:5173`。如果需要大模型功能，在根目录 `.env` 配置相应供应商的 key；严禁将真实密钥放进前端环境变量或提交到 Git。

## 测试与构建

```powershell
.venv\Scripts\python.exe -m pytest -q
cd frontend
npm test
npm run build
```

在已安装 GNU Make 的环境中，运行 `make stats` 查看近30天匿名聚合的菜品推荐采纳率；也可直接运行 `python scripts/stats.py`。

本地评测运行 `python -m eval.run_eval`；与原始基线的对比见 [评测结果](docs/EVALUATION_RESULTS.md)。

阶段一评测用例的逐条审核清单见 [docs/eval_case_review.md](docs/eval_case_review.md)。根据 `eval/cases/core.yaml` 重新生成时，若清单已有人工改动会拒绝覆盖；需要明确丢弃审核意见时才使用 `--force`。

菜谱标签人工复核表可用固定种子重新导出（人工填写列会留空）：

```powershell
.venv\Scripts\python.exe scripts\export_tag_audit.py
```

人工完成 CSV 中的 `人工...` 列后，运行只读评分器汇总字段准确率和时间误差；尚未填写时会显示待审核，不生成虚构分数：

```powershell
.venv\Scripts\python.exe scripts\score_tag_audit.py
```

登录用户的菜单运行轨迹可通过 `GET /api/agent/runs` 查看；本机可按 ID 播放安全节点轨迹（不会重跑菜单或调用模型）：

```powershell
.venv\Scripts\python.exe -m app.agent.replay 123
```

公开只读工具摘要可用 `--verify-inputs <本地参数JSON>` 显式核对；不会重放账号操作或模型决策。格式与限制见 [ADR 0001](docs/adr/0001-privacy-safe-agent-trace.md)。

Linux / Nginx 部署见 [docs/DEPLOY.md](docs/DEPLOY.md)，项目结构和学习路线见 [docs/PROJECT_GUIDE.md](docs/PROJECT_GUIDE.md)。
剩余人工审核和真实环境验收步骤见 [docs/ACCEPTANCE_CHECKLIST.md](docs/ACCEPTANCE_CHECKLIST.md)。
各阶段交付与限制见 [阶段交付报告](docs/DELIVERY_REPORT.md)。

## MCP 本机接入

项目提供 MCP stdio 服务。Claude Desktop 可在 `%APPDATA%\Claude\claude_desktop_config.json` 中配置（将路径替换为本机项目路径）：

```json
{
  "mcpServers": {
    "meal-agent": {
      "command": "E:\\hundsun\\agentstudy\\.venv\\Scripts\\python.exe",
      "args": ["E:\\hundsun\\agentstudy\\mcp_server.py"],
      "env": {
        "MEAL_AGENT_MCP_SESSION_TOKEN": "本机应用登录会话令牌",
        "MEAL_AGENT_MCP_CONFIRM_TOKEN": "独立的库存操作确认令牌"
      }
    }
  }
}
```

Codex 使用 `~/.codex/config.toml`，配置格式不同：

```toml
[mcp_servers.meal_agent]
command = 'E:\\hundsun\\agentstudy\\.venv\\Scripts\\python.exe'
args = ['E:\\hundsun\\agentstudy\\mcp_server.py']
env = { MEAL_AGENT_MCP_SESSION_TOKEN = '本机应用登录会话令牌', MEAL_AGENT_MCP_CONFIRM_TOKEN = '独立的库存操作确认令牌' }
```

查询公开菜谱无需登录；个人菜单规划和反馈写入要求应用会话；库存变更还必须在该次工具调用中明确提供确认令牌。会话令牌是登录凭据，只放在本机私有 MCP 配置中，不要发进普通聊天或提交到 Git。MCP stdio 只供本机客户端使用，不要暴露到公网。配置格式见 [Claude Desktop 本地 MCP 文档](https://modelcontextprotocol.io/docs/develop/connect-local-servers) 和 [Codex 配置参考](https://developers.openai.com/ja-JP/docs/config-file/config-reference)，详细安全边界见 [docs/DEPLOY.md](docs/DEPLOY.md)。

## 数据与限制

- SQLite 默认位于 `instance/meal_agent.db`；可通过 `MEAL_AGENT_DB` 指定数据库文件。该变量传相对路径时以项目根目录为基准，不受启动终端目录影响。
- 菜单生成中的 LLM 候选排序默认关闭；技术评测不代表人工质量签收。开发试用可在 `.env` 设置 `MEAL_AGENT_LLM_MENU_PROPOSAL=1`，确定性忌口/结构规则与本地回退仍生效。
- 登录后的 Agent 会话在 SQLite 中按账号保存结构化偏好和已确认字段，用于进程重启后的恢复；原始聊天文本不写入会话快照。普通命令解析最多临时使用最近12条对话、每条截断至500字符，仅保存在当前控制器内存中，登出、进程重启或重置会清除；菜谱问答另有独立的有界内存上下文。账号导出包含结构化会话快照，不包含原始聊天历史；删除账号时由外键级联删除。SQLite 文件是本地明文数据库文件，部署时应限制文件、备份和日志访问权限；需要静态加密时请使用服务器加密卷。
- 菜谱、基础营养信息和部分本地缓存使用 `data/` 下的 JSON 文件；用户数据与本地运行产物不应提交。
- 价格为模拟参考价，不是实时门店报价；营养数据不完整时估算会有偏差，不能替代医疗或营养专业建议。
- 可选天气上下文只在用户手动输入城市并主动查询时请求 Open-Meteo；不读取设备定位，城市不写入账号。
- 当前接入 Open-Meteo 免费天气 API 仅面向非商业用途，受请求限额影响且无可用性保证；天气数据按 CC BY 4.0 在结果旁署名。商业部署前需改用获许可的商业计划/供应商，见 [官方条款](https://open-meteo.com/en/terms)。
- 室内温湿度和空气等级目前只是用户点击后加载的模拟样本，不是真实传感器数据；样本不保存到账号，菜单历史也不记录具体读数。
- 菜谱标签和用量覆盖度有限，生成结果需要结合实际食材、设备和食品安全要求判断。
- 已有 44 条评测用例、原始基线和兼容对比；技术审核与指标见 [评测结果](docs/EVALUATION_RESULTS.md)。预算和营养存在数据不足，不能视为通过。`docs/label_audit.md` 的人工标签列尚未完成审核，不能据此宣称标签准确率达标。
- MCP 的 stdio 协议、权限和工具调用有自动测试；尚未在真实 Claude Desktop 或 Codex GUI 中手动验收自然语言交互。
- CI 已验证 Linux 测试和 API 冒烟流程；项目尚未在用户自己的 Linux 服务器完成首次部署、备份恢复和升级演练。

## 主要入口

- `api_server.py`：FastAPI 服务
- `frontend/`：React + Vite 用户界面
- `app/agents/menu_graph.py`：LangGraph 菜单工作流
- `app/agent/loop.py`、`app/agent/tools/`：有界模型-工具循环与带 schema 的工具注册表
- `mcp_server.py`：分级权限的本机 MCP 服务（公开菜谱查询、登录反馈、确认后库存修改）
- `app/agents/tool_loop.py`：聊天菜谱问答的白名单工具循环
- `database.py`：SQLite 账号、会话及用户数据
- `agent.py`：本地菜单生成核心
- `scripts/`：开发、部署检查和菜谱数据处理脚本
