# 项目结构、技术栈与学习路线

这份文档用于帮助你快速读懂、修改、测试和部署当前的“今天吃点啥”项目。

## 1. 项目现在是什么

这是一个本地运行的智能菜单规划应用。它可以根据人数、预算、忌口、口味、健康目标、几荤几素、库存和保质期，生成多天菜单、做法、购物清单，并支持换菜、删菜、收藏、不喜欢、菜谱浏览和对话式调用 Qwen API。

当前项目已经从早期命令行/桌面聊天工具，发展成了一个前后端分离的小应用：

- 后端：Python + FastAPI
- 前端：React + Vite
- 数据：SQLite 保存账号与用户数据，JSON 保存菜谱、库存等静态/本地数据
- AI：Qwen API，key 放在 `.env` 或环境变量
- Agent：LangGraph 编排菜单生成工作流
- 测试：pytest

## 2. 当前目录结构

```text
E:\hundsun\agentstudy
├── api_server.py              # FastAPI 后端入口，给前端提供 HTTP API
├── agent.py                   # 菜单生成核心：选菜、购物清单、时间、难度、评分
├── app/
│   └── agents/
│       ├── menu_graph.py      # LangGraph 协调器：调度菜单规划和专职分析 Agent
│       ├── quality_agent.py  # 校验菜单结构、天数和购物清单
│       ├── nutrition_agent.py # 营养估算、未知食材提示和健康目标评估
│       ├── budget_agent.py    # 模拟估价、预算状态和替换建议
│       └── tool_loop.py       # 菜谱问答的受限工具循环
├── agent_controller.py        # 对话控制器：聊天状态、生成、换菜、删菜
├── models.py                  # 核心数据结构：UserPrefs、Meal、MealSet、DayPlan
├── llm_qwen.py                # Qwen API 客户端封装，读取 QWEN_API_KEY 等 key
├── prefs_extractor.py         # 从自然语言中提取人数、预算、忌口、菜数等偏好
├── conversation.py            # 多轮对话状态
├── command_parser.py          # 命令解析
├── command_schema.py          # 命令结构定义
├── main.py                    # 离线命令行入口
├── chat_ui_qwen.py            # 旧 Tkinter + Qwen 聊天入口
├── qwen_smoke_test.py         # Qwen 连通性测试
├── tools.py                   # JSON/文本读写工具
├── requirements.txt           # Python 依赖
├── .env                       # 本地私密 key，不应提交 Git
├── .env.example               # key 配置示例
│
├── frontend/
│   ├── package.json           # 前端依赖和脚本
│   ├── src/
│   │   ├── main.jsx           # React 前端主入口和页面逻辑
│   │   └── styles.css         # 前端样式，苹果风格 UI
│   └── dist/                  # npm run build 后生成的前端产物
│
├── skills/
│   ├── meal_composer.py       # 将候选菜组合成一餐：主菜/配菜/主食/汤
│   ├── meal_classifier.py     # 判断菜品类型：荤菜、素菜、主食、汤等
│   ├── meal_replace.py        # 换菜逻辑
│   ├── cooking_profile.py     # 难度、时间、评分、时间轴估算
│   ├── recipe_quality.py      # 菜谱清洗、标签增强、临期库存优先
│   ├── pantry_aware.py        # 库存管理能力
│   ├── pantry_parser.py       # 库存文本解析
│   ├── nutrition_calculator.py# 营养估算
│   ├── budget_enforcer.py     # 预算控制
│   ├── price_fetcher.py       # 价格缓存/价格获取
│   └── shopping_list_optimizer.py # 购物清单分类和优化
│
├── scripts/
│   ├── import_howtocook.py    # 从 HowToCook 开源菜谱导入 recipes.json
│   ├── tag_recipes.py         # 给菜谱清洗并打标签，生成 recipes_tagged.json
│   └── check_qwen_key.py      # 检查 Qwen key 是否能被读取
│
├── data/
│   ├── recipes.json           # 原始菜谱数据
│   ├── recipes_tagged.json    # 清洗和标签增强后的菜谱数据
│   ├── pantry.json            # 当前库存，含数量/单位/分类/保质期
│   ├── fridge.json            # 冰箱示例数据
│   ├── nutrition_db.json      # 本地营养数据库
│   └── price_cache.json       # 价格缓存
│
├── output/
│   ├── meal_plan.md           # 生成的菜单
│   ├── shopping_list.json     # 生成的购物清单
│   ├── prefs.json             # 本次生成使用的偏好
│   └── nutrition_report.md    # 营养报告
│
├── tests/
│   ├── test_agent_offline.py  # 后端核心离线测试
│   └── test_api_server.py     # FastAPI 接口测试
│
├── hardware/
│   └── hardware_interface.py  # 后续硬件/NFC/ESP8266 预留接口
│
└── HowToCook/                 # 开源菜谱源数据
```

