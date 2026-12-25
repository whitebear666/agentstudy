from skills.budget_enforcer import BudgetEnforcerSkill


def test_budget_suggestion_uses_quantity_adjusted_replacement_price():
    enforcer = BudgetEnforcerSkill()

    over, over_amount, suggestions = enforcer.check_budget(
        {"牛肉": 33.0},
        budget=25.0,
        replacement_prices={"牛肉": 10.8},
    )

    assert over is True
    assert over_amount == 8.0
    assert len(suggestions) == 1
    assert suggestions[0].suggested_item == "鸡肉"
    assert suggestions[0].suggested_price == 10.8
    assert suggestions[0].savings == 22.2


def test_budget_suggestion_omitted_when_replacement_is_not_cheaper():
    enforcer = BudgetEnforcerSkill()

    over, _, suggestions = enforcer.check_budget(
        {"牛肉": 12.0}, budget=10.0, replacement_prices={"牛肉": 14.0}
    )

    assert over is True
    assert suggestions == []


def test_optimized_shopping_analysis_reuses_the_recipe_quantity():
    enforcer = BudgetEnforcerSkill()
    optimized = {
        "肉蛋奶": [{
            "name": "牛肉", "estimated_price": 33.0, "qty": "300", "unit": "g",
        }],
    }
    measured = []

    def estimate(name, quantity, unit):
        measured.append((name, quantity, unit))
        return 10.8

    over, _, suggestions = enforcer.analyze_optimized_shopping(optimized, 25, estimate)

    assert over is True
    assert measured == [("鸡肉", 300.0, "g")]
    assert suggestions[0].savings == 22.2
