# 部署说明

本项目是 React/Vite 前端 + FastAPI 后端。开发时前后端分开跑；部署时可以让 Nginx 托管前端静态文件，并把 `/api` 代理到 FastAPI。

## 本机开发启动

在项目根目录运行：

```powershell
.\scripts\start_dev.ps1
```

脚本会做这些事：

- 检查 `.venv\Scripts\python.exe`
- 检查默认模型接口配置（不发起网络请求；配置不可用时仍可启动本地规则功能）
- 如果前端依赖不存在，执行 `npm install`
- 仅停止可确认属于本项目的 8000/5173 旧进程；端口被其他进程占用时会报错并保留该进程
- 启动 FastAPI：`http://127.0.0.1:8000`
- 启动 Vite：`http://127.0.0.1:5173`
- 检查 Vite 的 `/api/health` 代理确实连通 FastAPI

## 前端 API 地址配置

前端默认使用同域相对地址 `/api`：

```text
/api
```

如果要改成局域网或服务器地址，在 `frontend/.env` 中写：

```env
# 留空，使用同域 /api
VITE_API_BASE=
```

示例文件：

```text
frontend/.env.example
```

注意：修改 `.env` 后需要重启 Vite。

## 局域网访问

如果想用手机访问电脑上的服务：

1. 查电脑局域网 IP，例如 `192.168.1.8`
2. 后端用 `0.0.0.0` 启动
3. 前端用 `0.0.0.0` 启动
4. 前端 `.env` 改成电脑 IP

示例：

```powershell
.venv\Scripts\python.exe -m uvicorn api_server:app --host 0.0.0.0 --port 8000

cd frontend
npm run dev -- --host 0.0.0.0 --port 5173
```

`frontend/.env`（推荐仍走 Vite 代理，不设置 `VITE_API_BASE`）：

```env
VITE_API_PROXY_TARGET=http://127.0.0.1:8000
```

还需要确认 Windows 防火墙允许 8000 和 5173 端口。

## 生产构建

前端构建：

```powershell
cd frontend
npm install
npm run build
```

构建结果在：

```text
frontend/dist
```

后端安装依赖：

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

后端启动：

```powershell
.venv\Scripts\python.exe -m uvicorn api_server:app --host 127.0.0.1 --port 8000
```

## 云服务器推荐结构

```text
用户浏览器
  ↓
Nginx
  ├── /      -> frontend/dist
  └── /api   -> 127.0.0.1:8000
```

建议学习：

- Linux 基础命令
- SSH
- Python venv
- Node.js/npm
- Nginx 静态文件托管
- Nginx 反向代理
- systemd 后台服务
- 域名和 HTTPS

## Linux 部署参考

以下以 Ubuntu、项目目录 `/opt/meal-agent`、服务用户 `mealagent` 为例。先安装 Git、Python、Node.js、npm、Nginx，再检出应用并准备运行目录。前端 Vite 8 要求 Node.js `^20.19.0` 或 `>=22.12.0`；安装后可用 `node --version` 确认版本，再运行 `npm ci`。GitHub CI 会对 Python 与 npm 依赖执行漏洞审计，并由 Dependabot 每周检查 pip、npm 和 GitHub Actions 更新；更新 PR 仍需通过 CI，不会自动合并。

```bash
sudo useradd --system --create-home --shell /usr/sbin/nologin mealagent
sudo git clone <你的 Git 仓库地址> /opt/meal-agent
sudo chown -R mealagent:mealagent /opt/meal-agent
sudo install -d -o mealagent -g mealagent -m 0750 /opt/meal-agent/output /var/lib/meal-agent
sudo -u mealagent python3 -m venv /opt/meal-agent/.venv
sudo -u mealagent /opt/meal-agent/.venv/bin/pip install -r /opt/meal-agent/requirements.txt
sudo -u mealagent npm --prefix /opt/meal-agent/frontend ci
sudo -u mealagent npm --prefix /opt/meal-agent/frontend run build
```

复制示例配置并编辑 `/opt/meal-agent/.env`，设置 `AI_PROVIDER`、模型密钥、`COOKIE_SECURE=1`、准确的 `MEAL_AGENT_ALLOWED_ORIGINS` 和 `MEAL_AGENT_DB=/var/lib/meal-agent/meal_agent.db`。限制 `.env` 权限为 `600`，数据库目录只允许服务用户访问。服务用户必须能写入项目目录中的 `data/` 和 `output/`，以保存用户菜谱及生成文件；不要在这些目录放置静态网页可直接访问的内容。