## 3. 一条请求是怎么跑起来的

以你在网页点击“生成菜单”为例：

```text
React 页面
  ↓ POST /api/generate
api_server.py
  ↓ 把表单转成 GenerateRequest
agent_controller.py
  ↓ 更新 UserPrefs、调用 agent
agent.py
  ↓ 调用 LangGraph 编译后的菜单工作流
app/agents/menu_graph.py
  ↓ 校验请求 → 生成菜单 → 校验结构并估算营养 → 保存菜单与质检报告
agent.py
  ↓ 读取 data/recipes_tagged.json、data/pantry.json
skills/recipe_quality.py
  ↓ 清洗菜谱、临期库存排序
skills/meal_composer.py
  ↓ 组合早/中/晚餐
skills/cooking_profile.py
  ↓ 估算时间、难度、评分、时间轴
agent.py
  ↓ 写 output/meal_plan.md、shopping_list.json、prefs.json
api_server.py
  ↓ 返回 artifacts 给前端
React 页面
  ↓ 展示菜单、做法、购物清单、时间轴
```

## 4. 用了哪些技术栈

### 后端

- Python：核心语言
- FastAPI：提供 HTTP API 给前端
- Uvicorn：运行 FastAPI 服务
- dataclasses：定义轻量数据结构
- SQLite：保存用户账号、登录凭据和个人资料
- JSON 文件：保存菜谱、库存和部分生成产物
- LangGraph：协调菜单规划、质量校验、营养分析、预算分析和结果保存
- 多 Agent：规划由既有 GroceryMealAgent 完成，质量/营养/预算由独立专职 Agent 承担；Agent 之间传递结构化结果
- pytest：自动化测试

### 前端

- React：构建页面和交互
- Vite：前端开发服务器和打包工具
- CSS：手写样式
- lucide-react：图标库

### AI 与数据

- Qwen API：用于更自然的对话/偏好提取
- `.env` / 环境变量：保存 API key
- HowToCook：开源菜谱来源

### 当前不是重度使用的东西

- 账号资料、库存、菜单历史和反馈已使用 SQLite；公共菜谱及每用户自定义菜谱仍以 JSON 文件维护
- 已有基础注册、登录、个人资料、数据导出和账号删除能力
- 登录与注册接口已有失败限流；密码采用 PBKDF2 哈希，服务端会话只保存令牌哈希
- LangGraph 已接入菜单生成主流程，并将结构校验、营养分析、预算分析拆分为专职 Agent；规划主体仍复用本地菜谱领域逻辑
- 菜谱问答使用 provider-neutral JSON 工具循环，只有公开菜谱搜索和详情查询可调用，最多3轮；私人自定义菜谱命中时优先在本地直接返回
- 没有 Docker
- Linux 部署有 systemd、Nginx 模板和部署冒烟检查，但首次部署、升级、备份恢复仍待 Linux 实机验证；没有一键云部署脚本
- 没有复杂状态管理库，例如 Redux

## 5. 你应该怎么学习，才能读懂并修改这个项目

建议不要一上来学一大堆理论。按“能改项目”为目标，分阶段学。

## 阶段 A：先能跑、能定位问题

你要掌握：

- 命令行基础：进入目录、运行命令、看报错
- Python 虚拟环境：`.venv`
- pip 安装依赖
- npm 安装依赖
- Git 基础：查看改动、提交、忽略敏感文件

你要会的命令：

```powershell
cd E:\hundsun\agentstudy
.\scripts\start_dev.ps1

.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m uvicorn api_server:app --host 127.0.0.1 --port 8000

cd frontend
npm install
npm run dev
npm run build
```

快速入门方法：

