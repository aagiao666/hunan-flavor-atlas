# -*- coding: utf-8 -*-
"""湘味寻踪 · FastAPI 后端。

启动：
    python app.py              # 或 python start.py / run.bat
API 文档：http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import csv
import io
import json
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from core import config
from core.culture import generate_intro
from core.data_loader import FoodStore
from core.embeddings import get_embedder
from core.hallucination import audit_text
from core.llm import LLMClient
from core.profile import parse_taste
from core.recommender import Recommender
from core.route import build_route_from_ids, load_preset_routes

TZ_CN = timezone(timedelta(hours=8))


class AppState:
    def __init__(self, store: FoodStore | None = None) -> None:
        self.store = store or FoodStore()
        self.embedder = get_embedder()
        self.recommender = Recommender(self.store, self.embedder)
        self.llm = LLMClient()
        self.preset_routes = load_preset_routes(self.store)
        self.started_at = time.time()


state = AppState() if os.environ.get("HUNAN_LAZY_STATE", "0") == "1" else None


def get_state() -> AppState:
    global state
    if state is None:
        state = AppState()
    return state


# ---------------------------------------------------------------------------
# 请求模型
# ---------------------------------------------------------------------------
class RecommendRequest(BaseModel):
    query: str = Field(default="", max_length=600)
    city: str | None = Field(default=None, max_length=30)
    categories: list[str] = Field(default_factory=list, max_length=12)
    scenes: list[str] = Field(default_factory=list, max_length=6)
    budget: float | None = Field(default=None, ge=0, le=100000)
    spicy_limit: float | None = Field(default=None, ge=0, le=5)
    avoid_touristy: bool = False
    top_k: int = Field(default=6, ge=1, le=12)
    weights: dict[str, float] | None = None
    diversity: bool = False
    strict: bool = False
    mode: Literal["full", "keyword", "semantic_only"] = "full"


class RouteRequest(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=20)
    preset_id: str | None = Field(default=None, max_length=60)
    start_city: str | None = Field(default=None, max_length=30)
    name: str | None = Field(default=None, max_length=80)
    days: int | None = Field(default=None, ge=1, le=14)
    order: Literal["nearest", "given"] = "nearest"


class IntroRequest(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=20)
    query: str = Field(default="", max_length=600)
    budget: float | None = Field(default=None, ge=0, le=100000)
    spicy_limit: float | None = Field(default=None, ge=0, le=5)
    use_llm: bool = True


class AuditRequest(BaseModel):
    text: str = Field(max_length=8000)
    ids: list[str] = Field(default_factory=list, max_length=20)
    extra_text: str = Field(default="", max_length=600)


class VerifyRequest(BaseModel):
    address_checked: bool = False
    price_checked: bool = False
    flavor_checked: bool = False
    verifier: str = Field(min_length=2, max_length=40)
    notes: str = Field(default="", max_length=400)
    evidence: str = Field(default="", max_length=400)


# ---------------------------------------------------------------------------
# 应用生命周期
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(_: FastAPI):
    get_state()
    yield


app = FastAPI(
    title="湘味寻踪 · 湖南家乡美食地图 API",
    description="本地向量嵌入 + 个性化口味匹配 + 可核验湘潭菜文化介绍（课程研究原型）",
    version=config.VERSION,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:*", "http://localhost:*", "http://127.0.0.1:5173", "http://localhost:5173"],
    allow_origin_regex=r"http://(127\.0\.0\.1|localhost)(:\d+)?",
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _now() -> str:
    return datetime.now(TZ_CN).isoformat(timespec="seconds")


def _uniq(ids: list[str]) -> list[str]:
    return list(dict.fromkeys(i for i in ids if i))


# ---------------------------------------------------------------------------
# 基础接口
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health() -> dict[str, Any]:
    s = get_state()
    llm = s.llm.status(force=False)
    data_meta = {}
    meta_path = config.DATA_DIR / "metadata.json"
    if meta_path.exists():
        try:
            data_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data_meta = {}
    return {
        "ok": True,
        "app": "湘味寻踪",
        "version": config.VERSION,
        "time": _now(),
        "counts": {
            "foods": len(s.store.foods),
            "cities": len({f["city"] for f in s.store.foods}),
            "categories": len({f["category"] for f in s.store.foods}),
            "preset_routes": len(s.preset_routes),
        },
        "verification": s.store.verification_summary(),
        "embedder": {
            "name": getattr(s.embedder, "name", "unknown"),
            "label": getattr(s.embedder, "label", ""),
            "backend": getattr(s.embedder, "backend", "unknown"),
            "dim": int(getattr(s.embedder, "dim", 0)),
            "device": "CPU",
        },
        "llm": {
            "available": bool(llm.get("available")),
            "provider": llm.get("provider"),
            "provider_label": llm.get("provider_label"),
            "model": llm.get("model"),
            "reason": llm.get("reason"),
        },
        "data_meta": {
            k: data_meta.get(k)
            for k in ("title", "version", "generated_at", "notes", "source_notice")
        },
        "privacy_notice": "本原型数据为课程研究用合成/整理样例，不含个人隐私；地址与价格均为待人工核验状态。请勿用于商业决策。",
    }


@app.get("/api/foods")
def list_foods(
    city: str | None = Query(default=None, max_length=30),
    kind: str | None = Query(default=None, max_length=30),
    category: str | None = Query(default=None, max_length=30),
    q: str | None = Query(default=None, max_length=100),
    verified: bool | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=1000),
) -> dict[str, Any]:
    s = get_state()
    all_foods = s.store.search(city=city, kind=kind, category=category, q=q, verified=verified, limit=None)
    items = all_foods[offset : offset + limit]
    return {"total": len(all_foods), "limit": limit, "offset": offset, "items": items}


@app.get("/api/foods/{food_id}")
def get_food(food_id: str) -> dict[str, Any]:
    s = get_state()
    food = s.store.get(food_id)
    if food is None:
        raise HTTPException(status_code=404, detail=f"未找到美食记录：{food_id}")
    return food


@app.get("/api/cities")
def cities() -> dict[str, Any]:
    s = get_state()
    return {"items": s.store.cities()}


@app.get("/api/categories")
def categories() -> dict[str, Any]:
    s = get_state()
    return {"items": s.store.categories()}


@app.get("/api/scenes")
def scenes() -> dict[str, Any]:
    all_scenes: dict[str, int] = {}
    for f in get_state().store.foods:
        for scene in f.get("scene", []):
            all_scenes[scene] = all_scenes.get(scene, 0) + 1
    order = ["一人食", "早餐", "朋友聚餐", "家庭聚餐", "夜宵", "下午茶", "伴手礼"]
    items = [{"scene": k, "count": all_scenes[k]} for k in order if k in all_scenes]
    for k, v in all_scenes.items():
        if k not in order:
            items.append({"scene": k, "count": v})
    return {"items": items}


# ---------------------------------------------------------------------------
# 推荐
# ---------------------------------------------------------------------------
@app.post("/api/recommend")
def recommend(req: RecommendRequest) -> dict[str, Any]:
    s = get_state()
    weights = req.weights
    if weights is not None:
        cleaned = {}
        for k in config.DEFAULT_WEIGHTS:
            try:
                cleaned[k] = max(0.0, min(1.0, float(weights.get(k, config.DEFAULT_WEIGHTS[k]))))
            except (TypeError, ValueError):
                cleaned[k] = config.DEFAULT_WEIGHTS[k]
        if sum(cleaned.values()) <= 0:
            raise HTTPException(status_code=422, detail="权重不能全部为 0")
        weights = cleaned
    result = s.recommender.search(
        query=req.query,
        city=(req.city or None),
        categories=req.categories,
        scenes=req.scenes,
        budget=req.budget,
        spicy_limit=req.spicy_limit,
        avoid_touristy=req.avoid_touristy,
        top_k=req.top_k,
        weights=weights,
        diversity=req.diversity,
        strict=req.strict,
        mode=req.mode,
    )
    result["requested_at"] = _now()
    result["notice"] = (
        "当前分数为规则+向量混合的相对排序，不等于真实好评度；请结合核验状态、距离与现场信息判断。"
    )
    return result


# ---------------------------------------------------------------------------
# 路线
# ---------------------------------------------------------------------------
@app.get("/api/routes")
def routes() -> dict[str, Any]:
    s = get_state()
    return {"items": s.preset_routes, "notice": "预设路线为教学演示顺序，距离为估算值，非导航路径。"}


@app.get("/api/routes/{route_id}")
def route_detail(route_id: str) -> dict[str, Any]:
    s = get_state()
    for r in s.preset_routes:
        if r.get("id") == route_id:
            return r
    raise HTTPException(status_code=404, detail="未找到该预设路线")


@app.post("/api/route")
def make_route(req: RouteRequest) -> dict[str, Any]:
    s = get_state()
    if req.preset_id:
        for r in s.preset_routes:
            if r.get("id") == req.preset_id:
                return r
        raise HTTPException(status_code=404, detail="未找到该预设路线")
    ids = _uniq(req.ids)
    if not ids:
        raise HTTPException(status_code=422, detail="请至少选择一个点位")
    kwargs: dict[str, Any] = {"start_city": req.start_city, "order": req.order}
    if req.name:
        kwargs["name"] = req.name
    if req.days is not None:
        kwargs["days"] = req.days
    route = build_route_from_ids(s.store, ids, **kwargs)
    route["missing_ids"] = [i for i in ids if s.store.get(i) is None]
    return route


# ---------------------------------------------------------------------------
# 人文介绍与幻觉审计
# ---------------------------------------------------------------------------
@app.post("/api/intro")
def intro(req: IntroRequest) -> dict[str, Any]:
    s = get_state()
    ids = _uniq(req.ids)
    records = s.store.get_many(ids)
    if not records:
        raise HTTPException(status_code=422, detail="请至少选择一家店铺/特产")
    profile = parse_taste(req.query)
    if req.budget is not None and req.budget > 0:
        profile["budget_hint"] = float(req.budget)
    if req.spicy_limit is not None:
        old = profile["caps"].get("spicy")
        profile["caps"]["spicy"] = float(req.spicy_limit) if old is None else min(float(old), float(req.spicy_limit))
    result = generate_intro(records, query=req.query, profile=profile, use_llm=req.use_llm, llm=s.llm)
    result["requested_at"] = _now()
    if result.get("mode") != "llm":
        result["used_llm_note"] = "本次实际使用了证据模板（非 LLM 生成自由文本）。"
    return result


@app.post("/api/audit")
def audit(req: AuditRequest) -> dict[str, Any]:
    s = get_state()
    ids = _uniq(req.ids)
    records = s.store.get_many(ids) if ids else s.store.foods
    result = audit_text(req.text, records, extra_text=req.extra_text.strip())
    result["scope"] = {"type": "selected" if ids else "all", "record_count": len(records), "ids": ids}
    result["requested_at"] = _now()
    return result


# ---------------------------------------------------------------------------
# 人工核验
# ---------------------------------------------------------------------------
@app.get("/api/verification/summary")
def verification_summary() -> dict[str, Any]:
    s = get_state()
    return {"summary": s.store.verification_summary(), "log_file": "data/verification_log.jsonl"}


@app.get("/api/verification/log")
def verification_log(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
    s = get_state()
    path = config.VERIFICATION_LOG
    if not path.exists():
        return {"items": []}
    rows: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return {"items": rows[-limit:][::-1]}


@app.post("/api/verify/{food_id}")
def verify(food_id: str, req: VerifyRequest) -> dict[str, Any]:
    s = get_state()
    food = s.store.get(food_id)
    if food is None:
        raise HTTPException(status_code=404, detail=f"未找到美食记录：{food_id}")
    if not (req.address_checked or req.price_checked or req.flavor_checked):
        raise HTTPException(status_code=422, detail="至少勾选一项已核实内容")
    if not req.evidence.strip() and not req.notes.strip():
        raise HTTPException(status_code=422, detail="请填写核验依据或备注（例如：2026-12-26 美团页面 / 电话确认）")
    if req.verifier.strip().lower() in {"test", "测试", "匿名", "admin", "root"}:
        raise HTTPException(status_code=422, detail="请填写真实核验人（或课程小组成员代号），不接受匿名/测试占位")
    event = {
        "id": food_id,
        "name": food["name"],
        "address_checked": req.address_checked,
        "price_checked": req.price_checked,
        "flavor_checked": req.flavor_checked,
        "verifier": req.verifier.strip(),
        "notes": req.notes.strip(),
        "evidence": req.evidence.strip(),
        "checked_at": _now(),
        "source": "manual_review_workbench",
    }
    updated = s.store.append_verification(event)
    return {
        "ok": True,
        "food": updated,
        "verification": updated["verification"],
        "summary": s.store.verification_summary(),
        "notice": "已追加一条核验日志。核验仅代表核验人当次确认，不构成平台担保。",
    }


# ---------------------------------------------------------------------------
# 评估结果与统计
# ---------------------------------------------------------------------------
@app.get("/api/evaluation/summary")
def evaluation_summary() -> dict[str, Any]:
    path = config.RESULTS_DIR / "metrics.json"
    if not path.exists():
        return {"available": False, "notice": "尚未运行 evaluation/evaluate.py 生成 metrics.json。"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {"available": False, "notice": f"metrics.json 读取失败：{exc}"}

    def _rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Flatten method.metrics onto the method so the browser table can render both suites."""
        flat: list[dict[str, Any]] = []
        for row in rows or []:
            metrics = row.get("metrics") or {}
            flat.append(
                {
                    "id": row.get("id"),
                    "label": row.get("label"),
                    "detail": row.get("detail"),
                    "embedder": row.get("embedder"),
                    "mode": row.get("mode"),
                    **metrics,
                }
            )
        return flat

    audit_path = config.RESULTS_DIR / "rule_audit_metrics.json"
    audit: dict[str, Any] = {}
    try:
        if audit_path.exists():
            audit_doc = json.loads(audit_path.read_text(encoding="utf-8"))
            audit = audit_doc.get("metrics") or {}
    except (OSError, json.JSONDecodeError):
        audit = {}

    clean_cases = int(audit.get("clean_cases") or 0)
    clean_fp = int(audit.get("clean_false_positives") or 0)
    hallucination = {
        "cases": audit.get("case_count"),
        "clean_cases": clean_cases,
        "clean_false_positives": clean_fp,
        "clean_pass_rate": audit.get("clean_pass_rate"),
        "false_positive_rate": (clean_fp / clean_cases) if clean_cases else None,
        "detection_rate": audit.get("adversarial_case_detection_rate"),
        "adversarial_cases": audit.get("adversarial_cases"),
        "adversarial_detected": audit.get("adversarial_detected"),
        "expected_check_recall": audit.get("expected_check_recall"),
        "check_recall": audit.get("check_recall") or {},
        "limitation_cases": audit.get("limitation_cases"),
        "limitation_flagged": audit.get("limitation_flagged"),
        "risk_level_distribution": audit.get("risk_level_distribution") or {},
        "notes": [
            "幻觉样例为课程小组人工构造的规则层压力测试，不是真实大模型输出的无偏样本。",
            "否定/比较语境仍可能误报：limitation 样例中“最好吃”“不是 28 元”会被规则命中。",
            "数字与短语按集合级比对，无法自动判断句内归属；真实 LLM 审计需在 Ollama 可用时另行运行。",
        ],
        "type_recall": audit.get("check_recall") or {},
    }

    test_set = data.get("test_set") or {}
    broad_test_set = data.get("broad_test_set") or {}
    return {
        "available": True,
        "generated_at": data.get("generated_at"),
        "dataset": data.get("dataset") or {},
        "embedder": data.get("embedder") or {},
        "recommendation": {
            "case_count": test_set.get("cases"),
            "embedder": (data.get("embedder") or {}).get("label") or (data.get("embedder") or {}).get("name"),
            "methods": _rows(data.get("methods") or []),
            "leaderboard": data.get("leaderboard") or [],
            "notes": data.get("notes") or [],
            "test_set": test_set,
        },
        "broad_recommendation": {
            "case_count": broad_test_set.get("cases"),
            "embedder": (data.get("embedder") or {}).get("label") or (data.get("embedder") or {}).get("name"),
            "methods": _rows(data.get("broad_methods") or []),
            "leaderboard": data.get("broad_leaderboard") or [],
            "notes": [broad_test_set.get("description") or ""] + list(broad_test_set.get("limitations") or []),
            "test_set": broad_test_set,
        },
        "hallucination": hallucination,
        "limitations": list(test_set.get("limitations") or []) + list(broad_test_set.get("limitations") or []),
        "llm": data.get("llm") or {},
    }


