"""聊天流程控制模块。

作用：
    作为 UI 和核心 Agent 之间的协调层，处理用户输入、命令解析、
    偏好更新、冰箱库存、换菜、生成菜单、购物清单优化和预算检查。

关联模块：
    chat_ui_qwen.py 将用户输入交给本模块。
    command_parser.py 使用 Qwen 将自然语言解析为结构化命令。
    intent.py 提供本地规则 fallback。
    prefs_extractor.py 从自然语言中抽取偏好。
    agent.py 负责真正的菜单生成。
    skills/* 提供冰箱、营养、价格、预算、换菜等能力。
"""

# agent_controller.py
from __future__ import annotations
from skills.shopping_list_optimizer import ShoppingListOptimizer  #购物清单带价格
from skills.price_fetcher import PriceFetcher #价格获取器
from skills.pantry_aware import PantryAwareSkill  #冰箱感知
from skills.nutrition_calculator import NutritionCalculator  #能量计算
from skills.budget_enforcer import BudgetEnforcerSkill  #预算控制

import copy
import json
import logging
from pathlib import Path
from command_parser import parse_command_with_qwen, CommandParseError
from typing import Dict, Any, List, Optional

from agent import GroceryMealAgent
from conversation import ConversationState
from intent import detect_intent
from prefs_extractor import extract_prefs_update_local, extract_prefs_update_with_qwen, PrefsExtractError
from tools import ROOT, WriteJsonTool
from skills.meal_replace import MealReplaceSkill
from models import DayPlan, MealSet, UserPrefs
from app.agents.tool_loop import RecipeToolLoop
from mcp_server import search_recipes
import llm_qwen
from llm_qwen import get_qwen_client, QwenAPIError

logger = logging.getLogger(__name__)


def _log_event(event: str, **fields: Any) -> None:
    logger.info(json.dumps({"event": event, **fields}, ensure_ascii=False, default=str))

HELP_TEXT = (
    "你可以用自然语言描述需求，我会记住并可多轮修改。\n\n"
    "示例：\n"
    " - 帮我规划三天\n"
    " - 两个人\n"
    " - 预算150，不要香菜，清淡点\n"
    " - 生成\n\n"
    "指令：\n"
    " - 生成 / 开始：生成 meal_plan 与 shopping_list\n"
    " - 替换 / 换菜：例如「把第2天的晚餐主菜换成清淡的」\n"
    " - 当前偏好 / 参数：查看我记住的内容\n"
    " - 撤销 / undo：撤销上一条更新\n"
    " - 重置：清空本次会话\n"
)


def _prefs_to_dict(prefs) -> Dict[str, Any]:
    return {
        "people": prefs.people,
        "days": prefs.days,
        "budget": prefs.budget,
        "avoid": prefs.avoid or [],
        "cuisine": prefs.cuisine,
        "has_kitchen": prefs.has_kitchen,
        "dish_count": getattr(prefs, "dish_count", None),
        "meat_count": getattr(prefs, "meat_count", None),
        "vegetable_count": getattr(prefs, "vegetable_count", None),
        "breakfast_style": getattr(prefs, "breakfast_style", None),
        "lunch_style": getattr(prefs, "lunch_style", None),
        "dinner_style": getattr(prefs, "dinner_style", None),
        "health_goal": getattr(prefs, "health_goal", None),  # 新增
    }


def _missing_questions(state: ConversationState) -> List[str]:
    questions: List[str] = []
    if "people" not in state.confirmed_fields:
        questions.append("请问几个人吃？例如：2个人")
    if "days" not in state.confirmed_fields:
        questions.append("请问要规划几天？例如：3天")
    return questions


