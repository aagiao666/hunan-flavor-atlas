# -*- coding: utf-8 -*-
"""把自然语言口味描述解析为八维风味目标 + 类别/场景/预算约束。"""
from __future__ import annotations

import re
from typing import Any

from .config import DIM_LABELS, DIMS

# (维度, 正则, 目标值, 辣度上限或 None) —— 先处理“不要/少/清淡”这类更严格约束并锁定该维度
NEG_OR_LOW_RULES: list[tuple[str, str, float, float | None]] = [
    ("spicy", r"不吃辣|不要辣|不能吃辣|怕辣|不辣|无辣|完全不辣|一点辣都不", 0.3, 0.8),
    ("spicy", r"少辣|微辣|不太辣|不要太辣|别太辣|不能太辣|一点点辣|一点辣", 2.0, 2.5),
    ("spicy", r"清淡|清爽|清口", 1.5, 2.5),
    ("oily", r"清淡|清爽|不油|少油|怕油|不腻|解腻|不油腻|不要太油|别太油|不要重油|别重油|不太油|少点油|油少一点", 1.0, None),
    ("sweet", r"不甜|少甜|不太甜|怕甜|低糖|不要糖|控糖", 0.5, None),
    ("sour", r"不吃酸|不要酸|怕酸|不酸", 0.5, None),
    ("savory", r"不咸|少盐|淡一点|不要太咸", 1.5, None),
]

# (维度, 正则, 目标值)
POS_RULES: list[tuple[str, str, float]] = [
    ("spicy", r"重辣|特辣|变态辣|爆辣|无辣不欢|越辣越好|嗜辣|辣王", 5.0),
    ("spicy", r"麻辣|香辣|酸辣|鲜辣|辣味|吃辣|爱吃辣|喜欢辣|辣椒|辣", 4.0),
    ("sour", r"酸辣|酸爽|酸香|酸坛|酸汤|发酵酸|酸笋|酸豆角|酸萝卜|爱吃酸|喜酸|酸", 4.0),
    ("sweet", r"甜糯|嗜甜|爱甜|喜欢甜|甜食|甜品|甜", 4.0),
    ("savory", r"咸鲜|鲜美|鲜香|鲜辣|汤鲜|咸香|鲜|咸", 4.0),
    ("aroma", r"浓香|香浓|锅气|腊味|烟熏|茶香|酱香|焦香|香辣|麻香|香", 4.0),
    ("oily", r"重油|油润|重口|香润|肥而不腻|油", 4.0),
    ("soft", r"软糯|糯|软滑|软嫩|滑嫩|粉糯|软", 4.0),
    ("crisp", r"酥脆|焦脆|脆爽|脆嫩|嘎嘣脆|外酥里嫩|酥|脆", 4.0),
]

CATEGORY_HINTS: list[tuple[str, str]] = [
    ("米粉面馆", r"米粉|嗦粉|粉店|鱼粉|牛肉粉|酸粉|圆粉|扁粉|河粉|米线"),
    ("湘菜正餐", r"湘菜|剁椒鱼头|辣椒炒肉|小炒黄牛肉|毛氏红烧肉|腊味合蒸|正餐|湘菜馆"),
    ("小吃夜宵", r"小吃|夜宵|宵夜|臭豆腐|糖油粑粑|口味虾|炸串|米豆腐|嗦螺|锅贴|糖油"),
    ("烧烤", r"烧烤|烤串|烤肉|铁板烧|烤鱼|烤鸡"),
    ("地方菜", r"土菜|三下锅|血鸭|东安鸡|芷江鸭|血浆鸭|血粑鸭|牛杂|三合汤|酸肉|酸鱼|腊肉|腊味|土家菜|苗家菜|侗家|地方菜"),
    ("茶饮甜品", r"茶饮|奶茶|甜品|下午茶|擂茶|糖水|冰粉"),
    ("糕点特产", r"糕点|年糕|灯芯糕|月饼|绿豆糕|糖油粑粑|粑粑"),
    ("卤味特产", r"卤味|卤菜|酱板鸭|麻辣肉|鸭脖|卤"),
    ("腌腊特产", r"腌鱼|腌肉|香肠|腊肉|腊味|猪血丸子|腌腊"),
    ("豆制品特产", r"香干|豆干|豆腐|豆制品|腐乳"),
    ("酱菜特产", r"酱菜|辣酱|泡菜|剁椒|辣椒酱"),
    ("茶馆特产", r"黑茶|银针|黄金茶|莓茶|茶叶|茶馆|茶博"),
    ("水果特产", r"杨梅|冰糖橙|橙子|柚子|香柚|水果"),
    ("农特产", r"香芋|葛根|干货|农特产"),
    ("素食/斋菜", r"素斋|素食|吃素|斋菜"),
]

