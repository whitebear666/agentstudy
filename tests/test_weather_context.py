from skills.weather_context import WeatherLookupError, _describe_weather, get_current_weather
from skills.environment_context import get_mock_environment
from urllib.parse import parse_qs, urlparse


def test_weather_lookup_uses_selected_city_and_returns_non_location_context(monkeypatch):
    urls = []
    responses = [
        {"results": [{"id": 1, "name": "杭州", "admin1": "浙江省", "country": "中国", "latitude": 30.2, "longitude": 120.1}]},
        {"current": {"temperature_2m": 8, "apparent_temperature": 5, "weather_code": 61, "time": "2026-12-22T12:00"}},
    ]

    def fake_get(url):
        urls.append(url)
        return responses.pop(0)

    monkeypatch.setattr("skills.weather_context._get_json", fake_get)
    result = get_current_weather("杭州")
    assert parse_qs(urlparse(urls[0]).query)["name"] == ["杭州"]
    assert "latitude=30.2" in urls[1]
    assert result["category"] == "rain"
    assert result["temperature_c"] == 8
    assert "latitude" not in result and "longitude" not in result


def test_weather_requires_selection_for_multiple_places(monkeypatch):
    import pytest

    places = [{"id": 1, "name": "朝阳", "admin1": "北京", "latitude": 1, "longitude": 2},
              {"id": 2, "name": "朝阳", "admin1": "辽宁", "latitude": 3, "longitude": 4}]
    urls = []

    def fake_get(url):
        urls.append(url)
        if "geocoding" in url:
            return {"results": places}
        return {"current": {"temperature_2m": 12, "apparent_temperature": 10, "weather_code": 0}}

    monkeypatch.setattr("skills.weather_context._get_json", fake_get)
    result = get_current_weather("朝阳")
    assert len(urls) == 1 and len(result["candidates"]) == 2
    assert "latitude" not in str(result)
    assert get_current_weather("朝阳", 2)["city"] == "朝阳, 辽宁"
    assert "latitude=3" in urls[-1]
    with pytest.raises(WeatherLookupError, match="失效"):
        get_current_weather("朝阳", 99)


def test_weather_lookup_rejects_empty_city_without_network(monkeypatch):
    monkeypatch.setattr("skills.weather_context._get_json", lambda _url: (_ for _ in ()).throw(AssertionError()))
    try:
        get_current_weather("  ")
        assert False, "expected validation error"
    except WeatherLookupError:
        pass


def test_weather_code_mapping_covers_thunder_and_snow():
    assert _describe_weather(95) == ("雷雨", "storm")
    assert _describe_weather(73) == ("有雪", "snow")


def test_mock_environment_is_explicit_and_does_not_claim_sensor_source():
    sample = get_mock_environment()
    assert sample == {
        "temperature_c": 28.0,
        "humidity_percent": 72.0,
        "air_quality": "moderate",
        "source": "mock",
    }
