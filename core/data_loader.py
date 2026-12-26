# -*- coding: utf-8 -*-
"""美食数据集加载、脱敏检查与人工核验日志合并。"""
from __future__ import annotations

import copy
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .config import DATA_FILE, VERIFICATION_LOG

TZ = ZoneInfo("Asia/Shanghai")

PII_PATTERNS = {
    "mobile": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "landline": re.compile(r"(?<!\d)0\d{2,3}-?\d{7,8}(?!\d)"),
    "email": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "id_card": re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
    "url": re.compile(r"https?://\S+"),
}


def now_iso() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not Path(path).exists():
        return []
    out: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _verification_status(v: dict[str, Any]) -> str:
    addr = bool(v.get("address_checked"))
    price = bool(v.get("price_checked"))
    flavor = bool(v.get("flavor_checked"))
    if addr and price and flavor:
        return "已完整人工核验"
    if addr and price:
        return "已核验地址与价格"
    if addr or price or flavor:
        return "部分核验"
    return "待人工核验"


def merge_verification(food: dict[str, Any], event: dict[str, Any]) -> None:
    """Merge one verification event into food['verification'] (latest wins)."""
    v = food.setdefault("verification", {})
    for key in ("address_checked", "price_checked", "flavor_checked"):
        if key in event:
            v[key] = bool(event[key])
    for key in ("verifier", "checked_at", "evidence", "notes"):
        if key in event:
            v[key] = event[key]
    v["human_verified"] = bool(v.get("address_checked") and v.get("price_checked"))
    v["status"] = _verification_status(v)


def pii_hits(text: str) -> list[str]:
    hits = []
    for name, pattern in PII_PATTERNS.items():
        if pattern.search(text or ""):
            hits.append(name)
    return hits


def load_foods(apply_verification: bool = True) -> list[dict[str, Any]]:
    foods = load_jsonl(DATA_FILE)
    if apply_verification:
        events = load_jsonl(VERIFICATION_LOG)
        by_id = {f["id"]: f for f in foods}
        for event in events:
            food = by_id.get(event.get("id"))
            if food is not None:
                merge_verification(food, event)
    for food in foods:
        food["verification"]["human_verified"] = bool(
            food["verification"].get("address_checked") and food["verification"].get("price_checked")
        )
        food["verification"]["status"] = _verification_status(food["verification"])
        # 地址+菜品+背景中若发现手机号/邮箱/身份证等，标记 datapolicy 供核验台处理
        full_text = " ".join(
            str(food.get(k, "")) for k in ("name", "address", "signature", "ingredients", "local_background", "tips", "price_note")
        )
        food["verification"]["pii_scan"] = pii_hits(full_text)
    return foods


def doc_text(food: dict[str, Any]) -> str:
    """Text used for semantic embedding; keep factual fields only."""
    tags = "、".join(food.get("flavor_tags") or [])
    scenes = "、".join(food.get("scene") or [])
    return (
        f"{food.get('name', '')}。品类：{food.get('category', '')}。"
        f"地点：{food.get('city_full', '')}{food.get('district', '')}。"
        f"招牌：{food.get('signature', '')}。口味：{tags}。"
        f"参考价：{food.get('price', '')}{food.get('price_unit', '')}。"
        f"风土背景：{food.get('local_background', '')}。"
        f"适合场景：{scenes}。"
    )


class FoodStore:
    def __init__(self) -> None:
        self.foods: list[dict[str, Any]] = []
        self.by_id: dict[str, dict[str, Any]] = {}
        self.reload()

    def reload(self) -> None:
        self.foods = load_foods()
        self.by_id = {f["id"]: f for f in self.foods}

    def get(self, food_id: str) -> dict[str, Any] | None:
        return self.by_id.get(food_id)

    def get_many(self, ids: list[str]) -> list[dict[str, Any]]:
        seen = set()
        out = []
        for fid in ids:
            if fid in seen:
                continue
            seen.add(fid)
            food = self.by_id.get(fid)
            if food:
                out.append(food)
        return out

    def cities(self) -> list[dict[str, Any]]:
        counts: dict[str, int] = {}
        verified: dict[str, int] = {}
        for f in self.foods:
            counts[f["city"]] = counts.get(f["city"], 0) + 1
            if f["verification"].get("human_verified"):
                verified[f["city"]] = verified.get(f["city"], 0) + 1
        return [
            {"city": c, "city_full": c + "市" if not c.endswith("州") else c, "count": n, "verified": verified.get(c, 0)}
            for c, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        ]

    def categories(self) -> list[dict[str, Any]]:
        counts: dict[str, int] = {}
        for f in self.foods:
            counts[f["category"]] = counts.get(f["category"], 0) + 1
        return [{"category": c, "count": n} for c, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]

    def verification_summary(self) -> dict[str, int]:
        total = len(self.foods)
        human = sum(1 for f in self.foods if f["verification"].get("human_verified"))
        full = sum(1 for f in self.foods if f["verification"].get("status") == "已完整人工核验")
        any_checked = sum(
            1
            for f in self.foods
            if any(f["verification"].get(k) for k in ("address_checked", "price_checked", "flavor_checked"))
        )
        return {"total": total, "human_verified": human, "full_verified": full, "partial": any_checked, "unverified": total - human}

    def search(
        self,
        city: str | None = None,
        kind: str | None = None,
        category: str | None = None,
        q: str | None = None,
        district: str | None = None,
        verified: bool | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        out = []
        qn = (q or "").strip().lower()
        for f in self.foods:
            if city and f["city"] != city:
                continue
            if kind and f["kind"] != kind:
                continue
            if category and f["category"] != category:
                continue
            if district and f.get("district") != district:
                continue
            if verified is not None and bool(f["verification"].get("human_verified")) != verified:
                continue
            if qn:
                hay = " ".join(
                    str(f.get(k, "")) for k in ("name", "city", "district", "address", "signature", "category", "local_background", "ingredients")
                ).lower()
                if qn not in hay:
                    continue
            out.append(f)
        if limit is not None:
            out = out[offset : offset + limit]
        return out

    def append_verification(self, event: dict[str, Any]) -> dict[str, Any]:
        """Persist event and update in-memory record."""
        event = copy.deepcopy(event)
        event["checked_at"] = event.get("checked_at") or now_iso()
        VERIFICATION_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(VERIFICATION_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
        food = self.by_id.get(event.get("id", ""))
        if food is None:
            raise KeyError(event.get("id"))
        merge_verification(food, event)
        food["verification"]["human_verified"] = bool(
            food["verification"].get("address_checked") and food["verification"].get("price_checked")
        )
        food["verification"]["status"] = _verification_status(food["verification"])
        return food