SCENE_HINTS: list[tuple[str, str]] = [
    ("早餐", r"早餐|早饭|早上吃|早点"),
    ("夜宵", r"夜宵|宵夜|深夜|晚上吃"),
    ("一人食", r"一人食|一个人|独自|自己吃|单人"),
    ("朋友聚餐", r"朋友|同学|同事|聚会|聚餐"),
    ("家庭聚餐", r"家庭|家人|带爸妈|带父母|带娃|亲子|小孩|老人"),
    ("下午茶", r"下午茶|茶歇"),
    ("伴手礼", r"伴手礼|带回家|送人|送朋友|手信|带回去"),
    ("下酒", r"下酒|配酒|喝酒"),
    ("商务宴请", r"商务|宴请|请客"),
    ("工作餐", r"工作餐|上班|午休吃"),
    ("学生", r"学生党|学生"),
    ("素食", r"素食|吃素"),
    ("逛吃", r"逛吃|边走边吃|小吃街"),
]

_CUE_NUM = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_NUM_CHARS = "0-9一二两三四五六七八九十百"


def cn_to_int(text: str) -> int | None:
    """Convert Chinese numerals up to 999 (e.g. 三十 -> 30, 一百二 -> 120)."""
    text = text.strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    total = 0
    current = 0
    for ch in text:
        if ch in _CUE_NUM:
            current = _CUE_NUM[ch]
        elif ch == "十":
            total += (current or 1) * 10
            current = 0
        elif ch == "百":
            total += (current or 1) * 100
            current = 0
        else:
            return None
    total += current
    return total or None


def parse_budget(query: str) -> int | None:
    q = (query or "").strip()
    patterns = [
        rf"(?:人均|预算|不超过|控制在|最多|别超过|最好在)\s*(?:为|是|在)?\s*([{_NUM_CHARS}]+)\s*(?:元|块|rmb|左右|以内|以下|上下)?",
        rf"([{_NUM_CHARS}]+)\s*(?:元|块|rmb)\s*(?:左右|以内|以下|上下)?",
    ]
    for pat in patterns:
        m = re.search(pat, q, flags=re.IGNORECASE)
        if not m:
            continue
        val = cn_to_int(m.group(1))
        # 允许“1 元/3 元”这类极端预算进入硬过滤，宁可返回空集也不悄悄忽略预算。
        if val is not None and 1 <= val <= 2000:
            return val
    return None


def _search(pattern: str, text: str) -> bool:
    return re.search(pattern, text) is not None