```bash
sudo -u mealagent cp /opt/meal-agent/.env.example /opt/meal-agent/.env
sudo -u mealagent nano /opt/meal-agent/.env
sudo chown mealagent:mealagent /opt/meal-agent/.env
sudo chmod 600 /opt/meal-agent/.env
sudo -u mealagent test -w /opt/meal-agent/data
sudo -u mealagent test -w /opt/meal-agent/output
```

`/etc/systemd/system/meal-agent.service`：

可从仓库模板 `deploy/meal-agent.service.example` 复制后按实际路径和服务用户修改：

```ini
[Unit]
Description=Meal Agent API
After=network.target

[Service]
User=mealagent
Group=mealagent
WorkingDirectory=/opt/meal-agent
EnvironmentFile=/opt/meal-agent/.env
ExecStart=/opt/meal-agent/.venv/bin/uvicorn api_server:app --host 127.0.0.1 --port 8000
Restart=on-failure
RestartSec=3
UMask=0077
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now meal-agent
sudo systemctl status meal-agent
```

Nginx 示例配置见 `deploy/nginx.conf.example`。将域名、证书和项目路径替换为实际值；模板托管 `/opt/meal-agent/frontend/dist`，并把 `/api/` 反向代理到 `http://127.0.0.1:8000/api/`。TLS 终止在 Nginx，外网不要开放 8000 端口。前端与 API 使用不同子域名时，来源白名单需填写前端的 HTTPS 域名。

SQLite 在线备份不要直接复制正在使用中的数据库主文件。使用项目脚本调用 SQLite 在线备份 API，备份副本通过完整性检查后才会发布；目标已存在时会拒绝覆盖：

```bash
sudo -u mealagent /opt/meal-agent/.venv/bin/python /opt/meal-agent/scripts/backup_database.py \
  --db /var/lib/meal-agent/meal_agent.db \
  /var/backups/meal-agent-$(date +%F).db
```

也可在 Windows 开发环境运行 `.venv\Scripts\python.exe scripts\backup_database.py backup.db`；相对目标路径按项目根目录解析。

恢复演练必须先停止服务，并保留当前数据库作为回滚副本。确认备份文件可信后，将其复制到原数据库路径；脚本会先校验来源并拒绝覆盖目标，因此先移动当前数据库：

```bash
sudo systemctl stop meal-agent
sudo mv /var/lib/meal-agent/meal_agent.db \
  "/var/lib/meal-agent/meal_agent.db.pre-restore-$(date +%F-%H%M%S)"
sudo -u mealagent /opt/meal-agent/.venv/bin/python /opt/meal-agent/scripts/backup_database.py \
  --db /var/backups/meal-agent-2026-01-01.db \
  /var/lib/meal-agent/meal_agent.db
sudo systemctl start meal-agent
sudo systemctl status meal-agent --no-pager
curl --fail http://127.0.0.1:8000/api/health
```

将示例备份文件名替换为实际文件。恢复副本只有通过 SQLite 完整性检查后才会发布；恢复失败时服务保持停止，先调查错误，不要删除 `.pre-restore-*` 回滚副本。恢复后还要通过应用界面确认账号数据，再结束演练。备份与恢复都应在实际服务器记录时间、结果和回滚副本位置。

同时备份 `data/` 中的菜谱/用户自定义菜谱及 `output/` 中需要保留的生成文件。部署更新时，以 `mealagent` 用户更新代码、依赖和前端构建产物，确保新生成的 `data/`、`output/` 文件仍归服务用户所有。更新前先备份数据库，重启服务后检查 `/api/health`。

部署后可在项目目录运行 `bash scripts/check_deployment.sh` 做生产冒烟检查。跨平台检查逻辑位于 `scripts/check_deployment.py`，验证前端构建产物、生产 Cookie/来源配置、SQLite 完整性、API 健康状态及匿名访问拦截；数据库以只读模式打开。开发环境可用 `.venv/bin/python scripts/check_deployment.py`，并按需添加 `--api-base` 或 `--db` 参数。

配置真实域名和证书后，可显式添加 `--public-origin https://你的域名`，检查 HTTPS 首页、健康接口和匿名访问拦截。该检查使用系统证书验证，不发送登录凭据，也不跟随重定向；默认不访问公网。

## 密钥安全

不要提交：

- `.env`
- 真实 Qwen key
- 个人库存数据
- 运行缓存

推荐 key 放置方式：

```env
QWEN_API_KEY=你的key
```

后端会读取：

- 当前进程环境变量
- 项目根目录 `.env`
- 用户目录 `.qwen.env`

从其他工作目录启动时，不会读取启动目录下的 `.env`；请将项目配置放在项目根目录，或显式设置进程环境变量。

