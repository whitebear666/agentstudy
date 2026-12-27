"""购物清单优化模块。

作用：
    将平铺的食材清单按类别整理，补充数量、单位、价格和统计信息，并
    渲染 Markdown 购物清单。

关联模块：
    skills/price_fetcher.py 提供价格估算。
    agent_controller.py 调用本模块生成优化版购物清单。
    agent.py 生成原始 shopping dict。
"""

# skills/shopping_list_optimizer.py
from __future__ import annotations

from datetime import datetime
import re
from typing import Dict, List, Optional, Tuple, Callable
from collections import defaultdict

from skills.price_fetcher import PriceFetcher, PriceInfo
from skills.ingredient_normalizer import normalize_shopping


class ShoppingListOptimizer:
    """
    购物清单优化器：将平铺的食材清单分类、量化、估价。
    支持实时价格获取（API/爬虫/用户输入/默认值）
    """

    CATEGORY_MAP = {
        "蔬菜": ("白菜", "菠菜", "生菜", "青菜", "菜", "瓜", "茄", "椒", "土豆", "萝卜", "胡萝卜", "洋葱", "番茄", "西红柿", "蘑菇", "香菇", "木耳", "玉米", "葱", "姜", "蒜", "香菜"),
        "肉蛋奶": ("肉", "鸡", "鸭", "牛", "羊", "猪", "鱼", "虾", "蟹", "蛋", "奶", "豆腐", "豆浆"),
        "主食": ("米", "面", "粉", "粥", "馒头", "面包", "燕麦", "饼"),
        "调料": ("盐", "糖", "油", "酱", "醋", "料酒", "蚝油", "胡椒", "淀粉", "香料", "孜然"),
        "水果": ("苹果", "香蕉", "梨", "橙", "橘", "葡萄", "草莓", "蓝莓", "水果", "柠檬", "桃", "西瓜"),
    }
    PIECE_WEIGHT_G = {
        "西红柿": 150, "番茄": 150, "黄瓜": 200, "土豆": 150,
        "胡萝卜": 100, "洋葱": 150, "青椒": 100, "鸡蛋": 50,
    }

    def __init__(self, price_fetcher: Optional[PriceFetcher] = None):
        self.price_fetcher = price_fetcher or PriceFetcher()
        self.user_price_callback: Optional[Callable] = None

    def set_user_price_callback(self, callback: Callable[[str], Optional[float]]):
        """设置用户价格输入回调函数"""
        self.user_price_callback = callback

    def _get_category(self, ingredient: str) -> str:
        """按关键词分类；不确定的食材保留在“其他”中，不丢失清单行。"""
        for category, keywords in self.CATEGORY_MAP.items():
            if any(keyword in ingredient for keyword in keywords):
                return category
        return "其他"

    def _parse_quantity(self, ingredient: str, qty_str: str) -> Tuple[float, str]:
        """
        解析数量字符串，返回 (数值, 单位)
        不在这里计算价格，价格由 price_fetcher 单独获取
        """
        qty_str = qty_str.strip()

        import re
        match = re.match(r'(\d+(?:\.\d+)?)\s*(\D*)', qty_str)
        if match:
            num = float(match.group(1))
            unit = match.group(2).strip() or "份"
            return (num, unit)

        if any(token in qty_str for token in ("少许", "适量", "少量")):
            return (0.1, "份")

        return (1, "份")

    def _estimate_item_price(self, ingredient: str, quantity: float, unit: str, price_info: PriceInfo) -> Tuple[float, str]:
        """将菜谱用量换算到参考价单位；无法换算时明确标记粗略估算。"""
        price_unit = price_info.unit.strip()
        unit_aliases = {"克": "g", "千克": "kg", "公斤": "kg", "斤": "斤", "两": "两"}
        quantity_unit = unit_aliases.get(unit, unit)
        price_unit = unit_aliases.get(price_unit, price_unit)

        grams_per_unit = {"g": 1, "kg": 1000, "斤": 500, "两": 50}
        if price_unit in grams_per_unit and quantity_unit in grams_per_unit:
            if price_unit == quantity_unit:
                return price_info.price * quantity, f"按{price_unit}计价"
            amount = quantity * grams_per_unit[quantity_unit] / grams_per_unit[price_unit]
            return price_info.price * amount, f"按{price_unit}价换算{quantity_unit}"

        if price_unit == "斤":
            if quantity_unit in {"个", "只", "根"}:
                weight = next(
                    (grams for name, grams in self.PIECE_WEIGHT_G.items() if name in ingredient),
                    None,
                )
                if weight is None:
                    return price_info.price * quantity, "单件重量未知，按参考价粗略估算"
                return price_info.price * quantity * weight / 500, f"按每{quantity_unit}约{weight}克换算"
            return price_info.price * quantity, "按参考价单位粗略估算"

        if price_unit == "份" and quantity_unit in {"g", "kg", "斤", "两"}:
            return price_info.price, "缺少重量单价，按一份模拟参考价估算"
        if quantity_unit == "份":
            return price_info.price * quantity, "按参考价单位粗略估算"
        if quantity_unit == price_unit:
            return price_info.price * quantity, f"按{price_unit}计价"
        return price_info.price * quantity, "单位不匹配，按参考价单位粗略估算"

    def estimate_cost(self, ingredient: str, quantity: float, unit: str) -> float:
        """按菜谱中的相同用量估算一种替代食材的价格。"""
        price_info = self.price_fetcher.get_price(ingredient)
        amount, _ = self._estimate_item_price(ingredient, quantity, unit, price_info)
        return round(amount, 2)

    def optimize(
            self,
            shopping_dict: Dict[str, str],
            budget: Optional[float] = None,
            force_refresh_price: bool = False
    ) -> Dict:
        """
        优化购物清单

        参数:
            shopping_dict: {"食材名": "数量", ...}
            budget: 用户预算（可选）
            force_refresh_price: 是否强制刷新价格（忽略缓存）

        返回:
            结构化的购物清单
        """
        # 分类统计
        categorized: Dict[str, List[Dict]] = defaultdict(list)
        category_totals: Dict[str, float] = defaultdict(float)
        total_price = 0.0
        known_subtotal = 0.0
        unknown_items = 0

        # 批量获取价格
        shopping_dict = normalize_shopping(shopping_dict)
        ingredients = list(shopping_dict.keys())
        price_infos = self.price_fetcher.get_prices_batch(
            ingredients,
            user_callback=self.user_price_callback,
            force_refresh=force_refresh_price
        )

        for ingredient, qty_str in shopping_dict.items():
            category = self._get_category(ingredient)
            num, unit = self._parse_quantity(ingredient, qty_str)

            # 获取价格信息
            price_info = price_infos.get(ingredient)
            if price_info:
                unit_price = price_info.price
                source = price_info.source
                store = price_info.store
                item_price, estimate_note = self._estimate_item_price(
                    ingredient, num, unit, price_info
                )
            else:
                unit_price = 5.0
                source = "unknown"
                store = "未知"
                item_price = unit_price * num
                estimate_note = "缺少价格数据，按默认参考价估算"

            explicit_quantity = bool(re.fullmatch(r"\s*\d+(?:\.\d+)?\s*[^\d+；]+\s*", qty_str))
            known_price = bool(price_info and source != "unknown" and
                               (source != "mock" or ingredient in self.price_fetcher.MOCK_PRICES))
            convertible = "粗略" not in estimate_note and "不匹配" not in estimate_note and "缺少" not in estimate_note
            price_complete = explicit_quantity and known_price and convertible
            if price_complete:
                known_subtotal += item_price
            else:
                unknown_items += 1

            categorized[category].append({
                "name": ingredient,
                "qty": f"{num:.0f}" if num == int(num) else f"{num:.1f}",
                "unit": unit,
                "unit_price": round(unit_price, 2),
                "estimated_price": round(item_price, 2),
                "price_source": source,
                "store": store,
                "estimate_note": estimate_note,
                "price_complete": price_complete,
            })
            total_price += item_price
            category_totals[category] += item_price

        # 构建结果
        result = dict(categorized)

        # 添加统计信息
        total_items = sum(len(items) for items in categorized.values())
        result["统计"] = dict(
            总项目数=total_items,
            预估总价=round(total_price, 2),
            已知小计=round(known_subtotal, 2),
            未知项目数=unknown_items,
            估价完整=bool(ingredients) and unknown_items == 0,
            分类小计={category: round(amount, 2) for category, amount in category_totals.items()},
            价格更新时间=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

        if budget is not None:
            result["统计"]["预算"] = budget
            result["统计"]["剩余"] = round(budget - total_price, 2)
            result["统计"]["是否超支"] = (True if known_subtotal > budget else
                False if ingredients and unknown_items == 0 else None)

        # 确保分类顺序固定
        ordered_result = {}
        for cat in ["蔬菜", "肉蛋奶", "主食", "调料", "水果", "其他"]:
            if cat in result:
                ordered_result[cat] = result[cat]
        ordered_result["统计"] = result["统计"]

        return ordered_result

    def to_markdown(self, optimized: Dict) -> str:
        """将优化后的购物清单转换为 Markdown 格式"""
        lines = ["# 🛒 购物清单\n"]

        for category, items in optimized.items():
            if category == "统计" or category == "预算报告":
                continue
            if not items:
                continue

            lines.append(f"## {category}\n")
            lines.append("| 食材 | 数量 | 单价(元/基准单位) | 预估价格 | 估算方式 |")
            lines.append("|------|------|------------------|----------|----------|")
            for item in items:
                lines.append(
                    f"| {item['name']} | {item['qty']}{item['unit']} | "
                    f"¥{item['unit_price']} | ¥{item['estimated_price']} | {item.get('estimate_note', '参考估算')} |"
                )
            lines.append("")

        # 统计信息
        stats = optimized.get("统计", {})
        lines.append("## 📊 统计信息\n")
        lines.append(f"- 总项目数：{stats.get('总项目数', 0)}")
        lines.append(f"- 预估总价：¥{stats.get('预估总价', 0)}")
        if not stats.get("估价完整", False):
            lines.append(f"- 估价数据不足：{stats.get('未知项目数', 0)} 项；已知小计 ¥{stats.get('已知小计', 0)}，总价含粗略估算")
        lines.append(f"- 价格更新时间：{stats.get('价格更新时间', '未知')}")

        if '预算' in stats:
            lines.append(f"- 预算：¥{stats['预算']}")
            if stats.get("估价完整", False):
                lines.append(f"- 预算剩余：¥{stats['剩余']}")
            elif stats.get("是否超支") is None:
                lines.append("- 无法判断是否在预算内")
            if stats.get('是否超支'):
                lines.append("- ⚠️ 预算超支！可以考虑替换掉一些高价食材")

        # 如果有预算报告，添加进去
        if "预算报告" in optimized:
            lines.append("\n" + optimized["预算报告"])

        lines.append("\n---\n")
        lines.append("**说明**：价格为模拟参考价，实际购买请以当地市场为准。")

        return "\n".join(lines)