- 每次改代码前先跑一次测试
- 每次改完再跑一次测试
- 出错时先看最后 20 行报错
- 用 `rg "关键词"` 搜索代码，不要靠肉眼翻文件
- 日常开发优先用 `.\scripts\start_dev.ps1` 一键启动前后端

## 阶段 B：读懂 Python 后端

你要学习：

- Python 函数、类、列表、字典
- 类型提示：`List[str]`、`Dict[str, Any]`
- dataclass
- 文件读写
- JSON
- pytest

本项目中最值得先读的文件顺序：

1. `models.py`
2. `agent.py`
3. `skills/meal_composer.py`
4. `skills/cooking_profile.py`
5. `skills/recipe_quality.py`
6. `api_server.py`
7. `tests/test_agent_offline.py`
8. `tests/test_api_server.py`

快速入门方法：

- 不要先看所有代码，先跟一条流程走。
- 从 `api_server.py` 的 `/api/generate` 开始，一路追到 `agent.run()`。
- 看测试比看全部源码更快，因为测试告诉你“这个模块应该做什么”。

## 阶段 C：读懂 FastAPI

你要学习：

- 什么是 API
- GET 和 POST
- JSON 请求体
- Pydantic/BaseModel
- CORS
- Uvicorn

本项目要重点看：

- `api_server.py`
- `GenerateRequest`
- `ReplaceMealRequest`
- `/api/state`
- `/api/generate`
- `/api/menu/replace`
- `/api/pantry`

快速入门方法：

- 打开浏览器访问 `http://127.0.0.1:8000/docs`
- FastAPI 会自动生成接口文档
- 在 docs 里直接测试接口

## 阶段 D：读懂 React 前端

你要学习：

- JSX
- 组件
- `useState`
- `useEffect`
- `useMemo`
- fetch 请求
- 表单绑定
- 条件渲染
- CSS Grid/Flex

本项目要重点看：

- `frontend/src/main.jsx`
- `frontend/src/styles.css`

建议按组件读：

1. `App`
2. `PlanningForm`
3. `MenuEditor`
4. `RecipeBrowser`
5. `PantryPage`
6. `ShoppingList`
7. `ChatPanel`

快速入门方法：

- 先学会“一个输入框如何修改 state”
- 再学会“点击按钮如何 fetch 后端”
- 最后学会“后端返回数据后如何渲染列表”

## 阶段 E：读懂这个项目的业务逻辑

你要理解这些业务概念：

- `UserPrefs`：用户偏好，例如人数、预算、忌口、几荤几素
- `Meal`：一道菜
- `MealSet`：一餐，包含主菜/配菜/主食/汤
- `DayPlan`：一天的早中晚餐
- `recipe_meta/tags`：菜谱标签，例如做法、辣度、餐次
- `pantry`：库存
- `shopping_list`：购物清单

修改项目时先判断你要改的是哪一层：

- 改页面：`frontend/src/main.jsx`、`styles.css`
- 改接口：`api_server.py`
- 改生成逻辑：`agent.py`
- 改选菜组合：`skills/meal_composer.py`
- 改时间/难度/评分：`skills/cooking_profile.py`
- 改菜谱清洗：`skills/recipe_quality.py`
- 改数据导入：`scripts/import_howtocook.py`、`scripts/tag_recipes.py`

## 6. 如果你想部署，需要学习什么

部署可以分三个等级。

## 等级 1：本机稳定运行

目标：你自己的电脑上随时打开网页用。

需要学习：

- Windows 进程管理
- Python 后台服务
- npm dev server
- 环境变量

启动方式：

```powershell
cd E:\hundsun\agentstudy
.\scripts\start_dev.ps1
```

也可以手动启动：

```powershell
.venv\Scripts\python.exe -m uvicorn api_server:app --host 127.0.0.1 --port 8000

cd E:\hundsun\agentstudy\frontend
npm run dev
```

前端 API 地址可以用 `frontend/.env` 配置：

```env
VITE_API_BASE=http://127.0.0.1:8000
```

## 等级 2：局域网部署

目标：手机或同一 Wi-Fi 下其他电脑也能访问。

需要学习：

- 局域网 IP
- 防火墙端口
- Vite host 配置
- FastAPI host 配置

大致命令：

```powershell
.venv\Scripts\python.exe -m uvicorn api_server:app --host 0.0.0.0 --port 8000

cd frontend
npm run dev -- --host 0.0.0.0
```

