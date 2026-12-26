# -*- coding: utf-8 -*-
"""推荐、路线、模板介绍与规则审计的核心逻辑测试。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.culture import generate_intro  # noqa: E402
from core.data_loader import FoodStore  # noqa: E402
from core.hallucination import audit_text  # noqa: E402
from core.recommender import Recommender  # noqa: E402
from core.route import build_route_from_ids, load_preset_routes  # noqa: E402

QUERY = "一个人 早餐 米粉 香辣 不要太油 25元以内 不要网红"


class RecommenderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.store = FoodStore()
        cls.rec = Recommender(cls.store)

    def test_strict_budget_taste_city_and_tourist_constraints(self) -> None:
        resp = self.rec.search(query=QUERY, city="长沙", strict=True, top_k=5)
        self.assertEqual(resp["filters"]["relaxed"], [])
        self.assertGreaterEqual(len(resp["results"]), 1)
        for item in resp["results"]:
            self.assertEqual(item["city"], "长沙")
            self.assertLessEqual(float(item["price"]), 25.0)
            self.assertNotIn("网红打卡", item.get("scene", []))
            self.assertLessEqual(float(item.get("touristy", 99)), 5.0)
        scores = [item["score"]["final"] for item in resp["results"]]
        self.assertEqual(scores, sorted(scores, reverse=True), "结果必须按 score 降序")

    def test_known_query_returns_grounded_candidates(self) -> None:
        resp = self.rec.search(query=QUERY, city="长沙", strict=True, top_k=5)
        ids = [item["id"] for item in resp["results"]]
        self.assertIn(ids[0], {"HN016", "HN015"})
        self.assertTrue(set(ids) <= {"HN016", "HN015", "HN027", "HN007", "HN008"})
        self.assertEqual(resp["total_records"], 100)

    def test_avoid_touristy_does_not_leak_high_tourist_default(self) -> None:
        resp = self.rec.search(query="不要网红 本地人常去", city="长沙", strict=True, top_k=8)
        self.assertTrue(resp["filters"]["avoid_touristy"])
        for item in resp["results"]:
            self.assertLessEqual(float(item["touristy"]), 3.0)

    def test_ablation_changes_scores_but_not_hard_filters(self) -> None:
        full = self.rec.search(query=QUERY, city="长沙", strict=True, top_k=5)
        ablated = self.rec.search(
            query=QUERY, city="长沙", strict=True, top_k=5,
            weights={"semantic": 0.35, "taste": 0.0, "value": 0.20, "authenticity": 0.10},
        )
        self.assertEqual({x["id"] for x in full["results"]}, {x["id"] for x in ablated["results"]})
        self.assertNotEqual(full["results"][0]["score"]["final"], ablated["results"][0]["score"]["final"])
        self.assertEqual(full["filters"]["city"], ablated["filters"]["city"])

    def test_relaxation_never_loosens_explicit_budget_or_taste(self) -> None:
        # 查询写死 1 元预算时不应放宽预算来凑结果，宁可返回空集或按严格策略处理。
        resp = self.rec.search(query="米粉 1元以内", city="长沙", strict=True, top_k=3)
        for item in resp["results"]:
            self.assertLessEqual(float(item["price"]), 1.0)
        self.assertNotIn("budget", resp["filters"].get("relaxed", []))

    def test_template_intro_uses_records_and_passes_audit(self) -> None:
        records = self.store.get_many(["HN001", "HN016"])
        intro = generate_intro(records, query="香辣 米粉", use_llm=False)
        self.assertFalse(intro["used_llm"])
        self.assertEqual(intro["mode"], "template")
        self.assertFalse(intro["audit"]["risk_score"] > 0, msg=str(intro["audit"]["flags"]))
        self.assertEqual(len(intro["stations"]), 2)
        self.assertIn("火宫殿", intro["title"] + intro["text"])

    def test_audit_flags_price_history_rating_and_pii(self) -> None:
        records = self.store.get_many(["HN001"])
        bad = (
            "火宫殿（坡子街总店）始于1902年，人均只要12元，地址在长沙市天心区解放西路999号；"
            "评分4.9分，老板电话13800138000，这是长沙最好吃的臭豆腐。"
        )
        result = audit_text(bad, records)
        checks = {flag["check"] for flag in result["flags"]}
        self.assertFalse(result["passed"])
        for expected in ("价格一致", "地址一致", "历史可溯源", "数字可溯源", "非绝对化", "评分销量", "隐私脱敏"):
            self.assertIn(expected, checks, msg=f"缺少 {expected}: {result['flags']}")

    def test_route_builder_keeps_all_selected_stops(self) -> None:
        route = build_route_from_ids(self.store, ["HN001", "HN003", "HN004"], name="测试路线")
        self.assertEqual(route["stop_count"], 3)
        self.assertEqual({s["id"] for s in route["stops"]}, {"HN001", "HN003", "HN004"})
        self.assertTrue(route["notes"])

    def test_route_presets_load(self) -> None:
        presets = load_preset_routes(self.store)
        self.assertEqual(len(presets), 4)
        for preset in presets:
            self.assertGreaterEqual(preset["stop_count"], 3)
            self.assertTrue(preset["stops"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
