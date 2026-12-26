#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成可放进报告与提交包的静态地图预览（Pillow，无需浏览器）。

用法：python tools/make_map_preview.py
输出：artifacts/map_preview.png
"""
from __future__ import annotations

import json
import math
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts" / "map_preview.png"
GEO = ROOT / "web" / "assets" / "hunan.json"
FOODS = ROOT / "data" / "hunan_foods.jsonl"
ROUTES = ROOT / "data" / "routes.json"

W, H, S = 1600, 1080, 2
PAPER = (246, 240, 229)
INK = (39, 55, 48)
MUTED = (104, 112, 103)
LINE = (207, 194, 173)
RED = (165, 59, 42)
GREEN = (67, 104, 87)
GOLD = (160, 116, 56)

FONT_REG = Path(r"C:\Windows\Fonts\msyh.ttc")
FONT_BOLD = Path(r"C:\Windows\Fonts\msyhbd.ttc")


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path = FONT_BOLD if bold and FONT_BOLD.exists() else FONT_REG
    if not path.exists():
        return ImageFont.load_default(size=size * S)
    return ImageFont.truetype(str(path), size * S)


def xy(px: float, py: float) -> tuple[int, int]:
    return int(round(px * S)), int(round(py * S))


def text(d: ImageDraw.ImageDraw, p: tuple[float, float], s: str, size: int, fill=INK, bold=False, anchor="la") -> None:
    d.text(xy(*p), s, font=font(size, bold), fill=fill, anchor=anchor)


def rrect(d: ImageDraw.ImageDraw, box: tuple[float, float, float, float], radius: int, fill, outline=None, width: int = 1) -> None:
    d.rounded_rectangle(tuple(int(v * S) for v in box), radius=radius * S, fill=fill, outline=outline, width=width * S)


def ring_points(ring: list[list[float]], transform) -> list[tuple[int, int]]:
    return [xy(*transform(lng, lat)) for lng, lat in ring]


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    geo = json.loads(GEO.read_text(encoding="utf-8"))
    foods = [json.loads(line) for line in FOODS.read_text(encoding="utf-8").splitlines() if line.strip()]
    by_id = {f["id"]: f for f in foods}
    routes_doc = json.loads(ROUTES.read_text(encoding="utf-8"))
    routes = routes_doc.get("presets", routes_doc) if isinstance(routes_doc, dict) else routes_doc
    route = next((r for r in routes if r.get("id") == "xiangnan"), routes[0])

    canvas = Image.new("RGB", (W * S, H * S), PAPER)
    d = ImageDraw.Draw(canvas, "RGBA")

    # soft background patterns
    for i in range(0, W, 80):
        d.line([xy(i, 0), xy(i, H)], fill=(232, 223, 208, 70), width=1 * S)
    for j in range(0, H, 80):
        d.line([xy(0, j), xy(W, j)], fill=(232, 223, 208, 70), width=1 * S)

    # header
    text(d, (52, 30), "湘味寻踪", 42, RED, True)
    text(d, (220, 48), "湖南家乡美食地图 · 课程样例数据与路线预览", 19, MUTED)
    rrect(d, (1296, 38, 1548, 80), 21, (250, 246, 238), LINE)
    text(d, (1422, 59), "本地 BGE · 开源 LLM 可选", 14, GREEN, anchor="mm")

    # map panel
    rrect(d, (40, 112, 842, 1010), 20, (252, 249, 242), LINE)
    text(d, (64, 130), "湖南省 · 14 市州", 15, GOLD, True)
    text(d, (816, 130), "点位为课程样例示意位置", 12, MUTED, anchor="ra")

    # projection
    map_x0, map_y0, map_x1, map_y1 = 64, 164, 818, 980
    polys = []
    min_lng = min_lat = 1e9
    max_lng = max_lat = -1e9
    for feature in geo["features"]:
        geom = feature["geometry"]
        name = feature["properties"].get("name", "")
        rings: list[list[list[float]]] = []
        if geom["type"] == "Polygon":
            rings = geom["coordinates"]
        elif geom["type"] == "MultiPolygon":
            for poly in geom["coordinates"]:
                rings.extend(poly)
        for ring in rings:
            for lng, lat in ring:
                min_lng = min(min_lng, lng)
                max_lng = max(max_lng, lng)
                min_lat = min(min_lat, lat)
                max_lat = max(max_lat, lat)
        polys.append((name, rings))

    coslat = math.cos(math.radians((min_lat + max_lat) / 2))
    span_x = (max_lng - min_lng) * coslat
    span_y = max_lat - min_lat
    scale = min((map_x1 - map_x0) / span_x, (map_y1 - map_y0) / span_y) * 0.97
    used_w = span_x * scale
    used_h = span_y * scale
    off_x = map_x0 + ((map_x1 - map_x0) - used_w) / 2
    off_y = map_y0 + ((map_y1 - map_y0) - used_h) / 2

    def transform(lng: float, lat: float) -> tuple[float, float]:
        return (off_x + (lng - min_lng) * coslat * scale, off_y + (max_lat - lat) * scale)

    fills = [(232, 233, 216), (226, 231, 215), (237, 231, 212), (229, 225, 208)]
    for idx, (name, rings) in enumerate(polys):
        for ring in rings:
            pts = ring_points(ring, transform)
            if len(pts) >= 3:
                d.polygon(pts, fill=fills[idx % len(fills)] + (255,))
    # boundaries on top
    d = ImageDraw.Draw(canvas, "RGBA")
    for name, rings in polys:
        for ring in rings:
            pts = ring_points(ring, transform)
            if len(pts) >= 2:
                d.line(pts + [pts[0]], fill=(168, 157, 137, 255), width=max(1, int(1.2 * S)))

    # city labels at centroid of largest ring
    for name, rings in polys:
        best = None
        best_area = -1
        for ring in rings:
            if len(ring) < 3:
                continue
            xs = [p[0] for p in ring]
            ys = [p[1] for p in ring]
            area = (max(xs) - min(xs)) * (max(ys) - min(ys))
            if area > best_area:
                best_area = area
                best = ring
        if best:
            lngs = [p[0] for p in best]
            lats = [p[1] for p in best]
            # bbox-center is more stable than polygon centroid for concave city shapes
            cx, cy = transform((min(lngs) + max(lngs)) / 2, (min(lats) + max(lats)) / 2)
            short = name.replace("市", "").replace("土家族苗族自治州", "州")
            text(d, (cx / S, cy / S), short, 12, (124, 118, 103), anchor="mm")

    # all points
    route_ids = [s["id"] if isinstance(s, dict) else str(s) for s in route["stops"]]
    route_set = set(route_ids)
    for f in foods:
        if f["id"] in route_set:
            continue
        px, py = transform(float(f["lng"]), float(f["lat"]))
        r = 3.6 * S
        d.ellipse((px * S - r, py * S - r, px * S + r, py * S + r), fill=(55, 92, 80, 150), outline=(252, 248, 238, 220), width=max(1, int(0.7 * S)))

    # route line with stop jitter for overlapping points
    base = []
    for sid in route_ids:
        f = by_id[sid]
        base.append(transform(float(f["lng"]), float(f["lat"])))
    placed: list[tuple[float, float]] = []
    for px, py in base:
        x, y = px, py
        guard = 0
        while any(math.hypot(x - qx, y - qy) < 26 * S for qx, qy in placed) and guard < 32:
            guard += 1
            angle = guard * 2.399963
            radius = 14 * S * (0.7 + guard / 32)
            x = px + math.cos(angle) * radius
            y = py + math.sin(angle) * radius
        placed.append((x, y))
    for a, b in zip(placed, placed[1:]):
        d.line([xy(*a), xy(*b)], fill=(165, 59, 42, 170), width=3 * S)
    for n, (x, y) in enumerate(placed, start=1):
        mx, my = xy(x, y)
        r = 12 * S
        d.ellipse((mx - r - 2 * S, my - r - 2 * S, mx + r + 2 * S, my + r + 2 * S), fill=(252, 249, 242, 255))
        d.ellipse((mx - r, my - r, mx + r, my + r), fill=(165, 59, 42, 255))
        text(d, (x, y - 1), str(n), 10, (255, 250, 241), True, anchor="mm")

    # north indicator + scale note
    nx, ny = 790, 200
    d.polygon([xy(nx, ny - 24), xy(nx - 8, ny), xy(nx, ny - 5), xy(nx + 8, ny)], fill=(80, 92, 82, 255))
    text(d, (nx, ny + 9), "N", 10, MUTED, True, anchor="mm")
    text(d, (70, 986), "边界来自项目内置 GeoJSON；点位与连线均为示意，不替代实地导航。", 12, MUTED)

    # right panel: route card
    rx0, rx1 = 874, 1548
    rrect(d, (rx0, 112, rx1, 398), 20, (251, 247, 240), LINE)
    text(d, (rx0 + 24, 132), "本期策展路线", 13, GOLD, True)
    text(d, (rx0 + 24, 158), route["name"], 24, INK, True)
    city_order = []
    for sid in route_ids:
        c = by_id[sid]["city"]
        if not city_order or city_order[-1] != c:
            if c not in city_order:
                city_order.append(c)
    text(d, (rx0 + 24, 202), f"{len(route_ids)} 站 · {' → '.join(city_order)}", 14, GREEN, True)
    summary = route.get("summary") or route.get("description") or "以粉店、土菜与地方风物为线索，串起湘南的鱼粉、酸辣与烟火气。"
    # wrap summary into 2-3 lines
    max_chars = 33
    lines = [summary[i:i + max_chars] for i in range(0, min(len(summary), max_chars * 3), max_chars)]
    for k, line in enumerate(lines[:3]):
        text(d, (rx0 + 24, 232 + k * 25), line, 13, MUTED)
    first_ids = route_ids[:5]
    chips_y = 338
    text(d, (rx0 + 24, chips_y - 20), "前 5 站", 12, GOLD, True)
    for i, sid in enumerate(first_ids):
        f = by_id[sid]
        label = f["name"].split("（")[0]
        if len(label) > 6:
            label = label[:6] + "…"
        cx0 = rx0 + 24 + i * 128
        rrect(d, (cx0, chips_y, cx0 + 120, chips_y + 34), 9, (244, 236, 223), LINE)
        text(d, (cx0 + 9, chips_y + 17), f"{i + 1}. {label}", 11, INK, anchor="lm")

    # right panel: data cards
    rrect(d, (rx0, 414, rx1, 700), 20, (251, 247, 240), LINE)
    text(d, (rx0 + 24, 434), "数据速览", 13, GOLD, True)
    prices = sorted(float(f["price"]) for f in foods)
    avg_price = sum(prices) / len(prices)
    kpis = [
        (str(len(foods)), "条美食与特产品牌"),
        (str(len({f["city"] for f in foods})), "个湖南市州"),
        (f"{avg_price:.0f} 元", "平均参考价/份"),
        (str(len({f["category"] for f in foods})), "个品类"),
    ]
    for i, (big, small) in enumerate(kpis):
        cx0 = rx0 + 24 + i * 160
        rrect(d, (cx0, 460, cx0 + 148, 564), 13, (245, 238, 227), LINE)
        text(d, (cx0 + 74, 492), big, 27, RED, True, anchor="mm")
        text(d, (cx0 + 74, 530), small, 11, MUTED, anchor="mm")
    text(d, (rx0 + 24, 584), f"参考价区间 ¥{prices[0]:.0f} – ¥{prices[-1]:.0f}；人均/份价混合，以门店现场标价为准。", 12, MUTED)
    text(d, (rx0 + 24, 612), "100 条记录当前均为「待人工核验」；本图不展示实时评分、销量或排队时长。", 12, MUTED)
    text(d, (rx0 + 24, 640), "路线顺序由规则规划生成，并非营业时间/交通最优解。", 12, MUTED)

    # right panel: category bars
    rrect(d, (rx0, 716, rx1, 1010), 20, (251, 247, 240), LINE)
    text(d, (rx0 + 24, 736), "品类构成", 13, GOLD, True)
    counts = Counter(f["category"] for f in foods).most_common(8)
    max_count = counts[0][1]
    bar_x, bar_w = rx0 + 154, 350
    for i, (cat, count) in enumerate(counts):
        y = 770 + i * 27
        text(d, (rx0 + 24, y + 9), cat, 12, MUTED, anchor="lm")
        d.rounded_rectangle(tuple(int(v * S) for v in (bar_x, y, bar_x + bar_w, y + 16)), radius=7 * S, fill=(238, 229, 214, 255))
        w = max(9, int(bar_w * count / max_count))
        d.rounded_rectangle(tuple(int(v * S) for v in (bar_x, y, bar_x + w, y + 16)), radius=7 * S, fill=(80, 112, 93, 230))
        text(d, (bar_x + bar_w + 18, y + 9), str(count), 12, INK, True, anchor="lm")
    text(d, (rx0 + 24, 986), "全量 17 个品类，含米粉面馆、湘菜正餐、小吃夜宵、地方菜、茶饮甜品与 9 类特产。", 11, MUTED)

    # footer
    text(d, (52, 1042), "湘味寻踪 · 湖南家乡美食地图（课程样例）", 12, MUTED)
    text(d, (1548, 1042), "地图与路线仅作课程研究展示 · 数据仅限课程使用", 12, MUTED, anchor="ra")

    canvas = canvas.resize((W, H), Image.Resampling.LANCZOS)
    canvas.convert("RGB").save(OUT, "PNG", optimize=True)
    print(f"saved {OUT} ({OUT.stat().st_size} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
