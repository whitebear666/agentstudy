from eval.run_eval import quality_gate_failures


def test_quality_gate_rejects_observed_violations_but_not_unknowns():
    report = {"results": [{"id": "case-a", "requirements": {"budget": "unverified", "days": "pass"},
                           "counts": {"budget_met": [0, 0], "shopping_pollution": [0, 12]}}]}
    assert quality_gate_failures(report) == []
    report["results"][0]["requirements"]["days"] = "fail"
    report["results"][0]["counts"]["shopping_pollution"] = [1, 12]
    assert quality_gate_failures(report) == ["case-a: days", "case-a: shopping_pollution (1/12)"]


def test_quality_gate_checks_fixtures_and_positive_metrics():
    report = {"results": [{"id": "case-b", "fixture_checks": {"clean": False},
                           "counts": {"structure": [1, 2], "breakfast_appropriate": [0, 1]}}]}
    assert quality_gate_failures(report) == ["case-b: clean", "case-b: structure (1/2)",
                                             "case-b: breakfast_appropriate (0/1)"]
