/*
 * Role:
 *   React/Vite web client for the meal-planning agent.
 *
 * Related modules:
 *   api_server.py provides menu, recipe, pantry, and chat APIs.
 *   frontend/src/styles.css owns the Apple-like visual system for these views.
 */
import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import { resolveAccountProfile } from "./accountProfile.mjs";
import {
  BookOpen,
  Ban,
  CalendarDays,
  CheckCircle2,
  ChefHat,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Eye,
  Heart,
  Home,
  Leaf,
  ListChecks,
  MessageCircle,
  Pin,
  RefreshCw,
  Send,
  ShoppingBag,
  Sparkles,
  Save,
  Star,
  Trash2,
  Utensils,
  PackagePlus,
  PlayCircle,
  User,
  Download,
  Plus,
} from "lucide-react";
import "./styles.css";

const API_BASE = import.meta.env.VITE_API_BASE || "";
const apiFetch = (url, options = {}) => fetch(url, { credentials: "include", ...options });

const T = {
  appTitle: "\u4eca\u5929\u5403\u70b9\u5565",
  plan: "\u89c4\u5212",
  mini: "\u5c0f\u7a0b\u5e8f",
  calendar: "日历",
  recipes: "\u83dc\u54c1",
  assistant: "\u52a9\u624b",
  pantry: "\u5e93\u5b58",
  profile: "\u753b\u50cf",
  backHome: "返回首页",
  formTitle: "\u586b\u5199\u89c4\u5212\u4fe1\u606f",
  generate: "\u751f\u6210\u83dc\u5355",
  generating: "\u751f\u6210\u4e2d",
  people: "\u4eba\u6570",
  days: "\u89c4\u5212\u5929\u6570",
  budget: "\u9884\u7b97",
  cuisine: "\u53e3\u5473/\u83dc\u7cfb",
  dishCount: "\u6bcf\u9910\u51e0\u9053\u83dc",
  meatCount: "\u51e0\u8364",
  vegCount: "\u51e0\u7d20",
  clearInventoryMode: "\u6e05\u5e93\u5b58\u6a21\u5f0f",
  healthGoal: "\u5065\u5eb7\u76ee\u6807",
  avoid: "\u5fcc\u53e3/\u8fc7\u654f",
  breakfastStyle: "\u65e9\u9910\u504f\u597d",
  lunchStyle: "\u5348\u9910\u504f\u597d",
  dinnerStyle: "\u665a\u9910\u504f\u597d",
  home: "\u5bb6\u5e38",
  light: "\u6e05\u6de1",
  sichuan: "\u5ddd\u83dc",
  fatLoss: "\u51cf\u8102",
  cantonese: "\u7ca4\u83dc",
  none: "\u4e0d\u6307\u5b9a",
  muscle: "\u589e\u808c",
  maintain: "\u7ef4\u6301",
  gain: "\u589e\u91cd",
  mealPlan: "\u83dc\u5355\u89c4\u5212",
  noMenu: "\u8fd8\u6ca1\u6709\u751f\u6210\u83dc\u5355",
  noMenuHint: "\u5728\u4e0a\u65b9\u8868\u5355\u586b\u5199\u4eba\u6570\u3001\u9884\u7b97\u3001\u8364\u7d20\u548c\u53e3\u5473\u540e\u751f\u6210\u3002",
  view: "\u67e5\u770b",
  replace: "\u6362\u4e00\u9053",
  replaceLight: "\u6e05\u6de1",
  replaceFast: "\u5feb\u624b",
  replaceVeg: "\u7d20\u83dc",
  replaceProtein: "\u9ad8\u86cb\u767d",
  rerollMeal: "\u91cd\u6392\u8fd9\u9910",
  rerollDay: "\u91cd\u6392\u8fd9\u5929",
  remove: "\u5220\u9664",
  fixed: "\u5df2\u56fa\u5b9a",
  fix: "\u56fa\u5b9a",
  recipeLibrary: "\u83dc\u54c1\u5e93",
  searchRecipe: "\u641c\u7d22\u83dc\u540d",
  selectedOnly: "\u53ea\u770b\u5df2\u9009",
  clearSelected: "\u6e05\u7a7a\u9009\u62e9",
  addToList: "\u52a0\u5165\u6e05\u5355",
  addCustomRecipe: "\u6dfb\u52a0\u5bb6\u5e38\u83dc",
  customRecipeHint: "\u628a\u81ea\u5df1\u5bb6\u5e38\u505a\u7684\u83dc\u5b58\u8fdb\u83dc\u54c1\u5e93\uff0c\u4e0b\u6b21\u89c4\u5212\u4e5f\u80fd\u7528\u3002",
  recipeName: "\u83dc\u540d",
  ingredientLines: "\u98df\u6750\uff08\u6bcf\u884c\u4e00\u4e2a\uff09",
  stepLines: "\u6b65\u9aa4\uff08\u6bcf\u884c\u4e00\u6b65\uff09",
  saveRecipe: "\u4fdd\u5b58\u83dc\u8c31",
  selected: "\u5df2\u9009\u62e9",
  favorite: "\u6536\u85cf",
  favorited: "\u5df2\u6536\u85cf",
  favoriteMenu: "\u6536\u85cf\u8fd9\u4efd\u83dc\u5355",
  favoriteMenus: "\u6536\u85cf\u83dc\u5355",
  markEaten: "\u4eca\u5929\u5403\u4e86",
  likeDish: "\u559c\u6b22",
  tooExpensive: "\u592a\u8d35",
  tooSpicy: "\u592a\u8fa3",
  consumeMeal: "\u6211\u5df2\u505a\u5b8c\u8fd9\u9910",
  consumeDone: "\u5df2\u6263\u51cf\u5e93\u5b58",
  tooTrouble: "\u592a\u9ebb\u70e6",
  blacklist: "\u4e0d\u559c\u6b22",
  blacklisted: "\u5df2\u5c4f\u853d",
  hideBlacklisted: "\u9690\u85cf\u9ed1\u540d\u5355",
  blacklistCount: "\u9ed1\u540d\u5355",
  favoriteCount: "\u6536\u85cf",
  selectedShopping: "\u591a\u83dc\u8d2d\u4e70\u6e05\u5355",
  selectedHint: "\u52fe\u9009\u83dc\u54c1\u540e\u8fd9\u91cc\u4f1a\u6c47\u603b\u98df\u6750\u3002",
  ingredients: "\u98df\u6750",
  steps: "\u505a\u6cd5",
  noRecipes: "\u6682\u65e0\u83dc\u8c31\u6570\u636e",
  expiringOnly: "\u53ea\u770b\u4e34\u671f\u98df\u6750\u53ef\u505a",
  chatTitle: "\u5bf9\u8bdd\u52a9\u624b",
  thinking: "\u601d\u8003\u4e2d",
  online: "\u5728\u7ebf",
  you: "\u4f60",
  send: "\u53d1\u9001",
  allShopping: "\u5168\u83dc\u5355\u8d2d\u4e70\u6e05\u5355",
  shoppingEmpty: "\u751f\u6210\u83dc\u5355\u540e\u4f1a\u663e\u793a\u9700\u8981\u8d2d\u4e70\u7684\u98df\u6750\u3002",
  addPantry: "\u6dfb\u52a0\u5e93\u5b58",
  pantryName: "\u98df\u6750\u540d",
  quantity: "\u6570\u91cf",
  unit: "\u5355\u4f4d",
  category: "\u5206\u7c7b",
  pantryHint: "\u5e93\u5b58\u4e2d\u5df2\u6709\u7684\u98df\u6750\uff0c\u751f\u6210\u8d2d\u7269\u6e05\u5355\u65f6\u4f1a\u81ea\u52a8\u6263\u9664\u3002",
  templates: "\u573a\u666f\u6a21\u677f",
  timeline: "\u53a8\u623f\u65f6\u95f4\u8f74",
  reasons: "\u63a8\u8350\u7406\u7531",
  exportMenu: "\u5bfc\u51fa\u83dc\u5355",
  exportShopping: "\u5bfc\u51fa\u8d2d\u7269\u6e05\u5355",
  hideDone: "\u9690\u85cf\u5df2\u8d2d\u4e70",
  expiryDate: "\u4fdd\u8d28\u671f",
  expiringSoon: "\u4e34\u671f",
  expired: "\u5df2\u8fc7\u671f",
  expiringTitle: "\u4e34\u671f\u5e93\u5b58\u63d0\u9192",
  expiringHint: "\u8fd9\u4e9b\u98df\u6750\u4f1a\u5728\u751f\u6210\u83dc\u5355\u65f6\u81ea\u52a8\u4f18\u5148\u4f7f\u7528\u3002",
  useExpiring: "\u7528\u8fd9\u4e9b\u98df\u6750\u751f\u6210",
  daysLeft: "\u5269\u4f59",
  menuHistory: "\u83dc\u5355\u5386\u53f2",
  restoreHistory: "\u6062\u590d",
  viewDetail: "\u8be6\u60c5",
  noHistory: "\u751f\u6210\u83dc\u5355\u540e\u4f1a\u4fdd\u5b58\u6700\u8fd1\u5386\u53f2\u3002",
  noFavoriteMenus: "\u6536\u85cf\u559c\u6b22\u7684\u6574\u4efd\u83dc\u5355\u540e\u4f1a\u51fa\u73b0\u5728\u8fd9\u91cc\u3002",
  detail: "\u8be6\u60c5",
  close: "\u5173\u95ed",
  currentMenu: "\u5f53\u524d\u83dc\u5355",
  weeklyCalendar: "菜单日历",
  calendarHint: "生成菜单后，可以按天查看早中晚安排。",
  noCalendar: "还没有可展示的日历",
  quickActions: "\u5feb\u6377\u64cd\u4f5c",
  planReasons: "\u4e3a\u4ec0\u4e48\u8fd9\u6837\u63a8\u8350",
  recentEaten: "\u6700\u8fd1\u5403\u8fc7",
  tasteProfile: "\u6211\u5bb6\u5e38\u5403",
  editTasteProfile: "编辑个人画像",
  applyProfile: "应用到菜单表单",
  profileSaved: "画像已保存",
  commonCuisine: "常吃菜系",
  dislikedIngredients: "不爱吃的食材",
  preferredBudget: "常用预算",
  preferredTime: "偏好烹饪时间",
  preferredRatio: "偏好荤素比例",
  householdSize: "家庭人数",
  weekdayDinner: "工作日晚餐",
  weekendMeal: "周末餐",
  preferenceMemory: "\u53e3\u5473\u8bb0\u5fc6",
  rememberedAvoid: "\u5df2\u8bb0\u4f4f\u907f\u5f00",
  dishFeedback: "\u83dc\u54c1\u53cd\u9988",
  commonPantry: "\u5bb6\u91cc\u5e38\u5907",
  clearMemory: "\u6e05\u7a7a\u8bb0\u5fc6",
  startCooking: "\u5f00\u59cb\u505a\u996d",
  cookingMode: "\u505a\u996d\u6a21\u5f0f",
  prevStep: "\u4e0a\u4e00\u6b65",
  nextStep: "\u4e0b\u4e00\u6b65",
  finishCooking: "\u5b8c\u6210",
  exportMemo: "\u5907\u5fd8\u5f55\u683c\u5f0f",
  addShoppingItem: "\u52a0\u4e00\u9879",
  itemName: "\u7269\u54c1\u540d",
  dismiss: "\u5173\u95ed",
  preference: "偏好设置",
  breakfast: "\u65e9\u9910",
  lunch: "\u5348\u9910",
  dinner: "\u665a\u9910",
  main: "\u4e3b\u83dc",
  side: "\u914d\u83dc",
  staple: "\u4e3b\u98df",
  soup: "\u6c64",
  minutes: "\u5206\u949f",
  difficulty: "\u96be\u5ea6",
  score: "\u8bc4\u5206",
  todayStatus: "今天的状态",
  energy: "今天精力",
  lowEnergy: "有点累",
  normalEnergy: "状态正常",
  highEnergy: "精力充足",
  timeAvailable: "可用做饭时间",
  appetite: "今天想吃",
  appetiteAny: "都可以",
  appetiteLight: "清淡一些",
  appetiteHearty: "想吃得满足",
  minutesEstimate: "分钟（估算）",
};

const categoryLabels = {
  vegetables: "蔬菜区",
  protein: "肉蛋奶/蛋白质",
  proteins: "肉蛋奶/蛋白质",
  staples: "主食区",
  seasonings: "调料区",
  fruits: "水果区",
  other: "其他",
  others: "其他",
};

function displayCategoryName(category) {
  return categoryLabels[category] || category;
}

function splitChineseList(value) {
  return String(value || "").split(/[\uFF0C,\s、]+/).map((item) => item.trim()).filter(Boolean);
}

const initialPrefs = {
  people: 2,
  days: 1,
  budget: 100,
  cuisine: T.home,
  avoid: "",
  dish_count: 3,
  meat_count: 1,
  vegetable_count: 2,
  breakfast_style: "",
  lunch_style: "",
  dinner_style: T.light,
  health_goal: "",
  clear_inventory_mode: false,
  today_status: { energy: "normal", time_limit: 45, appetite: "any" },
};

const initialTasteProfile = {
  household_size: 2,
  common_cuisine: "家常、清淡",
  disliked_ingredients: "",
  usual_budget: 100,
  preferred_time: "30分钟内",
  meat_count: 1,
  vegetable_count: 2,
  dish_count: 3,
  weekday_dinner: "清淡、快手、少油",
  weekend_meal: "可以稍微丰富一点",
};

const quickPrompts = [
  "2\u4e2a\u4eba\u4e00\u8364\u4e24\u7d20\uff0c\u9884\u7b97150\uff0c\u751f\u6210",
  "\u6bcf\u99103\u9053\u83dc\uff0c\u665a\u9910\u6e05\u6de1\u4e00\u70b9",
  "\u4e0d\u8981\u592a\u8fa3\uff0c30\u5206\u949f\u5de6\u53f3",
  "\u5168\u7d20\uff0c\u89c4\u52122\u5929",
];

const scenarioTemplates = [
  { label: "\u5de5\u4f5c\u65e5\u665a\u9910", patch: { days: 1, budget: 80, dish_count: 2, meat_count: 1, vegetable_count: 1, dinner_style: "\u6e05\u6de1" } },
  { label: "30\u5206\u949f\u5feb\u624b\u9910", patch: { days: 1, budget: 80, dish_count: 2, meat_count: 1, vegetable_count: 1, dinner_style: "\u5feb\u624b" } },
  { label: "\u51cf\u8102\u4e00\u5468", patch: { days: 7, budget: 350, dish_count: 3, meat_count: 1, vegetable_count: 2, cuisine: "\u51cf\u8102", health_goal: "\u51cf\u8102" } },
  { label: "\u5e26\u996d\u83dc\u5355", patch: { days: 3, budget: 180, dish_count: 3, meat_count: 1, vegetable_count: 2, lunch_style: "\u9002\u5408\u5e26\u996d" } },
  { label: "\u670b\u53cb\u6765\u5bb6\u5403\u996d", patch: { people: 4, days: 1, budget: 240, dish_count: 5, meat_count: 2, vegetable_count: 3 } },
];

const mealTypes = [
  ["breakfast", T.breakfast],
  ["lunch", T.lunch],
  ["dinner", T.dinner],
];

