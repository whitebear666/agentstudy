from eval.compare_context import measure


def test_context_comparison_runs_actual_planner_reproducibly():
    first = measure(42)
    assert first == measure(42)
    assert set(first["contexts"]) == {"normal", "cold", "hot"}
    assert all(r["dish_count"] > 0 for r in first["contexts"].values())
    assert first["contexts"]["cold"]["changed_names"] > 0
    assert first["contexts"]["hot"]["changed_names"] > 0
    assert first["contexts"]["cold"]["warm_count"] > first["contexts"]["normal"]["warm_count"]
    assert first["contexts"]["hot"]["light_count"] > first["contexts"]["normal"]["light_count"]
