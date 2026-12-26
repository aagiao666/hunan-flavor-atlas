# -*- coding: utf-8 -*-
"""游览路线：距离估算、最近邻排序、主题路线。"""
from __future__ import annotations

import json
import math
from collections import defaultdict
from typing import Any

from .config import ROUTES_FILE

EARTH_RADIUS_KM = 6371.0088
ROAD_FACTOR = 1.25


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def travel_km(a: dict[str, Any], b: dict[str, Any]) -> float:
    return haversine_km(float(a["lat"]), float(a["lng"]), float(b["lat"]), float(b["lng"])) * ROAD_FACTOR


def _center(items: list[dict[str, Any]]) -> tuple[float, float]:
    return (
        sum(float(x["lat"]) for x in items) / len(items),
        sum(float(x["lng"]) for x in items) / len(items),
    )


def _nearest_sequence(items: list[dict[str, Any]], start: tuple[float, float]) -> list[dict[str, Any]]:
    remaining = list(items)
    ordered: list[dict[str, Any]] = []
    cur = start
    while remaining:
        best = min(
            remaining,
            key=lambda f: (haversine_km(cur[0], cur[1], float(f["lat"]), float(f["lng"])), f["id"]),
        )
        ordered.append(best)
        remaining.remove(best)
        cur = (float(best["lat"]), float(best["lng"]))
    return ordered


def _stop_view(food: dict[str, Any], order: int, day: int, leg_km: float) -> dict[str, Any]:
    return {
        "order": order,
        "day": day,
        "id": food["id"],
        "name": food["name"],
        "city": food["city"],
        "city_full": food.get("city_full", food["city"]),
        "district": food.get("district", ""),
        "address": food.get("address", ""),
        "lng": food["lng"],
        "lat": food["lat"],
        "price": food["price"],
        "price_unit": food.get("price_unit", "元/人"),
        "category": food["category"],
        "signature": food.get("signature", ""),
        "image": food.get("image", ""),
        "local_background": food.get("local_background", ""),
        "flavor_tags": food.get("flavor_tags", []),
        "tips": food.get("tips", ""),
        "verification": food.get("verification", {}),
        "leg_km": round(leg_km, 1),
    }


def build_route(
    foods: list[dict[str, Any]],
    *,
    start_city: str | None = None,
    name: str | None = None,
    description: str = "",
    days: int | None = None,
    tags: list[str] | None = None,
    order: str = "nearest",
) -> dict[str, Any]:
    if not foods:
        return {
            "name": name or "未选择点位",
            "description": description,
            "days": 0,
            "tags": tags or [],
            "stop_count": 0,
            "total_km": 0.0,
            "city_order": [],
            "stops": [],
            "segments": [],
            "order_mode": order,
            "notes": ["尚未选择点位。"],
        }

    if order == "given":
        ordered = list(foods)
        city_order: list[str] = []
        for f in ordered:
            if f["city"] not in city_order:
                city_order.append(f["city"])
    else:
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for f in foods:
            groups[f["city"]].append(f)
        centroids = {city: _center(items) for city, items in groups.items()}
        remaining = set(groups)
        city_order = []
        if start_city and start_city in groups:
            first = start_city
        else:
            # 以输入顺序中第一个出现的城市为起点（推荐列表第一名）
            first = foods[0]["city"]
        current = centroids[first]
        while remaining:
            city = min(
                remaining,
                key=lambda c: (
                    haversine_km(current[0], current[1], centroids[c][0], centroids[c][1]),
                    c,
                ),
            )
            city_order.append(city)
            current = centroids[city]
            remaining.remove(city)
        ordered = []
        for city in city_order:
            ordered.extend(_nearest_sequence(groups[city], centroids[city]))

    n = len(ordered)
    if days is None:
        days = max(1, math.ceil(n / 3) + max(0, len(city_order) - 2))
    days = max(1, min(int(days), n))
    per_day = max(1, math.ceil(n / days))

    stops: list[dict[str, Any]] = []
    segments: list[dict[str, Any]] = []
    total = 0.0
    for idx, food in enumerate(ordered):
        leg = 0.0
        if idx > 0:
            prev = ordered[idx - 1]
            leg = travel_km(prev, food)
            total += leg
            segments.append(
                {
                    "from": prev["id"],
                    "to": food["id"],
                    "from_name": prev["name"],
                    "to_name": food["name"],
                    "km": round(leg, 1),
                }
            )
        day = min(days, 1 + idx // per_day)
        stops.append(_stop_view(food, idx + 1, day, leg))

    return {
        "name": name or "我的湘味路线",
        "description": description,
        "days": days,
        "tags": tags or [],
        "stop_count": n,
        "total_km": round(total, 1),
        "city_order": city_order,
        "stops": stops,
        "segments": segments,
        "order_mode": order,
        "notes": [
            "距离为点位坐标间的直线距离 × 1.25 道路系数估算，不是导航里程与实际耗时。",
            "坐标多为城区/街区示意坐标，非精确门牌定位；出发前请用地图复核。",
            "门店地址、价格均需按核验台或官方渠道人工确认。",
        ],
    }


def load_preset_routes(store) -> list[dict[str, Any]]:
    if not ROUTES_FILE.exists():
        return []
    try:
        raw = json.loads(ROUTES_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    routes = []
    for item in raw if isinstance(raw, list) else raw.get("routes", []):
        foods = []
        for sid in item.get("stops", []):
            food = store.get(sid)
            if food is not None:
                foods.append(food)
        if not foods:
            continue
        route = build_route(
            foods,
            start_city=item.get("start_city"),
            name=item.get("name"),
            description=item.get("description", ""),
            days=item.get("days"),
            tags=item.get("tags", []),
            order="given",
        )
        route["id"] = item.get("id", "")
        route["theme"] = item.get("theme", "")
        routes.append(route)
    return routes


def build_route_from_ids(store, ids: list[str], **kwargs) -> dict[str, Any]:
    foods = store.get_many(ids)
    return build_route(foods, **kwargs)
