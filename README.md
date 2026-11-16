# 今天吃点啥：买菜 / 食谱规划 Agent（从 0 手搓）

这是一个本地优先的菜单规划应用：React + Vite 前端、FastAPI 后端、SQLite 用户数据，以及由 LangGraph 调度的专职菜单 Agent。

## 当前版本快速开始

Windows PowerShell 在项目根目录执行：

```powershell
.\scripts\start_dev.ps1
```

启动后打开 `http://127.0.0.1:5173`。脚本会启动前后端并检查 API 代理；Qwen key 放在项目根目录 `.env` 或服务器环境变量中，不要放到前端配置。

- 项目结构和技术栈：[PROJECT_GUIDE.md](PROJECT_GUIDE.md)
- Linux / Nginx 部署：[DEPLOY.md](DEPLOY.md)
- 后端回归测试：`.venv\Scripts\python.exe -m pytest -q`
- 前端回归测试：`cd frontend; npm test`
- 前端生产构建：`cd frontend; npm run build`

当前图工作流由 `app/agents/menu_graph.py` 协调：本地菜谱规划、结构质检、营养分析、预算分析和结果保存分别承担明确职责。营养与预算分析使用本地数据和参考估价，不是医疗建议或实时门店报价。

---

## 早期 MVP 说明

以下内容记录项目早期的命令行和桌面入口；现在的网页应用以上面的快速开始和部署文档为准。

它会根据人数、天数、预算、忌口、口味等偏好生成：

- **N 天食谱规划**（`output/meal_plan.md`）
- **购物清单**（`output/shopping_list.json`）
- **本次生成所用参数**（`output/prefs.json`，便于复现/答辩）

---

## 功能特性

- 支持**对话式多轮输入**（可逐步补充/修改）
- 支持 **撤销（undo）/重置（reset）/查看当前偏好**
- 生成结果写入本地文件，适合日常做饭规划与买菜准备
- 核心生成逻辑可离线运行（不依赖大模型）
- 引入 Qwen（可选）用于更自然的参数抽取

---

## 项目结构

```
├── 应用入口层
│ ├── chat_ui_qwen.py # Tkinter 对话 UI（推荐）
│ └── main.py # 离线入口（不依赖大模型）
│
├── Agent 核心层
│ ├── agent.py # 生成：食谱规划 + 购物清单 + 落盘
│ ├── agent_controller.py # 对话控制器（多轮状态、追问、生成）
│ ├── conversation.py # 会话状态（prefs + confirmed_fields）
│ ├── models.py # 数据结构（UserPrefs/Meal/MealSet/DayPlan）
│ └── tools.py # 工具：读写 JSON/文本
│
├── 对话理解层
│ ├── intent.py # 意图识别（生成/重置/撤销等）
│ ├── prefs_extractor.py # 偏好抽取（本地规则兜底 + Qwen）
│ └── prompts.py # 提示词模板
│
├── LLM 服务层
│ └── llm_qwen.py # Qwen 客户端封装
│
├── Skill 能力层
│ ├── meal_composer.py # 菜单组合生成
│ ├── meal_classifier.py # 菜品分类
│ ├── meal_replace.py # 动态替换
│ ├── pantry_aware.py # 冰箱食材感知
│ ├── nutrition_calculator.py # 营养评估
│ ├── budget_enforcer.py # 预算硬约束
│ └── shopping_list_optimizer.py # 购物清单优化
│
├── 数据处理脚本
│ ├── tag_recipes.py # 菜谱标签生成
│ └── import_howtocook.py # 导入菜谱数据
│
├── 数据层
│ ├── data/
│ │ ├── recipes_tagged.json # 标签化菜谱库（390+ 菜品）
│ │ ├── fridge.json # 冰箱库存示例
│ │ └── kitchen.json # 厨具配置
│ └── output/ # 运行后生成（.gitignore 忽略）
│ ├── meal_plan.md
│ ├── shopping_list.json
│ ├── shopping_list.md
│ ├── shopping_list_optimized.json
│ ├── nutrition_report.md
│ └── prefs.json
│
├── 硬件接口层
│ └── hardware/
│ └── hardware_interface.py # ESP8266/NFC 预留接口
│
├── 测试层
│ └── tests/ # 离线测试（pytest）
│
├── 配置文件
│ ├── .env.example # 环境变量示例
│ ├── requirements.txt # Python 依赖
│ └── README.md # 项目说明
│
└── 旧脚本
└── chat_ui.py # 备用聊天界面（已废弃）             # 离线测试（pytest）
```

---

## 快速开始

### 1) 环境要求
- Python 3.10+（推荐 3.11）

### 2) 安装依赖（仅测试需要）
如果你要跑测试：

```bash
pip install -r requirements.txt
```

---

## 旧桌面入口：Tkinter 对话 UI

### 1) 配置 API Key
参考 `.env.example`，将你的 key 配置到环境变量（推荐）：

- Windows PowerShell：
  ```powershell
  setx QWEN_API_KEY "你的key"
  ```

或在当前终端临时设置：

```powershell
$env:QWEN_API_KEY="你的key"
```

> 注意：不要把真实 key 提交到仓库。

### 2) 启动 UI
在项目根目录：

```bash
python chat_ui_qwen.py
```

### 3) 对话指令
- `生成 / 开始`：生成输出文件
- `当前偏好 / 参数`：查看当前记住的参数
- `撤销 / undo`：撤销上一条更新
- `重置 / reset`：清空会话
- `帮助`：查看示例

---

## 运行方式 B：离线运行（不依赖大模型）

```bash
python main.py
```

运行成功后会生成：
- `output/meal_plan.md`
- `output/shopping_list.json`

---

## 测试

```bash
pytest -q

cd frontend
npm test
npm run build
```

---

## 下一步计划
- 补跑 GitHub Actions 的 Linux 全流程，并根据结果修复跨平台问题
- 在 Linux 主机实际演练首次部署、升级、备份与恢复
- 继续提升食材营养和模拟价格数据的覆盖率，并清楚标注估算边界
- 根据真实使用反馈优化移动端做饭与买菜流程

当前核心能力已包括登录和多用户数据隔离、LangGraph 菜单校验与预算/营养分析、多模型配置、库存和菜单历史等。Linux 部署模板及冒烟检查见 [`DEPLOY.md`](DEPLOY.md)；首次部署和升级尚未在 Linux 主机上完成实操验证。
