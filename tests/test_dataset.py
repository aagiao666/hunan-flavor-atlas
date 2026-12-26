# -*- coding: utf-8 -*-
"""数据集、路线与地理底图的一致性测试（不调用网络）。"""
from __future__ import annotations

import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.config import CATEGORIES, DATA_FILE, DIMS, HUNAN_CITIES, ROUTES_FILE, WEB_DIR  # noqa: E402
from core.data_loader import FoodStore  # noqa: E402

REQUIRED_FIELDS = {
    "id", "name", "kind", "city", "city_full", "district", "address", "lng", "lat",
    "price", "price_unit", "price_note", "signature", "category", "flavor_tags",
    "ingredients", "local_background", "scene", "local_authenticity", "touristy",
    "tips", "image", "source", "verification",
}


class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.store = FoodStore()
        cls.foods = cls.store.foods
        cls.by_id = {f["id"]: f for f in cls.foods}

    def test_100_records_and_unique_ids(self) -> None:
        self.assertEqual(len(self.foods), 100)
        self.assertEqual(len(self.by_id), 100)
        self.assertTrue(all(f["id"].startswith("HN") for f in self.foods))

    def test_required_fields_and_types(self) -> None:
        for food in self.foods:
            missing = REQUIRED_FIELDS - set(food)
            self.assertFalse(missing, f"{food.get('id')} 缺少字段 {missing}")
            self.assertIsInstance(food["name"], str)
            self.assertTrue(food["name"])
            self.assertGreater(float(food["price"]), 0)
            self.assertTrue(food["flavor_tags"])
            self.assertEqual(set(food["flavor"]), set(DIMS), food["id"])
            for dim, value in food["flavor"].items():
                # 0 是合法取值，例如茶饮甜品的辣度为 0；八维口味统一用 0–5 标度。
                self.assertGreaterEqual(float(value), 0, f"{food['id']} {dim}")
                self.assertLessEqual(float(value), 5, f"{food['id']} {dim}")
            self.assertGreaterEqual(float(food["local_authenticity"]), 1)
            self.assertLessEqual(float(food["local_authenticity"]), 5)
            self.assertGreaterEqual(float(food["touristy"]), 1)
            self.assertLessEqual(float(food["touristy"]), 5)

    def test_city_and_category_domains(self) -> None:
        cities = Counter(f["city"] for f in self.foods)
        self.assertEqual(set(cities), set(HUNAN_CITIES), "市州覆盖应为 14 个")
        self.assertEqual(len(cities), 14)
        for food in self.foods:
            self.assertIn(food["category"], CATEGORIES, food["id"])
        self.assertGreaterEqual(len({f["category"] for f in self.foods}), 15)

    def test_coordinates_in_hunan_bbox(self) -> None:
        # 湖南省大致范围：东经 108.5–114.5，北纬 24.5–30.5
        for food in self.foods:
            self.assertGreaterEqual(float(food["lng"]), 108.5, food["id"])
            self.assertLessEqual(float(food["lng"]), 114.5, food["id"])
            self.assertGreaterEqual(float(food["lat"]), 24.5, food["id"])
            self.assertLessEqual(float(food["lat"]), 30.5, food["id"])

    def test_verification_shape_and_consistency(self) -> None:
        statuses = Counter()
        for food in self.foods:
            v = food["verification"]
            for key in ("status", "human_verified", "address_checked", "price_checked", "flavor_checked"):
                self.assertIn(key, v, food["id"])
            statuses[v["status"]] += 1
            if v["human_verified"]:
                # 任何已核验记录都必须留痕，防止“无证据的已核验”
                self.assertTrue(v.get("verifier"), food["id"])
                self.assertTrue(v.get("checked_at"), food["id"])
                self.assertTrue(v.get("evidence") or v.get("notes"), food["id"])
                self.assertTrue(v.get("address_checked") and v.get("price_checked") and v.get("flavor_checked"))
        # 课程初始状态为全部待核验；之后若完成核验，状态分布会变化，但上面的留痕规则必须一直成立。
        self.assertGreaterEqual(len(statuses), 1)

    def test_data_file_is_utf8_jsonl(self) -> None:
        lines = [line for line in DATA_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(lines), 100)
        for line in lines:
            json.loads(line)

    def test_geo_features_match_cities(self) -> None:
        geo = json.loads((WEB_DIR / "assets" / "hunan.json").read_text(encoding="utf-8"))
        self.assertEqual(len(geo["features"]), 14)
        names = "\n".join(str(feature.get("properties", {})) for feature in geo["features"])
        for city in HUNAN_CITIES:
            # 湘西州在 GeoJSON 中为“湘西土家族苗族自治州”
            token = city if city != "湘西州" else "湘西"
            self.assertIn(token, names)

    def test_route_presets_reference_existing_foods(self) -> None:
        data = json.loads(ROUTES_FILE.read_text(encoding="utf-8"))
        routes = data.get("presets", data) if isinstance(data, dict) else data
        self.assertEqual(len(routes), 4)
        for route in routes:
            stops = route["stops"]
            self.assertGreaterEqual(len(stops), 3, route["id"])
            for stop in stops:
                stop_id = stop["id"] if isinstance(stop, dict) else str(stop)
                self.assertIn(stop_id, self.by_id, f"{route['id']} 引用了不存在的美食 {stop_id}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