@app.get("/api/evaluation/llm_audit")
def evaluation_llm_audit(limit: int = Query(default=30, ge=1, le=200)) -> dict[str, Any]:
    path = config.RESULTS_DIR / "llm_hallucination_audit.jsonl"
    if not path.exists():
        return {"available": False, "items": [], "notice": "未生成模型输出审计样本；可在 evaluation/evaluate.py 中运行 --llm-audit。"}
    rows: list[dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return {"available": True, "total": len(rows), "items": rows[-limit:][::-1]}


# ---------------------------------------------------------------------------
# 数据集导出（清洗后、已脱敏）
# ---------------------------------------------------------------------------
def _food_flat(food: dict[str, Any]) -> dict[str, Any]:
    """把嵌套的美食记录展平为一行，便于 CSV/表格查看。"""
    v = food.get("verification") or {}
    f = food.get("flavor") or {}
    return {
        "id": food.get("id", ""),
        "name": food.get("name", ""),
        "kind": food.get("kind", ""),
        "category": food.get("category", ""),
        "city": food.get("city", ""),
        "district": food.get("district", ""),
        "address": food.get("address", ""),
        "price": food.get("price", ""),
        "price_unit": food.get("price_unit", ""),
        "price_note": food.get("price_note", ""),
        "signature": " | ".join(food.get("signature", []) or []),
        "flavor_tags": " | ".join(food.get("flavor_tags", []) or []),
        "flavor_spicy": f.get("spicy", ""),
        "flavor_sour": f.get("sour", ""),
        "flavor_sweet": f.get("sweet", ""),
        "flavor_savory": f.get("savory", ""),
        "flavor_aroma": f.get("aroma", ""),
        "flavor_oily": f.get("oily", ""),
        "flavor_soft": f.get("soft", ""),
        "flavor_crisp": f.get("crisp", ""),
        "local_background": food.get("local_background", ""),
        "scene": " | ".join(food.get("scene", []) or []),
        "local_authenticity": food.get("local_authenticity", ""),
        "touristy": food.get("touristy", ""),
        "tips": food.get("tips", ""),
        "source_type": food.get("source_type", ""),
        "platforms": " | ".join(food.get("platforms", []) or []),
        "evidence_note": food.get("evidence_note", ""),
        "source_url": food.get("url") or "",
        "collected_at": food.get("collected_at", ""),
        "verification_status": v.get("status", "待人工核验"),
        "address_checked": v.get("address_checked", False),
        "price_checked": v.get("price_checked", False),
        "flavor_checked": v.get("flavor_checked", False),
        "verifier": v.get("verifier") or "",
        "checked_at": v.get("checked_at") or "",
        "verification_evidence": v.get("evidence") or "",
        "verification_notes": v.get("notes") or "",
    }


@app.get("/api/export/foods.csv")
def export_foods_csv() -> Response:
    """下载清洗后数据集的 CSV（UTF-8 BOM，Excel 可直接打开）。"""
    s = get_state()
    rows = [_food_flat(f) for f in s.store.foods]
    headers = list(rows[0].keys()) if rows else []
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=headers, lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    content = "\ufeff" + buf.getvalue()
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="hunan_foods.csv"'},
    )


