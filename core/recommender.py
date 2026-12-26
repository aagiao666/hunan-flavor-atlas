# -*- coding: utf-8 -*-
"""混合推荐：本地语义向量 + 八维口味 + 同品类性价比 + 本地真实度。"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from statistics import median
from typing import Any, Sequence

import numpy as np

from .config import DEFAULT_WEIGHTS, DIM_LABELS, DIMS
from .data_loader import FoodStore, doc_text
from .embeddings import get_embedder
from .profile import parse_taste, profile_compact

MODE_WEIGHTS: dict[str, dict[str, float]] = {
    "keyword": {"semantic": 0.60, "taste": 0.0, "value": 0.25, "authenticity": 0.15},
    "semantic_only": {"semantic": 0.60, "taste": 0.0, "value": 0.25, "authenticity": 0.15},
}

_STOP_PHRASES = [
    "我想吃", "想吃", "想找", "想尝尝", "有没有", "推荐一家", "推荐", "麻烦", "帮我", "请问",
    "最好", "适合", "一下", "一家", "一些", "那种", "这种", "可以", "能够", "想要", "希望",
    "人均", "预算", "左右", "以内", "以下", "上下", "不超过", "控制在", "最多", "别超过",
    "本地人", "常去", "不要网红", "避开网红", "不要", "不要游客", "不排队", "不用排队",
    "好吃", "口味", "喜欢", "比较", "一点", "左右", "附近", "地方", "东西", "什么",
]
_STOP_RE = re.compile("|".join(sorted((re.escape(p) for p in _STOP_PHRASES), key=len, reverse=True)))
_BUDGET_RE = re.compile(r"[0-9]+(?:\.[0-9]+)?\s*(?:元|块|rmb)?", re.IGNORECASE)


def _normalize_text(text: str) -> str:
    text = (text or "").lower()
    text = _STOP_RE.sub("", text)
    text = _BUDGET_RE.sub("", text)
    return re.sub(r"[\s，。,.!?！？、；;：:（）()【】\[\]“”\"'·/\\-]+", "", text)


def _bigrams(text: str) -> set[str]:
    if not text:
        return set()
    if len(text) == 1:
        return {text}
    return {text[i : i + 2] for i in range(len(text) - 1)}


def keyword_relevance(query: str, doc: str) -> float:
    """Char bigram coverage of cleaned query in doc. Used as a lexical baseline."""
    q = _normalize_text(query)
    q_bg = _bigrams(q)
    if not q_bg:
        return 0.0
    d_bg = _bigrams(re.sub(r"\s+", "", (doc or "").lower()))
    hit = q_bg & d_bg
    return len(hit) / max(1, len(q_bg))


def _minmax(values: Sequence[float]) -> list[float]:
    vals = [float(v) for v in values]
    if not vals:
        return []
    lo, hi = min(vals), max(vals)
    if hi - lo < 1e-9:
        if hi > 1e-9:
            return [1.0 for _ in vals]
        return [0.5 for _ in vals]
    return [(v - lo) / (hi - lo) for v in vals]


def _clamp01(x: float) -> float:
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def normalize_weights(weights: dict[str, Any] | None, default: dict[str, float] | None = None) -> dict[str, float]:
    base = dict(DEFAULT_WEIGHTS if default is None else default)
    if weights:
        for k in DEFAULT_WEIGHTS:
            if k in weights:
                try:
                    base[k] = max(0.0, float(weights[k]))
                except (TypeError, ValueError):
                    pass
    total = sum(base.values())
    if total <= 1e-9:
        base = dict(DEFAULT_WEIGHTS)
        total = sum(base.values())
    return {k: round(v / total, 6) for k, v in base.items()}


class Recommender:
    def __init__(self, store: FoodStore, embedder=None):
        self.store = store
        self.embedder = embedder or get_embedder()
        self.foods = store.foods
        self.doc_texts = [doc_text(f) for f in self.foods]
        self.doc_vecs = self.embedder.embed_documents(self.doc_texts)
        self.by_id = {f["id"]: i for i, f in enumerate(self.foods)}
        self._build_price_stats()

    # ------------------------------------------------------------------ setup
    def _build_price_stats(self) -> None:
        by_cat: dict[str, list[float]] = defaultdict(list)
        for f in self.foods:
            by_cat[f["category"]].append(float(f["price"]))
        self.category_median = {cat: float(median(vals)) for cat, vals in by_cat.items() if vals}
        self.global_median = float(median([float(f["price"]) for f in self.foods])) if self.foods else 0.0

    def _peer_median(self, food: dict[str, Any]) -> tuple[float, str]:
        cat = food.get("category", "")
        if cat in self.category_median and len([1 for f in self.foods if f["category"] == cat]) >= 3:
            return self.category_median[cat], f"同品类（{cat}）中位价"
        return self.global_median, "全部样本中位价"

    def _taste_vec(self, food: dict[str, Any]) -> np.ndarray:
        return np.asarray([float(food["flavor"].get(d, 0.0)) for d in DIMS], dtype=np.float32)

    # ---------------------------------------------------------------- filtering
    def _candidates(
        self,
        *,
        city: str | None,
        budget: float | None,
        cap: float | None,
        categories: list[str],
        scenes: list[str],
        kind: str | None,
        avoid_touristy: bool,
        min_authenticity: float | None,
        strict: bool,
        relax_order: list[str] | None = None,
    ) -> tuple[list[int], list[str], dict[str, Any]]:
        base = [i for i in range(len(self.foods)) if (not city or self.foods[i]["city"] == city)]
        filter_chain: list[tuple[str, Any]] = []
        if kind:
            filter_chain.append(("特产类型", lambda f: f["kind"] == kind))
        if categories:
            filter_chain.append(("品类", lambda f: f["category"] in categories))
        if scenes:
            filter_chain.append(("场景", lambda f: bool(set(f.get("scene", [])) & set(scenes))))
        if min_authenticity is not None:
            filter_chain.append(
                ("最低本地真实度", lambda f: float(f.get("local_authenticity", 0)) >= float(min_authenticity))
            )
        if avoid_touristy:
            filter_chain.append(("避开网红", lambda f: int(f.get("touristy", 5)) <= 3))
        if budget is not None:
            filter_chain.append(("预算", lambda f: float(f["price"]) <= float(budget)))
        if cap is not None:
            filter_chain.append(("辣度上限", lambda f: float(f["flavor"].get("spicy", 0.0)) <= float(cap) + 1e-6))

        def apply_filters(excluded: set[str]) -> list[int]:
            active = [(label, pred) for label, pred in filter_chain if label not in excluded]
            return [i for i in base if all(pred(self.foods[i]) for _, pred in active)]

        idxs = apply_filters(set())
        relaxed: list[str] = []
        if not strict and not idxs:
            # 从最不影响“是否合口味/是否划算”的约束开始，逐级加入放宽，直到有候选或全部放宽。
            relax_order = list(relax_order or [])
            excluded: set[str] = set()
            for label in relax_order:
                if label not in {lbl for lbl, _ in filter_chain}:
                    continue
                excluded.add(label)
                idxs = apply_filters(excluded)
                relaxed.append(label)
                if idxs:
                    break

        info = {
            "city": city,
            "kind": kind,
            "categories": categories,
            "scenes": scenes,
            "budget": budget,
            "spicy_cap": cap,
            "avoid_touristy": avoid_touristy,
            "min_authenticity": min_authenticity,
            "strict": strict,
            "relaxed": relaxed,
        }
        return idxs, relaxed, info

    # ------------------------------------------------------------------ scoring
    def search(
        self,
        *,
        query: str = "",
        city: str | None = None,
        categories: list[str] | None = None,
        scenes: list[str] | None = None,
        budget: float | None = None,
        spicy_limit: float | None = None,
        avoid_touristy: bool | None = None,
        min_authenticity: float | None = None,
        top_k: int = 6,
        weights: dict[str, Any] | None = None,
        diversity: bool = False,
        strict: bool = False,
        mode: str = "full",
    ) -> dict[str, Any]:
        query = (query or "").strip()
        top_k = max(1, min(20, int(top_k)))
        profile = parse_taste(query)
        categories_given = bool(categories)
        scenes_given = bool(scenes)
        categories = list(categories or [])
        scenes = list(scenes or [])
        if not categories:
            categories = list(profile["categories"])
        if not scenes:
            scenes = list(profile["scenes"])

        budget_source = None
        if budget is not None:
            applied_budget = float(budget) if float(budget) > 0 else None
            budget_source = "request" if applied_budget is not None else None
        else:
            applied_budget = profile["budget_hint"]
            budget_source = "query" if applied_budget is not None else None

        caps = []
        if spicy_limit is not None:
            caps.append(float(spicy_limit))
        if profile["caps"].get("spicy") is not None:
            caps.append(float(profile["caps"]["spicy"]))
        applied_cap = min(caps) if caps else None
        avoid = bool(profile["avoid_touristy"] or avoid_touristy)

        relax_order: list[str] = []
        if not strict:
            if applied_budget is not None and budget_source == "query":
                relax_order.append("预算")
            if profile["scenes"] and not scenes_given:
                relax_order.append("场景")
            if profile["categories"] and not categories_given:
                relax_order.append("品类")
            if profile["kind_hint"]:
                relax_order.append("特产类型")

        idxs, relaxed, filters = self._candidates(
            city=city,
            budget=applied_budget,
            cap=applied_cap,
            categories=categories,
            scenes=scenes,
            kind=profile["kind_hint"],
            avoid_touristy=avoid,
            min_authenticity=min_authenticity,
            strict=strict,
            relax_order=relax_order,
        )
        filters["budget_source"] = budget_source
        filters["relaxed"] = relaxed

        mode = mode if mode in {"full", "keyword", "semantic_only"} else "full"
        if mode in MODE_WEIGHTS:
            applied_weights = normalize_weights(MODE_WEIGHTS[mode])
            use_taste = False
            use_embedding = mode != "keyword"
        else:
            applied_weights = normalize_weights(weights)
            use_taste = True
            use_embedding = True

        if idxs:
            # semantic
            if query and use_embedding:
                qvec = self.embedder.embed_query(query)
                sem_raw = [float(self.doc_vecs[i] @ qvec) for i in idxs]
                sem_norm = _minmax(sem_raw)
            elif query and mode == "keyword":
                sem_raw = [keyword_relevance(query, self.doc_texts[i]) for i in idxs]
                sem_norm = _minmax(sem_raw)
            else:
                sem_raw = [0.0 for _ in idxs]
                sem_norm = [0.5 for _ in idxs]

            # taste
            taste_raw: list[float] = []
            if use_taste and profile["taste_specified"]:
                target = np.asarray([float(profile["targets"][d]) for d in DIMS], dtype=np.float32)
                tnorm = float(np.linalg.norm(target)) or 1.0
                for i in idxs:
                    fv = self._taste_vec(self.foods[i])
                    denom = (float(np.linalg.norm(fv)) or 1.0) * tnorm
                    taste_raw.append(float(np.dot(fv, target) / denom))
                taste_norm = _minmax(taste_raw)
                taste_mode = "specified"
            else:
                taste_raw = [0.0 for _ in idxs]
                taste_norm = [0.65 for _ in idxs]
                taste_mode = "neutral"

            scored: list[dict[str, Any]] = []
            for pos, i in enumerate(idxs):
                f = self.foods[i]
                peer_median, peer_label = self._peer_median(f)
                price = float(f["price"])
                ratio = price / peer_median if peer_median > 0 else 1.0
                value_comp = _sigmoid(2.0 * (1.0 - ratio))
                auth_comp = _clamp01(
                    (float(f.get("local_authenticity", 3)) * 20.0 - (float(f.get("touristy", 3)) - 1.0) * 6.0) / 100.0
                )
                sem_comp = sem_norm[pos]
                taste_comp = taste_norm[pos]
                final = 100.0 * (
                    applied_weights["semantic"] * sem_comp
                    + applied_weights["taste"] * taste_comp
                    + applied_weights["value"] * value_comp
                    + applied_weights["authenticity"] * auth_comp
                )
                score = {
                    "final": round(final, 1),
                    "semantic": round(sem_comp * 100.0, 1),
                    "taste": round(taste_comp * 100.0, 1),
                    "value": round(value_comp * 100.0, 1),
                    "authenticity": round(auth_comp * 100.0, 1),
                    "semantic_raw": round(float(sem_raw[pos]), 4),
                    "taste_raw": round(float(taste_raw[pos]), 4),
                }
                reasons: list[str] = []
                if query and use_embedding:
                    reasons.append(f"语义相近：与“{query[:36]}”在描述上相关（{score['semantic']:.0f}/100）。")
                elif query and mode == "keyword":
                    reasons.append(f"关键词重合：与“{query[:36]}”的字面词重合（{score['semantic']:.0f}/100）。")
                if use_taste and profile["taste_specified"]:
                    top_dims = sorted(profile["specified"].items(), key=lambda kv: -kv[1])[:3]
                    detail = "；".join(
                        f"{DIM_LABELS[d]} 目标{target:g} → 本店{float(f['flavor'].get(d, 0)):g}"
                        for d, target in top_dims
                    )
                    reasons.append(f"口味匹配：{detail}（{score['taste']:.0f}/100）。")
                elif not use_taste:
                    reasons.append("本对照方法不使用口味向量（仅比较语义/关键词、性价比与本地度）。")
                elif not profile["taste_specified"]:
                    reasons.append("未输入明确口味，口味维度按中性 65 分处理（不影响排序）。")
                reasons.append(
                    f"性价比：{f.get('price')}{f.get('price_unit', '')}，{peer_label}约 ¥{peer_median:.0f}（{score['value']:.0f}/100）。"
                )
                reasons.append(
                    f"本地度：本地真实度 {f.get('local_authenticity')}/5，网红化 {f.get('touristy')}/5（{score['authenticity']:.0f}/100）；"
                    f"核验状态：{f['verification'].get('status', '待人工核验')}。"
                )
                scored.append(
                    {
                        "id": f["id"],
                        "name": f["name"],
                        "city": f["city"],
                        "category": f["category"],
                        "kind": f["kind"],
                        "price": f["price"],
                        "price_unit": f["price_unit"],
                        "flavor_tags": f["flavor_tags"],
                        "signature": f["signature"],
                        "address": f["address"],
                        "district": f["district"],
                        "peer_median": round(peer_median, 1),
                        "score": score,
                        "reasons": reasons,
                        "_idx": i,
                    }
                )
            scored.sort(key=lambda r: (-r["score"]["final"], -r["score"]["authenticity"], r["_idx"]))
            if diversity:
                scored = self._mmr(scored, top_k)
            else:
                scored = scored[:top_k]
        else:
            scored = []

        results = []
        for rank, item in enumerate(scored, start=1):
            food = self.foods[item["_idx"]]
            entry = dict(food)
            entry["rank"] = rank
            entry["peer_median"] = item["peer_median"]
            entry["score"] = item["score"]
            entry["reasons"] = item["reasons"]
            results.append(entry)

        embedder_backend = getattr(self.embedder, "backend", "hash")
        notes = list(profile["notes"])
        if relaxed:
            notes.append("在 strict=false 下因候选为空已逐级放宽：" + "、".join(relaxed) + "；请留意结果可能不符合原始约束。")
        return {
            "query": query,
            "profile": profile_compact(profile),
            "filters": {
                **filters,
                "budget_source": budget_source,
                "relaxed": relaxed,
                "spicy_cap": applied_cap,
            },
            "weights": applied_weights,
            "mode": mode,
            "top_k": top_k,
            "candidate_count": len(idxs),
            "total_records": len(self.foods),
            "embedder": {
                "name": getattr(self.embedder, "name", "unknown"),
                "label": getattr(self.embedder, "label", ""),
                "backend": embedder_backend,
                "dim": int(getattr(self.embedder, "dim", 0)),
            },
            "notes": notes,
            "results": results,
        }

    def _mmr(self, scored: list[dict[str, Any]], k: int, lambda_: float = 0.85) -> list[dict[str, Any]]:
        if not scored:
            return []
        selected: list[dict[str, Any]] = []
        pool = list(scored)
        while pool and len(selected) < k:
            if not selected:
                best = pool[0]
            else:
                best = None
                best_val = -1.0
                for cand in pool:
                    sim = max(
                        float(self.doc_vecs[cand["_idx"]] @ self.doc_vecs[sel["_idx"]]) for sel in selected
                    )
                    val = lambda_ * (cand["score"]["final"] / 100.0) + (1.0 - lambda_) * (1.0 - sim)
                    if val > best_val:
                        best_val = val
                        best = cand
            selected.append(best)
            pool.remove(best)
        return selected

    def parse_only(self, query: str) -> dict[str, Any]:
        return profile_compact(parse_taste(query))