const partTypes = [
  ["main", T.main],
  ["side", T.side],
  ["staple", T.staple],
  ["soup", T.soup],
];

function splitPlan(markdown) {
  if (!markdown) return [];
  return markdown
    .replace(/\r\n/g, "\n")
    .split(/\n(?=## Day|\n### )/g)
    .map((section) => section.trim())
    .filter(Boolean);
}

function shoppingItems(shoppingList) {
  return Object.entries(shoppingList?.items || shoppingList || {}).slice(0, 24);
}

function IconBadge({ icon: Icon, children }) {
  return (
    <span className="icon-badge">
      <Icon size={15} strokeWidth={2.2} />
      {children}
    </span>
  );
}

function Stat({ label, value, icon: Icon }) {
  return (
    <div className="stat">
      <Icon size={18} />
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

function Field({ label, children }) {
  return (
    <label className="field">
      <span>{label}</span>
      {children}
    </label>
  );
}

function stars(value) {
  const score = Math.max(1, Math.min(5, value || 1));
  return "\u2605".repeat(score) + "\u2606".repeat(5 - score);
}

function downloadText(filename, text, type = "text/plain;charset=utf-8") {
  const blob = new Blob([text], { type });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

function shoppingMemoText(shopping) {
  const groups = shopping?.categories || {};
  const items = shopping?.items || shopping || {};
  if (Object.keys(groups).length) {
    return Object.entries(groups)
      .map(([category, names]) => `${displayCategoryName(category)}\n${names.map((name) => `- [ ] ${name} ${items[name] || ""}`.trim()).join("\n")}`)
      .join("\n\n");
  }
  return Object.entries(items).map(([name, qty]) => `- [ ] ${name} ${qty}`).join("\n");
}

function cleanRecipeSteps(steps = []) {
  return steps
    .map((step) => String(step || "").replace(/^\d+[\.、]\s*/, "").trim())
    .filter((step) => step && !step.includes("\u9884\u4f30") && !step.includes("![") && !/^https?:\/\//.test(step))
    .filter((step) => step.length <= 180)
    .slice(0, 12);
}

function mealIngredients(meal) {
  const names = Object.values(meal?.parts || {})
    .filter(Boolean)
    .flatMap((dish) => Object.keys(dish.ingredients || {}));
  return [...new Set(names.filter(Boolean))];
}

function parseIngredientLines(text) {
  return String(text || "")
    .split(/\n+/)
    .map((line) => line.trim())
    .filter(Boolean)
    .reduce((acc, line) => {
      const match = line.match(/^(.+?)[\s:：,-]+(.+)$/);
      if (match) {
        acc[match[1].trim()] = match[2].trim();
      } else {
        acc[line] = "适量";
      }
      return acc;
    }, {});
}

function expiryState(expiryDate) {
  if (!expiryDate) return "";
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const expiry = new Date(`${expiryDate}T00:00:00`);
  if (Number.isNaN(expiry.getTime())) return "";
  const daysLeft = Math.ceil((expiry - today) / 86400000);
  if (daysLeft < 0) return "expired";
  if (daysLeft <= 3) return "soon";
  return "";
}

function useStoredList(key) {
  const [items, setItems] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem(key) || "[]");
    } catch {
      return [];
    }
  });

  useEffect(() => {
    localStorage.setItem(key, JSON.stringify(items));
  }, [key, items]);

  function toggle(item) {
    setItems((prev) => (prev.includes(item) ? prev.filter((name) => name !== item) : [...prev, item]));
  }

  return [items, toggle, setItems];
}

function useStoredJson(key, fallback) {
  const [value, setValue] = useState(() => {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  });

  useEffect(() => {
    localStorage.setItem(key, JSON.stringify(value));
  }, [key, value]);

  return [value, setValue];
}

function toggleStoredItem(items, setItems, item) {
  setItems((prev) => (prev.includes(item) ? prev.filter((name) => name !== item) : [...prev, item]));
}

function NoticeBar({ notice, onClose }) {
  if (!notice) return null;
  return (
    <div className={`notice-bar ${notice.type || "info"}`}>
      <span>{notice.message}</span>
      <button onClick={onClose}>{T.dismiss}</button>
    </div>
  );
}

function CompactDishList({ menu }) {
  if (!menu?.length) return <p className="muted">{T.noMenuHint}</p>;
  const firstDay = menu[0];
  return (
    <div className="compact-dish-list">
      {mealTypes.map(([mealType, mealLabel]) => {
        const meal = firstDay.meals?.[mealType];
        const names = Object.values(meal?.parts || {}).filter(Boolean).map((dish) => dish.name);
        if (!names.length) return null;
        return (
          <section key={mealType}>
            <span>{meal?.title || mealLabel}</span>
            <strong>{names.slice(0, 3).join(" / ")}</strong>
          </section>
        );
      })}
    </div>
  );
}

function MenuDetailModal({ item, onClose, onRestore }) {
  if (!item) return null;
  const artifacts = item.artifacts || {};
  const prefs = artifacts.prefs || {};
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <section className="modal-panel" onClick={(event) => event.stopPropagation()}>
        <div className="panel-header tight">
          <div>
            <p className="eyebrow">{T.detail}</p>
            <h2><ChefHat size={21} /> {item.title}</h2>
          </div>
          <button className="select-action" onClick={onClose}>{T.close}</button>
        </div>
        <div className="stats-grid modal-stats">
          <Stat icon={ChefHat} label={T.people} value={prefs.people || "-"} />
          <Stat icon={ListChecks} label={T.days} value={prefs.days || "-"} />
          <Stat icon={ShoppingBag} label={T.budget} value={prefs.budget ? `¥${prefs.budget}` : "-"} />
          <Stat icon={Utensils} label={T.dishCount} value={prefs.dish_count ? `${prefs.dish_count}\u9053` : "-"} />
        </div>
        <CompactDishList menu={artifacts.menu} />
        <div className="modal-actions">
          <button className="primary-action" onClick={() => onRestore(item)}>
            <RefreshCw size={17} />
            {T.restoreHistory}
          </button>
          <button className="select-action" onClick={onClose}>{T.close}</button>
        </div>
      </section>
    </div>
  );
}

function ExpiringPantryAlert({ items, onGenerate, loading }) {
  if (!items?.length) return null;
  return (
    <section className="expiring-alert">
      <div>
        <p className="eyebrow">库存提醒</p>
        <h2><Clock3 size={21} /> {T.expiringTitle}</h2>
        <p>{T.expiringHint}</p>
      </div>
      <div className="expiring-items">
        {items.slice(0, 6).map((item) => (
          <span className={item.status === "expired" ? "expired" : ""} key={`${item.name}-${item.expiry_date}`}>
            {item.name}
            <em>{item.days_left < 0 ? T.expired : `${T.daysLeft} ${item.days_left} \u5929`}</em>
          </span>
        ))}
      </div>
      <button className="primary-action" disabled={loading} onClick={onGenerate}>
        <Sparkles size={17} />
        {loading ? T.generating : T.useExpiring}
      </button>
    </section>
  );
}

function PlanningForm({ form, setForm, onGenerate, loading, blacklistedCount, favoriteCount }) {
  const [weatherCity, setWeatherCity] = useState("");
  const [weatherLoading, setWeatherLoading] = useState(false);
  const [weatherMessage, setWeatherMessage] = useState("");
  const [weatherCandidates, setWeatherCandidates] = useState([]);
  const [environmentLoading, setEnvironmentLoading] = useState(false);
  const [environmentMessage, setEnvironmentMessage] = useState("");
  function update(key, value) {
    setForm((prev) => ({ ...prev, [key]: value }));
  }

  async function loadWeather(placeId = null) {
    if (!weatherCity.trim()) {
      setWeatherMessage("请先填写城市名称");
      return;
    }
    setWeatherLoading(true);
    setWeatherMessage("");
    setWeatherCandidates([]);
    try {
      const response = await apiFetch(`${API_BASE}/api/context/weather`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ city: weatherCity.trim(), place_id: placeId }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "天气查询失败");
      if (result.candidates) {
        setWeatherCandidates(result.candidates);
        setWeatherMessage("请选择对应城市");
        return;
      }
      update("today_status", {
        ...form.today_status,
        weather: result.category,
        temperature_c: result.temperature_c,
      });
      setWeatherMessage(`${result.city} · ${result.condition} · ${result.temperature_c}℃`);
    } catch (error) {
      setWeatherMessage(error.message || "天气查询失败");
    } finally {
      setWeatherLoading(false);
    }
  }

  async function loadMockEnvironment() {
    setEnvironmentLoading(true);
    setEnvironmentMessage("");
    try {
      const response = await apiFetch(`${API_BASE}/api/context/environment/mock`, { method: "POST" });
      const result = await readJsonResponse(response);
      update("today_status", { ...form.today_status, environment: result });
      setEnvironmentMessage(`模拟值：${result.temperature_c}℃ · 湿度${result.humidity_percent}% · 空气等级${result.air_quality}`);
    } catch (error) {
      setEnvironmentMessage(error.message || "模拟环境数据获取失败");
    } finally {
      setEnvironmentLoading(false);
    }
  }

  return (
    <section className="panel form-panel">
      <div className="panel-header">
        <div>
          <p className="eyebrow">菜单表单</p>
          <h2><ListChecks size={21} /> {T.formTitle}</h2>
        </div>
        <button className="primary-action" disabled={loading} onClick={onGenerate}>
          <Sparkles size={17} />
          {loading ? T.generating : T.generate}
        </button>
      </div>
      {blacklistedCount ? (
        <p className="form-note">{T.blacklistCount}: {blacklistedCount} \u9053\u83dc\u5c06\u5728\u751f\u6210\u65f6\u81ea\u52a8\u6392\u9664</p>
      ) : null}
      {favoriteCount ? (
        <p className="form-note">{T.favoriteCount}: {favoriteCount} \u9053\u83dc\u4f1a\u5728\u751f\u6210\u65f6\u4f18\u5148\u63a8\u8350</p>
      ) : null}
      <div className="template-row">
        <span>{T.templates}</span>
        {scenarioTemplates.map((template) => (
          <button key={template.label} onClick={() => setForm((prev) => ({ ...prev, ...template.patch }))}>
            {template.label}
          </button>
        ))}
      </div>

      <div className="form-grid">
        <Field label={T.people}>
          <input type="number" min="1" max="10" value={form.people} onChange={(e) => update("people", e.target.value)} />
        </Field>
        <Field label={T.days}>
          <input type="number" min="1" max="14" value={form.days} onChange={(e) => update("days", e.target.value)} />
        </Field>
        <Field label={T.budget}>
          <input type="number" min="0" value={form.budget} onChange={(e) => update("budget", e.target.value)} />
        </Field>
        <Field label={T.cuisine}>
          <select value={form.cuisine} onChange={(e) => update("cuisine", e.target.value)}>
            {[T.home, T.light, T.sichuan, T.fatLoss, T.cantonese].map((item) => <option key={item}>{item}</option>)}
          </select>
        </Field>
        <Field label={T.dishCount}>
          <input type="number" min="1" max="6" value={form.dish_count} onChange={(e) => update("dish_count", e.target.value)} />
        </Field>
        <Field label={T.meatCount}>
          <input type="number" min="0" max="6" value={form.meat_count} onChange={(e) => update("meat_count", e.target.value)} />
        </Field>
        <Field label={T.vegCount}>
          <input type="number" min="0" max="6" value={form.vegetable_count} onChange={(e) => update("vegetable_count", e.target.value)} />
        </Field>
        <Field label={T.healthGoal}>
          <select value={form.health_goal} onChange={(e) => update("health_goal", e.target.value)}>
            <option value="">{T.none}</option>
            {[T.fatLoss, T.muscle, T.maintain, T.gain].map((item) => <option key={item}>{item}</option>)}
          </select>
        </Field>
        <label className="field toggle-field">
          <span>{T.clearInventoryMode}</span>
          <input type="checkbox" checked={!!form.clear_inventory_mode} onChange={(e) => update("clear_inventory_mode", e.target.checked)} />
        </label>
        <Field label={T.avoid}>
          <input value={form.avoid} onChange={(e) => update("avoid", e.target.value)} placeholder="香菜、辣椒、牛奶" />
        </Field>
        <Field label={T.breakfastStyle}>
          <input value={form.breakfast_style} onChange={(e) => update("breakfast_style", e.target.value)} placeholder="粥、面、清淡" />
        </Field>
        <Field label={T.lunchStyle}>
          <input value={form.lunch_style} onChange={(e) => update("lunch_style", e.target.value)} placeholder="要肉、少油" />
        </Field>
        <Field label={T.dinnerStyle}>
          <input value={form.dinner_style} onChange={(e) => update("dinner_style", e.target.value)} placeholder="清淡、少主食" />
        </Field>
      </div>
      <div className="today-status-panel">
        <div className="today-status-heading">
          <strong>{T.todayStatus}</strong>
          <span>按今天的精力、时间和食欲调整推荐</span>
        </div>
        <div className="form-grid today-status-grid">
          <Field label={T.energy}>
            <select value={form.today_status?.energy || "normal"} onChange={(e) => update("today_status", { ...form.today_status, energy: e.target.value })}>
              <option value="low">{T.lowEnergy}</option><option value="normal">{T.normalEnergy}</option><option value="high">{T.highEnergy}</option>
            </select>
          </Field>
          <Field label={T.timeAvailable}>
            <select value={form.today_status?.time_limit || 45} onChange={(e) => update("today_status", { ...form.today_status, time_limit: Number(e.target.value) })}>
              {[20, 30, 45, 60, 90].map((value) => <option key={value} value={value}>{value} {T.minutesEstimate}</option>)}
            </select>
          </Field>
          <Field label={T.appetite}>
            <select value={form.today_status?.appetite || "any"} onChange={(e) => update("today_status", { ...form.today_status, appetite: e.target.value })}>
              <option value="any">{T.appetiteAny}</option><option value="light">{T.appetiteLight}</option><option value="hearty">{T.appetiteHearty}</option>
            </select>
          </Field>
          <Field label="今日天气（可选）">
            <div className="weather-query-control">
              <input value={weatherCity} onChange={(e) => { setWeatherCity(e.target.value); setWeatherCandidates([]); }} maxLength={80} placeholder="手动输入城市，如杭州" />
              <button type="button" disabled={weatherLoading} onClick={() => loadWeather()}>{weatherLoading ? "查询中" : "查询天气"}</button>
            </div>
            {weatherCandidates.length > 0 && <select aria-label="选择天气城市" value="" disabled={weatherLoading}
              onChange={(e) => loadWeather(Number(e.target.value))}>
              <option value="" disabled>选择对应城市</option>
              {weatherCandidates.map((city) => <option key={city.id} value={city.id}>{city.label}</option>)}
            </select>}
          </Field>
          <Field label="室内环境（模拟）">
            <button type="button" disabled={environmentLoading} onClick={loadMockEnvironment}>
              {environmentLoading ? "读取中" : "读取模拟环境"}
            </button>
          </Field>
        </div>
        <p className="muted weather-privacy-note">仅在点击查询时把城市名称发送给 Open-Meteo；不读取设备定位，城市不保存到账号。{weatherMessage ? <> {weatherMessage} · 数据来源：<a href="https://open-meteo.com/en/license" target="_blank" rel="noreferrer">Open-Meteo（CC BY 4.0）</a>，已转换为天气类别用于菜单排序。</> : null}</p>
        {environmentMessage ? <p className="muted weather-privacy-note">{environmentMessage}；数据为模拟示例，不代表实际传感器读数。</p> : null}
      </div>
    </section>
  );
}

