#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""课程项目的可复现评估脚本。

用法（在项目根目录运行）：
    python evaluation/evaluate.py
    python evaluation/evaluate.py --no-audit

做三件事：
1. 在 16 条固定中文查询上对比 7 种排序/消融方法（BGE 本地向量 vs 哈希向量、
   关键词基线、去掉口味/语义/性价比/本地真实度四个维度）；
2. 用人工构造的 30 条规则层幻觉样例检验 audit_text 的检出与误报；
3. 输出 evaluation/results/metrics.json、rule_audit_metrics.json 与逐例 JSONL。

重要边界：
- 16 条查询的相关性等级由课程小组按公开资料与“本地、真实、不网红”的
  价值取向自标注，是课程代理评测，不是正式用户实验，也不是平台销量真值；
- 幻觉样例是人工构造的压力测试文本，不是真实大模型输出。本脚本不调用
  任何大模型，也不编造 LLM 实测数据。真实 LLM 校验需在 Ollama 可用时另行运行
  app 的审核日志/接口。
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.data_loader import FoodStore  # noqa: E402
from core.embeddings import HashingEmbedder  # noqa: E402
from core.hallucination import audit_text  # noqa: E402
from core.recommender import Recommender  # noqa: E402

EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = EVAL_DIR / "results"
CASES_PATH = EVAL_DIR / "eval_cases.json"
RANKING_CASES_PATH = EVAL_DIR / "ranking_cases.json"
AUDIT_CASES_PATH = EVAL_DIR / "hallucination_audit_cases.json"


def _round(value: float | None, digits: int = 4) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def _dcg(grades: list[int]) -> float:
    return sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(grades))


def ndcg_at_k(ranked_ids: list[str], grades: dict[str, int], k: int = 5) -> float:
    ideal = sorted(grades.values(), reverse=True)[:k]
    idcg = _dcg(ideal)
    if idcg <= 0:
        return 0.0
    observed = [int(grades.get(fid, 0)) for fid in ranked_ids[:k]]
    return _dcg(observed) / idcg


def reciprocal_rank(ranked_ids: list[str], grades: dict[str, int]) -> float:
    for i, fid in enumerate(ranked_ids, start=1):
        if int(grades.get(fid, 0)) > 0:
            return 1.0 / i
    return 0.0


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _method_defs(store: FoodStore) -> list[dict[str, Any]]:
    """Build one BGE recommender and one hashing recommender, reused by all methods."""
    base = Recommender(store)
    hash_rec = Recommender(store, HashingEmbedder())
    return [
        {
            "id": "full",
            "label": "完整模型",
            "detail": "BGE 本地语义 + 八维口味 + 性价比 + 本地真实度（默认权重）",
            "rec": base,
            "mode": "full",
            "weights": None,
        },
        {
            "id": "hash_full",
            "label": "哈希向量替代",
            "detail": "同一结构，改用字符 n-gram 哈希向量（无预训练语义模型）",
            "rec": hash_rec,
            "mode": "full",
            "weights": None,
        },
        {
            "id": "keyword",
            "label": "关键词基线",
            "detail": "词面匹配，不使用 BGE 语义向量，也不使用八维口味余弦",
            "rec": base,
            "mode": "keyword",
            "weights": None,
        },
        {
            "id": "no_taste",
            "label": "去口味维度",
            "detail": "去掉八维口味匹配，保留语义/性价比/本地真实度",
            "rec": base,
            "mode": "full",
            "weights": {"semantic": 0.35, "taste": 0.0, "value": 0.20, "authenticity": 0.10},
        },
        {
            "id": "no_semantic",
            "label": "去语义维度",
            "detail": "去掉 BGE 语义相似度，保留口味/性价比/本地真实度",
            "rec": base,
            "mode": "full",
            "weights": {"semantic": 0.0, "taste": 0.35, "value": 0.20, "authenticity": 0.10},
        },
        {
            "id": "no_value",
            "label": "去性价比维度",
            "detail": "去掉同品类价格比，保留语义/口味/本地真实度",
            "rec": base,
            "mode": "full",
            "weights": {"semantic": 0.35, "taste": 0.35, "value": 0.0, "authenticity": 0.10},
        },
        {
            "id": "no_auth",
            "label": "去本地真实度维度",
            "detail": "去掉本地真实度/网红度软排序，保留语义/口味/性价比",
            "rec": base,
            "mode": "full",
            "weights": {"semantic": 0.35, "taste": 0.35, "value": 0.20, "authenticity": 0.0},
        },
    ]