@app.get("/api/export/foods.jsonl")
def export_foods_jsonl() -> Response:
    """下载清洗后数据集的 JSONL（与 data/hunan_foods.jsonl 同构）。"""
    s = get_state()
    lines = [json.dumps(f, ensure_ascii=False) for f in s.store.foods]
    return Response(
        content="\n".join(lines) + "\n",
        media_type="application/x-ndjson; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="hunan_foods.jsonl"'},
    )


@app.get("/api/export/references.md")
def export_references_md() -> Response:
    """下载参考文献 Markdown（供报告与网页共用）。"""
    path = config.DOCS_DIR / "references.md"
    if not path.exists():
        raise HTTPException(status_code=404, detail="尚未生成 docs/references.md")
    return Response(
        content=path.read_text(encoding="utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="references.md"'},
    )


# ---------------------------------------------------------------------------
# 静态前端
# ---------------------------------------------------------------------------
if config.WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=str(config.WEB_DIR), html=True), name="web")


if __name__ == "__main__":
    import uvicorn

    port = int(os.environ.get("HUNAN_PORT", "8000"))
    print(f"湘味寻踪 API 启动中：http://127.0.0.1:{port} （按 Ctrl+C 停止）")
    uvicorn.run("app:app", host="127.0.0.1", port=port, reload=False, log_level="info")
