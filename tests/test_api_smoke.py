# -*- coding: utf-8 -*-
"""FastAPI 接口冒烟测试。不会提交人工核验，也不会调用外部 LLM。"""
from __future__ import annotations

import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from fastapi.testclient import TestClient
    from app import app
except Exception as exc:  # pragma: no cover - 缺少依赖时给出可操作提示
    raise SystemExit(f"无法导入应用，请先 pip install -r requirements.txt：{exc}") from exc


class ApiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._ctx = TestClient(app)
        cls.client = cls._ctx.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls._ctx.__exit__(None, None, None)
        except Exception:
            pass

    def get_json(self, path: str, **kwargs):
        resp = self.client.get(path, **kwargs)
        self.assertEqual(resp.status_code, 200, f"GET {path}: {resp.text[:500]}")
        return resp.json()

    def test_health(self) -> None:
        data = self.get_json("/api/health")
        self.assertTrue(data.get("ok"))
        self.assertEqual(data["counts"]["foods"], 100)
        self.assertEqual(data["counts"]["cities"], 14)
        self.assertIn("llm", data)

    def test_foods_filters_and_pagination(self) -> None:
        data = self.get_json("/api/foods", params={"limit": 200})
        self.assertEqual(data.get("total"), 100)
        self.assertEqual(len(data.get("items", [])), 100)
        city = self.get_json("/api/foods", params={"city": "长沙", "limit": 100})
        self.assertGreater(city.get("total", 0), 0)
        self.assertTrue(all(item["city"] == "长沙" for item in city["items"]))
        one = self.get_json("/api/foods/HN001")
        self.assertEqual(one.get("id", one.get("food", {}).get("id")), "HN001")

    def test_taxonomy(self) -> None:
        cities = self.get_json("/api/cities")
        categories = self.get_json("/api/categories")
        scenes = self.get_json("/api/scenes")
        self.assertEqual(len(cities.get("items", cities.get("cities", []))), 14)
        self.assertGreaterEqual(len(categories.get("items", categories.get("categories", []))), 15)
        self.assertGreaterEqual(len(scenes.get("items", scenes.get("scenes", []))), 6)

    def test_recommend_route_intro_audit_flow(self) -> None:
        rec = self.client.post(
            "/api/recommend",
            json={"query": "一个人 早餐 米粉 香辣 不要太油 25元以内 不要网红", "city": "长沙", "top_k": 5, "strict": True},
        )
        self.assertEqual(rec.status_code, 200, rec.text[:400])
        rec_data = rec.json()
        self.assertGreaterEqual(len(rec_data.get("results", [])), 1)
        ids = [item["id"] for item in rec_data["results"][:3]]
        self.assertTrue(ids)

        route = self.client.post("/api/route", json={"ids": ids, "name": "冒烟测试路线"})
        self.assertEqual(route.status_code, 200, route.text[:400])
        route_data = route.json()
        self.assertGreaterEqual(route_data.get("stop_count", 0), 1)
        self.assertEqual({s["id"] for s in route_data.get("stops", [])}, set(ids))

        intro = self.client.post("/api/intro", json={"ids": ids, "query": rec_data["query"], "use_llm": False})
        self.assertEqual(intro.status_code, 200, intro.text[:400])
        intro_data = intro.json()
        self.assertFalse(intro_data.get("used_llm"))
        self.assertTrue(intro_data.get("text"))
        self.assertEqual(intro_data.get("audit", {}).get("risk_score"), 0, msg=str(intro_data.get("audit", {}).get("flags")))

        audit = self.client.post(
            "/api/audit",
            json={"text": "火宫殿（坡子街总店）人均只要 12 元，地址在长沙市天心区解放西路 999 号，评分 4.9 分。", "ids": ["HN001"]},
        )
        self.assertEqual(audit.status_code, 200, audit.text[:400])
        self.assertFalse(audit.json()["passed"])

    def test_exports_available(self) -> None:
        csv_resp = self.client.get("/api/export/foods.csv")
        self.assertEqual(csv_resp.status_code, 200)
        text = csv_resp.content.decode("utf-8-sig")
        lines = text.strip().splitlines()
        self.assertEqual(len(lines), 101, "100 条数据 + 1 行表头")
        self.assertIn("id", lines[0])
        self.assertIn("local_background", lines[0])

        ref = self.client.get("/api/export/references.md")
        self.assertEqual(ref.status_code, 200)
        self.assertIn("C-Pack", ref.content.decode("utf-8"))
        self.assertEqual(ref.headers.get("content-disposition", "").count("references.md"), 1)

    def test_verification_rejects_empty_or_placeholder_without_writing(self) -> None:
        bad = self.client.post(
            "/api/verify/HN001",
            json={"address_checked": False, "price_checked": False, "flavor_checked": False, "verifier": "tester", "evidence": "x", "notes": ""},
        )
        self.assertEqual(bad.status_code, 422)
        bad2 = self.client.post(
            "/api/verify/HN001",
            json={"address_checked": True, "price_checked": False, "flavor_checked": False, "verifier": "test", "evidence": "", "notes": ""},
        )
        self.assertEqual(bad2.status_code, 422)
        summary = self.get_json("/api/verification/summary")
        self.assertEqual(summary.get("summary", {}).get("total"), 100)

    def test_evaluation_endpoints(self) -> None:
        summary = self.get_json("/api/evaluation/summary")
        self.assertTrue(summary.get("available"))
        self.assertIn("recommendation", summary)
        self.assertIn("broad_recommendation", summary)
        self.assertIn("hallucination", summary)
        self.assertEqual(len(summary["recommendation"]["methods"]), 7)
        self.assertEqual(len(summary["broad_recommendation"]["methods"]), 7)
        self.assertEqual(summary["hallucination"]["cases"], 30)
        audit = self.get_json("/api/evaluation/llm_audit")
        self.assertIn("items", audit)

    def test_static_frontend(self) -> None:
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("app.js", home.text)
        for path in ("/app.js", "/styles.css", "/assets/hunan.json", "/vendor/echarts.min.js"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200, path)
            self.assertGreater(len(resp.content), 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
