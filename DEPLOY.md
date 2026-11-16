# 部署说明

本项目是 React/Vite 前端 + FastAPI 后端。开发时前后端分开跑；部署时可以让 Nginx 托管前端静态文件，并把 `/api` 代理到 FastAPI。

## 本机开发启动

在项目根目录运行：

```powershell
.\scripts\start_dev.ps1
```

脚本会做这些事：

- 检查 `.venv\Scripts\python.exe`
- 检查 Qwen key
- 如果前端依赖不存在，执行 `npm install`
- 停掉 8000 和 5173 端口上的旧进程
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

以下以 Ubuntu、项目目录 `/opt/meal-agent`、服务用户 `mealagent` 为例。先安装 Git、Python、Node.js、npm、Nginx，再检出应用并准备运行目录：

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

SQLite 在线备份不要直接复制正在使用中的数据库主文件；使用 SQLite 的备份命令：

```bash
sudo -u mealagent sqlite3 /var/lib/meal-agent/meal_agent.db ".backup '/var/backups/meal-agent-$(date +%F).db'"
```

同时备份 `data/` 中的菜谱/用户自定义菜谱及 `output/` 中需要保留的生成文件。部署更新时，以 `mealagent` 用户更新代码、依赖和前端构建产物，确保新生成的 `data/`、`output/` 文件仍归服务用户所有。更新前先备份数据库，重启服务后检查 `/api/health`。

部署后可在项目目录运行 `bash scripts/check_deployment.sh` 做生产冒烟检查。跨平台检查逻辑位于 `scripts/check_deployment.py`，验证前端构建产物、生产 Cookie/来源配置、SQLite 完整性、API 健康状态及匿名访问拦截；数据库以只读模式打开。开发环境可用 `.venv/bin/python scripts/check_deployment.py`，并按需添加 `--api-base` 或 `--db` 参数。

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

## 账号与浏览器安全配置

生产环境必须使用 HTTPS，并设置：

```env
COOKIE_SECURE=1
MEAL_AGENT_ALLOWED_ORIGINS=https://你的前端域名
```

如前端有多个域名，用英文逗号分隔；只填写可信的完整来源（协议 + 域名 + 端口），不要使用 `*`。此白名单同时控制跨域访问和浏览器写请求的来源校验。SQLite 数据库默认位于 `instance/meal_agent.db`，部署时应限制该目录权限并纳入备份；不要把数据库文件放在公开静态目录中。

## AI 模型切换

默认使用 Qwen 原生接口。后端可同时配置 Qwen、一个通用 OpenAI Chat Completions 兼容接口，以及 DeepSeek、硅基流动、OpenAI 等独立兼容接口；用户在个人设置中选择的模型会保存在该用户的账号资料中。密钥仅由服务器读取：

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

## 部署前检查

```powershell
.venv\Scripts\python.exe -m pytest -q

cd frontend
npm test
npm run build
```

后端测试、前端测试和生产构建都通过后再部署。