function dishKey(day, mealType, partType, name) {
  return `${day}:${mealType}:${partType}:${name}`;
}

function MenuEditor({ menu, onInspect, onReplace, onRemove, onRerollMeal, onRerollDay, onMarkEaten, onFeedbackAvoid, onConsumeMeal, fixedDishKeys, onToggleFixed }) {
  if (!menu?.length) return null;
  return (
    <div className="menu-editor">
      {menu.map((day) => (
        <article className="meal-card" key={day.day}>
          <div className="meal-card-header">
            <h3>第 {day.day} 天</h3>
            <button onClick={() => onRerollDay(day.day)}><RefreshCw size={15} /> {T.rerollDay}</button>
          </div>
          {mealTypes.map(([mealType, mealLabel]) => {
            const meal = day.meals?.[mealType];
            return (
              <section className="menu-meal-block" key={`${day.day}-${mealType}`}>
                <div className="meal-block-header">
                  <h4>{meal?.title || mealLabel}</h4>
                  <div className="meal-block-actions">
                    <button onClick={() => onConsumeMeal(meal)}><CheckCircle2 size={15} /> {T.consumeMeal}</button>
                    <button onClick={() => onRerollMeal(day.day, mealType)}><RefreshCw size={15} /> {T.rerollMeal}</button>
                  </div>
                </div>
                <div className="menu-dish-grid">
                  {[...partTypes, ...Object.keys(meal?.parts || {}).filter((key) => key.startsWith("extra_")).map((key, index) => [key, `加菜 ${index + 1}`])].map(([partType, partLabel]) => {
                    const dish = meal?.parts?.[partType];
                    if (!dish) return null;
                    const key = dishKey(day.day, mealType, partType, dish.name);
                    const isFixed = fixedDishKeys.includes(key);
                    return (
                      <div className="dish-tile" key={`${day.day}-${mealType}-${partType}`}>
                        <div>
                          <span>{partLabel}</span>
                          <strong>{dish.name}</strong>
                        </div>
                        <p>
                          {dish.meta?.cook_time_minutes || 25} {T.minutes} · {T.difficulty} {stars(dish.meta?.difficulty)}
                        </p>
                        {dish.reasons?.length ? (
                          <div className="reason-list">
                            {dish.reasons.map((reason) => <span key={reason}>{reason}</span>)}
                          </div>
                        ) : null}
                        <div className="dish-actions">
                          <button onClick={() => onInspect(dish.name)}><Eye size={15} /> {T.view}</button>
                          <button className={isFixed ? "active" : ""} onClick={() => onToggleFixed(key)}><Pin size={15} /> {isFixed ? T.fixed : T.fix}</button>
                          {!partType.startsWith("extra_") && <button disabled={isFixed} onClick={() => onReplace(day.day, mealType, partType)}><RefreshCw size={15} /> {T.replace}</button>}
                          <button disabled={isFixed} onClick={() => onReplace(day.day, mealType, partType, "\u6e05\u6de1")}><RefreshCw size={15} /> {T.replaceLight}</button>
                          <button disabled={isFixed} onClick={() => onReplace(day.day, mealType, partType, "\u5feb\u624b")}><RefreshCw size={15} /> {T.replaceFast}</button>
                          <button disabled={isFixed} onClick={() => onReplace(day.day, mealType, partType, "\u7d20\u83dc")}><RefreshCw size={15} /> {T.replaceVeg}</button>
                          <button disabled={isFixed} onClick={() => onReplace(day.day, mealType, partType, "\u9ad8\u86cb\u767d \u8089")}><RefreshCw size={15} /> {T.replaceProtein}</button>
                          <button onClick={() => onMarkEaten(dish.name, { day_index: day.day, meal_type: mealType, part_type: partType })}><ListChecks size={15} /> {T.markEaten}</button>
                          <button onClick={() => onFeedbackAvoid(dish.name)}><Ban size={15} /> {T.tooTrouble}</button>
                          <button disabled={isFixed} onClick={() => onRemove(day.day, mealType, partType)}><Trash2 size={15} /> {T.remove}</button>
                        </div>
                      </div>
                    );
                  })}
                </div>
                {meal?.timeline?.length ? (
                  <div className="timeline-block">
                    <span>{T.timeline}</span>
                    <div className="timeline-track">
                      {meal.timeline.map((item) => (
                        <div className="timeline-item" key={`${day.day}-${mealType}-${item.offset_minutes}-${item.title}`}>
                          <strong>T+{item.offset_minutes}</strong>
                          <p>{item.title}</p>
                          {item.detail ? <small>{item.detail}</small> : null}
                        </div>
                      ))}
                    </div>
                  </div>
                ) : null}
              </section>
            );
          })}
        </article>
      ))}
    </div>
  );
}

