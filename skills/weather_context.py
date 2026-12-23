"""按用户主动输入的城市读取当前天气，不使用设备定位或持久化位置。"""

from __future__ import annotations

import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from typing import Any, Dict


class WeatherLookupError(ValueError):
    pass


def _get_json(url: str) -> Dict[str, Any]:
    request = Request(url, headers={"User-Agent": "meal-agent/1.0"})
    try:
        with urlopen(request, timeout=5) as response:
            data = json.loads(response.read(64 * 1024).decode("utf-8"))
    except Exception as exc:
        raise WeatherLookupError("天气服务暂时不可用") from exc
    if not isinstance(data, dict):
        raise WeatherLookupError("天气服务返回格式无效")
    return data


def _describe_weather(code: int) -> tuple[str, str]:
    if code == 0:
        return "晴", "clear"
    if code in {1, 2, 3}:
        return "多云", "cloudy"
    if code in {45, 48}:
        return "有雾", "cloudy"
    if code in {51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82}:
        return "有雨", "rain"
    if code in {71, 73, 75, 77, 85, 86}:
        return "有雪", "snow"
    if code in {95, 96, 99}:
        return "雷雨", "storm"
    return "天气变化", "cloudy"


def get_current_weather(city: str) -> Dict[str, Any]:
    city = city.strip()
    if not city or len(city) > 80:
        raise WeatherLookupError("请输入不超过80个字符的城市名称")
    geo_query = urlencode({"name": city, "count": 1, "language": "zh", "format": "json"})
    geo = _get_json(f"https://geocoding-api.open-meteo.com/v1/search?{geo_query}")
    results = geo.get("results")
    if not isinstance(results, list) or not results:
        raise WeatherLookupError("没有找到这个城市，请补充省份或国家名称")
    place = results[0]
    if not isinstance(place, dict) or not isinstance(place.get("latitude"), (int, float)) or not isinstance(place.get("longitude"), (int, float)):
        raise WeatherLookupError("城市坐标数据无效")
    forecast_query = urlencode({
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "current": "temperature_2m,apparent_temperature,weather_code",
        "timezone": "auto",
    })
    forecast = _get_json(f"https://api.open-meteo.com/v1/forecast?{forecast_query}")
    current = forecast.get("current")
    if not isinstance(current, dict):
        raise WeatherLookupError("天气服务暂时没有当前天气数据")
    try:
        temperature = float(current["temperature_2m"])
        apparent = float(current["apparent_temperature"])
        code = int(current["weather_code"])
    except (KeyError, TypeError, ValueError) as exc:
        raise WeatherLookupError("天气服务返回数据不完整") from exc
    label, category = _describe_weather(code)
    return {
        "city": ", ".join(str(place[key]) for key in ("name", "admin1", "country") if place.get(key)),
        "temperature_c": temperature,
        "apparent_temperature_c": apparent,
        "weather_code": code,
        "condition": label,
        "category": category,
        "time": current.get("time"),
        "source": "Open-Meteo",
    }
