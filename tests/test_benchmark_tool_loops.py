import pytest

from eval.benchmark_tool_loops import benchmark


def test_tool_loop_benchmark_compares_actual_routes():
    result = benchmark(2)
    assert result["outputs_equal"]
    assert result["fixture_model_calls"] == 3
    assert result["fixture_tokens"] == 150
    assert result["driver_lines"]["manual"] > 0
    assert result["driver_lines"]["graph"] > 0
    assert set(result["median_ms"]) == {"manual", "graph"}


@pytest.mark.parametrize("repeats", [0, 101])
def test_tool_loop_benchmark_bounds(repeats):
    with pytest.raises(ValueError):
        benchmark(repeats)
