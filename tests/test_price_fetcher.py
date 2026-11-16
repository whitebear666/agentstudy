from __future__ import annotations

import json
from datetime import datetime

from skills.price_fetcher import PriceFetcher


def test_mock_estimates_are_stable_and_replace_old_random_cache(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cache_dir = tmp_path / "data"
    cache_dir.mkdir()
    cache_file = cache_dir / "price_cache.json"
    cache_file.write_text(json.dumps({
        "西红柿": {
            "price": 99.9,
            "unit": "斤",
            "source": "mock",
            "updated_at": datetime.now().isoformat(),
            "store": "模拟价格",
        }
    }), encoding="utf-8")

    first = PriceFetcher().get_price("西红柿")
    second = PriceFetcher().get_price("西红柿")
    refreshed = PriceFetcher().get_price("西红柿", force_refresh=True)

    assert first.price == second.price == refreshed.price == 5.0
    assert first.unit == second.unit == "斤"
    assert first.source == "mock"