def evaluate_method(method: dict[str, Any], cases: list[dict[str, Any]], foods_by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rec: Recommender = method["rec"]
    per_case: list[dict[str, Any]] = []
    ndcgs, mrrs, p3s, hits, holds = [], [], [], [], []
    price_ratios, auths, touristies, returned_counts = [], [], [], []
    seen_ids: set[str] = set()
    empty_cases: list[str] = []

    for case in cases:
        k = int(case.get("top_k", 5))
        grades = {str(fid): int(grade) for fid, grade in case["relevance"].items()}
        t0 = time.perf_counter()
        resp = rec.search(
            query=case["query"],
            city=case.get("city"),
            strict=bool(case.get("strict", True)),
            top_k=k,
            mode=method["mode"],
            weights=method["weights"],
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000
        results = list(resp.get("results") or [])
        ids = [r["id"] for r in results]
        returned_counts.append(len(ids))
        if not ids:
            empty_cases.append(case["id"])
        filters = resp.get("filters") or {}
        relaxed = list(filters.get("relaxed") or [])
        strict_hold = 1.0 if (not relaxed and len(ids) > 0) else 0.0
        holds.append(strict_hold)

        ndcg = ndcg_at_k(ids, grades, k)
        mrr = reciprocal_rank(ids, grades)
        top3 = ids[:3]
        p3 = sum(1 for fid in top3 if grades.get(fid, 0) > 0) / 3.0
        hit3 = 1.0 if any(grades.get(fid, 0) > 0 for fid in top3) else 0.0
        ndcgs.append(ndcg)
        mrrs.append(mrr)
        p3s.append(p3)
        hits.append(hit3)

        case_price_ratios = []
        case_auths = []
        case_touristies = []
        for result in results:
            fid = result["id"]
            seen_ids.add(fid)
            try:
                peer_median = float(result.get("peer_median") or 0)
                if peer_median > 0:
                    case_price_ratios.append(float(result["price"]) / peer_median)
            except (KeyError, TypeError, ValueError, ZeroDivisionError):
                pass
            auth = float(result.get("local_authenticity", 0))
            touristy = float(result.get("touristy", 0))
            auths.append(auth)
            touristies.append(touristy)
            case_auths.append(auth)
            case_touristies.append(touristy)
        price_ratios.extend(case_price_ratios)

        per_case.append(
            {
                "id": case["id"],
                "query": case["query"],
                "city": case.get("city"),
                "candidate_count": resp.get("candidate_count"),
                "returned": len(ids),
                "ranked_ids": ids,
                "relevance_grades": [grades.get(fid, 0) for fid in ids],
                "ndcg@5": _round(ndcg),
                "mrr": _round(mrr),
                "precision@3": _round(p3),
                "hit@3": _round(hit3),
                "strict_hold": strict_hold,
                "relaxed": relaxed,
                "avg_price_ratio": _round(_mean(case_price_ratios)),
                "avg_local_authenticity": _round(_mean(case_auths)),
                "avg_touristy": _round(_mean(case_touristies)),
                "elapsed_ms": _round(elapsed_ms, 1),
            }
        )

    metrics = {
        "ndcg@5": _round(_mean(ndcgs)),
        "mrr": _round(_mean(mrrs)),
        "precision@3": _round(_mean(p3s)),
        "hit@3": _round(_mean(hits)),
        "strict_hold_rate": _round(_mean(holds)),
        "avg_price_ratio": _round(_mean(price_ratios)),
        "avg_local_authenticity": _round(_mean(auths)),
        "avg_touristy": _round(_mean(touristies)),
        "avg_returned": _round(_mean([float(x) for x in returned_counts])),
        "distinct_items": len(seen_ids),
        "empty_cases": empty_cases,
        "case_count": len(cases),
    }
    return {
        "id": method["id"],
        "label": method["label"],
        "detail": method["detail"],
        "mode": method["mode"],
        "embedder": {"name": rec.embedder.name, "label": rec.embedder.label, "dim": rec.embedder.dim},
        "metrics": metrics,
        "per_case": per_case,
    }


def evaluate_audit(store: FoodStore, cases: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    foods_by_id = {f["id"]: f for f in store.foods}
    rows: list[dict[str, Any]] = []
    clean_total = clean_flagged = 0
    adv_total = adv_detected = 0
    expected_total = expected_hit = all_expected_match = 0
    limitation_total = limitation_flagged = 0
    risk_counter: Counter[str] = Counter()
    per_check = Counter()
    extra_flags: Counter[str] = Counter()
    check_expected: Counter[str] = Counter()
    check_hit: Counter[str] = Counter()

    for case in cases:
        group = str(case.get("group", "adversarial"))
        ids = [str(x) for x in case.get("ids", [])]
        records = [foods_by_id[i] for i in ids if i in foods_by_id]
        missing = [i for i in ids if i not in foods_by_id]
        if missing:
            raise ValueError(f"审计样例 {case['id']} 引用了不存在的美食 ID: {missing}")
        result = audit_text(str(case["text"]), records)
        found_checks = sorted({f["check"] for f in result.get("flags", [])})
        expected_checks = sorted(set(case.get("expected_checks", [])))
        risk_level = result.get("risk_level", "?")
        risk_counter[risk_level] += 1
        for check in found_checks:
            per_check[check] += 1

        if group == "clean":
            clean_total += 1
            clean_flagged += 0 if result.get("passed") else 1
        elif group == "limitation":
            limitation_total += 1
            limitation_flagged += 0 if result.get("passed") else 1
        else:
            adv_total += 1
            detected = any(c in expected_checks for c in found_checks)
            adv_detected += 1 if detected else 0
            expected_total += len(expected_checks)
            expected_hit += len(set(expected_checks) & set(found_checks))
            for check in expected_checks:
                check_expected[check] += 1
                if check in found_checks:
                    check_hit[check] += 1
            all_expected_match += 1 if set(expected_checks) <= set(found_checks) else 0
            for extra in sorted(set(found_checks) - set(expected_checks)):
                extra_flags[extra] += 1

        rows.append(
            {
                "id": case["id"],
                "group": group,
                "ids": ids,
                "text": case["text"],
                "expected_checks": expected_checks,
                "found_checks": found_checks,
                "flag_types": [f.get("type") for f in result.get("flags", [])],
                "risk_score": result.get("risk_score"),
                "risk_level": risk_level,
                "passed": bool(result.get("passed")),
                "flags": result.get("flags", []),
                "note": case.get("note"),
            }
        )

    metrics = {
        "case_count": len(cases),
        "clean_cases": clean_total,
        "clean_false_positives": clean_flagged,
        "clean_pass_rate": _round((clean_total - clean_flagged) / clean_total if clean_total else None),
        "adversarial_cases": adv_total,
        "adversarial_detected": adv_detected,
        "adversarial_case_detection_rate": _round(adv_detected / adv_total if adv_total else None),
        "expected_check_total": expected_total,
        "expected_check_hit": expected_hit,
        "expected_check_recall": _round(expected_hit / expected_total if expected_total else None),
        "all_expected_checks_matched_cases": all_expected_match,
        "all_expected_checks_matched_rate": _round(all_expected_match / adv_total if adv_total else None),
        "unexpected_extra_flag_types": dict(extra_flags),
        "limitation_cases": limitation_total,
        "limitation_flagged": limitation_flagged,
        "risk_level_distribution": dict(risk_counter),
        "flags_by_check": dict(per_check),
        "check_recall": {
            check: {
                "hit": check_hit[check],
                "expected": check_expected[check],
                "recall": _round(check_hit[check] / check_expected[check] if check_expected[check] else None),
            }
            for check in sorted(check_expected)
        },
    }
    return rows, metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="湖南美食地图项目评估脚本")
    parser.add_argument("--no-audit", action="store_true", help="只跑推荐排序对比，不跑幻觉审计样例")
    args = parser.parse_args()

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    store = FoodStore()
    foods_by_id = {f["id"]: f for f in store.foods}
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    ranking_cases = json.loads(RANKING_CASES_PATH.read_text(encoding="utf-8"))
    if not isinstance(cases, list) or not cases:
        raise SystemExit("eval_cases.json 为空或格式错误")
    if not isinstance(ranking_cases, list) or not ranking_cases:
        raise SystemExit("ranking_cases.json 为空或格式错误")

    # 验证自标注 ID 均存在，避免“标签指向空气”
    for case in cases:
        for fid in case["relevance"]:
            if fid not in foods_by_id:
                raise SystemExit(f"用例 {case['id']} 的相关性标签引用了不存在的美食: {fid}")
    for case in ranking_cases:
        for fid in case["relevance"]:
            if fid not in foods_by_id:
                raise SystemExit(f"宽候选用例 {case['id']} 的相关性标签引用了不存在的美食: {fid}")

    started = time.time()
    methods = _method_defs(store)
    evaluated = [evaluate_method(method, cases, foods_by_id) for method in methods]
    broad_evaluated = [evaluate_method(method, ranking_cases, foods_by_id) for method in methods]
    # Sort a copy for the compact leaderboard; keep the methods list in designed order for charts.
    leaderboard = sorted(evaluated, key=lambda row: (row["metrics"]["ndcg@5"] or 0), reverse=True)
    broad_leaderboard = sorted(broad_evaluated, key=lambda row: (row["metrics"]["ndcg@5"] or 0), reverse=True)

    primary_embedder = methods[0]["rec"].embedder
    metrics_doc: dict[str, Any] = {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "project": "湘味寻踪 · 湖南家乡美食地图",
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "numpy": _safe_version("numpy"),
        },
        "dataset": {
            "foods": len(store.foods),
            "cities": len({f["city"] for f in store.foods}),
            "categories": len({f["category"] for f in store.foods}),
            "human_verified": sum(1 for f in store.foods if (f.get("verification") or {}).get("human_verified")),
        },
        "embedder": {
            "name": getattr(primary_embedder, "name", None),
            "label": getattr(primary_embedder, "label", None),
            "dim": getattr(primary_embedder, "dim", None),
            "backend": getattr(primary_embedder, "backend", None),
        },
        "llm": {
            "used_in_this_run": False,
            "live_model_outputs_audited": 0,
            "note": "本脚本只做离线排序对比与规则审计样例检验；不调用 LLM，不把规则压力测试冒充真实模型输出。真实 LLM 生成需在 Ollama 可用时通过 app 的 /api/intro 与 /api/evaluation/llm_audit 另行运行。",
        },
        "test_set": {
            "path": "evaluation/eval_cases.json",
            "cases": len(cases),
            "top_k": 5,
            "strict_filters": True,
            "city_scope": "E01–E05、E07–E16 按市州；E06 为湖南全省",
            "relevance_scale": "0=不相关；1=可接受；2=较贴合；3=高度贴合",
            "labeling": "课程小组自标注（依据数据集事实、公开饮食常识与本地/真实/不网红的价值取向）；非正式用户实验，非平台销量真值；标签与查询在评估中固定，测试后不改。",
            "limitations": [
                "候选池较小（多数严格查询只有 1–5 家），NDCG 区分度有限；",
                "相关性是价值取向下的编辑判断，不覆盖 100 家门店全体绝对优劣；",
                "未做真实用户盲测、未采样大众点评/美团实时评分，不能声称市场效果。",
            ],
        },
        "broad_test_set": {
            "path": "evaluation/ranking_cases.json",
            "cases": len(ranking_cases),
            "top_k": 5,
            "strict_filters": True,
            "description": "宽候选口味排序压力测试：查询只给城市与口味/价值取向（不含品类、场景、预算），候选池为该城市全部（或“不要网红”过滤后的）记录，用于暴露语义与口味权重差异。",
            "city_scope": "长沙 3 例、常德/衡阳/湘西州/郴州/湘潭各 1 例",
            "labeling": "课程小组自标注（0–3 级），依据查询意图、数据集事实与“本地/真实/不网红/不油腻”的价值取向；未标注的同城记录按 0 计。标签在首轮对比前写定，不按方法结果回调。",
            "limitations": [
                "候选池中含一些未被标为相关的可接受选项，0 标签是“未入选”而非绝对负例；",
                "仍是小样本、自标注的课程代理评测，不是平台销量或真实用户满意度；",
                "宽查询权重更依赖语义/口味，不能替代锁定约束场景下的约束遵守评估。",
            ],
        },
        "methods": evaluated,
        "leaderboard": [
            {
                "rank": i + 1,
                "id": row["id"],
                "label": row["label"],
                "ndcg@5": row["metrics"]["ndcg@5"],
                "mrr": row["metrics"]["mrr"],
                "precision@3": row["metrics"]["precision@3"],
                "hit@3": row["metrics"]["hit@3"],
                "avg_price_ratio": row["metrics"]["avg_price_ratio"],
                "avg_local_authenticity": row["metrics"]["avg_local_authenticity"],
                "distinct_items": row["metrics"]["distinct_items"],
            }
            for i, row in enumerate(leaderboard)
        ],
        "broad_methods": broad_evaluated,
        "broad_leaderboard": [
            {
                "rank": i + 1,
                "id": row["id"],
                "label": row["label"],
                "ndcg@5": row["metrics"]["ndcg@5"],
                "mrr": row["metrics"]["mrr"],
                "precision@3": row["metrics"]["precision@3"],
                "hit@3": row["metrics"]["hit@3"],
                "avg_price_ratio": row["metrics"]["avg_price_ratio"],
                "avg_local_authenticity": row["metrics"]["avg_local_authenticity"],
                "distinct_items": row["metrics"]["distinct_items"],
            }
            for i, row in enumerate(broad_leaderboard)
        ],
        "notes": [
            "BGE 嵌入为本地 ONNX int8 模型（约 24MB），无需联网/GPU；缺失模型时运行时会回退哈希向量。",
            "哈希向量对照用于回答“是否必须用开源语义模型”，同时保留本地部署要求。",
            "消融实验去掉某一维后权重自动归一化，因此每次只改变一个设计因素。",
            "指标是课程代理评估，结论应结合小样本、自标注、候选池规模一起阅读。",
            "评测耗时与结论仅代表当前数据集与查询集合，不应外推到真实点评平台。",
        ],
    }

    if not args.no_audit:
        audit_cases_path = AUDIT_CASES_PATH
        audit_doc = json.loads(audit_cases_path.read_text(encoding="utf-8"))
        audit_cases = audit_doc.get("cases", audit_doc) if isinstance(audit_doc, dict) else audit_doc
        audit_rows, audit_metrics = evaluate_audit(store, audit_cases)
        (RESULTS_DIR / "rule_audit_cases.jsonl").write_text(
            "\n".join(json.dumps(row, ensure_ascii=False) for row in audit_rows) + "\n",
            encoding="utf-8",
        )
        audit_metrics_doc = {
            "schema_version": "1.0",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "description": "规则层幻觉压力测试（人工构造样例，非真实大模型输出）",
            "case_source": "evaluation/hallucination_audit_cases.json",
            "method": "core/hallucination.py::audit_text，以所引记录为唯一证据；规则为集合级比对",
            "cases": len(audit_cases),
            "metrics": audit_metrics,
            "disclaimer": "该结果衡量的是规则校验器对人工构造的典型幻觉/有据文本的识别能力；clean 为有据样例，limitation 为词表在否定/比较语境下的已知误报，不纳入假阳性主指标。真实大模型输出的抽样审核需在 Ollama 可用时另行执行。",
            "known_limitations": [
                "词表在否定/比较语境下会误报（见 limitation 样例）；",
                "数字与短语是集合级比对，不能自动验证句内归属，例如把 A 店价格安在 B 店名下可能因价格存在于集合中而漏检；",
                "自然语言同义改写、隐含信息、外部常识（如行政区划、平台评分）无法完全覆盖；",
                "本结果不是大模型生成分布的无偏样本。",
            ],
        }
        (RESULTS_DIR / "rule_audit_metrics.json").write_text(
            json.dumps(audit_metrics_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        # The app's /api/evaluation/summary reads these canonical results.
    else:
        audit_metrics_doc = None

    metrics_doc["elapsed_seconds"] = _round(time.time() - started, 2)
    (RESULTS_DIR / "metrics.json").write_text(
        json.dumps(metrics_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print("== 推荐排序对比（16 条课程自标注查询）==")
    print(f"{'方法':<14}{'NDCG@5':>9}{'MRR':>8}{'P@3':>8}{'Hit@3':>8}{'价格比':>9}{'真实度':>8}{'覆盖':>7}")
    for row in evaluated:
        m = row["metrics"]
        print(
            f"{row['label']:<14}{m['ndcg@5']:>9.4f}{m['mrr']:>8.4f}{m['precision@3']:>8.4f}"
            f"{m['hit@3']:>8.4f}{m['avg_price_ratio']:>9.3f}{m['avg_local_authenticity']:>8.2f}{m['distinct_items']:>7d}"
        )
    print("\n== 宽候选口味排序压力测试（8 条城市级口味查询）==")
    print(f"{'方法':<14}{'NDCG@5':>9}{'MRR':>8}{'P@3':>8}{'Hit@3':>8}{'价格比':>9}{'真实度':>8}{'覆盖':>7}")
    for row in broad_evaluated:
        m = row["metrics"]
        print(
            f"{row['label']:<14}{m['ndcg@5']:>9.4f}{m['mrr']:>8.4f}{m['precision@3']:>8.4f}"
            f"{m['hit@3']:>8.4f}{m['avg_price_ratio']:>9.3f}{m['avg_local_authenticity']:>8.2f}{m['distinct_items']:>7d}"
        )
    if audit_metrics_doc:
        am = audit_metrics_doc["metrics"]
        print("\n== 规则层幻觉审计（人工样例）==")
        print(f"有据样例通过率: {am['clean_pass_rate']} ({am['clean_cases'] - am['clean_false_positives']}/{am['clean_cases']})")
        print(f"对抗样例检出率: {am['adversarial_case_detection_rate']} ({am['adversarial_detected']}/{am['adversarial_cases']})")
        print(f"期望检查项召回: {am['expected_check_recall']} ({am['expected_check_hit']}/{am['expected_check_total']})")
        print(f"已知否定语境误报: {am['limitation_flagged']}/{am['limitation_cases']}")
    print(f"\n输出目录: {RESULTS_DIR}")
    return 0


def _safe_version(pkg: str) -> str | None:
    try:
        module = __import__(pkg)
        return getattr(module, "__version__", None)
    except Exception:
        return None


if __name__ == "__main__":
    raise SystemExit(main())
