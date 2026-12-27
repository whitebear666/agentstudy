"""FastAPI backend for the web UI.

Role:
    Exposes the existing meal-planning controller through HTTP endpoints so the
    React/Vite frontend can chat with the agent and read generated artifacts.

Related modules:
    agent_controller.py owns chat, preference, pantry, and generation behavior.
    agent.py writes meal_plan.md and shopping-list artifacts.
    frontend/ contains the React client that calls these endpoints.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent_controller import AgentController
from models import Meal, RecipeMeta
from skills.cooking_profile import build_mealset_timeline
from skills.ingredient_normalizer import merge_shopping
from skills.weather_context import get_current_weather, WeatherLookupError
from skills.environment_context import get_mock_environment
import database
import hashlib
import hmac
import os
import secrets
import shutil
from contextvars import ContextVar
import llm_qwen


ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT / "output"
DATA_DIR = ROOT / "data"
_DEFAULT_ORIGINS = (
    "http://localhost:5173,http://127.0.0.1:5173,"
    "http://localhost:5174,http://127.0.0.1:5174,"
    "http://localhost:5317,http://127.0.0.1:5317,"
    "http://localhost:8000,http://127.0.0.1:8000"
)
ALLOWED_ORIGINS = {
    origin.strip().rstrip("/")
    for origin in os.getenv("MEAL_AGENT_ALLOWED_ORIGINS", _DEFAULT_ORIGINS).split(",")
    if origin.strip()
}

app = FastAPI(title="Meal Planning Agent API")
_active_user_id: ContextVar[Optional[int]] = ContextVar("active_user_id", default=None)
_controllers: Dict[int, AgentController] = {}
_default_controller = AgentController()


class _ControllerProxy:
    def __getattr__(self, name):
        user_id = _active_user_id.get()
        if user_id is None:
            return getattr(_default_controller, name)
        if user_id not in _controllers:
            _controllers[user_id] = AgentController()
            _controllers[user_id].output_dir = OUTPUT_DIR / f"user_{user_id}"
            _controllers[user_id].agent.output_dir = OUTPUT_DIR / f"user_{user_id}"
            _controllers[user_id].restore_session(database.load_agent_session(user_id))
        return getattr(_controllers[user_id], name)


controller = _ControllerProxy()
database.initialize_database()
database.import_legacy_pantry(DATA_DIR / "pantry.json")

app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(ALLOWED_ORIGINS),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def authenticate_api_requests(request: Request, call_next):
    public_paths = {"/api/health", "/api/auth/register", "/api/auth/login", "/api/auth/logout"}
    if request.url.path.startswith("/api/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") not in ALLOWED_ORIGINS:
            return JSONResponse({"detail": "请求来源不受信任"}, status_code=403)
    if request.url.path.startswith("/api/") and request.url.path not in public_paths:
        try:
            user = _current_user(request)
        except HTTPException as exc:
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        token = _active_user_id.set(int(user["id"]))
        profile = database.read_profile(int(user["id"]))
        model_token = llm_qwen.set_provider_override(profile.get("model_provider"))
        try:
            return await call_next(request)
        finally:
            llm_qwen.reset_provider_override(model_token)
            _active_user_id.reset(token)
    return await call_next(request)


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 310_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def _verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, salt_hex, digest_hex = encoded.split("$", 2)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), 310_000)
        return hmac.compare_digest(digest, bytes.fromhex(digest_hex))
    except (ValueError, TypeError):
        return False


def _current_user(request: Request) -> Dict[str, Any]:
    token = request.cookies.get("meal_session", "")
    user = database.get_session_user(token) if token else None
    if not user:
        raise HTTPException(status_code=401, detail="请先登录")
    return user


def _set_session(response: Response, user_id: int) -> None:
    token = database.issue_session(user_id)
    response.set_cookie(
        "meal_session", token, httponly=True,
        secure=os.getenv("COOKIE_SECURE", "0") == "1",
        samesite="lax", max_age=14 * 86400, path="/",
    )


class ChatRequest(BaseModel):
    message: str


class AuthRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=10, max_length=1024)


class ProfileRequest(BaseModel):
    profile: Dict[str, Any]


class ModelProviderRequest(BaseModel):
    provider: str


class RecipeFeedbackRequest(BaseModel):
    recipe_name: str
    feedback_type: str
    history_id: Optional[int] = Field(default=None, gt=0)
    day_index: Optional[int] = Field(default=None, gt=0)
    meal_type: Optional[Literal["breakfast", "lunch", "dinner"]] = None
    part_type: Optional[str] = Field(default=None, max_length=32)


class EnvironmentStatus(BaseModel):
    temperature_c: float = Field(ge=-10, le=60)
    humidity_percent: float = Field(ge=0, le=100)
    air_quality: Literal["good", "moderate", "poor"]
    source: Literal["mock", "sensor"] = "mock"


class TodayStatus(BaseModel):
    energy: Literal["low", "normal", "high"] = "normal"
    time_limit: int = Field(default=45, ge=10, le=240)
    appetite: Literal["any", "light", "hearty"] = "any"
    weather: Optional[Literal["clear", "cloudy", "rain", "snow", "storm"]] = None
    temperature_c: Optional[float] = Field(default=None, ge=-90, le=60)
    environment: Optional[EnvironmentStatus] = None


class WeatherRequest(BaseModel):
    city: str = Field(min_length=1, max_length=80)
    place_id: Optional[int] = Field(default=None, gt=0)


class GenerateRequest(BaseModel):
    people: int = 2
    days: int = 1
    budget: Optional[float] = None
    cuisine: str = "家常"
    avoid: List[str] = []
    blacklist: List[str] = []
    favorites: List[str] = []
    recent_recipes: List[str] = []
    feedback_avoid_recipes: List[str] = []
    clear_inventory_mode: bool = False
    dish_count: Optional[int] = None
    meat_count: Optional[int] = None
    vegetable_count: Optional[int] = None
    breakfast_style: Optional[str] = None
    lunch_style: Optional[str] = None
    dinner_style: Optional[str] = None
    health_goal: Optional[str] = None
    today_status: TodayStatus = Field(default_factory=TodayStatus)


class RecipeShoppingRequest(BaseModel):
    names: List[str]


class CustomRecipeRequest(BaseModel):
    name: str
    ingredients: Dict[str, str] = {}
    steps: List[str] = []
    difficulty: Optional[int] = None
    cook_time_minutes: Optional[int] = None
    score: Optional[float] = None
    tags: List[str] = []
    base_servings: Optional[int] = Field(default=None, ge=1, le=20)


class RecipeServingsRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    servings: Optional[int] = Field(default=None, ge=1, le=20)


class ReplaceMealRequest(BaseModel):
    day: int = 1
    meal_type: str = "dinner"
    part_type: str = "main"
    constraint: Optional[str] = None


class RemoveMealRequest(BaseModel):
    day: int = 1
    meal_type: str = "dinner"
    part_type: str = "main"


class RerollMealRequest(BaseModel):
    day: int = 1
    meal_type: str = "dinner"
    fixed_keys: List[str] = []


class RerollDayRequest(BaseModel):
    day: int = 1
    fixed_keys: List[str] = []


class PantryItemRequest(BaseModel):
    name: str
    quantity: float = 1
    unit: str = "份"
    category: str = "其他"
    expiry_date: Optional[str] = None


class PantryDeleteRequest(BaseModel):
    name: str


class PantryConsumption(BaseModel):
    name: str = Field(min_length=1)
    quantity: float = Field(gt=0, allow_inf_nan=False)
    unit: str = Field(min_length=1)


class PantryConsumeRequest(BaseModel):
    ingredients: List[PantryConsumption]


def _read_text(path: Path) -> Optional[str]:
    if not path.exists():
        return None
    return path.read_text(encoding="utf-8")


def _read_json(path: Path) -> Optional[Any]:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _custom_recipe_records() -> List[Dict[str, Any]]:
    user_id = _active_user_id.get()
    path = DATA_DIR / f"user_{user_id}" / "custom_recipes.json" if user_id is not None else DATA_DIR / "custom_recipes.json"
    raw = _read_json(path) or []
    return raw if isinstance(raw, list) else []


def _custom_recipe_meals() -> List[Meal]:
    meals: List[Meal] = []
    for item in _custom_recipe_records():
        name = str(item.get("name", "")).strip()
        ingredients = item.get("ingredients") if isinstance(item.get("ingredients"), dict) else {}
        steps = item.get("steps") if isinstance(item.get("steps"), list) else []
        if not name or not ingredients:
            continue
        meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
        raw_tags = item.get("tags")
        tags = {"style": [str(tag).strip() for tag in raw_tags if str(tag).strip()]} if isinstance(raw_tags, list) else {}
        tags["source"] = "custom"
        meals.append(
            Meal(
                name=name,
                ingredients={str(key).strip(): str(value).strip() for key, value in ingredients.items() if str(key).strip()},
                steps=[str(step).strip() for step in steps if str(step).strip()],
                base_servings=item.get("base_servings"),
                tags=tags,
                meta=RecipeMeta(
                    difficulty=meta.get("difficulty"),
                    cook_time_minutes=meta.get("cook_time_minutes"),
                    score=meta.get("score"),
                    time_source=meta.get("time_source", "custom"),
                ),
            )
        )
    return meals


def _sync_custom_recipes() -> None:
    agent = controller.agent
    custom = {meal.name: meal for meal in _custom_recipe_meals()}
    if custom:
        # Each authenticated account has its own controller. Replace collisions
        # only in that controller, including after a process restart.
        agent.recipe_db = [meal for meal in agent.recipe_db if meal.name not in custom]
        agent.recipe_db.extend(custom.values())
        for meal in custom.values():
            agent.recipe_meta[meal.name] = meal.tags
    user_id = _active_user_id.get()
    if user_id is not None:
        if not hasattr(agent, "_original_servings"):
            agent._original_servings = {}
        for name, meal in custom.items():
            agent._original_servings[name] = meal.base_servings
        overrides = database.list_recipe_servings(user_id)
        for meal in agent.recipe_db:
            agent._original_servings.setdefault(meal.name, meal.base_servings)
            meal.base_servings = overrides.get(meal.name, agent._original_servings[meal.name])


def _pantry_items() -> List[Dict[str, Any]]:
    return database.list_pantry(_active_user_id.get())


def _artifact_dir() -> Path:
    user_id = _active_user_id.get()
    return OUTPUT_DIR / f"user_{user_id}" if user_id is not None else OUTPUT_DIR


def _expiring_pantry_items(days: int = 3) -> List[Dict[str, Any]]:
    expiring: List[Dict[str, Any]] = []
    today = date.today()
    for item in _pantry_items():
        expiry_date = item.get("expiry_date")
        if not expiry_date:
            continue
        try:
            expiry = datetime.fromisoformat(str(expiry_date)).date()
        except ValueError:
            continue
        days_left = (expiry - today).days
        if days_left <= days:
            enriched = dict(item)
            enriched["days_left"] = days_left
            enriched["status"] = "expired" if days_left < 0 else "soon"
            expiring.append(enriched)
    expiring.sort(key=lambda item: item["days_left"])
    return expiring


def _artifacts() -> Dict[str, Any]:
    return {
        "mealPlanMarkdown": _read_text(_artifact_dir() / "meal_plan.md"),
        "shoppingList": _read_json(_artifact_dir() / "shopping_list.json"),
        "optimizedShoppingList": _read_json(_artifact_dir() / "shopping_list_optimized.json"),
        "nutritionReportMarkdown": _read_text(_artifact_dir() / "nutrition_report.md"),
        "qualityReport": _read_json(_artifact_dir() / "quality_report.json"),
        "prefs": _read_json(_artifact_dir() / "prefs.json"),
        "menu": _menu_payload(),
        "pantry": _pantry_items(),
        "expiringPantry": _expiring_pantry_items(),
        "planReasons": _plan_reasons(),
        "executionTrace": getattr(controller.agent, "last_execution_trace", []),
        "modelUsage": getattr(controller.agent, "last_model_usage", getattr(controller.agent, "last_tool_usage", None)),
    }


def _meal_payload(meal) -> Optional[Dict[str, Any]]:
    if not meal:
        return None
    return {
        "name": meal.name,
        "ingredients": meal.ingredients,
        "steps": meal.steps,
        "tags": meal.tags,
        "meta": {
            "difficulty": meal.meta.difficulty,
            "cook_time_minutes": meal.meta.cook_time_minutes,
            "score": meal.meta.score,
            "time_source": meal.meta.time_source,
        },
        "reasons": _recipe_reasons(meal),
    }


def _mealset_payload(title: str, mealset) -> Dict[str, Any]:
    # Frontend MenuEditor expects each meal to carry its dishes and timeline together.
    return {
        "title": title,
        "parts": {
            "main": _meal_payload(mealset.main),
            "side": _meal_payload(mealset.side),
            "staple": _meal_payload(mealset.staple),
            "soup": _meal_payload(mealset.soup),
            **{f"extra_{index + 1}": _meal_payload(meal) for index, meal in enumerate(mealset.extras)},
        },
        "timeline": _timeline_payload(mealset),
    }


def _menu_payload() -> List[Dict[str, Any]]:
    menu: List[Dict[str, Any]] = []
    for day in controller.current_day_plans:
        menu.append(
            {
                "day": day.day_index,
                "meals": {
                    "breakfast": _mealset_payload("早餐", day.breakfast),
                    "lunch": _mealset_payload("午餐", day.lunch),
                    "dinner": _mealset_payload("晚餐", day.dinner),
                },
            }
        )
    return menu


def _timeline_payload(mealset) -> List[Dict[str, Any]]:
    return [
        {"offset_minutes": item.offset_minutes, "title": item.title, "detail": item.detail}
        for item in build_mealset_timeline(mealset)
    ]


def _recipe_reasons(meal) -> List[str]:
    if not meal:
        return []
    prefs = controller.state.prefs
    pantry_names = {item["name"] for item in _pantry_items()}
    reasons: List[str] = []
    if prefs.favorite_recipes and meal.name in prefs.favorite_recipes:
        reasons.append("你收藏过这道菜")
    matched_stock = [name for name in meal.ingredients if any(stock == name or stock in name or name in stock for stock in pantry_names)]
    if matched_stock:
        reasons.append("用到了库存：" + "、".join(matched_stock[:3]))
    if meal.meta.cook_time_minutes and meal.meta.cook_time_minutes <= 30:
        reasons.append("30 分钟内可完成")
    if meal.meta.difficulty and meal.meta.difficulty <= 2:
        reasons.append("难度较低")
    if prefs.health_goal:
        reasons.append(f"匹配健康目标：{prefs.health_goal}")
    if prefs.clear_inventory_mode and matched_stock:
        reasons.append("清库存模式优先使用")
    status = prefs.today_status or {}
    if status.get("time_limit") and meal.meta.cook_time_minutes and meal.meta.cook_time_minutes <= int(status["time_limit"]):
        reasons.append(f"符合今天约 {int(status['time_limit'])} 分钟的时间安排")
    if status.get("energy") == "low" and meal.meta.difficulty and meal.meta.difficulty <= 2:
        reasons.append("考虑到今天有些累，优先选择了简单做法")
    if status.get("appetite") == "light" and any(word in meal.name for word in ("清蒸", "白灼", "凉拌", "青菜", "豆腐", "汤")):
        reasons.append("符合今天想吃清淡一些的偏好")
    if status.get("weather") in {"rain", "snow", "storm"} and any(word in meal.name for word in ("汤", "粥", "炖", "煲")):
        reasons.append("天气偏冷或有降水，优先考虑热菜")
    if isinstance(status.get("temperature_c"), (int, float)) and status["temperature_c"] >= 30 and any(
        word in meal.name for word in ("凉拌", "沙拉", "蒸", "白灼")
    ):
        reasons.append("气温较高，优先考虑清爽做法")
    environment = status.get("environment") or {}
    if isinstance(environment, dict) and (
        environment.get("temperature_c", 0) >= 28 or environment.get("humidity_percent", 0) >= 75
    ) and any(word in meal.name for word in ("凉拌", "沙拉", "蒸", "白灼", "青菜")):
        reasons.append("室内偏热或潮湿，优先考虑清爽做法")
    if isinstance(environment, dict) and environment.get("air_quality") == "poor" and any(
        word in meal.name for word in ("蒸", "煮", "炖", "汤")
    ):
        reasons.append("室内空气等级偏低，优先考虑少油烟做法")
    return reasons[:4]


def _plan_reasons() -> List[str]:
    prefs = controller.state.prefs
    reasons: List[str] = []
    expiring = _expiring_pantry_items()
    if expiring:
        reasons.append("优先考虑临期食材：" + "、".join(item["name"] for item in expiring[:4]))
    if prefs.clear_inventory_mode:
        reasons.append("清库存模式已开启，会优先使用家里已有食材")
    if prefs.budget:
        reasons.append(f"按预算 {prefs.budget:g} 元控制菜单")
    if prefs.dish_count is not None:
        reasons.append(f"按每餐 {prefs.dish_count} 道菜规划")
    if prefs.recent_recipes:
        reasons.append("已降低最近吃过菜品的重复概率")
    if prefs.feedback_avoid_recipes:
        reasons.append("已避开你反馈不喜欢或太麻烦的菜")
    reasons.extend(getattr(controller.agent, "last_schedule_notes", []))
    meal_labels = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}
    time_reasons = []
    for warning in getattr(controller.agent, "last_time_warnings", []):
        label = meal_labels.get(warning.get("meal"))
        if label:
            time_reasons.append(f"第{warning['day']}天{label}预计{warning['minutes']}分钟，超过可用时间{warning['limit']:g}分钟")
    status = prefs.today_status or {}
    if status:
        energy_labels = {"low": "有些疲惫", "normal": "状态正常", "high": "精力充足"}
        reasons.append(f"已参考今天的状态：{energy_labels.get(status.get('energy'), '状态正常')}，可用时间约 {status.get('time_limit', 45)} 分钟")
        if status.get("weather"):
            weather_labels = {"clear": "晴", "cloudy": "多云", "rain": "有雨", "snow": "有雪", "storm": "雷雨"}
            weather_label = weather_labels.get(status["weather"], "天气信息")
            reasons.append(f"已参考你主动查询的天气：{status.get('temperature_c')}℃，{weather_label}")
        environment = status.get("environment") or {}
        if isinstance(environment, dict):
            air_labels = {"good": "良好", "moderate": "一般", "poor": "较差"}
            source_label = "模拟环境" if environment.get("source") == "mock" else "环境数据"
            reasons.append(f"已参考本次{source_label}上下文（空气等级{air_labels.get(environment.get('air_quality'), '未知')}）")
    return reasons[:6] + time_reasons


def _recipe_payload() -> List[Dict[str, Any]]:
    _sync_custom_recipes()
    recipes: List[Dict[str, Any]] = []
    for meal in controller.agent.recipe_db:
        tags = controller.agent.recipe_meta.get(meal.name, {})
        recipes.append(
            {
                "name": meal.name,
                "ingredients": meal.ingredients,
                "steps": meal.steps,
                "meta": {
                    "difficulty": meal.meta.difficulty,
                    "cook_time_minutes": meal.meta.cook_time_minutes,
                    "score": meal.meta.score,
                    "time_source": meal.meta.time_source,
                },
                "tags": tags,
                "base_servings": meal.base_servings,
            }
        )
    return recipes


def _shopping_for_recipe_names(names: List[str]) -> Dict[str, str]:
    _sync_custom_recipes()
    wanted = {name.strip() for name in names if name.strip()}
    shopping = []
    for meal in controller.agent.recipe_db:
        meal_name = meal.name.strip()
        is_match = any(want == meal_name or want in meal_name or meal_name in want for want in wanted)
        if not is_match:
            continue
        for name, qty in meal.ingredients.items():
            shopping.append((name, qty))
    return merge_shopping(shopping)


def _matched_recipe_names(names: List[str]) -> List[str]:
    _sync_custom_recipes()
    wanted = [name.strip() for name in names if name.strip()]
    matched: List[str] = []
    for meal in controller.agent.recipe_db:
        meal_name = meal.name.strip()
        if any(want == meal_name or want in meal_name or meal_name in want for want in wanted):
            matched.append(meal_name)
    return matched


def _find_mealset(day: int, meal_type: str):
    for plan in controller.current_day_plans:
        if plan.day_index != day:
            continue
        if meal_type == "breakfast":
            return plan.breakfast
        if meal_type == "lunch":
            return plan.lunch
        if meal_type == "dinner":
            return plan.dinner
    return None


def _persist_current_menu() -> None:
    if not controller.current_prefs:
        return
    md = controller.agent.render_markdown(controller.current_prefs, controller.current_day_plans)
    controller.agent.write_text.run(f"{controller.output_dir}/meal_plan.md", md)
    controller.agent.write_json.run(f"{controller.output_dir}/shopping_list.json", controller.current_shopping)
    from app.agents.menu_graph import analyze_menu_artifacts

    analysis = analyze_menu_artifacts(
        controller.current_prefs,
        controller.current_day_plans,
        controller.current_shopping,
        controller.shopping_optimizer,
        controller.budget_enforcer,
    )
    controller.agent.write_text.run(
        f"{controller.output_dir}/nutrition_report.md",
        controller.nutrition_calculator.render_nutrition_markdown(
            controller.current_day_plans, controller.current_prefs.health_goal, controller.current_prefs.people
        ),
    )
    if analysis["optimized_shopping"] is not None:
        controller.agent.write_json.run(
            f"{controller.output_dir}/shopping_list_optimized.json",
            analysis["optimized_shopping"],
        )
    controller.agent.write_json.run(
        f"{controller.output_dir}/quality_report.json", analysis["quality_report"]
    )


def _is_fixed(day: int, meal_type: str, part_type: str, fixed_keys: List[str]) -> bool:
    prefix = f"{day}:{meal_type}:{part_type}:"
    return any(key.startswith(prefix) for key in fixed_keys)


def _reroll_parts(day: int, meal_type: str, fixed_keys: List[str]) -> List[str]:
    mealset = _find_mealset(day, meal_type)
    if mealset is None:
        return []
    changed: List[str] = []
    for part_type in ("main", "side", "staple", "soup"):
        if _is_fixed(day, meal_type, part_type, fixed_keys):
            continue
        if getattr(mealset, part_type, None) is None:
            continue
        before = getattr(mealset, part_type).name
        controller.replace_meal(day=day, meal_type=meal_type, part_type=part_type)
        after_meal = getattr(mealset, part_type, None)
        if after_meal and after_meal.name != before:
            changed.append(after_meal.name)
    return changed


@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {"ok": True}


@app.post("/api/auth/register")
def register(req: AuthRequest, request: Request, response: Response) -> Dict[str, Any]:
    remote_ip = request.client.host if request.client else "unknown"
    throttle_key = hashlib.sha256(f"register|{remote_ip}".encode("utf-8")).hexdigest()
    if database.login_is_locked(throttle_key):
        raise HTTPException(status_code=429, detail="注册请求过于频繁，请15分钟后再试")
    email = req.email.strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(status_code=422, detail="请输入有效邮箱")
    if len(req.password) < 10:
        raise HTTPException(status_code=422, detail="密码至少需要10位")
    database.record_login_failure(throttle_key, max_failures=10)
    if database.find_user_by_email(email):
        raise HTTPException(status_code=409, detail="该邮箱已注册")
    user = database.create_user(email, _hash_password(req.password))
    if not user:
        raise HTTPException(status_code=409, detail="该邮箱已注册")
    _set_session(response, user["id"])
    return {"user": user}


@app.post("/api/auth/login")
def login(req: AuthRequest, request: Request, response: Response) -> Dict[str, Any]:
    normalized_email = req.email.strip().lower()
    remote_ip = request.client.host if request.client else "unknown"
    account_key = hashlib.sha256(f"account|{normalized_email}|{remote_ip}".encode("utf-8")).hexdigest()
    ip_key = hashlib.sha256(f"ip|{remote_ip}".encode("utf-8")).hexdigest()
    if database.login_is_locked(account_key) or database.login_is_locked(ip_key):
        raise HTTPException(status_code=429, detail="登录尝试过多，请15分钟后再试")
    user = database.find_user_by_email(normalized_email)
    if not user or not _verify_password(req.password, user["password_hash"]):
        database.record_login_failure(account_key)
        database.record_login_failure(ip_key)
        raise HTTPException(status_code=401, detail="邮箱或密码不正确")
    database.clear_login_failures(account_key)
    database.clear_login_failures(ip_key)
    _set_session(response, user["id"])
    return {"user": {"id": user["id"], "email": user["email"]}}


@app.post("/api/auth/logout")
def logout(request: Request, response: Response) -> Dict[str, bool]:
    token = request.cookies.get("meal_session", "")
    if token:
        user = database.get_session_user(token)
        database.revoke_session(token)
        if user:
            _controllers.pop(int(user["id"]), None)
    response.delete_cookie("meal_session", path="/")
    return {"ok": True}


@app.get("/api/auth/me")
def auth_me(user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    return {"user": user}


@app.post("/api/auth/change-password")
def change_password(req: ChangePasswordRequest, request: Request, response: Response,
                    user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, bool]:
    account = database.find_user_by_email(user["email"])
    if not account or not _verify_password(req.current_password, account["password_hash"]):
        raise HTTPException(status_code=400, detail="当前密码不正确")
    if len(req.new_password) < 10:
        raise HTTPException(status_code=422, detail="新密码至少需要10位")
    database.update_password_and_revoke_sessions(user["id"], _hash_password(req.new_password))
    _set_session(response, user["id"])
    return {"ok": True}


@app.get("/api/profile")
def get_profile(user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    return {"profile": database.read_profile(user["id"])}


@app.get("/api/settings/models")
def get_model_settings(user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    profile = database.read_profile(user["id"])
    providers = llm_qwen.available_providers()
    selected = profile.get("model_provider") or llm_qwen.get_default_provider()
    if selected not in {item["id"] for item in providers}:
        selected = providers[0]["id"] if providers else None
    return {"providers": providers, "selected": selected}


@app.put("/api/settings/models")
def put_model_settings(req: ModelProviderRequest, user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    providers = llm_qwen.available_providers()
    if req.provider not in {item["id"] for item in providers}:
        raise HTTPException(status_code=422, detail="该模型未在服务器配置或暂不可用")
    profile = database.read_profile(user["id"])
    profile["model_provider"] = req.provider
    database.save_profile(user["id"], profile)
    return {"ok": True, "selected": req.provider}


@app.put("/api/profile")
def put_profile(req: ProfileRequest, user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    profile = dict(req.profile)
    try:
        profile_size = len(json.dumps(profile, ensure_ascii=False).encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise HTTPException(status_code=422, detail="个人资料包含无效字符") from exc
    if profile_size > 1024 * 1024:
        raise HTTPException(status_code=413, detail="个人资料超过1 MiB限制，请减少保存的历史内容")
    existing = database.read_profile(user["id"])
    if "model_provider" in existing:
        profile["model_provider"] = existing["model_provider"]
    database.save_profile(user["id"], profile)
    return {"ok": True, "profile": profile}


@app.get("/api/account/export")
def export_account(user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    exported = database.export_user_data(user["id"])
    exported["custom_recipes"] = _custom_recipe_records()
    exported["recipe_servings"] = database.list_recipe_servings(user["id"])
    return exported


@app.get("/api/menu/history")
def menu_history(user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    return {"items": database.list_menu_history(user["id"])}


@app.get("/api/agent/runs")
def agent_runs(user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    """Return per-account execution metadata without prompts or meal artifacts."""
    return {"items": database.list_agent_runs(user["id"])}


@app.post("/api/recipes/feedback")
def recipe_feedback(req: RecipeFeedbackRequest, user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, bool]:
    name = req.recipe_name.strip()
    allowed_types = {"like", "expensive", "spicy", "trouble", "dislike", "ate", "skipped"}
    if not name or len(name) > 120:
        raise HTTPException(status_code=422, detail="菜名不能为空且不能超过120个字符")
    if req.feedback_type not in allowed_types:
        raise HTTPException(status_code=422, detail="不支持的反馈类型")
    position = (req.history_id, req.day_index, req.meal_type, req.part_type)
    if any(value is not None for value in position):
        if any(value is None for value in position):
            raise HTTPException(status_code=422, detail="推荐菜位信息不完整")
        try:
            database.add_position_feedback(user["id"], name, req.feedback_type, *position)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"ok": True}
    database.add_recipe_feedback(user["id"], name, req.feedback_type)
    return {"ok": True}


@app.get("/api/recipes/feedback/summary")
def recipe_feedback_summary(user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    return database.recipe_feedback_summary(user["id"])


@app.post("/api/context/weather")
def current_weather(req: WeatherRequest, _user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    try:
        return get_current_weather(req.city, req.place_id) if req.place_id is not None else get_current_weather(req.city)
    except WeatherLookupError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/context/environment/mock")
def mock_environment(_user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    """Return an explicitly requested, non-persistent simulated environment sample."""
    return get_mock_environment()


@app.delete("/api/account")
def delete_account(request: Request, response: Response, user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, bool]:
    user_id = int(user["id"])
    token = request.cookies.get("meal_session", "")
    if token:
        database.revoke_session(token)
    for directory in (OUTPUT_DIR / f"user_{user_id}", DATA_DIR / f"user_{user_id}"):
        try:
            shutil.rmtree(directory)
        except FileNotFoundError:
            pass
        except OSError as exc:
            raise HTTPException(
                status_code=500,
                detail="账号文件清理失败；账号记录已保留，请重新登录后重试删除",
            ) from exc
    database.delete_user(user_id)
    _controllers.pop(user_id, None)
    response.delete_cookie("meal_session", path="/")
    return {"ok": True}


@app.get("/api/state")
def state() -> Dict[str, Any]:
    return {"artifacts": _artifacts(), "recipes": _recipe_payload()}


@app.post("/api/chat")
def chat(req: ChatRequest) -> Dict[str, Any]:
    _sync_custom_recipes()
    try:
        budget_tokens = min(100000, max(512, int(os.getenv("MODEL_REQUEST_TOKEN_BUDGET", "12000"))))
    except ValueError:
        budget_tokens = 12000
    with llm_qwen.track_model_usage(budget_tokens) as usage:
        reply = controller.handle_user_message(req.message)
    trace = getattr(controller.agent, "last_tool_trace", [])
    user_id = _active_user_id.get()
    if user_id is not None:
        database.save_agent_session(user_id, vars(controller.state.prefs), list(controller.state.confirmed_fields))
    if user_id is not None and trace:
        database.add_agent_run(user_id, "recipe_tool_loop", trace)
    controller.agent.last_model_usage = usage.summary()
    return {
        "reply": reply,
        "artifacts": _artifacts(),
    }


@app.post("/api/generate")
def generate(req: GenerateRequest) -> Dict[str, Any]:
    _sync_custom_recipes()
    prefs = controller.state.prefs
    prefs.people = max(1, min(10, int(req.people)))
    prefs.days = max(1, min(14, int(req.days)))
    prefs.budget = req.budget
    prefs.cuisine = (req.cuisine or "家常").strip()
    avoid_items = [item.strip() for item in [*req.avoid, *req.blacklist] if item.strip()]
    prefs.avoid = list(dict.fromkeys(avoid_items)) or None
    prefs.dish_count = req.dish_count
    prefs.meat_count = req.meat_count
    prefs.vegetable_count = req.vegetable_count
    prefs.breakfast_style = req.breakfast_style
    prefs.lunch_style = req.lunch_style
    prefs.dinner_style = req.dinner_style
    prefs.health_goal = req.health_goal
    feedback_prefs = database.recipe_feedback_preferences(_active_user_id.get()) if _active_user_id.get() is not None else {"favorites": [], "avoid": []}
    user_id = _active_user_id.get()
    recent = database.recently_eaten_recipes(user_id, days=7) if user_id is not None else req.recent_recipes
    prefs.recent_recipes = [item.strip() for item in recent if item.strip()] or None
    feedback_avoid = list(dict.fromkeys(
        [item.strip() for item in req.feedback_avoid_recipes if item.strip()] + feedback_prefs["avoid"]
    ))
    avoided_names = {name.casefold() for name in feedback_avoid}
    favorite_candidates = list(dict.fromkeys(
        [item.strip() for item in req.favorites if item.strip()] + feedback_prefs["favorites"]
    ))
    prefs.favorite_recipes = [
        name for name in favorite_candidates if name.casefold() not in avoided_names
    ] or None
    prefs.feedback_avoid_recipes = feedback_avoid or None
    prefs.clear_inventory_mode = bool(req.clear_inventory_mode)
    prefs.today_status = req.today_status.model_dump()
    controller.state.confirmed_fields.update({"people", "days"})
    user_id = _active_user_id.get()
    if user_id is not None:
        database.save_agent_session(user_id, vars(prefs), list(controller.state.confirmed_fields))
    controller.agent.last_execution_trace = []
    try:
        reply = controller.generate(pantry_data={item["name"]: item for item in _pantry_items()})
    except Exception:
        failure_trace = getattr(controller.agent, "last_execution_trace", [])
        if user_id is not None and failure_trace:
            database.add_agent_run(user_id, "menu_generation_failed", failure_trace)
        raise
    artifacts = _artifacts()
    run_id = None
    trace = getattr(controller.agent, "last_execution_trace", [])
    if user_id is not None and trace:
        run_id = database.add_agent_run(user_id, "menu_generation", trace)
    history_id = None
    if user_id is not None and artifacts.get("menu"):
        prefs_data = artifacts.get("prefs") or {}
        title = f"{prefs_data.get('days', 1)}天菜单 · {prefs_data.get('people', '未知')}人"
        history_id = database.add_menu_history(user_id, title, artifacts)
    return {"reply": reply, "artifacts": artifacts, "recipes": _recipe_payload(),
            "agent_run_id": run_id, "history_id": history_id}


@app.get("/api/recipes")
def recipes() -> Dict[str, Any]:
    return {"recipes": _recipe_payload()}


@app.put("/api/recipes/servings")
def put_recipe_servings(req: RecipeServingsRequest, user: Dict[str, Any] = Depends(_current_user)) -> Dict[str, Any]:
    name = req.name.strip()
    _sync_custom_recipes()
    if not any(meal.name == name for meal in controller.agent.recipe_db):
        raise HTTPException(status_code=404, detail="未找到菜谱")
    database.save_recipe_servings(user["id"], name, req.servings)
    return {"ok": True, "recipes": _recipe_payload()}


@app.post("/api/recipes/custom")
def custom_recipe(req: CustomRecipeRequest) -> Dict[str, Any]:
    name = req.name.strip()
    ingredients = {key.strip(): value.strip() for key, value in req.ingredients.items() if key.strip() and value.strip()}
    steps = [step.strip() for step in req.steps if step.strip()]
    if not name or not ingredients:
        return {"ok": False, "message": "菜名和食材不能为空。", "recipes": _recipe_payload()}

    records = [item for item in _custom_recipe_records() if item.get("name") != name]
    records.append(
        {
            "name": name,
            "ingredients": ingredients,
            "steps": steps,
            "meta": {
                "difficulty": max(1, min(5, int(req.difficulty or 2))),
                "cook_time_minutes": max(1, int(req.cook_time_minutes or 25)),
                "score": float(req.score or 4.2),
                "time_source": "custom",
            },
            "tags": req.tags,
            "base_servings": req.base_servings,
        }
    )
    user_id = _active_user_id.get()
    custom_path = DATA_DIR / f"user_{user_id}" / "custom_recipes.json" if user_id is not None else DATA_DIR / "custom_recipes.json"
    _write_json(custom_path, records)
    controller.agent.recipe_db = [meal for meal in controller.agent.recipe_db if meal.name != name]
    controller.agent.recipe_meta.pop(name, None)
    if hasattr(controller.agent, "_original_servings"):
        controller.agent._original_servings.pop(name, None)
    _sync_custom_recipes()
    return {"ok": True, "message": "自定义菜谱已保存。", "recipes": _recipe_payload()}


@app.post("/api/recipes/shopping")
def recipe_shopping(req: RecipeShoppingRequest) -> Dict[str, Any]:
    matched = _matched_recipe_names(req.names)
    missing = [
        name
        for name in req.names
        if not any(name.strip() == item or name.strip() in item or item in name.strip() for item in matched)
    ]
    return {
        "items": _shopping_for_recipe_names(req.names),
        "matched": matched,
        "missing": missing,
    }


@app.post("/api/menu/replace")
def replace_menu_meal(req: ReplaceMealRequest) -> Dict[str, Any]:
    reply = controller.replace_meal(
        day=req.day,
        meal_type=req.meal_type,
        part_type=req.part_type,
        constraint=req.constraint,
    )
    _persist_current_menu()
    return {"reply": reply, "artifacts": _artifacts(), "recipes": _recipe_payload()}


@app.post("/api/menu/remove")
def remove_menu_meal(req: RemoveMealRequest) -> Dict[str, Any]:
    mealset = _find_mealset(req.day, req.meal_type)
    if mealset is None:
        return {"reply": "未找到要删除的菜。", "artifacts": _artifacts(), "recipes": _recipe_payload()}
    if req.part_type.startswith("extra_"):
        try:
            extra_index = int(req.part_type.removeprefix("extra_")) - 1
        except ValueError:
            extra_index = -1
        if not 0 <= extra_index < len(mealset.extras):
            return {"reply": "未找到要删除的加菜。", "artifacts": _artifacts(), "recipes": _recipe_payload()}
        old_meal = mealset.extras.pop(extra_index)
        controller._rebuild_shopping_list()
        _persist_current_menu()
        return {"reply": f"已删除 {old_meal.name}，并更新购物清单。", "artifacts": _artifacts(), "recipes": _recipe_payload()}
    if req.part_type not in {"main", "side", "staple", "soup"}:
        return {"reply": "未找到要删除的菜。", "artifacts": _artifacts(), "recipes": _recipe_payload()}
    old_meal = getattr(mealset, req.part_type, None)
    if old_meal is None:
        return {"reply": "这个位置本来就是空的。", "artifacts": _artifacts(), "recipes": _recipe_payload()}

    setattr(mealset, req.part_type, None)
    controller._rebuild_shopping_list()
    _persist_current_menu()
    return {
        "reply": f"已删除 {old_meal.name}，并更新购物清单。",
        "artifacts": _artifacts(),
        "recipes": _recipe_payload(),
    }


@app.post("/api/menu/reroll-meal")
def reroll_menu_meal(req: RerollMealRequest) -> Dict[str, Any]:
    changed = _reroll_parts(req.day, req.meal_type, req.fixed_keys)
    _persist_current_menu()
    meal_type_cn = {"breakfast": "早餐", "lunch": "午餐", "dinner": "晚餐"}.get(req.meal_type, req.meal_type)
    if not changed:
        reply = f"没有可重排的第 {req.day} 天{meal_type_cn}，可能所有菜都已固定或该餐为空。"
    else:
        reply = f"已重排第 {req.day} 天{meal_type_cn}，保留固定菜，并更新购物清单。"
    return {"reply": reply, "artifacts": _artifacts(), "recipes": _recipe_payload()}


@app.post("/api/menu/reroll-day")
def reroll_menu_day(req: RerollDayRequest) -> Dict[str, Any]:
    changed: List[str] = []
    for meal_type in ("breakfast", "lunch", "dinner"):
        changed.extend(_reroll_parts(req.day, meal_type, req.fixed_keys))
    _persist_current_menu()
    if not changed:
        reply = f"没有可重排的第 {req.day} 天菜单，可能所有菜都已固定或菜单为空。"
    else:
        reply = f"已重排第 {req.day} 天菜单，保留固定菜，并更新购物清单。"
    return {"reply": reply, "artifacts": _artifacts(), "recipes": _recipe_payload()}


@app.get("/api/pantry")
def pantry_state() -> Dict[str, Any]:
    return {"items": _pantry_items()}


@app.post("/api/pantry")
def pantry_add(req: PantryItemRequest) -> Dict[str, Any]:
    name = req.name.strip()
    if not name:
        return {"items": _pantry_items(), "artifacts": _artifacts()}
    database.upsert_pantry_item({
        "name": name,
        "quantity": req.quantity,
        "unit": req.unit.strip() or "份",
        "category": req.category.strip() or "其他",
        "expiry_date": req.expiry_date,
    }, _active_user_id.get())
    return {"items": _pantry_items(), "artifacts": _artifacts()}


@app.post("/api/pantry/delete")
def pantry_delete(req: PantryDeleteRequest) -> Dict[str, Any]:
    database.delete_pantry_item(req.name.strip(), _active_user_id.get())
    return {"items": _pantry_items(), "artifacts": _artifacts()}


@app.post("/api/pantry/consume")
def pantry_consume(req: PantryConsumeRequest) -> Dict[str, Any]:
    consumed = database.consume_pantry_items([item.model_dump() for item in req.ingredients], _active_user_id.get())
    return {"consumed": consumed, "items": _pantry_items(), "artifacts": _artifacts()}