class AgentController:
    def __init__(self):
        self.output_dir = str(Path(__file__).resolve().parent / "output")
        self.state = ConversationState()
        self._recipe_chat_history: List[Dict[str, str]] = []
        self.agent = GroceryMealAgent()
        self.agent.output_dir = self.output_dir
        self.write_json = WriteJsonTool()
        self.replace_skill = MealReplaceSkill()
        self.pantry = PantryAwareSkill()
        self.nutrition_calculator = NutritionCalculator()  #能量计算
        self.price_fetcher = PriceFetcher()  #价格获取器
        self.shopping_optimizer = ShoppingListOptimizer(self.price_fetcher) #价格获取器爬虫
        self.budget_enforcer = BudgetEnforcerSkill()  #预算控制


        # 撤销栈：保存更新前的状态快照
        self._undo_stack: List[ConversationState] = []

        # 存储最近一次生成的菜单和购物清单（用于替换操作）
        self.current_day_plans: List[DayPlan] = []
        self.current_shopping: Dict[str, str] = {}
        self.current_prefs = None  # 存储生成时的偏好快照

    def restore_session(self, saved: Dict[str, Any]) -> None:
        """Restore persisted preferences without restoring raw chat history."""
        prefs = saved.get("prefs") if isinstance(saved, dict) else None
        if not isinstance(prefs, dict):
            return
        allowed = UserPrefs.__dataclass_fields__
        try:
            self.state.prefs = UserPrefs(**{key: value for key, value in prefs.items() if key in allowed})
        except (TypeError, ValueError):
            logger.warning(json.dumps({"event": "agent_session_restore_rejected"}, ensure_ascii=False))
            return
        confirmed = saved.get("confirmed_fields", [])
        if isinstance(confirmed, list):
            self.state.confirmed_fields = {field for field in confirmed if isinstance(field, str) and field in allowed}

    def reset(self) -> str:
        self.state = ConversationState()
        self._recipe_chat_history.clear()
        self._undo_stack.clear()
        self.current_day_plans = []
        self.current_shopping = {}
        self.current_prefs = None
        return "已重置本次会话。你可以重新描述需求。"

    def undo(self) -> str:
        if not self._undo_stack:
            return "没有可以撤销的操作。"
        self.state = self._undo_stack.pop()
        return "已撤销上一条更新。\n" + self.show_prefs()

    def show_prefs(self) -> str:
        prefs_dict = _prefs_to_dict(self.state.prefs)
        return "当前偏好如下：\n" + json.dumps(prefs_dict, ensure_ascii=False, indent=2)

    def update_pantry(self, text: str) -> str:
        """解析用户输入并更新冰箱库存（使用大模型）"""
        _log_event("pantry_update_received")

        # ===== 直接处理清空命令 =====
        if "清空" in text and ("冰箱" in text or "库存" in text):
            _log_event("pantry_clear_requested")
            self.pantry.clear_all()
            result = self.pantry.get_summary()
            _log_event("pantry_cleared")
            return "已清空冰箱库存。\n\n" + result
        # ===========================

        try:
            items, action = self.pantry.parse_user_input(text)
            _log_event("pantry_input_parsed", action=action, item_count=len(items))

            if action == "clear":
                self.pantry.clear_all()
                return "已清空冰箱库存。\n\n" + self.pantry.get_summary()

            if not items:
                return "我没能从你的描述中识别出食材。"

            action_names = {"add": "添加", "set": "设置", "remove": "消耗"}

            for item in items:
                quantity = item["quantity"]
                name = item["name"]
                unit = item.get("unit", "个")
                name = name.replace("我家有", "").replace("冰箱里有", "").strip()

                if action == "remove":
                    self.pantry.remove_item(name, abs(quantity))
                elif action == "set":
                    self.pantry.add_item(name, quantity, unit, mode="set")
                else:
                    self.pantry.add_item(name, quantity, unit, mode="add")

            action_cn = action_names.get(action, "更新")
            return f"已{action_cn} {len(items)} 种食材。\n\n{self.pantry.get_summary()}"

        except Exception as exc:
            logger.error(json.dumps({
                "event": "pantry_update_failed",
                "error_type": type(exc).__name__,
            }, ensure_ascii=False))
            return "冰箱库存更新失败，请稍后重试。"

    def show_pantry(self) -> str:
        """显示当前库存"""
        return self.pantry.get_summary()

    def use_ingredient(self, name: str, quantity: float = None) -> str:
        """使用/消耗食材"""
        success = self.pantry.remove_item(name, quantity)
        if success:
            return f"已从库存中扣除「{name}」。\n\n{self.pantry.get_summary()}"
        return f"未找到「{name}」或库存不足。"

    def show_current_menu(self) -> str:
        """显示当前已生成的菜单（如果有）"""
        if not self.current_day_plans:
            return "还没有生成菜单。请先说「生成」创建菜单。"
        return self.agent.show_current_menu(self.current_day_plans)

    def answer_recipe_question(self, question: str) -> str:
        """Use the allowlisted recipe tool loop, falling back to local deterministic lookup."""
        self.agent.last_tool_usage = {"calls": 0, "total_tokens": 0, "source": "local"}
        self.agent.last_tool_trace = []
        history = self._recipe_chat_history[-12:]

        def remember(answer: str) -> str:
            self._recipe_chat_history.extend([
                {"role": "user", "content": question[:500]},
                {"role": "assistant", "content": answer[:500]},
            ])
            del self._recipe_chat_history[:-12]
            return answer

        for meal in self.agent.recipe_db:
            normalized_name = meal.name.replace("的做法", "").replace("做法", "").strip()
            if normalized_name and normalized_name in question:
                return remember(self._format_recipe_answer({
                    "name": meal.name,
                    "ingredients": meal.ingredients,
                    "steps": meal.steps,
                }))
        loop = None
        try:
            loop = RecipeToolLoop(get_qwen_client(), max_steps=3)
            answer = loop.run(question, history=history)
            self.agent.last_tool_usage = loop.last_usage
            self.agent.last_tool_trace = loop.last_steps
            return remember(answer)
        except (QwenAPIError, ValueError) as exc:
            if loop is not None:
                self.agent.last_tool_usage = loop.last_usage
                self.agent.last_tool_trace = loop.last_steps
            logger.info("recipe_tool_loop_fallback error_type=%s", type(exc).__name__)
        ingredients = sorted(
            (name for meal in self.agent.recipe_db for name in meal.ingredients if name in question),
            key=len,
            reverse=True,
        )
        if ingredients:
            matches = search_recipes(ingredients[0], 5)
            if matches:
                names = "、".join(item["name"] for item in matches)
                return remember(f"菜谱库中找到这些相关菜品：{names}。你可以点名其中一道，我再给你查具体步骤。")
        return remember("我暂时无法从菜谱库中确认这道菜。你可以说出菜名，或换一个食材关键词再查。")

    @staticmethod
    def _format_recipe_answer(recipe: Dict[str, Any]) -> str:
        if recipe.get("error"):
            return "菜谱库中没有找到这道菜。"
        ingredients = recipe.get("ingredients", {})
        steps = recipe.get("steps", [])
        ingredient_lines = "\n".join(f"- {name}：{quantity}" for name, quantity in ingredients.items())
        step_lines = "\n".join(f"{index}. {step}" for index, step in enumerate(steps, 1))
        return f"【{recipe['name']}】\n食材：\n{ingredient_lines}\n做法：\n{step_lines}"

    def _format_next_step_hint(self) -> str:
        qs = _missing_questions(self.state)
        if not qs:
            return "已确认关键信息。你可以继续补充（预算/忌口/口味），或直接说生成。"
        return "我还需要你确认：\n- " + "\n- ".join(qs)

    def _update_prefs_from_text(self, text: str) -> str:
        try:
            partial = extract_prefs_update_with_qwen(text, retries=1)

            # 更新前压栈，支持撤销
            self._undo_stack.append(copy.deepcopy(self.state))

            self.state.update_from_partial(partial)
            return "我记住了。\n" + self._format_next_step_hint()
        except PrefsExtractError:
            return "我记住了。你可以继续补充人数/天数/预算/忌口/口味；确认好后对我说生成。"

    def _merge_local_prefs(self, text: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """把稳定的本地规则结果并入 Qwen 命令解析结果，避免新增偏好字段被模型漏掉。"""
        merged = dict(updates or {})
        local = extract_prefs_update_local(text)
        for key, value in local.items():
            if value is not None or key == "avoid":
                if value is not None or local.get("avoid") == []:
                    merged[key] = value
        return merged

    def generate(self, tk_root=None, pantry_data=None) -> str:
        with llm_qwen.track_model_usage() as usage:
            self.agent.last_model_usage = None
            try:
                return self._generate(tk_root=tk_root, pantry_data=pantry_data)
            finally:
                self.agent.last_model_usage = usage.summary()

    def _generate(self, tk_root=None, pantry_data=None) -> str:
        qs = _missing_questions(self.state)
        if qs:
            return "在生成前，我还需要确认一下：\n- " + "\n- ".join(qs)

        prefs = self.state.prefs
        prefs_dict = _prefs_to_dict(prefs)
        self.write_json.run(f"{self.output_dir}/prefs.json", prefs_dict)

        # 生成菜单
        plans, shopping = self.agent.run(
            prefs,
            save_output=True,
            pantry_data=pantry_data,
            shopping_optimizer=self.shopping_optimizer,
            budget_enforcer=self.budget_enforcer,
        )

        # 存储当前菜单数据
        self.current_day_plans = plans
        self.current_shopping = shopping
        self.current_prefs = copy.deepcopy(prefs)

        # 营养分析
        try:
            nutrition_md = self.nutrition_calculator.render_nutrition_markdown(plans, prefs.health_goal, prefs.people)
            self.agent.write_text.run(f"{self.output_dir}/nutrition_report.md", nutrition_md)
        except Exception as e:
            logger.exception(json.dumps({"event": "nutrition_report_failed"}, ensure_ascii=False))

        preview = self.agent.show_current_menu(plans)

        return (
            "生成完成。请查看输出文件：\n"
            "- output/prefs.json\n"
            "- output/meal_plan.md\n"
            "- output/shopping_list.json（原始清单）\n"
            "- output/shopping_list_optimized.json（分类优化清单）\n"
            "- output/shopping_list.md（可读版）\n"
            "- output/nutrition_report.md（营养报告）\n\n"
            f"【当前菜单预览】\n{preview}\n\n"
            "如果你想调整某道菜，可以说：\n"
            "- 「把第2天的晚餐主菜换成清淡的」\n"
            "- 「把第1天的午餐主菜换成鱼」\n"
            "- 「查看当前菜单」\n\n"
            "确认好后再说「生成」会重新生成完整菜单。"
        )

    def replace_meal(
            self,
            day: int,
            meal_type: str,
            part_type: str = "main",
            constraint: Optional[str] = None
    ) -> str:
        """
        动态替换某一餐的某个部分。

        参数:
            day: 第几天（1-based）
            meal_type: "breakfast" | "lunch" | "dinner"
            part_type: "main" | "side" | "staple" | "soup"（默认 main）
            constraint: 约束条件，如"清淡的"、"鱼"、"肉"等
        """
        # 1. 检查是否有已生成的菜单
        if not self.current_day_plans:
            return "还没有生成菜单，请先说「生成」创建菜单后再进行替换。"

        # 2. 找到要替换的 DayPlan
        target_plan = None
        for plan in self.current_day_plans:
            if plan.day_index == day:
                target_plan = plan
                break

        if not target_plan:
            return f"未找到第 {day} 天的菜单。当前有 {len(self.current_day_plans)} 天的菜单。"

        # 3. 获取要替换的 MealSet
        meal_set = None
        if meal_type == "breakfast":
            meal_set = target_plan.breakfast
        elif meal_type == "lunch":
            meal_set = target_plan.lunch
        elif meal_type == "dinner":
            meal_set = target_plan.dinner
        else:
            return f"未知的餐次类型：{meal_type}，请使用 breakfast/lunch/dinner"

        if not meal_set:
            return f"第 {day} 天的 {meal_type} 菜单不存在。"

        # 4. 获取当前已用的菜名集合（避免同一天重复）
        used_names = set()
        for plan in self.current_day_plans:
            for mt in ['breakfast', 'lunch', 'dinner']:
                ms = getattr(plan, mt, None)
                if ms:
                    if ms.main:
                        used_names.add(ms.main.name)
                    if ms.side:
                        used_names.add(ms.side.name)
                    if ms.staple:
                        used_names.add(ms.staple.name)
                    if ms.soup:
                        used_names.add(ms.soup.name)

        # 5. 获取当前菜品对应的部分（如果已存在，也加入 used_names）
        old_meal = getattr(meal_set, part_type, None)
        if old_meal and old_meal.name in used_names:
            used_names.remove(old_meal.name)  # 允许替换成别的菜，但排除自己

        # 6. 调用 ReplaceMealSkill 获取新菜
        avoid = self.state.prefs.avoid if self.state.prefs else None

        new_meal = self.replace_skill.replace_meal_part(
            recipe_db=self.agent.recipe_db,
            recipe_meta=self.agent.recipe_meta,
            part_type=part_type,
            constraint=constraint,
            avoid=avoid,
            used_names=used_names,
        )

        if not new_meal:
            constraint_msg = f"符合「{constraint}」要求的" if constraint else ""
            return f"抱歉，没有找到{constraint_msg}{part_type}菜品。请换个要求试试，比如「清淡的」「鱼」「肉类」等。"

        # 7. 记录旧菜名用于反馈
        old_name = old_meal.name if old_meal else "无"

        # 8. 更新 MealSet 中的对应部分
        setattr(meal_set, part_type, new_meal)

        # 9. 重新合并购物清单
        self._rebuild_shopping_list()

        # 10. 重新生成输出文件
        if self.current_prefs:
            md = self.agent.render_markdown(self.current_prefs, self.current_day_plans)
            self.agent.write_text.run(f"{self.output_dir}/meal_plan.md", md)
            self.agent.write_json.run(f"{self.output_dir}/shopping_list.json", self.current_shopping)

        # 11. 生成替换成功的反馈
        part_names = {
            "main": "主菜",
            "side": "配菜",
            "staple": "主食",
            "soup": "汤"
        }
        part_cn = part_names.get(part_type, part_type)
        meal_type_cn = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}.get(meal_type, meal_type)

        preview = self.agent.show_current_menu(self.current_day_plans)

        return (
            f"已将第 {day} 天的{meal_type_cn}的{part_cn}从「{old_name}」替换为「{new_meal.name}」。\n\n"
            f"【更新后的菜单预览】\n{preview}\n\n"
            f"已自动更新 output/meal_plan.md 和 output/shopping_list.json。"
        )

    def _rebuild_shopping_list(self) -> None:
        """根据当前菜单重新合并购物清单"""
        from models import MealSet

        need: Dict[str, str] = {}

        # 尝试加载冰箱数据
        try:
            fridge = self.agent.read_json.run(str(ROOT / "data" / "fridge.json"))
            have_all = sum((fridge.get(cat, []) for cat in fridge.keys()), [])
        except Exception:
            have_all = []

        def add_mealset(ms: MealSet) -> None:
            if not ms:
                return
            for meal in [ms.main, ms.side, ms.staple, ms.soup, *ms.extras]:
                if not meal:
                    continue
                for k, v in meal.ingredients.items():
                    if k in have_all:
                        continue
                    need[k] = "适量/按需"

        for dp in self.current_day_plans:
            add_mealset(dp.breakfast)
            add_mealset(dp.lunch)
            add_mealset(dp.dinner)

        self.current_shopping = need

        # 重新生成优化后的购物清单
        if self.current_prefs:
            optimized_shopping = self.shopping_optimizer.optimize(need, self.current_prefs.budget)
            self.write_json.run(f"{self.output_dir}/shopping_list_optimized.json", optimized_shopping)
            shopping_md = self.shopping_optimizer.to_markdown(optimized_shopping)
            self.agent.write_text.run(f"{self.output_dir}/shopping_list.md", shopping_md)

    def handle_user_message(self, text: str) -> str:
        with llm_qwen.track_model_usage() as usage:
            self.agent.last_model_usage = None
            try:
                normalized = (text or "").strip()
                response = self._handle_user_message(normalized)
                if normalized and not response.startswith("已重置本次会话"):
                    self.state.history.extend([
                        {"role": "user", "content": normalized[:500]},
                        {"role": "assistant", "content": response[:500]},
                    ])
                    del self.state.history[:-12]
                return response
            finally:
                self.agent.last_model_usage = usage.summary()

    def _handle_user_message(self, text: str) -> str:
        text = (text or "").strip()
        if not text:
            return "请输入你的需求。"
        self.agent.last_tool_usage = None
        self.agent.last_tool_trace = []

        if text in ("当前偏好", "查看偏好", "查看我的偏好", "查看我记住的内容", "查看参数"):
            return self.show_prefs()

        # ========== 清空冰箱：最高优先级 ==========
        if text in ["清空冰箱", "清空库存", "重置冰箱", "重置库存", "清空"]:
            self.pantry.clear_all()
            return "已清空冰箱库存。\n\n" + self.pantry.get_summary()
        # ========================================
        # ========== 冰箱相关命令：最高优先级 ==========
        # 查看冰箱
        view_keywords = ["冰箱", "库存", "家里有什么", "查看冰箱", "冰箱有什么", "看冰箱", "冰箱里有啥"]
        if any(keyword in text for keyword in view_keywords):
            return self.show_pantry()

        # 更新冰箱库存
        update_keywords = ["我家有", "冰箱里有", "库存有", "添加食材", "我有", "家里有", "有个",
                           "新买了", "用了", "吃了", "清空冰箱", "改成", "设置为", "变为"]
        if any(keyword in text for keyword in update_keywords):
            return self.update_pantry(text)
        # ============================================

        if any(marker in text for marker in ("怎么做", "做法", "步骤", "如何制作", "制作方法")):
            return self.answer_recipe_question(text)

        # 1) 优先：让大模型解析为"结构化命令"，能解析就直接执行
        try:
            cmd = parse_command_with_qwen(text, retries=1, history=self.state.history)

            # ===== 关键修改：在 try 块中再次检查冰箱命令 =====
            # 防止 LLM 误判为其他意图
            if cmd.intent == "show_pantry":
                return self.show_pantry()
            if cmd.intent == "update_pantry":
                return self.update_pantry(text)
            # 如果 LLM 把冰箱命令误判为 replace，也要拦截
            if cmd.intent == "replace" and any(keyword in text for keyword in update_keywords):
                return self.update_pantry(text)
            # ============================================

            # 有 updates 才入撤销栈（避免"完成/生成"也压栈）
            cmd.updates = self._merge_local_prefs(text, cmd.updates)
            if cmd.updates and any(v is not None for v in cmd.updates.values()) or cmd.updates.get("avoid") == []:
                self._undo_stack.append(copy.deepcopy(self.state))
                self.state.update_from_partial(cmd.updates)

            if cmd.intent == "help":
                return HELP_TEXT
            if cmd.intent == "undo":
                return self.undo()
            if cmd.intent == "reset":
                return self.reset()
            if cmd.intent == "show_prefs":
                return self.show_prefs()
            if cmd.intent == "show_menu":
                return self.show_current_menu()
            if cmd.intent == "recipe_question":
                return self.answer_recipe_question(text)
            if cmd.intent == "generate":
                return self.generate()
            if cmd.intent == "replace":
                return self._handle_replace_command(cmd)

            return "我记住了。\n" + self._format_next_step_hint()

        except CommandParseError:
            pass

        # 2) 回退：旧 intent + prefs_update
        intent = detect_intent(text).type

        if intent == "help":
            return HELP_TEXT
        if intent == "undo":
            return self.undo()
        if intent == "reset":
            return self.reset()
        if intent == "show_prefs":
            return self.show_prefs()
        if intent == "generate":
            try:
                return self.generate()
            except Exception as e:
                return f"生成过程出错：{e}"

        return self._update_prefs_from_text(text)

    def _handle_replace_command(self, cmd) -> str:
        """
        处理替换命令，从解析出的命令中提取参数。
        cmd 应包含:
            - day: int (第几天)
            - meal_type: str (breakfast/lunch/dinner)
            - part_type: str (main/side/staple/soup，默认 main)
            - constraint: str (约束条件)
        """
        day = getattr(cmd, 'day', None)
        meal_type = getattr(cmd, 'meal_type', None)
        part_type = getattr(cmd, 'part_type', 'main')
        constraint = getattr(cmd, 'constraint', None)

        # 参数校验
        if day is None:
            return "请指定要替换第几天的菜，例如「把第2天的晚餐主菜换成清淡的」"

        if meal_type is None:
            return "请指定要替换哪一餐（早餐/午餐/晚餐）"

        # 支持中文输入转换
        meal_type_map = {
            "早餐": "breakfast",
            "午餐": "lunch",
            "晚餐": "dinner",
            "breakfast": "breakfast",
            "lunch": "lunch",
            "dinner": "dinner",
        }
        meal_type = meal_type_map.get(meal_type, meal_type)

        if meal_type not in ["breakfast", "lunch", "dinner"]:
            return f"无法识别的餐次：{meal_type}，请使用 早餐/午餐/晚餐"

        # part_type 中文转换
        part_type_map = {
            "主菜": "main",
            "配菜": "side",
            "主食": "staple",
            "汤": "soup",
            "main": "main",
            "side": "side",
            "staple": "staple",
            "soup": "soup",
        }
        part_type = part_type_map.get(part_type, part_type)

        if part_type not in ["main", "side", "staple", "soup"]:
            part_type = "main"  # 默认替换主菜

        return self.replace_meal(day, meal_type, part_type, constraint)