注意：

- 前端里的 `API_BASE` 现在写的是 `http://127.0.0.1:8000`
- 如果手机访问，需要改成电脑局域网 IP，例如 `http://192.168.1.8:8000`

## 等级 3：云服务器部署

目标：公网访问。

需要学习：

- Linux 基础
- SSH
- Python venv
- Node.js
- Nginx
- 反向代理
- systemd
- 域名和 HTTPS
- 防火墙安全组
- `.env` 密钥管理

推荐部署结构：

```text
用户浏览器
  ↓
Nginx
  ├── /          → 前端静态文件 frontend/dist
  └── /api       → FastAPI/Uvicorn 127.0.0.1:8000
```

生产环境推荐流程：

```bash
# 后端
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn api_server:app --host 127.0.0.1 --port 8000

# 前端
cd frontend
npm install
npm run build
```

后续再用：

- Nginx 托管 `frontend/dist`
- systemd 守护 Uvicorn
- HTTPS 证书保护访问
- `.env` 放服务器本地，不提交 Git

## 7. 快速入门学习路线

## 第 1 周：能跑懂项目

目标：

- 能启动前后端
- 能跑测试
- 能知道请求从前端到后端怎么走

学习内容：

- Python 基础
- JSON
- pytest 基础
- React `useState` 和 `fetch`

练习：

- 修改一个表单默认值
- 修改一个按钮文案
- 新增一个测试
- 给一个接口加一个返回字段

## 第 2 周：能改业务逻辑

目标：

- 能改推荐规则
- 能改购物清单逻辑
- 能改菜谱清洗规则

学习内容：

- Python 排序和打分
- dataclass
- FastAPI 请求/响应
- React 列表渲染

练习：

- 增加一个“少油优先”的规则
- 增加一个“优先用库存”的推荐理由
- 增加一个购物清单分类
- 给菜谱清洗新增一条噪声过滤规则

## 第 3 周：能做小功能

目标：

- 能从前端到后端完整加一个功能

学习内容：

- API 设计
- 表单状态管理
- 后端测试
- 前端构建

练习：

- 阅读并追踪“重新生成当天菜单”的前后端调用链
- 阅读“收藏菜单、临期库存提醒、数据导出”的实现与测试
- 为已有功能补一个边界条件测试，再尝试改进移动端交互

## 第 4 周：能部署和维护

目标：

- 能部署到局域网或云服务器
- 能保护 API key
- 能定位线上问题

学习内容：

- Linux
- Nginx
- systemd
- 日志
- 环境变量
- Git 分支和提交

练习：

- 在另一台电脑访问前端
- 用 Nginx 代理后端
- 写一个启动脚本
- 写一个部署说明

## 8. 最值得优先补的能力

当前更实际的剩余工作是验证和提升可靠性，而不是再按旧清单重复实现已存在的功能：

1. 让 GitHub Actions 在 Linux 上完整通过，并修复实际发现的差异
2. 在 Linux 主机演练部署、升级、数据库备份和恢复
3. 持续扩充营养数据和价格估算数据，并保留“估算值、非医疗建议”的提示
4. 基于真实使用反馈完善移动端菜单执行和购物清单体验
5. 评估公共菜谱及用户自定义菜谱从 JSON 迁移到 SQLite 的收益，再决定是否迁移
6. 只有在需要容器化部署时，再补 Docker 镜像与 Compose 配置

## 9. 修改项目时的安全习惯

### 不要提交这些东西

- `.env`
- 真实 API key
- 本地缓存
- 个人数据

### 每次修改前后做三件事

```powershell
git status --short
.venv\Scripts\python.exe -m pytest -q
cd frontend
npm test
npm run build
```

### 推荐的修改顺序

1. 先写清楚你要改什么
2. 找到对应模块
3. 先改后端或业务逻辑
4. 补测试
5. 再改前端
6. 跑测试和构建
7. 最后再考虑提交 Git

## 10. 一句话总结

你这个项目现在最应该学的不是“所有编程知识”，而是这条主线：

```text
Python 基础
  → JSON 和文件读写
  → FastAPI 接口
  → React 页面状态
  → 项目业务规则
  → pytest 测试
  → Git 和部署
```

按这个顺序学，你会很快从“能运行”变成“能读懂”，再变成“能自己改功能”。
