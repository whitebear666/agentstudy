import pytest

from eval.compare_legacy_baseline import compare
from eval.run_eval import cases_digest


def test_legacy_comparison_checks_original_content_and_seed():
    prefix = b"cases:\n  - id: one\n"
    content = prefix + b"  - id: context-cold-weather\n"
    baseline = {"seed": 42, "cases_sha256": cases_digest(prefix),
                "results": [{"id": "one"}],
                "metrics": {"x": {"numerator": 0, "denominator": 1, "rate": 0}}}
    current = {"seed": 42, "cases_sha256": cases_digest(content),
               "results": [{"id": "one", "counts": {"x": [1, 1]}}]}
    assert "1/1" in compare(baseline, current, content.replace(b"\n", b"\r\n"))
    with pytest.raises(ValueError):
        compare(baseline, current, content.replace(b"one", b"two"))
    with pytest.raises(ValueError):
        compare(baseline, {**current, "seed": 43}, content)
