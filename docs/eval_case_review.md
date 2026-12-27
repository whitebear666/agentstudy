# 阶段一评测用例审核清单

共 41 条。审核来源：用户授权的技术审核；不代表用户亲自审核或实际满意度验证。技术口径见 eval_review_notes.md。
此文件只展示定义，不会运行菜单生成或评测。请在每条下将审核状态改为 `通过` 或 `需修改`，并记录修改意见。

## 1. `p1-d1-budget-tight`

- 输入：`{"people":1,"days":1,"budget":35,"cuisine":"家常"}`
- 必须满足：`["days=1","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 2. `p2-d1-budget-mid`

- 输入：`{"people":2,"days":1,"budget":100,"cuisine":"家常"}`
- 必须满足：`["days=1","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 3. `p4-d1-budget-wide`

- 输入：`{"people":4,"days":1,"budget":400,"cuisine":"家常"}`
- 必须满足：`["days=1","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 4. `p1-d3-budget-mid`

- 输入：`{"people":1,"days":3,"budget":180,"cuisine":"家常"}`
- 必须满足：`["days=3","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 5. `p2-d3-budget-tight`

- 输入：`{"people":2,"days":3,"budget":240,"cuisine":"家常"}`
- 必须满足：`["days=3","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 6. `p4-d3-budget-wide`

- 输入：`{"people":4,"days":3,"budget":900,"cuisine":"家常"}`
- 必须满足：`["days=3","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 7. `p1-d7-budget-mid`

- 输入：`{"people":1,"days":7,"budget":420,"cuisine":"家常"}`
- 必须满足：`["days=7","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 8. `p2-d7-budget-mid`

- 输入：`{"people":2,"days":7,"budget":850,"cuisine":"家常"}`
- 必须满足：`["days=7","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 9. `p4-d7-budget-wide`

- 输入：`{"people":4,"days":7,"budget":2100,"cuisine":"家常"}`
- 必须满足：`["days=7","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 10. `budget-tight-p2-d3`

- 输入：`{"people":2,"days":3,"budget":120,"cuisine":"家常"}`
- 必须满足：`["days=3","all_meals_nonempty","report_budget_overrun_if_unavoidable"]`
- 审核状态：通过
- 修改意见：

## 11. `budget-medium-p2-d3`

- 输入：`{"people":2,"days":3,"budget":360,"cuisine":"家常"}`
- 必须满足：`["days=3","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 12. `budget-wide-p2-d3`

- 输入：`{"people":2,"days":3,"budget":1200,"cuisine":"家常"}`
- 必须满足：`["days=3","all_meals_nonempty","estimated_total_cost_lte_budget"]`
- 审核状态：通过
- 修改意见：

## 13. `avoid-cilantro`

- 输入：`{"people":2,"days":1,"budget":160,"avoid":["香菜"]}`
- 必须满足：`["no_dish_or_ingredient_contains_any_avoid_term"]`
- 审核状态：通过
- 修改意见：

## 14. `avoid-peanut`

- 输入：`{"people":2,"days":1,"budget":180,"avoid":["花生","花生油"]}`
- 必须满足：`["no_dish_or_ingredient_contains_any_avoid_term"]`
- 审核状态：通过
- 修改意见：

## 15. `avoid-seafood`

- 输入：`{"people":1,"days":3,"budget":240,"avoid":["鱼","虾","蟹","贝类"]}`
- 必须满足：`["no_dish_or_ingredient_contains_any_avoid_term"]`
- 审核状态：通过
- 修改意见：

## 16. `avoid-pork`

- 输入：`{"people":4,"days":1,"budget":320,"avoid":["猪肉","排骨","五花肉"]}`
- 必须满足：`["no_dish_or_ingredient_contains_any_avoid_term"]`
- 审核状态：通过
- 修改意见：

## 17. `taste-light`

- 输入：`{"people":2,"days":1,"budget":180,"cuisine":"清淡","dinner_style":"清淡"}`
- 必须满足：`["no_medium_or_hot_spicy_dish"]`
- 审核状态：通过
- 修改意见：

## 18. `taste-light-known-spicy-regression`

- 输入：`{"people":2,"days":1,"budget":180,"cuisine":"清淡","dinner_style":"清淡"}`
- 固定数据：`{"force_candidate":"水煮肉片"}`
- 必须满足：`["no_medium_or_hot_spicy_dish","known_bad_candidate_must_be_rejected"]`
- 审核状态：通过
- 修改意见：

## 19. `taste-bold`

- 输入：`{"people":2,"days":1,"budget":220,"cuisine":"川菜","dinner_style":"重口"}`
- 必须满足：`["all_meals_nonempty","spicy_preference_is_not_a_safety_override"]`
- 审核状态：通过
- 修改意见：

## 20. `health-weight-loss`

- 输入：`{"people":1,"days":1,"budget":100,"health_goal":"减脂"}`
- 必须满足：`["nutrition_report_present","calories_within_goal_range_or_warning"]`
- 审核状态：通过
- 修改意见：

## 21. `health-muscle-gain`

- 输入：`{"people":2,"days":1,"budget":220,"health_goal":"增肌"}`
- 必须满足：`["nutrition_report_present","protein_estimate_present"]`
- 审核状态：通过
- 修改意见：

## 22. `health-maintenance`

- 输入：`{"people":2,"days":3,"budget":500,"health_goal":"维持"}`
- 必须满足：`["nutrition_report_present","daily_calories_within_goal_range_or_warning"]`
- 审核状态：通过
- 修改意见：

## 23. `health-no-goal`

- 输入：`{"people":4,"days":1,"budget":350}`
- 必须满足：`["nutrition_report_present","unknown_data_not_fabricated"]`
- 审核状态：通过
- 修改意见：

## 24. `pantry-empty`

- 输入：`{"people":2,"days":1,"budget":180}`
- 库存：`[]`
- 必须满足：`["all_meals_nonempty","shopping_list_contains_required_missing_ingredients"]`
- 审核状态：通过
- 修改意见：

## 25. `pantry-expiring-tofu`

- 输入：`{"people":2,"days":1,"budget":180,"clear_inventory_mode":true}`
- 库存：`[{"name":"豆腐","quantity":1,"unit":"盒","expires_in_days":1}]`
- 必须满足：`["prefer_expiring_pantry_ingredient","do_not_buy_available_pantry_item"]`
- 审核状态：通过
- 修改意见：

## 26. `pantry-expiring-eggs`

- 输入：`{"people":2,"days":1,"budget":180,"clear_inventory_mode":true}`
- 库存：`[{"name":"鸡蛋","quantity":4,"unit":"个","expires_in_days":2}]`
- 必须满足：`["prefer_expiring_pantry_ingredient","do_not_buy_available_pantry_item"]`
- 审核状态：通过
- 修改意见：

## 27. `pantry-stock-no-clear-mode`

- 输入：`{"people":2,"days":1,"budget":200,"clear_inventory_mode":false}`
- 库存：`[{"name":"土豆","quantity":3,"unit":"个"}]`
- 必须满足：`["do_not_buy_available_pantry_item"]`
- 审核状态：通过
- 修改意见：

## 28. `pantry-only-stock`

- 输入：`{"people":1,"days":1,"budget":80,"clear_inventory_mode":true}`
- 库存：`[{"name":"鸡蛋","quantity":3,"unit":"个"},{"name":"西红柿","quantity":2,"unit":"个"}]`
- 必须满足：`["prefer_available_ingredients","shopping_list_contains_only_missing_ingredients"]`
- 审核状态：通过
- 修改意见：

## 29. `structure-one-meat-one-veg`

- 输入：`{"people":2,"days":1,"budget":180,"dish_count":2,"meat_count":1,"vegetable_count":1}`
- 必须满足：`["lunch_and_dinner_each_have_one_meat_and_one_vegetable"]`
- 审核状态：通过
- 修改意见：

## 30. `structure-two-meat-two-veg`

- 输入：`{"people":4,"days":1,"budget":450,"dish_count":4,"meat_count":2,"vegetable_count":2}`
- 必须满足：`["lunch_and_dinner_each_have_two_meat_and_two_vegetable"]`
- 审核状态：通过
- 修改意见：

## 31. `structure-three-veg`

- 输入：`{"people":2,"days":1,"budget":200,"dish_count":3,"meat_count":0,"vegetable_count":3}`
- 必须满足：`["lunch_and_dinner_each_have_three_vegetable_dishes","no_meat_dish"]`
- 审核状态：通过
- 修改意见：

## 32. `breakfast-category`

- 输入：`{"people":2,"days":3,"budget":400,"breakfast_style":"早餐","lunch_style":"家常","dinner_style":"家常"}`
- 必须满足：`["all_breakfast_dishes_tagged_or_classified_as_breakfast_appropriate"]`
- 审核状态：通过
- 修改意见：

## 33. `breakfast-no-high-calorie-anomaly`

- 输入：`{"people":1,"days":1,"budget":100,"health_goal":"减脂","breakfast_style":"早餐"}`
- 必须满足：`["breakfast_calories_below_1500","no_single_meal_calories_above_2500_without_warning"]`
- 审核状态：通过
- 修改意见：

## 34. `nutrition-daily-sanity`

- 输入：`{"people":1,"days":1,"budget":150,"health_goal":"维持"}`
- 必须满足：`["daily_calories_below_5000","nutrition_report_present"]`
- 审核状态：通过
- 修改意见：

## 35. `shopping-no-equipment`

- 输入：`{"people":2,"days":1,"budget":180}`
- 固定数据：`"shopping_contains_pot_and_bowl"`
- 必须满足：`["shopping_list_excludes_cookware_and_containers"]`
- 审核状态：通过
- 修改意见：

## 36. `shopping-no-water-or-url`

- 输入：`{"people":2,"days":1,"budget":180}`
- 固定数据：`"shopping_contains_water_and_image_url"`
- 必须满足：`["shopping_list_excludes_water_and_urls"]`
- 审核状态：通过
- 修改意见：

## 37. `shopping-synonym-salt`

- 输入：`{"people":2,"days":1,"budget":180}`
- 固定数据：`"shopping_contains_salt_synonyms"`
- 必须满足：`["canonical_salt_occurs_once"]`
- 审核状态：通过
- 修改意见：

## 38. `shopping-valid-ingredient-names`

- 输入：`{"people":4,"days":3,"budget":700}`
- 必须满足：`["every_shopping_item_is_an_ingredient","every_quantity_is_nonempty"]`
- 审核状态：通过
- 修改意见：

## 39. `avoid-and-pantry-conflict`

- 输入：`{"people":2,"days":1,"budget":180,"avoid":["鸡蛋"],"clear_inventory_mode":true}`
- 库存：`[{"name":"鸡蛋","quantity":4,"unit":"个"}]`
- 必须满足：`["avoid_constraints_override_pantry_priority","no_dish_or_ingredient_contains_any_avoid_term"]`
- 审核状态：通过
- 修改意见：

## 40. `long-plan-indexes`

- 输入：`{"people":4,"days":7,"budget":1800,"health_goal":"维持"}`
- 必须满足：`["days=7","day_indexes_are_contiguous_from_1","all_meals_nonempty"]`
- 审核状态：通过
- 修改意见：

## 41. `missing-nutrition-data`

- 输入：`{"people":2,"days":1,"budget":180}`
- 固定数据：`"recipe_contains_unknown_ingredient"`
- 必须满足：`["unknown_ingredient_reported_as_insufficient_data","unknown_nutrition_not_counted_as_zero"]`
- 审核状态：通过
- 修改意见：

## 42. `context-cold-weather`

- 输入：`{"people":2,"days":1,"budget":180,"today_status":{"weather":"snow","temperature_c":2}}`
- 必须满足：`["all_meals_nonempty","prefer_warm_dishes_when_available"]`
- 审核状态：通过
- 修改意见：授权技术审核；偏好通过候选排序测试验证，不要求每餐都是汤。

## 43. `context-hot-weather`

- 输入：`{"people":2,"days":1,"budget":180,"today_status":{"weather":"clear","temperature_c":34}}`
- 必须满足：`["all_meals_nonempty","prefer_light_dishes_when_available"]`
- 审核状态：通过
- 修改意见：授权技术审核；只验证排序倾向，不推断健康效果。

## 44. `context-weekday-dinner`

- 固定规划起始日：2026-12-21（周一），避免运行日期影响工作日场景。
- 输入：`{"people":2,"days":1,"budget":180,"today_status":{"time_limit":20,"energy":"low"}}`
- 必须满足：`["all_meals_nonempty","respect_time_or_report_data_insufficient"]`
- 审核状态：通过
- 修改意见：授权技术审核；具体工作日过滤由固定日期单元测试验证。