def parse_taste(query: str | None) -> dict[str, Any]:
    """Parse a free-text query into taste targets and constraint hints."""
    q = (query or "").strip()
    targets: dict[str, float] = {d: 0.0 for d in DIMS}
    locked: set[str] = set()
    caps: dict[str, float] = {}
    notes: list[str] = []

    for dim, pattern, target, cap in NEG_OR_LOW_RULES:
        if _search(pattern, q):
            if dim not in locked or target < targets[dim]:
                targets[dim] = target
            locked.add(dim)
            if cap is not None:
                caps["spicy"] = min(caps.get("spicy", cap), cap)
            notes.append(f"{DIM_LABELS[dim]}偏好按更严格约束处理（目标 {target:g}/5" + (f"，上限 {cap:g}" if cap else "") + "）")

    for dim, pattern, target in POS_RULES:
        if dim in locked:
            continue
        if _search(pattern, q):
            targets[dim] = max(targets[dim], target)

    specified = {d: v for d, v in targets.items() if v > 0}
    if specified:
        desc = "、".join(f"{DIM_LABELS[d]} {v:g}" for d, v in sorted(specified.items(), key=lambda kv: -kv[1]))
        notes.append("解析到的口味目标：" + desc)

    categories: list[str] = []
    for cat, pattern in CATEGORY_HINTS:
        if _search(pattern, q):
            categories.append(cat)

    scenes: list[str] = []
    for scene, pattern in SCENE_HINTS:
        if _search(pattern, q):
            scenes.append(scene)

    wants_local = bool(re.search(r"本地人|地道|正宗|老字号|苍蝇馆|街坊|社区|老店|非遗|传统|家常|市井|本地", q))
    wants_value = bool(re.search(r"性价比|便宜|实惠|划算|平价|学生党|省钱|不贵|预算", q))
    # “本地人常去”只作为本地真实度偏好，不直接等同“必须过滤网红店”：
    # 若把它升级成硬过滤，会把价格更友好、但游客打卡指数偏高的社区型连锁全部排除。
    avoid_touristy = bool(re.search(r"不要网红|避开网红|不去网红|别推荐网红|不网红|不要游客|少游客|不排队|不用排队|不想排队|非网红|拒绝网红", q))
    kind_hint = "特产/非遗工坊" if re.search(r"特产|伴手礼|手信", q) else None
    if wants_local:
        notes.append("希望优先本地人常去的老店/街坊店，系统将提高本地真实度权重（不改变固定权重时会解释）。")
    if wants_value:
        notes.append("关注性价比：系统按同品类中位价比较，而不只看绝对价格。")
    if avoid_touristy:
        notes.append("已开启“避开网红化”：过滤游客化指数 > 3 的记录。")
    if scenes:
        notes.append("场景线索：" + "、".join(scenes))
    if categories:
        notes.append("品类线索：" + "、".join(categories))

    return {
        "raw_query": q,
        "targets": targets,
        "specified": specified,
        "locked": sorted(locked),
        "taste_vector": {d: targets[d] for d in DIMS},
        "caps": caps,
        "taste_specified": bool(specified),
        "categories": categories,
        "scenes": scenes,
        "kind_hint": kind_hint,
        "budget_hint": parse_budget(q),
        "wants_local": wants_local,
        "wants_value": wants_value,
        "avoid_touristy": avoid_touristy,
        "notes": notes,
    }


def taste_summary_display(profile: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "dim": d,
            "label": DIM_LABELS[d],
            "value": profile["targets"][d],
            "specified": d in profile["specified"],
            "locked": d in profile["locked"],
        }
        for d in DIMS
    ]


def profile_compact(profile: dict[str, Any]) -> dict[str, Any]:
    """Public-facing subset (avoid leaking long internal notes if unnecessary)."""
    return {
        "query": profile["raw_query"],
        "taste_vector": profile["taste_vector"],
        "taste_display": taste_summary_display(profile),
        "taste_specified": profile["taste_specified"],
        "specified": profile["specified"],
        "locked": profile["locked"],
        "caps": profile["caps"],
        "categories": profile["categories"],
        "scenes": profile["scenes"],
        "kind_hint": profile["kind_hint"],
        "budget_hint": profile["budget_hint"],
        "wants_local": profile["wants_local"],
        "wants_value": profile["wants_value"],
        "avoid_touristy": profile["avoid_touristy"],
        "notes": profile["notes"],
    }