## 账号与浏览器安全配置

生产环境必须使用 HTTPS，并设置：

```env
COOKIE_SECURE=1
MEAL_AGENT_ALLOWED_ORIGINS=https://你的前端域名
```

如前端有多个域名，用英文逗号分隔；只填写可信的完整来源（协议 + 域名 + 端口），不要使用 `*`。此白名单同时控制跨域访问和浏览器写请求的来源校验。SQLite 数据库默认位于 `instance/meal_agent.db`；POSIX 系统中应用每次连接时将数据库主文件及 WAL/SHM 旁文件权限收紧到 `0600`，生产冒烟检查会拒绝组/其他用户可读写的文件。数据库目录仍应限制权限并纳入备份；不要把数据库文件放在公开静态目录中。

## AI 模型切换

默认使用 Qwen 原生接口，默认模型为 `qwen3.8-flash`。代码会按模型选择 DashScope 文本或多模态 endpoint；若 API Key 属于特定地域或业务空间，设置 `QWEN_BASE_URL` 为百炼控制台为该 Key 提供的 endpoint。`qwen-turbo` 已于 2026-10-10 下线，参见[模型下线公告](https://help.aliyun.com/zh/model-studio/model-depreciation)；`qwen3.8-flash` 的调用 ID 和接口能力见[模型说明](https://help.aliyun.com/zh/model-studio/qwen3-8-flash)。可运行 `.venv\Scripts\python.exe qwen_smoke_test.py` 发起一次短模型请求，验证真实连通性；它会产生实际模型调用用量。若怀疑本地 HTTP(S) 代理不可用，可额外加 `--direct` 只让本次测试绕过代理，程序和系统环境不变。

后端可同时配置 Qwen、一个通用 OpenAI Chat Completions 兼容接口，以及 DeepSeek、硅基流动、OpenAI 等独立兼容接口；用户在个人设置中选择的模型会保存在该用户的账号资料中。密钥仅由服务器读取：

```env
# 一个或多个独立兼容服务，可同时填写
DEEPSEEK_API_KEY=服务商密钥
DEEPSEEK_BASE_URL=https://服务商接口地址/v1
DEEPSEEK_MODEL=服务商模型名称

SILICONFLOW_API_KEY=服务商密钥
SILICONFLOW_BASE_URL=https://服务商接口地址/v1
SILICONFLOW_MODEL=服务商模型名称
```

通用服务仍可使用 `AI_PROVIDER=openai-compatible`、`AI_API_KEY`、`AI_BASE_URL` 和 `AI_MODEL`；也支持用 `AI_PROVIDER` 指定默认模型。每个独立服务必须同时填写自己的密钥、接口地址和模型名称。密钥只放在后端环境变量或 `.env`，不要放进 `frontend/.env` 或任何 `VITE_` 变量。切换服务器配置后需重启后端；用户在网页中切换模型无需重启。

聊天和菜单生成控制器默认每个请求最多使用 12,000 token，可通过后端环境变量 `MODEL_REQUEST_TOKEN_BUDGET` 调整（有效范围 512 到 100,000）；请求内所有模型调用共用默认 120 秒总时限，可通过 `MODEL_REQUEST_TIME_BUDGET_SECONDS` 调整（有效范围 1 到 600）。每次 HTTP 调用的超时不超过60秒，也不超过本次请求剩余时间。若供应商不返回 usage，系统会按 UTF-8 字节数乘以 0.75 做偏安全的近似估算并标明来源；这不是模型 tokenizer，实际 token 数可能不同。预算检查不能撤销已经发出的调用，因此单次供应商实际用量仍可能越过 token 预算；越界后会阻止本请求继续发起后续调用。时间限制受底层网络读取超时语义影响，摘要会标记是否触及时限。预算不等于费用上限。

可选费用估算需自行按当前服务商价格配置 `MODEL_INPUT_USD_PER_MILLION_TOKENS` 和 `MODEL_OUTPUT_USD_PER_MILLION_TOKENS`。只有供应商返回输入/输出 token 用量且一次请求只涉及一个模型时才给出美元估算；估算 token 用量和混合多模型用量不计算金额。价格可能随模型、账户和时间变化，估算不等同账单。

## 部署前检查

可在独立进程运行 `python -m scripts.rehearse_restore`，使用临时 SQLite 和合成账号验证备份、恢复、完整性及应用资料读取。它不会连接生产数据库，也不能替代目标服务器的停机、权限和回滚演练。

运行 `python -m scripts.rehearse_upgrade` 可在临时库验证旧轨迹表升级、重复初始化和从升级前备份回滚。该演练只覆盖当前已实现的 SQLite 迁移，不会执行服务切换或代码回滚。生产升级前仍须备份数据库、代码版本和配置，并在目标服务器验证回滚。

```powershell
.venv\Scripts\python.exe -m pytest -q

cd frontend
npm test
npm run build
```

后端测试、前端测试和生产构建都通过后再部署。

推荐采纳统计可在项目根目录运行 `make stats`（默认近30天、全局聚合；不输出账号和菜名）。环境没有 GNU Make 时运行 `.venv/bin/python scripts/stats.py`，或用 `--days` 指定统计周期。

## MCP 菜谱服务

项目提供独立的 MCP stdio 服务。公开菜谱查询匿名可用；反馈写入和个人库存修改需要通过环境变量提供应用登录会话。安装依赖后可单独启动：

```powershell
.venv\Scripts\python.exe mcp_server.py
```

也可从项目根目录执行 `python -m app.mcp_server`。两种入口使用同一服务。`get_pantry`、`get_expiring_items`、`get_meal_history` 需要登录；`get_nutrition`、`check_budget` 和模拟 `get_weather` 为公开只读工具。所有调用均按权限记录审计结果，不记录凭据或参数原文。

兼容 MCP 的本地客户端可配置为（将会话令牌作为 MCP 子进程环境变量注入，不要写入仓库或分享配置文件）：

```json
{
  "mcpServers": {
    "meal-recipes": {
      "command": "E:\\hundsun\\agentstudy\\.venv\\Scripts\\python.exe",
      "args": ["E:\\hundsun\\agentstudy\\mcp_server.py"],
      "env": {
        "MEAL_AGENT_MCP_SESSION_TOKEN": "本机应用登录会话令牌",
        "MEAL_AGENT_MCP_CONFIRM_TOKEN": "独立的高风险操作确认令牌"
      }
    }
  }
}
```

工具权限：`search_recipes`、`get_recipe` 为匿名 `read`；`plan_menu` 为需登录的 `read`，最多规划7天并读取当前账号库存，但不会写菜单历史或文件；`record_feedback` 为 `write_low`，反馈类型支持 `ate`、`skipped`、`like`、`dislike`；`update_pantry_item` 为 `write_confirm`，除有效登录会话外还必须在本次工具调用中提供与 `MEAL_AGENT_MCP_CONFIRM_TOKEN` 相符的确认令牌。未提供时只返回待确认，不会修改库存；令牌错误则拒绝。每次工具调用都会审计，最多保留每身份最近1000条并清理30天前记录；只保留账号、工具名、权限、结果和时间，不记录参数或凭据。

MCP 使用现有应用登录会话作为本机认证凭据。令牌等同登录凭据，仅配置在受信任本机客户端的私有配置中，退出/撤销该应用会话即可使其失效；不要将令牌粘贴到普通聊天文本、提交到 Git 或同步到不可信机器。确认令牌应独立于会话令牌，且只在操作者明确确认写入时提交给工具。stdio 服务应由本机 MCP 客户端启动，不要直接暴露到公网；远程多用户部署必须先引入 OAuth 和交互式确认，不可复用此本机方案。

可用官方 SDK 启动真实 stdio 子进程并检查工具发现、菜谱检索；配置了 `MEAL_AGENT_MCP_SESSION_TOKEN` 时还会实际调用七日菜单规划：

```powershell
.venv\Scripts\python.exe scripts\check_mcp_stdio.py
```

## 可选天气上下文

菜单页允许用户手动输入城市并点击查询。请求由登录后的后端发给 Open-Meteo 地理编码与天气接口；不会读取浏览器定位，城市名和坐标不写入账号资料。只有当前天气类别和温度会随菜单请求参与排序。天气不可用时，用户仍可按精力、时间和食欲正常生成菜单。**截至 2026-12-23**，Open-Meteo 免费 API 仅限非商业用途，受请求限额约束且不保证服务可用性；商业用途需采用其商业 API 计划或其他获许可供应商。天气数据采用 CC BY 4.0，界面在天气结果旁提供来源与许可链接，并说明已转换为天气类别用于菜单排序。上线前仍须复核[官方条款](https://open-meteo.com/en/terms)、[价格与限额](https://open-meteo.com/en/pricing)及[数据许可](https://open-meteo.com/en/license)。

菜单表单还提供“读取模拟环境”按钮，对应 `POST /api/context/environment/mock`，返回明确标记为 `source=mock` 的温度、湿度和空气等级。模拟值只用于本次菜单排序，不代表实际传感器读数，也不保存到账号；未来接入传感器时沿用 `TodayStatus.environment` 字段并另行审查权限和保留策略。
