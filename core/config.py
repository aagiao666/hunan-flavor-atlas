# -*- coding: utf-8 -*-
"""全局路径与常量。"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
WEB_DIR = ROOT / "web"
DOCS_DIR = ROOT / "docs"
MODELS_DIR = ROOT / "models"
MODEL_DIR = MODELS_DIR / "bge-small-zh-v1.5"
EVAL_DIR = ROOT / "evaluation"
RESULTS_DIR = EVAL_DIR / "results"
OUTPUT_DIR = ROOT / "outputs"

VERSION = "1.0.0"

# 八维风味顺序（与数据集 flavor 字段一致）
DIMS = ("spicy", "sour", "sweet", "savory", "aroma", "oily", "soft", "crisp")
DIM_LABELS = {
    "spicy": "辣",
    "sour": "酸",
    "sweet": "甜",
    "savory": "咸鲜",
    "aroma": "香",
    "oily": "油润",
    "soft": "软糯",
    "crisp": "酥脆",
}

DEFAULT_WEIGHTS = {"semantic": 0.35, "taste": 0.35, "value": 0.20, "authenticity": 0.10}

CATEGORIES = [
    "湘菜正餐", "米粉面馆", "小吃夜宵", "烧烤", "地方菜", "茶饮甜品",
    "糕点特产", "卤味特产", "腌腊特产", "酱菜特产", "豆制品特产",
    "茶馆特产", "水果特产", "农特产", "素食/斋菜", "腊味特产", "茶饮特产",
]

HUNAN_CITIES = ["长沙", "株洲", "湘潭", "衡阳", "邵阳", "岳阳", "常德", "张家界", "益阳", "郴州", "永州", "怀化", "娄底", "湘西州"]

DATA_FILE = DATA_DIR / "hunan_foods.jsonl"
VERIFICATION_LOG = DATA_DIR / "verification_log.jsonl"
ROUTES_FILE = DATA_DIR / "routes.json"
DEFAULT_TOP_K = 6

# 面向用户的权重滑杆范围
WEIGHT_LIMITS = {k: (0.0, 1.0) for k in DEFAULT_WEIGHTS}


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default