function renderPlanLine(line, index) {
  if (line.startsWith("# ")) return null;
  if (line.startsWith("## ")) return <h3 key={index}>{line.replace(/^##\s*/, "")}</h3>;
  if (line.startsWith("### ")) return <h4 key={index}>{line.replace(/^###\s*/, "")}</h4>;
  if (line.startsWith("#### ")) return <h5 key={index}>{line.replace(/^####\s*/, "")}</h5>;
  if (line.startsWith("- \u96be\u5ea6")) return <p className="metric" key={index}><Star size={15} /> {line.replace(/^- /, "")}</p>;
  if (line.startsWith("- \u9884\u8ba1\u65f6\u95f4") || line.startsWith("- \u672c\u9910\u9884\u8ba1\u8017\u65f6")) {
    return <p className="metric" key={index}><Clock3 size={15} /> {line.replace(/^- /, "")}</p>;
  }
  if (line.startsWith("- \u63a8\u8350\u8bc4\u5206")) return <p className="metric" key={index}><Sparkles size={15} /> {line.replace(/^- /, "")}</p>;
  if (line.startsWith("- ")) return <p className="meta-line" key={index}>{line.replace(/^- /, "")}</p>;
  if (line.trim()) return <p key={index}>{line}</p>;
  return null;
}

function PlanReasons({ reasons }) {
  if (!reasons?.length) return null;
  return (
    <div className="plan-reasons">
      <span>{T.planReasons}</span>
      {reasons.map((reason) => <em key={reason}>{reason}</em>)}
    </div>
  );
}

function PlanQualityReport({ report }) {
  if (!report) return null;
  const nutrition = report.nutrition_by_day || [];
  return (
    <div className="plan-reasons" aria-label="菜单质量检查">
      <span>规划检查</span>
      {report.proposal_mode ? <em>{report.proposal_mode}</em> : null}
      <em>{report.planned_days} 天</em>
      <em>{report.shopping_item_count} 项待购</em>
      {report.budget_status ? <em>{report.budget_status}</em> : null}
      {Number.isFinite(report.estimated_cost) ? <em>{report.price_estimate_complete === false ? '含粗略估算' : '参考总价'} ¥{report.estimated_cost.toFixed(1)}</em> : null}
      {report.price_estimate_complete === false ? <em>已知小计 ¥{Number(report.known_cost_subtotal || 0).toFixed(1)}，{report.unknown_cost_items} 项数据不足</em> : null}
      {Number.isFinite(report.budget_remaining_estimate) ? <em>预算差额 ¥{report.budget_remaining_estimate.toFixed(1)}</em> : null}
      {Object.entries(report.estimated_cost_by_category || {}).map(([category, amount]) => (
        <em key={`cost-${category}`}>{category}约 ¥{Number(amount).toFixed(1)}</em>
      ))}
      {(report.budget_suggestions || []).map((item) => (
        <em key={`saving-${item.original_item}`}>
          可省钱替换：{item.original_item}换成{item.suggested_item}，约省 ¥{Number(item.savings).toFixed(1)}
        </em>
      ))}
      {report.price_basis ? <em>{report.price_basis}</em> : null}
      {nutrition.map((day) => (
        <React.Fragment key={day.day}>
          <em>第{day.day}天估算 {Math.round(day.total?.calories || 0)} 千卡</em>
          {day.unknown_ingredients?.length ? <em>第{day.day}天营养库未收录：{day.unknown_ingredients.join("、")}</em> : null}
        </React.Fragment>
      ))}
      {(report.health_goal_assessments || []).map((item) => (
        <em key={`goal-${item.day}`}>
          {item.status === "insufficient_data"
            ? `第${item.day}天目标评估：数据不足，缺少${item.unknown_ingredients?.join("、")}`
            : `第${item.day}天目标建议：${item.suggestions?.length ? item.suggestions.join("；") : "估算指标符合当前目标区间"}`}
        </em>
      ))}
      {report.nutrition_notice ? <small>{report.nutrition_notice}</small> : null}
    </div>
  );
}

function MealPlanView({ artifacts, onInspect, onReplace, onRemove, onRerollMeal, onRerollDay, onMarkEaten, onFeedbackAvoid, onConsumeMeal, fixedDishKeys, onToggleFixed }) {
  const sections = useMemo(() => splitPlan(artifacts.mealPlanMarkdown), [artifacts.mealPlanMarkdown]);
  const hasMenu = artifacts.menu?.length;
  return (
    <section className="panel plan-panel">
      <div className="panel-header">
        <div>
          <p className="eyebrow">菜单规划</p>
          <h2><ChefHat size={22} /> {T.mealPlan}</h2>
        </div>
      </div>

      <div className="plan-scroll">
        <PlanReasons reasons={artifacts.planReasons} />
        <PlanQualityReport report={artifacts.qualityReport} />
        {hasMenu ? (
          <MenuEditor
            menu={artifacts.menu}
            onInspect={onInspect}
            onReplace={onReplace}
            onRemove={onRemove}
            onRerollMeal={onRerollMeal}
            onRerollDay={onRerollDay}
            onMarkEaten={onMarkEaten}
            onFeedbackAvoid={onFeedbackAvoid}
            onConsumeMeal={onConsumeMeal}
            fixedDishKeys={fixedDishKeys}
            onToggleFixed={onToggleFixed}
          />
        ) : sections.length ? (
          sections.slice(0, 14).map((section, index) => (
            <article className="meal-card" key={index}>
              {section.split("\n").map(renderPlanLine)}
            </article>
          ))
        ) : (
          <div className="empty-state">
            <ChefHat size={34} />
            <h3>{T.noMenu}</h3>
            <p>{T.noMenuHint}</p>
          </div>
        )}
      </div>
    </section>
  );
}

function CalendarView({ menu, onInspect, onGenerate, loading }) {
  const [selectedDay, setSelectedDay] = useState(1);
  useEffect(() => {
    if (menu?.length && !menu.some((day) => day.day === selectedDay)) {
      setSelectedDay(menu[0].day);
    }
  }, [menu, selectedDay]);
  const activeDay = menu?.find((day) => day.day === selectedDay) || menu?.[0];

  return (
    <section className="calendar-layout">
      <div className="calendar-hero">
        <p className="eyebrow">菜单日历</p>
        <h2><CalendarDays size={24} /> {T.weeklyCalendar}</h2>
        <p>{T.calendarHint}</p>
        <button className="primary-action" onClick={onGenerate} disabled={loading}>
          <Sparkles size={17} />
          {loading ? T.generating : T.generate}
        </button>
      </div>

      {menu?.length ? (
        <>
          <div className="calendar-days">
            {menu.map((day) => (
              <button className={activeDay?.day === day.day ? "active" : ""} key={day.day} onClick={() => setSelectedDay(day.day)}>
                第 {day.day} 天
              </button>
            ))}
          </div>
          <div className="calendar-grid">
            {mealTypes.map(([mealType, mealLabel]) => {
              const meal = activeDay?.meals?.[mealType];
              const dishes = Object.values(meal?.parts || {}).filter(Boolean);
              return (
                <article className="calendar-meal" key={mealType}>
                  <div className="calendar-meal-head">
                    <span>{meal?.title || mealLabel}</span>
                    <em>{meal?.total_time_minutes || dishes.reduce((sum, dish) => sum + (dish.meta?.cook_time_minutes || 0), 0) || "-"} {T.minutes}</em>
                  </div>
                  {dishes.length ? (
                    <div className="calendar-dishes">
                      {dishes.map((dish) => (
                        <button key={`${mealType}-${dish.name}`} onClick={() => onInspect(dish.name)}>
                          <strong>{dish.name}</strong>
                          <small>{dish.meta?.cook_time_minutes || 25} {T.minutes} · {T.difficulty} {stars(dish.meta?.difficulty)}</small>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <p className="muted">{T.noMenuHint}</p>
                  )}
                  {meal?.timeline?.length ? (
                    <div className="calendar-timeline">
                      {meal.timeline.slice(0, 5).map((item) => (
                        <span key={`${mealType}-${item.offset_minutes}-${item.title}`}>T+{item.offset_minutes} {item.title}{item.detail ? `：${item.detail}` : ""}</span>
                      ))}
                    </div>
                  ) : null}
                </article>
              );
            })}
          </div>
        </>
      ) : (
        <div className="empty-state">
          <CalendarDays size={34} />
          <h3>{T.noCalendar}</h3>
          <p>{T.calendarHint}</p>
        </div>
      )}
    </section>
  );
}

function RecipeServingsEditor({ recipe, onSave }) {
  const [value, setValue] = useState(recipe.base_servings ?? "");
  return (
    <form className="consume-actions" onSubmit={(event) => {
      event.preventDefault();
      onSave(recipe.name, value === "" ? null : Number(value));
    }}>
      <label>菜谱用量对应人数
        <input type="number" min="1" max="20" value={value} placeholder="未知"
          onChange={(event) => setValue(event.target.value)} />
      </label>
      <button type="submit">保存份量</button>
    </form>
  );
}

function RecipeBrowser({
  recipes,
  selectedNames,
  setSelectedNames,
  shopping,
  expiringPantry,
  activeRecipeName,
  setActiveRecipeName,
  favoriteRecipes,
  onToggleFavorite,
  blacklistedRecipes,
  onToggleBlacklist,
  checkedItems,
  setCheckedItems,
  onStartCooking,
  customRecipeForm,
  setCustomRecipeForm,
  onSaveCustomRecipe,
  onSaveServings,
  onDishFeedback,
}) {
  const [query, setQuery] = useState("");
  const [selectedOnly, setSelectedOnly] = useState(false);
  const [hideBlacklisted, setHideBlacklisted] = useState(true);
  const [expiringOnly, setExpiringOnly] = useState(false);
  const expiringNames = useMemo(() => (expiringPantry || []).map((item) => item.name).filter(Boolean), [expiringPantry]);
  const filtered = useMemo(() => {
    const q = query.trim();
    return recipes
      .filter((recipe) => !hideBlacklisted || !blacklistedRecipes.includes(recipe.name))
      .filter((recipe) => !selectedOnly || selectedNames.includes(recipe.name))
      .filter((recipe) => !expiringOnly || Object.keys(recipe.ingredients || {}).some((name) => expiringNames.some((stock) => stock === name || stock.includes(name) || name.includes(stock))))
      .filter((recipe) => !q || recipe.name.includes(q))
      .slice(0, 80);
  }, [recipes, query, selectedNames, selectedOnly, hideBlacklisted, blacklistedRecipes, expiringOnly, expiringNames]);
  const active = recipes.find((recipe) => recipe.name === activeRecipeName) || filtered[0];
  const isFavorite = active ? favoriteRecipes.includes(active.name) : false;
  const isBlacklisted = active ? blacklistedRecipes.includes(active.name) : false;

  function toggle(name) {
    setSelectedNames((prev) => (prev.includes(name) ? prev.filter((item) => item !== name) : [...prev, name]));
  }

  function updateCustomRecipe(key, value) {
    setCustomRecipeForm((prev) => ({ ...prev, [key]: value }));
  }

  return (
    <section className="recipe-layout">
      <div className="panel recipe-list-panel">
        <div className="panel-header">
          <div>
            <p className="eyebrow">菜品库</p>
            <h2><BookOpen size={21} /> {T.recipeLibrary}</h2>
          </div>
        </div>
        <input className="search-input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={T.searchRecipe} />
        <div className="recipe-tools">
          <button className={selectedOnly ? "tool-chip active" : "tool-chip"} onClick={() => setSelectedOnly((value) => !value)}>
            {T.selectedOnly}
          </button>
          <button className={hideBlacklisted ? "tool-chip active" : "tool-chip"} onClick={() => setHideBlacklisted((value) => !value)}>
            {T.hideBlacklisted}
          </button>
          {expiringNames.length ? (
            <button className={expiringOnly ? "tool-chip active" : "tool-chip"} onClick={() => setExpiringOnly((value) => !value)}>
              {T.expiringOnly}
            </button>
          ) : null}
          <button className="tool-chip" onClick={() => setSelectedNames([])}>
            {T.clearSelected}
          </button>
        </div>
        <div className="recipe-list">
          {filtered.map((recipe) => (
            <button
              className={active?.name === recipe.name ? "recipe-row active" : "recipe-row"}
              key={recipe.name}
              onClick={() => setActiveRecipeName(recipe.name)}
            >
              <span>{recipe.name}</span>
              <em>{favoriteRecipes.includes(recipe.name) ? "\u2665 " : ""}{recipe.meta?.cook_time_minutes || 25} {T.minutes}</em>
            </button>
          ))}
        </div>
      </div>

      <div className="panel recipe-detail-panel">
        <section className="custom-recipe-box">
          <div>
            <p className="eyebrow">自定义菜谱</p>
            <h3><Plus size={18} /> {T.addCustomRecipe}</h3>
            <p className="muted">{T.customRecipeHint}</p>
          </div>
          <div className="custom-recipe-grid">
            <Field label={T.recipeName}>
              <input value={customRecipeForm.name} onChange={(e) => updateCustomRecipe("name", e.target.value)} placeholder="土豆烧肉" />
            </Field>
            <Field label={T.minutes}>
              <input type="number" min="1" value={customRecipeForm.cook_time_minutes} onChange={(e) => updateCustomRecipe("cook_time_minutes", e.target.value)} />
            </Field>
            <Field label={T.difficulty}>
              <input type="number" min="1" max="5" value={customRecipeForm.difficulty} onChange={(e) => updateCustomRecipe("difficulty", e.target.value)} />
            </Field>
            <Field label="基准人数（选填）">
              <input type="number" min="1" max="20" value={customRecipeForm.base_servings} onChange={(e) => updateCustomRecipe("base_servings", e.target.value)} placeholder="人数" />
            </Field>
            <Field label={T.ingredientLines}>
              <textarea value={customRecipeForm.ingredientsText} onChange={(e) => updateCustomRecipe("ingredientsText", e.target.value)} placeholder={"土豆 2个\n五花肉 300g\n生抽 适量"} />
            </Field>
            <Field label={T.stepLines}>
              <textarea value={customRecipeForm.stepsText} onChange={(e) => updateCustomRecipe("stepsText", e.target.value)} placeholder={"土豆切块\n五花肉煸出油\n加调料焖熟"} />
            </Field>
          </div>
          <button className="primary-action" onClick={onSaveCustomRecipe}><Plus size={16} /> {T.saveRecipe}</button>
        </section>

        {active ? (
          <>
            <div className="panel-header">
              <div>
                <p className="eyebrow">菜品详情</p>
                <h2><ChefHat size={22} /> {active.name}</h2>
              </div>
              <button className={selectedNames.includes(active.name) ? "select-action selected" : "select-action"} onClick={() => toggle(active.name)}>
                {selectedNames.includes(active.name) ? T.selected : T.addToList}
              </button>
            </div>
            <div className="recipe-metrics">
              <IconBadge icon={Clock3}>{active.meta?.cook_time_minutes || 25} {T.minutes}</IconBadge>
              <IconBadge icon={Star}>{T.difficulty} {stars(active.meta?.difficulty)}</IconBadge>
              <IconBadge icon={Sparkles}>{active.meta?.score || 4.0}/5</IconBadge>
            </div>
            <RecipeServingsEditor key={active.name + ":" + (active.base_servings ?? "")} recipe={active} onSave={onSaveServings} />
            <div className="recipe-preference-actions">
              <button onClick={() => onStartCooking(active)}><PlayCircle size={15} /> {T.startCooking}</button>
              <button onClick={() => onDishFeedback(active.name, "like")}><Heart size={15} /> {T.likeDish}</button>
              <button className={isFavorite ? "active" : ""} onClick={() => onToggleFavorite(active.name)}><Heart size={15} /> {isFavorite ? T.favorited : T.favorite}</button>
              <button onClick={() => onDishFeedback(active.name, "expensive")}><ShoppingBag size={15} /> {T.tooExpensive}</button>
              <button onClick={() => onDishFeedback(active.name, "spicy")}><Ban size={15} /> {T.tooSpicy}</button>
              <button className={isBlacklisted ? "danger active" : "danger"} onClick={() => onToggleBlacklist(active.name)}><Ban size={15} /> {isBlacklisted ? T.blacklisted : T.blacklist}</button>
            </div>
            <div className="detail-columns">
              <section>
                <h3>{T.ingredients}</h3>
                <ul className="ingredient-list">
                  {Object.entries(active.ingredients || {}).map(([name, qty]) => (
                    <li key={name}><span>{name}</span><em>{qty}</em></li>
                  ))}
                </ul>
              </section>
              <section>
                <h3>{T.steps}</h3>
                <ol className="steps-list">
                  {cleanRecipeSteps(active.steps).map((step, index) => (
                    <li key={`${active.name}-${index}`}>{step}</li>
                  ))}
                </ol>
              </section>
            </div>
          </>
        ) : (
          <div className="empty-state">{T.noRecipes}</div>
        )}
      </div>

      <div className="panel compact">
        <p className="eyebrow">已选菜品清单</p>
        <h2><ShoppingBag size={21} /> {T.selectedShopping}</h2>
        <p className="muted">{selectedNames.length ? `${T.selected} ${selectedNames.length} \u9053\u83dc` : T.selectedHint}</p>
        {selectedNames.length ? (
          <div className="selected-tags">
            {selectedNames.map((name) => (
              <button key={name} onClick={() => toggle(name)}>
                {name}
              </button>
            ))}
          </div>
        ) : null}
        <ShoppingList shopping={shopping} checkedItems={checkedItems} setCheckedItems={setCheckedItems} />
      </div>
    </section>
  );
}

function PantryPage({ pantryItems, pantryForm, setPantryForm, onAddPantry, onDeletePantry }) {
  function update(key, value) {
    setPantryForm((prev) => ({ ...prev, [key]: value }));
  }

  return (
    <section className="pantry-layout">
      <div className="panel form-panel">
        <div className="panel-header">
          <div>
            <p className="eyebrow">库存管理</p>
            <h2><PackagePlus size={21} /> {T.addPantry}</h2>
          </div>
          <button className="primary-action" onClick={onAddPantry}>
            <PackagePlus size={17} />
            {T.addPantry}
          </button>
        </div>
        <p className="form-note">{T.pantryHint}</p>
        <div className="form-grid pantry-form-grid">
          <Field label={T.pantryName}>
            <input value={pantryForm.name} onChange={(e) => update("name", e.target.value)} placeholder="鸡蛋" />
          </Field>
          <Field label={T.quantity}>
            <input type="number" min="0" value={pantryForm.quantity} onChange={(e) => update("quantity", e.target.value)} />
          </Field>
          <Field label={T.unit}>
            <input value={pantryForm.unit} onChange={(e) => update("unit", e.target.value)} placeholder="个/g/斤" />
          </Field>
          <Field label={T.category}>
            <select value={pantryForm.category} onChange={(e) => update("category", e.target.value)}>
              {["\u852c\u83dc", "\u8089\u86cb\u5976", "\u4e3b\u98df", "\u8c03\u6599", "\u6c34\u679c", "\u5176\u4ed6"].map((item) => (
                <option key={item}>{item}</option>
              ))}
            </select>
          </Field>
          <Field label={T.expiryDate}>
            <input type="date" value={pantryForm.expiry_date || ""} onChange={(e) => update("expiry_date", e.target.value)} />
          </Field>
        </div>
      </div>

      <div className="panel compact pantry-list-panel">
        <p className="eyebrow">当前库存</p>
        <h2><Utensils size={21} /> {T.pantry}</h2>
        {pantryItems.length ? (
          <ul className="pantry-list">
            {pantryItems.map((item) => {
              const state = expiryState(item.expiry_date);
              return (
              <li className={state ? `expiry-${state}` : ""} key={item.name}>
                <div>
                  <strong>{item.name}</strong>
                  <span>{item.category}</span>
                  {item.expiry_date ? (
                    <small>
                      {T.expiryDate}: {item.expiry_date}
                      {state === "soon" ? ` · ${T.expiringSoon}` : ""}
                      {state === "expired" ? ` · ${T.expired}` : ""}
                    </small>
                  ) : null}
                </div>
                <em>{item.quantity}{item.unit}</em>
                <button onClick={() => onDeletePantry(item.name)}><Trash2 size={15} /> {T.remove}</button>
              </li>
              );
            })}
          </ul>
        ) : (
          <p className="muted">{T.pantryHint}</p>
        )}
      </div>
    </section>
  );
}

function ProfileTagGroup({ title, items, emptyText, onClear }) {
  return (
    <section className="profile-card">
      <div className="profile-card-head">
        <h3>{title}</h3>
        {items?.length && onClear ? <button onClick={onClear}>{T.clearMemory}</button> : null}
      </div>
      {items?.length ? (
        <div className="profile-tags">
          {items.slice(0, 18).map((item) => <span key={item}>{item}</span>)}
        </div>
      ) : (
        <p className="muted">{emptyText}</p>
      )}
    </section>
  );
}

function ModelSettings() {
  const [data, setData] = useState({ providers: [], selected: "" });
  const [message, setMessage] = useState("");
  useEffect(() => {
    apiFetch(`${API_BASE}/api/settings/models`).then((r) => r.ok ? r.json() : null).then((value) => value && setData(value)).catch(() => {});
  }, []);
  async function choose(provider) {
    setData((current) => ({ ...current, selected: provider }));
    const response = await apiFetch(`${API_BASE}/api/settings/models`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ provider }),
    });
    setMessage(response.ok ? "模型偏好已保存" : "保存失败，请确认服务器已配置该模型");
    if (!response.ok) {
      const current = await apiFetch(`${API_BASE}/api/settings/models`).then((r) => r.json());
      setData(current);
    }
  }
  return (
    <section className="panel" style={{ marginTop: 16 }}>
      <div className="panel-header"><div><p className="eyebrow">AI 服务</p><h2>模型选择</h2></div></div>
      {data.providers.length ? <label>当前模型 <select value={data.selected || ""} onChange={(e) => choose(e.target.value)}>{data.providers.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.model}</option>)}</select></label> : <p>服务器尚未配置可用模型。</p>}
      <p className="muted">密钥由服务器保管，不会发送到浏览器。{message}</p>
    </section>
  );
}

function ProfilePage({
  form,
  tasteProfile,
  setTasteProfile,
  onApplyProfile,
  pantryItems,
  recentEaten,
  setRecentEaten,
  feedbackAvoidRecipes,
  setFeedbackAvoidRecipes,
  favoriteRecipes,
  setFavoriteRecipes,
  blacklistedRecipes,
  setBlacklistedRecipes,
  favoriteMenus,
  setFavoriteMenus,
  dishFeedback,
  setDishFeedback,
  authUser,
}) {
  const profile = { ...initialTasteProfile, ...tasteProfile };
  const [feedbackSummary, setFeedbackSummary] = useState({ total: 0, by_type: {}, recent: [] });
  const pantryNames = pantryItems.map((item) => item.name).filter(Boolean);
  useEffect(() => {
    let current = true;
    if (!authUser) {
      setFeedbackSummary({ total: 0, by_type: {}, recent: [] });
      return () => { current = false; };
    }
    apiFetch(`${API_BASE}/api/recipes/feedback/summary`)
      .then((response) => response.ok ? response.json() : { total: 0, by_type: {}, recent: [] })
      .then((data) => { if (current) setFeedbackSummary(data); })
      .catch(() => { if (current) setFeedbackSummary({ total: 0, by_type: {}, recent: [] }); });
    return () => { current = false; };
  }, [authUser?.id]);
  const feedbackTypeNames = { like: "喜欢", expensive: "太贵", spicy: "太辣", trouble: "太麻烦", dislike: "不喜欢" };
  const feedbackSummaryItems = [
    `累计反馈 ${feedbackSummary.total} 条`,
    ...Object.entries(feedbackSummary.by_type || {}).map(([type, count]) => `${feedbackTypeNames[type] || type} ${count} 条`),
    ...(feedbackSummary.recent || []).slice(0, 5).map((item) => `${item.recipe_name} · ${feedbackTypeNames[item.feedback_type] || item.feedback_type}`),
  ];
  const preferenceLines = [
    `${T.people}: ${profile.household_size || form.people}`,
    `${T.budget}: ¥${profile.usual_budget || form.budget || "-"}`,
    `${T.cuisine}: ${profile.common_cuisine || form.cuisine || T.home}`,
    `${T.dishCount}: ${profile.dish_count || form.dish_count}道 / ${profile.meat_count ?? form.meat_count}荤${profile.vegetable_count ?? form.vegetable_count}素`,
    `${T.dinnerStyle}: ${profile.weekday_dinner || form.dinner_style || T.light}`,
    `${T.preferredTime}: ${profile.preferred_time || "-"}`,
    `${T.healthGoal}: ${form.health_goal || T.none}`,
  ];

  function updateProfile(key, value) {
    setTasteProfile((prev) => ({ ...prev, [key]: value }));
  }

  return (
    <section className="profile-layout">
      <div className="profile-hero">
        <p className="eyebrow">口味画像</p>
        <h2><User size={24} /> {T.tasteProfile}</h2>
        <p>这里汇总你在项目里留下的口味、库存、收藏和反馈，生成菜单时会一起参考。</p>
        <div className="profile-summary">
          {preferenceLines.map((line) => <span key={line}>{line}</span>)}
        </div>
      </div>

      <section className="profile-editor panel">
        <div className="panel-header">
          <div>
            <p className="eyebrow">个人设置</p>
            <h2><User size={22} /> {T.editTasteProfile}</h2>
          </div>
          <button className="primary-action" onClick={onApplyProfile}><Save size={16} /> {T.applyProfile}</button>
        </div>
        <div className="form-grid profile-form-grid">
          <Field label={T.householdSize}>
            <input type="number" min="1" max="10" value={profile.household_size} onChange={(e) => updateProfile("household_size", e.target.value)} />
          </Field>
          <Field label={T.commonCuisine}>
            <input value={profile.common_cuisine} onChange={(e) => updateProfile("common_cuisine", e.target.value)} placeholder="家常、川菜、粤菜、减脂餐" />
          </Field>
          <Field label={T.dislikedIngredients}>
            <input value={profile.disliked_ingredients} onChange={(e) => updateProfile("disliked_ingredients", e.target.value)} placeholder="香菜、内脏、苦瓜" />
          </Field>
          <Field label={T.preferredBudget}>
            <input type="number" min="0" value={profile.usual_budget} onChange={(e) => updateProfile("usual_budget", e.target.value)} />
          </Field>
          <Field label={T.preferredTime}>
            <input value={profile.preferred_time} onChange={(e) => updateProfile("preferred_time", e.target.value)} placeholder="工作日30分钟内" />
          </Field>
          <Field label={T.dishCount}>
            <input type="number" min="1" max="6" value={profile.dish_count} onChange={(e) => updateProfile("dish_count", e.target.value)} />
          </Field>
          <Field label={T.meatCount}>
            <input type="number" min="0" max="6" value={profile.meat_count} onChange={(e) => updateProfile("meat_count", e.target.value)} />
          </Field>
          <Field label={T.vegCount}>
            <input type="number" min="0" max="6" value={profile.vegetable_count} onChange={(e) => updateProfile("vegetable_count", e.target.value)} />
          </Field>
          <Field label={T.weekdayDinner}>
            <input value={profile.weekday_dinner} onChange={(e) => updateProfile("weekday_dinner", e.target.value)} placeholder="清淡、快手、少油" />
          </Field>
          <Field label={T.weekendMeal}>
            <input value={profile.weekend_meal} onChange={(e) => updateProfile("weekend_meal", e.target.value)} placeholder="可以复杂一点、适合招待朋友" />
          </Field>
        </div>
      </section>

      <div className="profile-grid">
        <ProfileTagGroup title={T.recentEaten} items={recentEaten} emptyText="点「今天吃了」后会记到这里。" onClear={() => setRecentEaten([])} />
        <ProfileTagGroup title={T.rememberedAvoid} items={feedbackAvoidRecipes} emptyText="点「太麻烦」后会降低推荐权重。" onClear={() => setFeedbackAvoidRecipes([])} />
        <ProfileTagGroup title={T.favorite} items={favoriteRecipes} emptyText="收藏菜品后会优先推荐。" onClear={() => setFavoriteRecipes([])} />
        <ProfileTagGroup title={T.blacklist} items={blacklistedRecipes} emptyText="不喜欢的菜会尽量避开。" onClear={() => setBlacklistedRecipes([])} />
        <ProfileTagGroup title={T.dishFeedback} items={dishFeedback.map((item) => `${item.name} · ${item.type}`)} emptyText="在菜品详情里点喜欢/太贵/太辣后会出现在这里。" onClear={() => setDishFeedback([])} />
        <ProfileTagGroup title="账号反馈统计" items={feedbackSummaryItems} emptyText="登录后留下菜品反馈，这里会显示账号内的汇总和最近记录。" />
        <ProfileTagGroup title={T.commonPantry} items={pantryNames} emptyText="在库存页加入家里常备食材。" />
        <ProfileTagGroup title={T.favoriteMenus} items={favoriteMenus.map((item) => item.title)} emptyText="收藏整份菜单后会显示在这里。" onClear={() => setFavoriteMenus([])} />
      </div>
    </section>
  );
}

function CookingModeModal({ recipe, stepIndex, setStepIndex, onClose, onFinish }) {
  if (!recipe) return null;
  const steps = cleanRecipeSteps(recipe.steps);
  const safeSteps = steps.length ? steps : ["\u6309\u98df\u6750\u51c6\u5907\u3001\u52a0\u70ed\u3001\u8c03\u5473\u548c\u88c5\u76d8\u7684\u987a\u5e8f\u5b8c\u6210\u8fd9\u9053\u83dc\u3002"];
  const current = Math.max(0, Math.min(stepIndex, safeSteps.length - 1));
  const progress = Math.round(((current + 1) / safeSteps.length) * 100);

  return (
    <div className="modal-backdrop">
      <section className="modal-panel cooking-panel">
        <div className="modal-header">
          <div>
            <p className="eyebrow">{T.cookingMode}</p>
            <h2><ChefHat size={22} /> {recipe.name}</h2>
          </div>
          <button onClick={onClose}>{T.close}</button>
        </div>
        <div className="recipe-metrics">
          <IconBadge icon={Clock3}>{recipe.meta?.cook_time_minutes || 25} {T.minutes}</IconBadge>
          <IconBadge icon={Star}>{T.difficulty} {stars(recipe.meta?.difficulty)}</IconBadge>
          <IconBadge icon={Sparkles}>{current + 1}/{safeSteps.length}</IconBadge>
        </div>
        <div className="cooking-progress"><span style={{ width: `${progress}%` }} /></div>
        <div className="cooking-step">
          <span>第 {current + 1} 步</span>
          <p>{safeSteps[current]}</p>
        </div>
        <div className="cooking-ingredients">
          {Object.entries(recipe.ingredients || {}).slice(0, 12).map(([name, qty]) => <span key={name}>{name} {qty}</span>)}
        </div>
        <div className="step-controls">
          <button disabled={current === 0} onClick={() => setStepIndex(current - 1)}><ChevronLeft size={16} /> {T.prevStep}</button>
          {current < safeSteps.length - 1 ? (
            <button className="primary-action" onClick={() => setStepIndex(current + 1)}>{T.nextStep} <ChevronRight size={16} /></button>
          ) : (
            <button className="primary-action" onClick={onFinish}><CheckCircle2 size={16} /> {T.finishCooking}</button>
          )}
        </div>
      </section>
    </div>
  );
}

function ChatPanel({ messages, input, setInput, onSend, loading, modelUsage }) {
  return (
    <section className="panel chat-panel">
      <div className="panel-header">
        <div>
          <p className="eyebrow">通义千问助手</p>
          <h2><MessageCircle size={21} /> {T.chatTitle}</h2>
        </div>
        <span className={loading ? "status busy" : "status"}>{loading ? T.thinking : T.online}</span>
      </div>

      <div className="messages">
        {messages.map((msg, index) => (
          <div className={`message ${msg.role}`} key={`${msg.role}-${index}`}>
            <span>{msg.role === "user" ? T.you : "Agent"}</span>
            <p>{msg.content}</p>
          </div>
        ))}
      </div>
      {modelUsage?.calls > 0 ? (
        <p className="muted model-usage-note">
          本次聊天：{modelUsage.calls} 次模型请求，{modelUsage.total_tokens} token
          （{modelUsage.source === "provider" ? "服务商用量" : "估算用量"} / 预算 {modelUsage.budget_tokens}）
          {Number.isFinite(modelUsage.estimated_cost_usd)
            ? modelUsage.estimated_cost_usd > 0 && modelUsage.estimated_cost_usd < 0.000001
              ? " / 费用低于 $0.000001"
              : ` / 约 $${modelUsage.estimated_cost_usd.toFixed(6)}`
            : ""}
          {modelUsage.budget_exceeded ? "，已停止后续模型调用" : ""}
        </p>
      ) : null}

      <div className="quick-prompts">
        {quickPrompts.map((prompt) => (
          <button key={prompt} type="button" onClick={() => setInput(prompt)} disabled={loading}>
            {prompt}
          </button>
        ))}
      </div>

      <form className="composer" onSubmit={(event) => { event.preventDefault(); onSend(); }}>
        <input value={input} onChange={(event) => setInput(event.target.value)} placeholder="也可以直接说：一荤两素，预算150，生成" />
        <button disabled={loading || !input.trim()} type="submit" title={T.send}>
          <Send size={18} />
          {T.send}
        </button>
      </form>
    </section>
  );
}

function ShoppingList({ shopping, checkedItems, setCheckedItems }) {
  const [collapsed, setCollapsed] = useState([]);
  const [hideDone, setHideDone] = useState(false);
  const [editableItems, setEditableItems] = useState({});
  const [manualItem, setManualItem] = useState({ name: "", qty: "" });
  const sourceItems = useMemo(() => Object.fromEntries(shoppingItems(shopping)), [shopping]);
  useEffect(() => {
    setEditableItems(sourceItems);
  }, [sourceItems]);
  const items = Object.entries(editableItems).slice(0, 40);
  const categories = shopping?.categories || {};
  const grouped = Object.keys(categories).length
    ? Object.entries(categories).map(([category, names]) => [
        category,
        names.filter((name) => editableItems[name] != null).map((name) => [name, editableItems[name] || "\u9002\u91cf/\u6309\u9700"]),
      ])
    : [["\u5176\u4ed6", items]];
  const categorizedNames = new Set(Object.values(categories).flat());
  const manualGroup = Object.keys(categories).length
    ? [["\u624b\u52a8\u6e05\u5355", items.filter(([name]) => !categorizedNames.has(name))]]
    : [];
  const finalGroups = [...grouped, ...manualGroup].filter(([, categoryItems]) => categoryItems.length);

  function updateShoppingQty(name, qty) {
    setEditableItems((prev) => ({ ...prev, [name]: qty }));
  }

  function deleteShoppingItem(name) {
    setEditableItems((prev) => {
      const next = { ...prev };
      delete next[name];
      return next;
    });
    setCheckedItems((prev) => prev.filter((item) => item !== name));
  }

  function addManualShoppingItem() {
    const name = manualItem.name.trim();
    if (!name) return;
    setEditableItems((prev) => ({ ...prev, [name]: manualItem.qty.trim() || "\u9002\u91cf" }));
    setManualItem({ name: "", qty: "" });
  }

  if (!items.length && !manualItem.name) return (
    <div className="shopping-groups">
      <p className="muted">{T.shoppingEmpty}</p>
      <div className="shopping-edit-row">
        <input value={manualItem.name} onChange={(e) => setManualItem((prev) => ({ ...prev, name: e.target.value }))} placeholder={T.itemName} />
        <input value={manualItem.qty} onChange={(e) => setManualItem((prev) => ({ ...prev, qty: e.target.value }))} placeholder={T.quantity} />
        <button onClick={addManualShoppingItem}><Plus size={15} /> {T.addShoppingItem}</button>
      </div>
    </div>
  );
  return (
    <div className="shopping-groups">
      <div className="shopping-edit-row">
        <button className={hideDone ? "tool-chip active" : "tool-chip"} onClick={() => setHideDone((value) => !value)}>
          {T.hideDone}
        </button>
        <input value={manualItem.name} onChange={(e) => setManualItem((prev) => ({ ...prev, name: e.target.value }))} placeholder={T.itemName} />
        <input value={manualItem.qty} onChange={(e) => setManualItem((prev) => ({ ...prev, qty: e.target.value }))} placeholder={T.quantity} />
        <button onClick={addManualShoppingItem}><Plus size={15} /> {T.addShoppingItem}</button>
      </div>
      {finalGroups.map(([category, categoryItems]) => {
        const visibleItems = hideDone ? categoryItems.filter(([name]) => !checkedItems.includes(name)) : categoryItems;
        const isCollapsed = collapsed.includes(category);
        if (!visibleItems.length && hideDone) return null;
        return (
          <section className="shopping-category" key={category}>
            <button className="category-header" onClick={() => toggleStoredItem(collapsed, setCollapsed, category)}>
              <span>{displayCategoryName(category)}</span>
              <em>{visibleItems.length}</em>
            </button>
            {!isCollapsed ? (
              <ul className="shopping-list checkable">
                {visibleItems.map(([name, qty]) => {
                  const checked = checkedItems.includes(name);
                  return (
                    <li className={checked ? "checked" : ""} key={name}>
                      <label>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleStoredItem(checkedItems, setCheckedItems, name)}
                        />
                        <span>{name}</span>
                      </label>
                      <input className="shopping-qty-input" value={qty} onChange={(e) => updateShoppingQty(name, e.target.value)} />
                      <button className="shopping-delete" onClick={() => deleteShoppingItem(name)} title={T.remove}><Trash2 size={14} /></button>
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </section>
        );
      })}
    </div>
  );
}

function MenuHistory({ history, onRestore, onInspect }) {
  return (
    <section className="panel compact">
      <div className="panel-header tight">
        <div>
          <p className="eyebrow">历史记录</p>
          <h2><Clock3 size={21} /> {T.menuHistory}</h2>
        </div>
      </div>
      {history.length ? (
        <div className="history-list">
          {history.slice(0, 6).map((item) => (
            <button key={item.id} onClick={() => onInspect(item)}>
              <span>{item.title}</span>
              <em>{item.createdAt}</em>
              <strong>{T.viewDetail}</strong>
            </button>
          ))}
        </div>
      ) : (
        <p className="muted">{T.noHistory}</p>
      )}
    </section>
  );
}

function FavoriteMenuList({ favorites, onRestore, onInspect }) {
  return (
    <section className="panel compact">
      <div className="panel-header tight">
        <div>
          <p className="eyebrow">收藏菜单</p>
          <h2><Heart size={21} /> {T.favoriteMenus}</h2>
        </div>
      </div>
      {favorites.length ? (
        <div className="history-list">
          {favorites.slice(0, 6).map((item) => (
            <button key={item.id} onClick={() => onInspect(item)}>
              <span>{item.title}</span>
              <em>{item.createdAt}</em>
              <strong>{T.viewDetail}</strong>
            </button>
          ))}
        </div>
      ) : (
        <p className="muted">{T.noFavoriteMenus}</p>
      )}
    </section>
  );
}

function SidePanel({ artifacts, checkedItems, setCheckedItems, menuHistory, favoriteMenus, recentEaten, onRestoreHistory, onInspectHistory, onFavoriteMenu }) {
  const prefs = artifacts.prefs || {};
  return (
    <aside className="side-stack">
      <section className="panel compact">
        <p className="eyebrow">{T.preference}</p>
        <div className="export-actions">
          <button onClick={() => downloadText("meal_plan.md", artifacts.mealPlanMarkdown || "")}><Download size={15} /> {T.exportMenu}</button>
          <button onClick={() => downloadText("shopping_list.json", JSON.stringify(artifacts.shoppingList || {}, null, 2), "application/json;charset=utf-8")}><Download size={15} /> {T.exportShopping}</button>
          <button onClick={() => downloadText("shopping_memo.txt", shoppingMemoText(artifacts.shoppingList))}><Download size={15} /> {T.exportMemo}</button>
          <button onClick={onFavoriteMenu}><Heart size={15} /> {T.favoriteMenu}</button>
        </div>
        <div className="stats-grid">
          <Stat icon={ChefHat} label={T.people} value={prefs.people || "-"} />
          <Stat icon={ListChecks} label={T.days} value={prefs.days || "-"} />
          <Stat icon={ShoppingBag} label={T.budget} value={prefs.budget ? `¥${prefs.budget}` : "-"} />
          <Stat icon={Sparkles} label={T.cuisine} value={prefs.cuisine || "-"} />
          <Stat icon={Utensils} label={T.dishCount} value={prefs.dish_count ? `${prefs.dish_count}\u9053` : "-"} />
          <Stat icon={Leaf} label="荤素" value={prefs.meat_count != null || prefs.vegetable_count != null ? `${prefs.meat_count ?? "-"}荤${prefs.vegetable_count ?? "-"}素` : "-"} />
        </div>
      </section>

      <section className="panel compact">
        <div className="panel-header tight">
          <div>
            <p className="eyebrow">购物清单</p>
            <h2><ShoppingBag size={21} /> {T.allShopping}</h2>
          </div>
        </div>
        <ShoppingList shopping={artifacts.shoppingList} checkedItems={checkedItems} setCheckedItems={setCheckedItems} />
      </section>

      {recentEaten.length ? (
        <section className="panel compact">
          <p className="eyebrow">{T.recentEaten}</p>
          <div className="selected-tags">
            {recentEaten.slice(0, 10).map((name) => <button key={name}>{name}</button>)}
          </div>
        </section>
      ) : null}

      <MenuHistory history={menuHistory} onRestore={onRestoreHistory} onInspect={onInspectHistory} />
      <FavoriteMenuList favorites={favoriteMenus} onRestore={onRestoreHistory} onInspect={onInspectHistory} />
    </aside>
  );
}

function MiniProgramView({
  artifacts,
  loading,
  onGenerate,
  onFavoriteMenu,
  menuHistory,
  favoriteMenus,
  onInspectHistory,
  onRestoreHistory,
  checkedItems,
  setCheckedItems,
  setActiveView,
}) {
  const prefs = artifacts.prefs || {};
  return (
    <section className="mini-shell">
      <div className="mini-hero">
        <p className="eyebrow">小程序视图</p>
        <h2>{T.appTitle}</h2>
        <p>{prefs.people ? `${prefs.people}\u4eba · ${prefs.days || 1}\u5929 · ${prefs.cuisine || T.home}` : T.noMenuHint}</p>
        <div className="mini-actions">
          <button className="primary-action" onClick={onGenerate} disabled={loading}>
            <Sparkles size={17} />
            {loading ? T.generating : T.generate}
          </button>
          <button className="select-action" onClick={onFavoriteMenu}>
            <Heart size={16} />
            {T.favoriteMenu}
          </button>
        </div>
      </div>

      <div className="mini-grid">
        <section className="mini-card">
          <div className="mini-card-head">
            <span>{T.currentMenu}</span>
            <button onClick={() => setActiveView("plan")}>{T.view}</button>
          </div>
          <CompactDishList menu={artifacts.menu} />
        </section>

        <section className="mini-card">
          <div className="mini-card-head">
            <span>{T.expiringTitle}</span>
            <button onClick={() => setActiveView("pantry")}>{T.view}</button>
          </div>
          <div className="expiring-items mini-expiring">
            {(artifacts.expiringPantry || []).slice(0, 5).map((item) => (
              <span className={item.status === "expired" ? "expired" : ""} key={`${item.name}-${item.expiry_date}`}>
                {item.name}
                <em>{item.days_left < 0 ? T.expired : `${item.days_left}\u5929`}</em>
              </span>
            ))}
            {!(artifacts.expiringPantry || []).length ? <p className="muted">{T.pantryHint}</p> : null}
          </div>
        </section>

        <section className="mini-card">
          <div className="mini-card-head">
            <span>{T.allShopping}</span>
            <button onClick={() => setActiveView("plan")}>{T.view}</button>
          </div>
          <ShoppingList shopping={artifacts.shoppingList} checkedItems={checkedItems} setCheckedItems={setCheckedItems} />
        </section>

        <section className="mini-card">
          <div className="mini-card-head">
            <span>{T.menuHistory}</span>
            <button onClick={() => setActiveView("plan")}>{T.view}</button>
          </div>
          <div className="history-list mini-history">
            {[...favoriteMenus.slice(0, 2), ...menuHistory.slice(0, 3)].map((item) => (
              <button key={`mini-${item.id}`} onClick={() => onInspectHistory(item)}>
                <span>{item.title}</span>
                <em>{item.createdAt}</em>
                <strong>{T.viewDetail}</strong>
              </button>
            ))}
            {!favoriteMenus.length && !menuHistory.length ? <p className="muted">{T.noHistory}</p> : null}
          </div>
        </section>
      </div>
    </section>
  );
}

function AuthPage({ onAuthenticated }) {
  const [mode, setMode] = useState("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const response = await fetch(`${API_BASE}/api/auth/${mode}`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "登录失败");
      onAuthenticated(result.user);
    } catch (err) {
      setError(err.message || "无法连接服务");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="auth-shell">
      <form className="auth-panel" onSubmit={submit}>
        <p className="eyebrow">个人厨房</p>
        <h1>{mode === "login" ? "欢迎回来" : "创建你的账号"}</h1>
        <p>登录后保存你的口味画像、库存和菜单记录</p>
        {mode === "register" ? <p className="privacy-copy">只需要邮箱和密码。不会要求手机号、生日或真实姓名；昵称和头像可在进入后再设置，也可以跳过。</p> : null}
        <label className="field"><span>邮箱</span><input type="email" required autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} /></label>
        <label className="field"><span>密码</span><input type="password" required minLength={10} autoComplete={mode === "login" ? "current-password" : "new-password"} value={password} onChange={(event) => setPassword(event.target.value)} /><small>至少 10 位</small></label>
        {error ? <p className="auth-error">{error}</p> : null}
        <button className="primary-action" type="submit" disabled={busy}>{busy ? "请稍候…" : mode === "login" ? "登录" : "注册并登录"}</button>
        <button className="auth-mode" type="button" onClick={() => { setMode(mode === "login" ? "register" : "login"); setError(""); }}>{mode === "login" ? "还没有账号？立即注册" : "已有账号？返回登录"}</button>
      </form>
    </main>
  );
}

function ProfileSetup({ initial = {}, onDone }) {
  const [name, setName] = useState(initial.display_name || "");
  const [avatar, setAvatar] = useState(initial.avatar || "🍳");
  const avatars = ["🍳", "🥬", "🍅", "🥕", "🍜", "🍚"];
  return (
    <main className="auth-shell">
      <section className="auth-panel">
        <p className="eyebrow">首次使用 · 可跳过</p>
        <h1>给厨房助手一个称呼</h1>
        <p>昵称和图标只用于你的账户显示，不需要上传真实照片。</p>
        <label className="field"><span>昵称（选填）</span><input maxLength={32} value={name} onChange={(event) => setName(event.target.value)} placeholder="例如：小林的厨房" /></label>
        <div className="field"><span>选择一个头像图标</span><div className="avatar-options">{avatars.map((item) => <button type="button" key={item} aria-label={`选择头像${item}`} className={avatar === item ? "selected" : ""} onClick={() => setAvatar(item)}>{item}</button>)}</div></div>
        <div className="privacy-notice"><strong>你的数据与隐私</strong><p>画像、库存和菜单记录保存在本应用所在的服务器，可随时导出或删除。使用在线 AI 助手时，你发送的对话内容会传给配置的模型服务处理；不要在对话中输入密码、住址等敏感信息。</p></div>
        <button className="primary-action" onClick={() => onDone({ ...initial, display_name: name.trim(), avatar, onboarding_complete: true })}>保存并进入</button>
        <button className="auth-mode" onClick={() => onDone({ ...initial, onboarding_complete: true })}>暂时跳过</button>
      </section>
    </main>
  );
}

function App() {
  const [authUser, setAuthUser] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [profileLoaded, setProfileLoaded] = useState(false);
  const [profileOwnerId, setProfileOwnerId] = useState(null);
  const [profileLoadError, setProfileLoadError] = useState("");
  const [profileReloadKey, setProfileReloadKey] = useState(0);
  const [accountProfile, setAccountProfile] = useState({});
  const [activeView, setActiveView] = useState("mini");
  const [form, setForm] = useState(initialPrefs);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [artifacts, setArtifacts] = useState({});
  const [recommendationId, setRecommendationId] = useState(null);
  const [recipes, setRecipes] = useState([]);
  const [selectedNames, setSelectedNames] = useState([]);
  const [selectedShopping, setSelectedShopping] = useState({});
  const [activeRecipeName, setActiveRecipeName] = useState("");
  const [pantryItems, setPantryItems] = useState([]);
  const [pantryForm, setPantryForm] = useState({ name: "", quantity: 1, unit: "\u4efd", category: "\u5176\u4ed6", expiry_date: "" });
  const [customRecipeForm, setCustomRecipeForm] = useState({ name: "", ingredientsText: "", stepsText: "", cook_time_minutes: 25, difficulty: 2, base_servings: "" });
  const [notice, setNotice] = useState(null);
  const [consumeDraft, setConsumeDraft] = useState(null);
  const [detailItem, setDetailItem] = useState(null);
  const [cookingRecipe, setCookingRecipe] = useState(null);
  const [cookingStepIndex, setCookingStepIndex] = useState(0);
  const [menuHistory, setMenuHistory] = useStoredJson("mealPlanner.menuHistory", []);
  const [favoriteMenus, setFavoriteMenus] = useStoredJson("mealPlanner.favoriteMenus", []);
  const [tasteProfile, setTasteProfile] = useStoredJson("mealPlanner.tasteProfile", initialTasteProfile);
  const [recentEaten, setRecentEaten] = useStoredJson("mealPlanner.recentEaten", []);
  const [feedbackAvoidRecipes, setFeedbackAvoidRecipes] = useStoredJson("mealPlanner.feedbackAvoidRecipes", []);
  const [dishFeedback, setDishFeedback] = useStoredJson("mealPlanner.dishFeedback", []);
  const [checkedShoppingItems, setCheckedShoppingItems] = useStoredList("mealPlanner.checkedShoppingItems");
  const [fixedDishKeys, toggleFixedDish, setFixedDishKeys] = useStoredList("mealPlanner.fixedDishKeys");
  const [favoriteRecipes, toggleFavoriteRecipe, setFavoriteRecipes] = useStoredList("mealPlanner.favoriteRecipes");
  const [blacklistedRecipes, toggleBlacklistedRecipe, setBlacklistedRecipes] = useStoredList("mealPlanner.blacklistedRecipes");
  const [messages, setMessages] = useState([
    {
      role: "agent",
      content: "\u4f60\u597d\uff0c\u6211\u53ef\u4ee5\u5e2e\u4f60\u89c4\u5212\u83dc\u5355\u3001\u67e5\u770b\u505a\u6cd5\u3001\u751f\u6210\u8d2d\u7269\u6e05\u5355\u3002\u4f60\u53ef\u4ee5\u586b\u8868\u751f\u6210\uff0c\u4e5f\u53ef\u4ee5\u76f4\u63a5\u548c\u6211\u8bf4\u9700\u6c42\u3002",
    },
  ]);

  function clearLocalAccountState() {
    Object.keys(localStorage)
      .filter((key) => key.startsWith("mealPlanner.") && key !== "mealPlanner.legacyProfileImported")
      .forEach((key) => localStorage.removeItem(key));
    setAccountProfile({});
    setActiveView("mini");
    setForm(initialPrefs);
    setInput("");
    setLoading(false);
    setArtifacts({});
    setRecommendationId(null);
    setRecipes([]);
    setSelectedNames([]);
    setSelectedShopping({});
    setActiveRecipeName("");
    setPantryItems([]);
    setPantryForm({ name: "", quantity: 1, unit: "\u4efd", category: "\u5176\u4ed6", expiry_date: "" });
    setCustomRecipeForm({ name: "", ingredientsText: "", stepsText: "", cook_time_minutes: 25, difficulty: 2, base_servings: "" });
    setNotice(null);
    setDetailItem(null);
    setCookingRecipe(null);
    setCookingStepIndex(0);
    setMenuHistory([]);
    setFavoriteMenus([]);
    setTasteProfile(initialTasteProfile);
    setRecentEaten([]);
    setFeedbackAvoidRecipes([]);
    setDishFeedback([]);
    setCheckedShoppingItems([]);
    setFixedDishKeys([]);
    setFavoriteRecipes([]);
    setBlacklistedRecipes([]);
    setMessages([{
      role: "agent",
      content: "\u4f60\u597d\uff0c\u6211\u53ef\u4ee5\u5e2e\u4f60\u89c4\u5212\u83dc\u5355\u3001\u67e5\u770b\u505a\u6cd5\u3001\u751f\u6210\u8d2d\u7269\u6e05\u5355\u3002\u4f60\u53ef\u4ee5\u586b\u8868\u751f\u6210\uff0c\u4e5f\u53ef\u4ee5\u76f4\u63a5\u548c\u6211\u8bf4\u9700\u6c42\u3002",
    }]);
  }

  useEffect(() => {
    fetch(`${API_BASE}/api/auth/me`, { credentials: "include" })
      .then((res) => res.ok ? res.json() : null)
      .then((data) => { setAuthUser(data?.user || null); setAuthLoading(false); })
      .catch(() => setAuthLoading(false));
  }, []);

  useEffect(() => {
    const userId = authUser?.id;
    if (userId == null) {
      setProfileLoaded(false);
      setProfileOwnerId(null);
      setProfileLoadError("");
      return undefined;
    }
    let active = true;
    setProfileLoaded(false);
    setProfileOwnerId(null);
    setProfileLoadError("");

    fetch(`${API_BASE}/api/profile`, { credentials: "include" })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((data) => {
        if (!active) return;
        const profile = data?.profile || {};
        const legacyImported = localStorage.getItem("mealPlanner.legacyProfileImported") === "1";
        const accountState = resolveAccountProfile(profile, legacyImported, initialTasteProfile);
        if (accountState) {
          setAccountProfile(accountState.account);
          setTasteProfile(accountState.tasteProfile);
          setFavoriteRecipes(accountState.favoriteRecipes);
          setBlacklistedRecipes(accountState.blacklistedRecipes);
          setRecentEaten(accountState.recentEaten);
          setFeedbackAvoidRecipes(accountState.feedbackAvoidRecipes);
          setDishFeedback(accountState.dishFeedback);
          setMenuHistory(accountState.menuHistory);
          setFavoriteMenus(accountState.favoriteMenus);
        }
        localStorage.setItem("mealPlanner.legacyProfileImported", "1");
        setProfileOwnerId(userId);
        setProfileLoaded(true);
      })
      .catch(() => {
        if (active) setProfileLoadError("\u4e2a\u4eba\u8d44\u6599\u52a0\u8f7d\u5931\u8d25\uff0c\u8bf7\u68c0\u67e5\u7f51\u7edc\u540e\u91cd\u8bd5\u3002");
      });
    apiFetch(`${API_BASE}/api/menu/history`)
      .then((res) => res.ok ? res.json() : null)
      .then((data) => {
        if (!active || !data?.items?.length) return;
        setMenuHistory(data.items.map((item) => ({
          id: `server-${item.id}`,
          title: item.title,
          createdAt: new Date(item.created_at).toLocaleString(),
          artifacts: item.menu,
        })));
      })
      .catch(() => {});
    fetch(`${API_BASE}/api/state`, { credentials: "include" })
      .then((res) => res.json())
      .then((data) => {
        if (!active) return;
        setArtifacts(data.artifacts || {});
        setRecipes(data.recipes || []);
        setPantryItems(data.artifacts?.pantry || []);
      })
      .catch(() => {
        if (active) setNotice({ type: "error", message: "\u540e\u7aef\u672a\u8fde\u63a5\uff0c\u8bf7\u5148\u542f\u52a8 FastAPI \u670d\u52a1\u3002" });
      });
    return () => { active = false; };
  }, [authUser?.id, profileReloadKey]);

  useEffect(() => {
    if (!authUser || !profileLoaded || profileOwnerId !== authUser.id) return;
    apiFetch(`${API_BASE}/api/profile`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ profile: { tasteProfile, favoriteRecipes, blacklistedRecipes, recentEaten, feedbackAvoidRecipes, dishFeedback, menuHistory, favoriteMenus, account: accountProfile } }),
    }).catch(() => {});
  }, [authUser, profileLoaded, profileOwnerId, tasteProfile, favoriteRecipes, blacklistedRecipes, recentEaten, feedbackAvoidRecipes, dishFeedback, menuHistory, favoriteMenus, accountProfile]);

  useEffect(() => {
    if (!selectedNames.length) {
      setSelectedShopping({});
      return;
    }
    apiFetch(`${API_BASE}/api/recipes/shopping`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ names: selectedNames }),
    })
      .then((res) => res.json())
      .then((data) => setSelectedShopping(data.items || {}))
      .catch(() => setNotice({ type: "error", message: "\u83dc\u54c1\u8d2d\u7269\u6e05\u5355\u83b7\u53d6\u5931\u8d25\u3002" }));
  }, [selectedNames]);

  async function readJsonResponse(res) {
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    return res.json();
  }

  async function logout() {
    try {
      const response = await apiFetch(`${API_BASE}/api/auth/logout`, { method: "POST" });
      if (!response.ok) throw new Error("\u9000\u51fa\u5931\u8d25\uff0c\u8bf7\u91cd\u8bd5\u3002");
      clearLocalAccountState();
      setProfileLoaded(false);
      setProfileOwnerId(null);
      setAuthUser(null);
    } catch (error) {
      setNotice({ type: "error", message: error.message || "\u9000\u51fa\u5931\u8d25\u3002" });
    }
  }

  async function deleteAccount() {
    if (!window.confirm("\u786e\u5b9a\u6c38\u4e45\u5220\u9664\u8d26\u53f7\u3001\u753b\u50cf\u3001\u5e93\u5b58\u548c\u670d\u52a1\u5668\u4e0a\u7684\u83dc\u5355\u8bb0\u5f55\u5417\uff1f\u6b64\u64cd\u4f5c\u65e0\u6cd5\u64a4\u9500\u3002")) return;
    try {
      const response = await apiFetch(`${API_BASE}/api/account`, { method: "DELETE" });
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(data.detail || "\u5220\u9664\u8d26\u53f7\u5931\u8d25\u3002");
      }
      clearLocalAccountState();
      setProfileLoaded(false);
      setProfileOwnerId(null);
      setAuthUser(null);
    } catch (error) {
      setNotice({ type: "error", message: error.message || "\u5220\u9664\u8d26\u53f7\u5931\u8d25\u3002" });
    }
  }

  if (authLoading) return <main className="auth-shell"><p>正在确认登录状态…</p></main>;
  if (!authUser) return <AuthPage onAuthenticated={setAuthUser} />;
  if (!profileLoaded || profileOwnerId !== authUser.id) {
    return (
      <main className="auth-shell">
        <p>{profileLoadError || "正在加载你的个人资料…"}</p>
        {profileLoadError ? <button className="primary-action" onClick={() => setProfileReloadKey((value) => value + 1)}>重试</button> : null}
      </main>
    );
  }
  if (profileLoaded && !accountProfile.onboarding_complete) return <ProfileSetup initial={accountProfile} onDone={setAccountProfile} />;

  function makeMenuRecord(nextArtifacts, idPrefix = "history") {
    if (!nextArtifacts?.menu?.length) return;
    const prefs = nextArtifacts.prefs || {};
    const title = `${prefs.days || 1}\u5929\u83dc\u5355 · ${prefs.people || "-"}\u4eba · ${new Date().toLocaleString()}`;
    return {
      id: `${idPrefix}-${Date.now()}`,
      title,
      createdAt: new Date().toLocaleString(),
      artifacts: {
        mealPlanMarkdown: nextArtifacts.mealPlanMarkdown,
        shoppingList: nextArtifacts.shoppingList,
        optimizedShoppingList: nextArtifacts.optimizedShoppingList,
        nutritionReportMarkdown: nextArtifacts.nutritionReportMarkdown,
        qualityReport: nextArtifacts.qualityReport,
        prefs: nextArtifacts.prefs,
        menu: nextArtifacts.menu,
        pantry: nextArtifacts.pantry,
        expiringPantry: nextArtifacts.expiringPantry,
      },
    };
  }

  function saveMenuHistory(nextArtifacts) {
    const record = makeMenuRecord(nextArtifacts);
    if (!record) return;
    setMenuHistory((prev) => [record, ...prev.filter((item) => item.id !== record.id)].slice(0, 8));
  }

  function restoreMenuHistory(item) {
    setRecommendationId(/^server-\d+$/.test(item.id) ? Number(item.id.slice(7)) : null);
    setArtifacts(item.artifacts || {});
    setPantryItems(item.artifacts?.pantry || pantryItems);
    setCheckedShoppingItems([]);
    setActiveView("plan");
    setDetailItem(null);
    setNotice({ type: "success", message: "\u5df2\u6062\u590d\u5386\u53f2\u83dc\u5355\u3002" });
  }

  function favoriteCurrentMenu() {
    const record = makeMenuRecord(artifacts, "favorite");
    if (!record) {
      setNotice({ type: "error", message: "\u8fd8\u6ca1\u6709\u53ef\u6536\u85cf\u7684\u83dc\u5355\u3002" });
      return;
    }
    setFavoriteMenus((prev) => [record, ...prev].slice(0, 12));
    setNotice({ type: "success", message: "\u5df2\u6536\u85cf\u8fd9\u4efd\u83dc\u5355\u3002" });
  }

  function applyTasteProfileToForm() {
    setForm((prev) => ({
      ...prev,
      people: Number(tasteProfile.household_size) || prev.people,
      budget: tasteProfile.usual_budget === "" ? prev.budget : Number(tasteProfile.usual_budget) || prev.budget,
      cuisine: tasteProfile.common_cuisine || prev.cuisine,
      avoid: tasteProfile.disliked_ingredients || prev.avoid,
      dish_count: Number(tasteProfile.dish_count) || prev.dish_count,
      meat_count: Number(tasteProfile.meat_count) || 0,
      vegetable_count: Number(tasteProfile.vegetable_count) || 0,
      dinner_style: tasteProfile.weekday_dinner || prev.dinner_style,
      lunch_style: tasteProfile.preferred_time || prev.lunch_style,
    }));
    setNotice({ type: "success", message: `${T.profileSaved}，已应用到菜单表单。` });
    setActiveView("plan");
  }

  function markEaten(name, position = null) {
    setRecentEaten((prev) => [name, ...prev.filter((item) => item !== name)].slice(0, 30));
    setNotice({ type: "success", message: `\u5df2\u8bb0\u5f55\u300c${name}\u300d\uff0c\u4e0b\u6b21\u4f1a\u51cf\u5c11\u91cd\u590d\u63a8\u8350\u3002` });
    apiFetch(`${API_BASE}/api/recipes/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ recipe_name: name, feedback_type: "ate",
        ...(recommendationId && position ? { history_id: recommendationId, ...position } : {}) }),
    }).then((response) => {
      if (!response.ok) throw new Error("feedback sync failed");
    }).catch(() => {
      setNotice({ type: "error", message: "\u672c\u5730\u5df2\u8bb0\u5f55\uff0c\u4f46\u672a\u80fd\u540c\u6b65\u5230\u8d26\u53f7\u3002\u4e0b\u6b21\u751f\u6210\u65f6\u8bf7\u91cd\u8bd5\u3002" });
    });
  }

  function feedbackAvoid(name) {
    setFeedbackAvoidRecipes((prev) => [name, ...prev.filter((item) => item !== name)].slice(0, 30));
    setNotice({ type: "success", message: `\u5df2\u8bb0\u4f4f\u300c${name}\u300d\u592a\u9ebb\u70e6/\u4e0d\u60f3\u5403\uff0c\u4e0b\u6b21\u4f1a\u907f\u5f00\u3002` });
  }

  function recordDishFeedback(name, type) {
    setDishFeedback((prev) => [{ name, type, createdAt: new Date().toLocaleString() }, ...prev].slice(0, 80));
    apiFetch(`${API_BASE}/api/recipes/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ recipe_name: name, feedback_type: type }),
    }).catch(() => {});
    if (type === "like") {
      if (!favoriteRecipes.includes(name)) toggleFavoriteRecipe(name);
      setNotice({ type: "success", message: `\u5df2\u8bb0\u5f55\u559c\u6b22\u300c${name}\u300d\uff0c\u540e\u7eed\u4f1a\u66f4\u504f\u5411\u63a8\u8350\u3002` });
      return;
    }
    setFeedbackAvoidRecipes((prev) => [name, ...prev.filter((item) => item !== name)].slice(0, 30));
    const label = type === "expensive" ? T.tooExpensive : type === "spicy" ? T.tooSpicy : T.tooTrouble;
    setNotice({ type: "success", message: `\u5df2\u8bb0\u5f55\u300c${name}\u300d${label}\uff0c\u4e0b\u6b21\u4f1a\u5c11\u63a8\u3002` });
  }

  function startCooking(recipe) {
    setCookingRecipe(recipe);
    setCookingStepIndex(0);
  }

  async function saveCustomRecipe() {
    const payload = {
      name: customRecipeForm.name.trim(),
      ingredients: parseIngredientLines(customRecipeForm.ingredientsText),
      steps: customRecipeForm.stepsText.split(/\n+/).map((step) => step.trim()).filter(Boolean),
      cook_time_minutes: Number(customRecipeForm.cook_time_minutes) || 25,
      difficulty: Number(customRecipeForm.difficulty) || 2,
      base_servings: customRecipeForm.base_servings ? Number(customRecipeForm.base_servings) : null,
      score: 4.3,
      tags: ["custom"],
    };
    if (!payload.name || !Object.keys(payload.ingredients).length) {
      setNotice({ type: "error", message: "\u8bf7\u81f3\u5c11\u586b\u5199\u83dc\u540d\u548c\u98df\u6750\u3002" });
      return;
    }
    try {
      const res = await apiFetch(`${API_BASE}/api/recipes/custom`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await readJsonResponse(res);
      if (!data.ok) {
        throw new Error(data.message || "\u4fdd\u5b58\u5931\u8d25");
      }
      setRecipes(data.recipes || recipes);
      setActiveRecipeName(payload.name);
      setCustomRecipeForm({ name: "", ingredientsText: "", stepsText: "", cook_time_minutes: 25, difficulty: 2, base_servings: "" });
      setNotice({ type: "success", message: "\u81ea\u5b9a\u4e49\u83dc\u8c31\u5df2\u52a0\u5165\u83dc\u54c1\u5e93\u3002" });
    } catch (error) {
      setNotice({ type: "error", message: `\u4fdd\u5b58\u83dc\u8c31\u5931\u8d25\uff1a${error.message}` });
    }
  }

  async function saveRecipeServings(name, servings) {
    try {
      const response = await apiFetch(`${API_BASE}/api/recipes/servings`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, servings }),
      });
      const data = await readJsonResponse(response);
      setRecipes(data.recipes);
      setNotice({ type: "success", message: "个人菜谱份量已保存。" });
    } catch (error) {
      setNotice({ type: "error", message: `保存份量失败：${error.message}` });
    }
  }

  function consumeMeal(meal) {
    const ingredients = mealIngredients(meal);
    if (!ingredients.length) {
      setNotice({ type: "error", message: "\u8fd9\u9910\u6ca1\u6709\u53ef\u6263\u51cf\u7684\u98df\u6750\u3002" });
      return;
    }
    const rows = pantryItems.filter((item) => ingredients.includes(item.name))
      .map((item) => ({ name: item.name, unit: item.unit, available: item.quantity, quantity: "" }));
    setConsumeDraft({ meal, rows });
  }

  async function confirmConsume() {
    if (!consumeDraft) return;
    const ingredients = consumeDraft.rows.filter((row) => Number(row.quantity) > 0)
      .map((row) => ({ name: row.name, unit: row.unit, quantity: Number(row.quantity) }));
    if (ingredients.some((row) => row.quantity > consumeDraft.rows.find((item) => item.name === row.name).available)) {
      setNotice({ type: "error", message: "消耗量不能超过当前库存。" });
      return;
    }
    try {
      const res = await apiFetch(`${API_BASE}/api/pantry/consume`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ingredients }),
      });
      const data = await readJsonResponse(res);
      setPantryItems(data.items || []);
      setArtifacts(data.artifacts || artifacts);
      const consumed = data.consumed || [];
      Object.values(consumeDraft.meal?.parts || {}).filter(Boolean).forEach((dish) => markEaten(dish.name));
      setConsumeDraft(null);
      setNotice({
        type: "success",
        message: consumed.length ? `${T.consumeDone}\uff1a${consumed.join("\u3001")}` : "\u5df2\u8bb0\u5f55\u8fd9\u9910\uff0c\u5e93\u5b58\u4e2d\u6ca1\u6709\u627e\u5230\u5339\u914d\u98df\u6750\u3002",
      });
    } catch (error) {
      setNotice({ type: "error", message: `\u6263\u51cf\u5e93\u5b58\u5931\u8d25\uff1a${error.message}` });
    }
  }

  async function onGenerate() {
    setLoading(true);
    const profileAvoid = splitChineseList(tasteProfile.disliked_ingredients);
    const formAvoid = splitChineseList(form.avoid);
    const payload = {
      ...form,
      people: Number(form.people || tasteProfile.household_size) || 2,
      days: Number(form.days) || 1,
      budget: form.budget === "" ? Number(tasteProfile.usual_budget) || null : Number(form.budget),
      cuisine: form.cuisine || tasteProfile.common_cuisine || T.home,
      dish_count: form.dish_count === "" ? Number(tasteProfile.dish_count) || null : Number(form.dish_count),
      meat_count: form.meat_count === "" ? Number(tasteProfile.meat_count) || null : Number(form.meat_count),
      vegetable_count: form.vegetable_count === "" ? Number(tasteProfile.vegetable_count) || null : Number(form.vegetable_count),
      dinner_style: form.dinner_style || tasteProfile.weekday_dinner,
      lunch_style: form.lunch_style || tasteProfile.preferred_time,
      avoid: [...new Set([...formAvoid, ...profileAvoid])],
      blacklist: blacklistedRecipes,
      favorites: favoriteRecipes,
      recent_recipes: recentEaten,
      feedback_avoid_recipes: feedbackAvoidRecipes,
      clear_inventory_mode: !!form.clear_inventory_mode,
      today_status: form.today_status || initialPrefs.today_status,
    };
    try {
      const res = await apiFetch(`${API_BASE}/api/generate`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await readJsonResponse(res);
      setRecommendationId(data.history_id || null);
      setArtifacts(data.artifacts || {});
      setRecipes(data.recipes || recipes);
      setPantryItems(data.artifacts?.pantry || pantryItems);
      saveMenuHistory(data.artifacts || {});
      setCheckedShoppingItems([]);
      setFixedDishKeys([]);
      setNotice({ type: "success", message: "\u83dc\u5355\u5df2\u751f\u6210\u5e76\u4fdd\u5b58\u5230\u5386\u53f2\u3002" });
      setMessages((prev) => [...prev, { role: "agent", content: "\u8868\u5355\u83dc\u5355\u5df2\u7ecf\u751f\u6210\uff0c\u53ef\u4ee5\u76f4\u63a5\u67e5\u770b\u3001\u6362\u83dc\u6216\u8fdb\u5165\u83dc\u54c1\u9875\u770b\u505a\u6cd5\u3002" }]);
    } catch (error) {
      setNotice({ type: "error", message: `\u751f\u6210\u83dc\u5355\u5931\u8d25\uff1a${error.message}` });
    } finally {
      setLoading(false);
    }
  }

  async function onReplace(day, mealType, partType, constraint = null) {
    setLoading(true);
    try {
      const res = await apiFetch(`${API_BASE}/api/menu/replace`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ day, meal_type: mealType, part_type: partType, constraint }),
      });
      const data = await readJsonResponse(res);
      setRecommendationId(null);
      setArtifacts(data.artifacts || {});
      setRecipes(data.recipes || recipes);
      setPantryItems(data.artifacts?.pantry || pantryItems);
      setMessages((prev) => [...prev, { role: "agent", content: data.reply || "\u5df2\u6362\u83dc\u5e76\u66f4\u65b0\u8d2d\u7269\u6e05\u5355\u3002" }]);
    } catch (error) {
      setNotice({ type: "error", message: `\u6362\u83dc\u5931\u8d25\uff1a${error.message}` });
    } finally {
      setLoading(false);
    }
  }

  async function onRemove(day, mealType, partType) {
    setLoading(true);
    try {
      const res = await apiFetch(`${API_BASE}/api/menu/remove`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ day, meal_type: mealType, part_type: partType }),
      });
      const data = await readJsonResponse(res);
      setRecommendationId(null);
      setArtifacts(data.artifacts || {});
      setRecipes(data.recipes || recipes);
      setPantryItems(data.artifacts?.pantry || pantryItems);
      setMessages((prev) => [...prev, { role: "agent", content: data.reply || "\u5df2\u5220\u9664\u5e76\u66f4\u65b0\u8d2d\u7269\u6e05\u5355\u3002" }]);
    } catch (error) {
      setNotice({ type: "error", message: `\u5220\u9664\u83dc\u54c1\u5931\u8d25\uff1a${error.message}` });
    } finally {
      setLoading(false);
    }
  }

  async function onRerollMeal(day, mealType) {
    setLoading(true);
    try {
      const res = await apiFetch(`${API_BASE}/api/menu/reroll-meal`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ day, meal_type: mealType, fixed_keys: fixedDishKeys }),
      });
      const data = await readJsonResponse(res);
      setRecommendationId(null);
      setArtifacts(data.artifacts || {});
      setRecipes(data.recipes || recipes);
      setPantryItems(data.artifacts?.pantry || pantryItems);
      setMessages((prev) => [...prev, { role: "agent", content: data.reply || "\u5df2\u91cd\u6392\u8fd9\u9910\u3002" }]);
    } catch (error) {
      setNotice({ type: "error", message: `\u91cd\u6392\u8fd9\u9910\u5931\u8d25\uff1a${error.message}` });
    } finally {
      setLoading(false);
    }
  }

  async function onRerollDay(day) {
    setLoading(true);
    try {
      const res = await apiFetch(`${API_BASE}/api/menu/reroll-day`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ day, fixed_keys: fixedDishKeys }),
      });
      const data = await readJsonResponse(res);
      setRecommendationId(null);
      setArtifacts(data.artifacts || {});
      setRecipes(data.recipes || recipes);
      setPantryItems(data.artifacts?.pantry || pantryItems);
      setMessages((prev) => [...prev, { role: "agent", content: data.reply || "\u5df2\u91cd\u6392\u8fd9\u5929\u3002" }]);
    } catch (error) {
      setNotice({ type: "error", message: `\u91cd\u6392\u8fd9\u5929\u5931\u8d25\uff1a${error.message}` });
    } finally {
      setLoading(false);
    }
  }

  async function onAddPantry() {
    const name = pantryForm.name.trim();
    if (!name) return;
    try {
      const res = await apiFetch(`${API_BASE}/api/pantry`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...pantryForm,
          name,
          quantity: Number(pantryForm.quantity) || 1,
        }),
      });
      const data = await readJsonResponse(res);
      setPantryItems(data.items || []);
      setArtifacts(data.artifacts || artifacts);
      setPantryForm((prev) => ({ ...prev, name: "", quantity: 1, expiry_date: "" }));
      setNotice({ type: "success", message: "\u5e93\u5b58\u5df2\u66f4\u65b0\u3002" });
    } catch (error) {
      setNotice({ type: "error", message: `\u6dfb\u52a0\u5e93\u5b58\u5931\u8d25\uff1a${error.message}` });
    }
  }

  async function onDeletePantry(name) {
    try {
      const res = await apiFetch(`${API_BASE}/api/pantry/delete`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name }),
      });
      const data = await readJsonResponse(res);
      setPantryItems(data.items || []);
      setArtifacts(data.artifacts || artifacts);
      setNotice({ type: "success", message: "\u5df2\u5220\u9664\u5e93\u5b58\u98df\u6750\u3002" });
    } catch (error) {
      setNotice({ type: "error", message: `\u5220\u9664\u5e93\u5b58\u5931\u8d25\uff1a${error.message}` });
    }
  }

  function inspectRecipe(name) {
    setActiveRecipeName(name);
    setActiveView("recipes");
  }

  async function onSend() {
    const message = input.trim();
    if (!message) return;
    setInput("");
    setMessages((prev) => [...prev, { role: "user", content: message }]);
    setLoading(true);
    try {
      const res = await apiFetch(`${API_BASE}/api/chat`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message }),
      });
      const data = await readJsonResponse(res);
      setMessages((prev) => [...prev, { role: "agent", content: data.reply || "\u5df2\u5904\u7406\u3002" }]);
      setArtifacts(data.artifacts || {});
      if (data.artifacts?.menu?.length) {
        saveMenuHistory(data.artifacts);
      }
    } catch (error) {
      const message = `\u540e\u7aef\u8bf7\u6c42\u5931\u8d25\uff1a${error.message}`;
      setNotice({ type: "error", message });
      setMessages((prev) => [...prev, { role: "agent", content: message }]);
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="app-shell">
      {consumeDraft && (
        <dialog open className="consume-dialog" aria-label="确认本餐库存消耗">
          <h2>确认本餐库存消耗</h2>
          <p>填写实际使用量，留空的食材不会扣减。</p>
          {consumeDraft.rows.length === 0 && <p>没有找到同名库存，可直接记录这餐。</p>}
          {consumeDraft.rows.map((row, index) => (
            <label className="consume-row" key={row.name}>
              <span>{row.name}（库存 {row.available}{row.unit}）</span>
              <input type="number" min="0" max={row.available} step="any" value={row.quantity}
                onChange={(e) => setConsumeDraft((draft) => ({ ...draft, rows: draft.rows.map((item, i) => i === index ? { ...item, quantity: e.target.value } : item) }))} />
            </label>
          ))}
          <div className="consume-actions">
            <button onClick={() => setConsumeDraft(null)}>取消</button>
            <button className="primary-action" onClick={confirmConsume}>确认记录</button>
          </div>
        </dialog>
      )}
      <header className="topbar">
        <div>
          <p className="eyebrow">本地智能菜单助手</p>
          <h1>{T.appTitle}</h1>
        </div>
        <div className="top-actions">
          <span className="account-avatar">{accountProfile.avatar || "🍳"}</span>
          <span className="signed-in-user">{accountProfile.display_name || authUser.email}</span>
          <button className="home-action" title="修改密码并使其他设备退出" onClick={async () => { const current_password = window.prompt("请输入当前密码"); if (!current_password) return; const new_password = window.prompt("请输入至少10位的新密码"); if (!new_password) return; const response = await apiFetch(`${API_BASE}/api/auth/change-password`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current_password, new_password }) }); const data = await response.json(); setNotice({ type: response.ok ? "success" : "error", message: response.ok ? "密码已修改，其他设备已退出登录。" : (data.detail || "修改密码失败") }); }}>修改密码</button>
          <button className="home-action" title="导出我的数据" onClick={async () => { const res = await apiFetch(`${API_BASE}/api/account/export`); const data = await res.json(); downloadText("我的菜单助手数据.json", JSON.stringify(data, null, 2), "application/json;charset=utf-8"); }}>导出数据</button>
          <button className="home-action" title="永久删除账号和相关数据" onClick={deleteAccount}>删除账号</button>
          <button className="home-action" onClick={logout}>退出</button>
          {activeView !== "mini" ? (
            <button className="home-action" onClick={() => setActiveView("mini")}><Home size={16} /> {T.backHome}</button>
          ) : null}
          <IconBadge icon={Sparkles}>React + Vite</IconBadge>
          <IconBadge icon={ChefHat}>FastAPI</IconBadge>
        </div>
      </header>

      <NoticeBar notice={notice} onClose={() => setNotice(null)} />

      <nav className="view-tabs">
        <button className={activeView === "mini" ? "active" : ""} onClick={() => setActiveView("mini")}><Sparkles size={17} /> {T.mini}</button>
        <button className={activeView === "plan" ? "active" : ""} onClick={() => setActiveView("plan")}><ListChecks size={17} /> {T.plan}</button>
        <button className={activeView === "calendar" ? "active" : ""} onClick={() => setActiveView("calendar")}><CalendarDays size={17} /> {T.calendar}</button>
        <button className={activeView === "recipes" ? "active" : ""} onClick={() => setActiveView("recipes")}><BookOpen size={17} /> {T.recipes}</button>
        <button className={activeView === "pantry" ? "active" : ""} onClick={() => setActiveView("pantry")}><PackagePlus size={17} /> {T.pantry}</button>
        <button className={activeView === "profile" ? "active" : ""} onClick={() => setActiveView("profile")}><User size={17} /> {T.profile}</button>
        <button className={activeView === "chat" ? "active" : ""} onClick={() => setActiveView("chat")}><MessageCircle size={17} /> {T.assistant}</button>
      </nav>

      {activeView === "mini" && (
        <MiniProgramView
          artifacts={artifacts}
          loading={loading}
          onGenerate={onGenerate}
          onFavoriteMenu={favoriteCurrentMenu}
          menuHistory={menuHistory}
          favoriteMenus={favoriteMenus}
          onInspectHistory={setDetailItem}
          onRestoreHistory={restoreMenuHistory}
          checkedItems={checkedShoppingItems}
          setCheckedItems={setCheckedShoppingItems}
          setActiveView={setActiveView}
        />
      )}

      {activeView === "plan" && (
        <div className="planning-page">
          <ExpiringPantryAlert items={artifacts.expiringPantry} onGenerate={onGenerate} loading={loading} />
          <PlanningForm
            form={form}
            setForm={setForm}
            onGenerate={onGenerate}
            loading={loading}
            blacklistedCount={blacklistedRecipes.length}
            favoriteCount={favoriteRecipes.length}
          />
          <div className="workspace">
            <MealPlanView
              artifacts={artifacts}
              onInspect={inspectRecipe}
              onReplace={onReplace}
              onRemove={onRemove}
              onRerollMeal={onRerollMeal}
              onRerollDay={onRerollDay}
              onMarkEaten={markEaten}
              onFeedbackAvoid={feedbackAvoid}
              onConsumeMeal={consumeMeal}
              fixedDishKeys={fixedDishKeys}
              onToggleFixed={toggleFixedDish}
            />
            <SidePanel
              artifacts={artifacts}
              checkedItems={checkedShoppingItems}
              setCheckedItems={setCheckedShoppingItems}
              menuHistory={menuHistory}
              favoriteMenus={favoriteMenus}
              recentEaten={recentEaten}
              onRestoreHistory={restoreMenuHistory}
              onInspectHistory={setDetailItem}
              onFavoriteMenu={favoriteCurrentMenu}
            />
          </div>
        </div>
      )}

      {activeView === "calendar" && (
        <CalendarView
          menu={artifacts.menu}
          onInspect={inspectRecipe}
          onGenerate={onGenerate}
          loading={loading}
        />
      )}

      {activeView === "recipes" && (
        <RecipeBrowser
          recipes={recipes}
          selectedNames={selectedNames}
          setSelectedNames={setSelectedNames}
          shopping={selectedShopping}
          expiringPantry={artifacts.expiringPantry}
          activeRecipeName={activeRecipeName}
          setActiveRecipeName={setActiveRecipeName}
          favoriteRecipes={favoriteRecipes}
          onToggleFavorite={toggleFavoriteRecipe}
          blacklistedRecipes={blacklistedRecipes}
          onToggleBlacklist={toggleBlacklistedRecipe}
          checkedItems={checkedShoppingItems}
          setCheckedItems={setCheckedShoppingItems}
          onStartCooking={startCooking}
          customRecipeForm={customRecipeForm}
          setCustomRecipeForm={setCustomRecipeForm}
          onSaveCustomRecipe={saveCustomRecipe}
          onSaveServings={saveRecipeServings}
          onDishFeedback={recordDishFeedback}
        />
      )}

      {activeView === "pantry" && (
        <PantryPage
          pantryItems={pantryItems}
          pantryForm={pantryForm}
          setPantryForm={setPantryForm}
          onAddPantry={onAddPantry}
          onDeletePantry={onDeletePantry}
        />
      )}

      {activeView === "profile" && (
        <>
        <ProfilePage
          form={form}
          tasteProfile={tasteProfile}
          setTasteProfile={setTasteProfile}
          onApplyProfile={applyTasteProfileToForm}
          pantryItems={pantryItems}
          recentEaten={recentEaten}
          setRecentEaten={setRecentEaten}
          feedbackAvoidRecipes={feedbackAvoidRecipes}
          setFeedbackAvoidRecipes={setFeedbackAvoidRecipes}
          favoriteRecipes={favoriteRecipes}
          setFavoriteRecipes={setFavoriteRecipes}
          blacklistedRecipes={blacklistedRecipes}
          setBlacklistedRecipes={setBlacklistedRecipes}
          favoriteMenus={favoriteMenus}
          setFavoriteMenus={setFavoriteMenus}
          dishFeedback={dishFeedback}
          setDishFeedback={setDishFeedback}
          authUser={authUser}
        />
        <ModelSettings />
        </>
      )}

      {activeView === "chat" && (
        <ChatPanel messages={messages} input={input} setInput={setInput} onSend={onSend} loading={loading} modelUsage={artifacts.modelUsage} />
      )}

      <MenuDetailModal item={detailItem} onClose={() => setDetailItem(null)} onRestore={restoreMenuHistory} />
      <CookingModeModal
        recipe={cookingRecipe}
        stepIndex={cookingStepIndex}
        setStepIndex={setCookingStepIndex}
        onClose={() => setCookingRecipe(null)}
        onFinish={() => {
          if (cookingRecipe?.name) markEaten(cookingRecipe.name);
          setCookingRecipe(null);
        }}
      />
    </main>
  );
}

createRoot(document.getElementById("root")).render(<App />);
