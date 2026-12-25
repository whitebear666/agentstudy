import pytest

from eval.compare_orchestrators import compare


def test_comparison_excludes_fallback_and_rejects_mismatched_cases():
    row = {"id": "one", "proposal_status": "applied", "seconds": 1, "tokens": 10, "counts": {"x": [1, 2]}}
    manual = {"mode": "manual-model", "seed": 42, "cases_sha256": "abc", "selected_case_ids": ["one"], "results": [row],
              "planning_start": "2026-12-21", "catalog_sha256": "def",
              "model_identity": {"provider": "test", "model": "test-model"}}
    graph = {**manual, "mode": "graph-model", "results": [{**row, "proposal_status": "fallback"}]}
    assert compare(manual, graph)["paired_applied"] == []
    assert compare(manual, graph)["excluded"][0]["id"] == "one"
    graph["results"] = [row]
    assert compare(manual, graph)["paired_applied"][0]["metrics"]["x"]["rate_delta"] == 0
    with pytest.raises(ValueError):
        compare(manual, {**graph, "seed": 1})
    with pytest.raises(ValueError):
        compare(manual, {**graph, "results": []})
    for key in ("planning_start", "catalog_sha256", "model_identity"):
        with pytest.raises(ValueError):
            compare(manual, {**graph, key: None})
