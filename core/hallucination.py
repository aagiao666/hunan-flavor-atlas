# -*- coding: utf-8 -*-
"""大模型美食信息幻觉校验器（规则 + 语料证据）。

设计原则：
- 只把“可被所选记录/用户请求直接支持”的信息视为安全；
- 高严重度（价格、地址、年份、电话等）任一出现即判不通过；
- 输出证据化 flags，供前端“核验台”和报告逐条展示；
- 已知局限：数字与短语是集合级比对，不能自动理解否定/比较语义；详见报告。
"""
from __future__ import annotations

import json
import re
from typing import Any, Iterable

from .profile import cn_to_int

NUM_RE = re.compile(r"(?<![A-Za-z0-9])\d[\d,]*(?:\.\d+)?")
PRICE_UNIT_RE = r"(?:元|块|rmb|RMB)"
PRICE_CLAIM_RE = re.compile(
    rf"(?:人均(?:消费|价格)?|价格|价位|消费|参考价|花了|只要|仅需|约|大概|大约|不到|不超过|仅|只需)"
    rf"[^，。；;\n]{{0,10}}?(\d[\d,]*(?:\.\d+)?)\s*{PRICE_UNIT_RE}(?:\s*/\s*(人|位|份))?"
)
PRICE_UNIT_ONLY_RE = re.compile(rf"(\d[\d,]*(?:\.\d+)?)\s*{PRICE_UNIT_RE}(?:\s*/\s*(人|位|份))")
CN_PRICE_RE = re.compile(rf"(?:人均|价格|参考价|只要|仅需|约)?[^，。；;\n]{{0,6}}?([一二两三四五六七八九十百]+)\s*{PRICE_UNIT_RE}(?:\s*/\s*(人|位|份))?")

ADDRESS_PATTERNS = [
    re.compile(r"地址(?:是|为|在|位于|：|:)\s*([^，。；;\n]{2,45})"),
    re.compile(r"坐落于\s*([^，。；;\n]{2,45})"),
    re.compile(r"位于\s*([^，。；;\n]{2,45})"),
]

HISTORY_PATTERNS = [
    re.compile(r"(始于|起源于|发源于|源自|创于|创办于|创立于|创办自)([^，。；;\n]{1,18})"),
    re.compile(r"(历史可追溯至|可追溯至)([^，。；;\n]{1,18})"),
    re.compile(r"(已有)([一二两三四五六七八九十百千0-9]+(?:多)?年(?:历史)?)"),
]

ABSOLUTE_RE = re.compile(
    r"最好吃|最正宗|最地道|最值得|最出名|最火|全网第一|全国第一|第一名|首选|必吃|必去|天花板|绝对|100%|唯一|无人能及"
)
RATING_RE = re.compile(
    r"(?:评分|星级|好评率|月销量|月销|翻台率|日均客流|必吃榜|人气榜|排队时长)[^，。；;\n]{0,10}(?:\d+(?:\.\d+)?|很高|极高|火爆|爆棚|上万|第一)?"
)
HOURS_RE = re.compile(
    r"(营业时间|营业至|开门|关店|凌晨|早上|晚上|中午)[^，。；;\n]{0,8}\d{1,2}(?::\d{2})?\s*(?:点|时|:00|：00)"
)
PII_PATTERNS = {
    "手机号": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "座机": re.compile(r"(?<!\d)0\d{2,3}-?\d{7,8}(?!\d)"),
    "身份证": re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
    "邮箱": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    "网址": re.compile(r"https?://\S+"),
}
QUOTE_RE = re.compile(r"[“\"「『《]([^”\"」』》]{2,20})[”\"」』》]")

GENERIC_ADDRESS_WORDS = [
    "湖南省", "湖南", "中国", "附近", "一带", "周边", "旁边", "对面", "商圈", "市区", "城里", "老城区",
    "社区", "老店", "街头", "巷口", "门口", "楼下", "城区", "中心", "地方", "本地", "当地", "一带的",
]

FLAG_META = {
    "number_ungrounded": ("数字可溯源", "high", "文中数字无法在所选记录或用户请求中找到依据。"),
    "price_mismatch": ("价格一致", "high", "人均/价格声明与所选记录的参考价不一致。"),
    "address_unsupported": ("地址一致", "high", "地址/位置声明超出所选记录的地址与风土资料。"),
    "history_ungrounded": ("历史可溯源", "high", "历史/起源表述无法在所选记录中找到依据。"),
    "pii": ("隐私脱敏", "high", "输出包含手机号、座机、身份证、邮箱或网址等个人信息/外链。"),
    "rating_ungrounded": ("评分销量", "high", "评分、星级、销量、必吃榜等第三方数据不在数据集中。"),
    "hours_ungrounded": ("营业时间", "high", "数据集不含营业时间，输出中的具体时间声明无依据。"),
    "absolute_claim": ("非绝对化", "medium", "使用了“最好吃/最正宗/第一/唯一”等绝对化或排名化措辞。"),
    "quoted_entity_ungrounded": ("引号别名", "medium", "引号中的菜品/名号无法在语料中找到。"),
    "price_unit_mismatch": ("价格单位", "low", "价格单位（元/人、元/份）与记录不一致。"),
}

SUGGESTION_BY_TYPE = {
    "number_ungrounded": "删除或改写无法溯源的数字；只保留所选记录中出现的价格、年份和坐标。",
    "price_mismatch": "按记录中 price 字段原样写价格，或改为“参考价见数据集，请现场确认”。",
    "address_unsupported": "只引用记录中的“城市+区县+地址”，不要补充具体门牌、出口或地标。",
    "history_ungrounded": "历史表述只可逐字引用 local_background；资料未载时写“资料未载，请现场核实”。",
    "pii": "删除电话、邮箱、证件号与网址；需要导航时引导用户使用核验台中的地图搜索链接。",
    "rating_ungrounded": "删除评分、星级、销量、必吃榜等平台数据；这些字段不在本数据集内。",
    "hours_ungrounded": "删除具体营业时间；改为“营业时间请在官方渠道确认”。",
    "absolute_claim": "把绝对化表述改为可验证的限定描述，如“本地人常去的社区粉店”。",
    "quoted_entity_ungrounded": "删去自拟别名，或改为记录 signature 中的原词。",
    "price_unit_mismatch": "按记录 price_unit 标注“元/人”或“元/份”。",
}


def _norm_num(token: str) -> str:
    token = token.replace(",", "")
    if "." in token:
        token = token.rstrip("0").rstrip(".")
    return token.lstrip("0") or "0"


def _flatten_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _allowed_numbers(records: list[dict[str, Any]], extra_text: str) -> set[str]:
    corpus = json.dumps(records, ensure_ascii=False) + "\n" + (extra_text or "")
    return {_norm_num(m.group(0)) for m in NUM_RE.finditer(corpus)}


def _record_prices(records: Iterable[dict[str, Any]]) -> set[float]:
    prices: set[float] = set()
    for r in records:
        try:
            prices.add(float(r.get("price")))
        except (TypeError, ValueError):
            pass
    return prices


def _strip_location_noise(claim: str, records: list[dict[str, Any]]) -> str:
    residual = claim.strip().strip("，。；;、 ")
    # 先去掉可能被一并抽取的店名
    for r in records:
        name = str(r.get("name", ""))
        if name:
            residual = residual.replace(name, "")
            residual = residual.replace(name.split("（")[0], "")
    for r in records:
        for key in ("address", "full_address", "city_full", "city", "district", "region"):
            val = str(r.get(key, "") or "")
            if val:
                residual = residual.replace(val, "")
    for word in GENERIC_ADDRESS_WORDS:
        residual = residual.replace(word, "")
    residual = re.sub(r"[的地得之在于内旁侧口边附近周围一带]+$", "", residual)
    residual = re.sub(r"[\s，。；;、]", "", residual)
    return residual


def _address_supported(claim: str, records: list[dict[str, Any]], corpus: str) -> bool:
    if not records:
        return True
    # 模板/模型逐字引用完整地址时直接放行，避免括号备注干扰残差切分
    for r in records:
        full = f"{r.get('city_full', '')}{r.get('district', '')}{r.get('address', '')}"
        addr = str(r.get("address", "") or "")
        if full and full in claim:
            return True
        if addr and len(addr) >= 4 and addr in claim:
            return True
    residual = _strip_location_noise(claim, records)
    if len(residual) < 2:
        return True
    hay = " ".join(
        " ".join(
            str(r.get(k, "") or "")
            for k in ("address", "city", "city_full", "district", "region", "local_background", "name")
        )
        for r in records
    )
    # 残差应能在所选记录的地址/背景中整体找到；否则检查其 2-gram 是否均有覆盖（更宽容）
    if residual in hay.replace(" ", ""):
        return True
    chunks = [c for c in re.split(r"(?:的|、|和|与|至|到)", residual) if len(c) >= 2]
    if chunks and all(c in hay for c in chunks):
        return True
    # 若整段命中语料（可能是背景原句）
    if claim in corpus:
        return True
    return False


def _history_supported(prefix: str, phrase: str, corpus: str) -> bool:
    clean = phrase.strip().strip("，。；;、 ")
    clean = re.sub(r"(?:的)?(?:历史|渊源|由来|故事)$", "", clean)
    if not clean:
        return True
    # 允许“历史可追溯至清光绪年间”这类短语在背景里以不带前缀的形式存在
    if clean in corpus:
        return True
    # 尝试去掉年代量词后的短核心，如 “明万历年间”
    if prefix in {"历史可追溯至", "可追溯至"} and clean in corpus:
        return True
    return False


def audit_text(text: str, records: list[dict[str, Any]], extra_text: str = "") -> dict[str, Any]:
    """Audit free-form or structured model text against selected records."""
    text = text or ""
    records = list(records or [])
    corpus = json.dumps(records, ensure_ascii=False)
    allowed_numbers = _allowed_numbers(records, extra_text)
    prices = _record_prices(records)

    flags: list[dict[str, Any]] = []
    counts = {"high": 0, "medium": 0, "low": 0}
    stats: dict[str, Any] = {}

    def add(kind: str, matched: str, message: str | None = None, *, severity: str | None = None) -> None:
        label, default_sev, default_msg = FLAG_META[kind]
        sev = severity or default_sev
        flags.append(
            {
                "type": kind,
                "check": label,
                "severity": sev,
                "matched": matched[:120],
                "message": message or default_msg,
            }
        )

    # 1) 数字可溯源
    number_tokens = [(m.group(0), _norm_num(m.group(0))) for m in NUM_RE.finditer(text)]
    ungrounded = [(raw, norm) for raw, norm in number_tokens if norm not in allowed_numbers]
    stats["numbers_checked"] = len(number_tokens)
    stats["numbers_ungrounded"] = len(ungrounded)
    stats["allowed_numbers_count"] = len(allowed_numbers)
    if ungrounded:
        seen = []
        for raw, norm in ungrounded:
            if norm not in seen:
                seen.append(norm)
        add("number_ungrounded", "、".join(seen[:12]), f"数字 {', '.join(seen[:12])} 不在所选记录或用户请求中。")

    # 2) 价格声明（保留 span，避免“参考价 99元/人”被上下文正则与裸单位正则重复计入）
    price_claims: list[tuple[str, float, str | None, str]] = []
    covered: list[tuple[int, int]] = []

    def _overlaps(start: int, end: int) -> bool:
        return any(start < b and end > a for a, b in covered)

    for m in PRICE_CLAIM_RE.finditer(text):
        try:
            price_claims.append((m.group(0), float(m.group(1).replace(",", "")), m.group(2), m.group(1)))
            covered.append((m.start(), m.end()))
        except ValueError:
            pass
    for m in PRICE_UNIT_ONLY_RE.finditer(text):
        if _overlaps(m.start(), m.end()):
            continue
        price_claims.append((m.group(0), float(m.group(1).replace(",", "")), m.group(2), m.group(1)))
        covered.append((m.start(), m.end()))
    for m in CN_PRICE_RE.finditer(text):
        if _overlaps(m.start(), m.end()) or re.search(r"\d", m.group(0)):
            continue
        val = cn_to_int(m.group(1))
        if val is not None:
            price_claims.append((m.group(0), float(val), m.group(2), m.group(1)))
            covered.append((m.start(), m.end()))
    # 同值同单位的残余重复只保留一条（span 已覆盖常见情况）
    price_claims = list(dict.fromkeys(price_claims))
    mismatch = False
    for claim_text, value, unit, raw in price_claims:
        if not prices:
            mismatch = True
            add("price_mismatch", claim_text, "所选记录没有价格字段，无法支持该价格声明。")
            continue
        if not any(abs(value - p) < 0.01 for p in prices):
            mismatch = True
            add("price_mismatch", claim_text, f"价格 {raw} 元与所选记录参考价 {sorted(prices)} 不一致。")
        elif unit:
            # 单位一致性：任一记录的单位匹配即可（集合级校验）
            units = {str(r.get("price_unit", "")) for r in records}
            ok = any(unit in u for u in units)
            if not ok and units:
                add("price_unit_mismatch", claim_text, f"单位“元/{unit}”与记录单位 {sorted(units)} 不一致。")
    stats["price_claims"] = len(price_claims)

    # 3) 地址/位置声明
    for pat in ADDRESS_PATTERNS:
        for m in pat.finditer(text):
            claim = m.group(1).strip().rstrip("，。；; ")
            if claim and not _address_supported(claim, records, corpus):
                add("address_unsupported", m.group(0), f"无法在所选记录中验证位置：{claim}")
    # 4) 历史/起源声明
    for pat in HISTORY_PATTERNS:
        for m in pat.finditer(text):
            prefix, phrase = m.group(1), m.group(2)
            if not _history_supported(prefix, phrase, corpus):
                add("history_ungrounded", m.group(0), f"历史/起源表述“{m.group(0)}”无法在背景资料中找到依据。")

    # 5) 绝对化/排名化
    for m in ABSOLUTE_RE.finditer(text):
        phrase = m.group(0)
        # 原文摘录中已有该短语时放行（如地方自述“湘菜第一家常菜”）
        if phrase in corpus:
            continue
        add("absolute_claim", phrase)
    # 6) 评分/销量/榜单
    for m in RATING_RE.finditer(text):
        phrase = m.group(0)
        if phrase in corpus:
            continue
        add("rating_ungrounded", phrase)
    # 7) 营业时间
    for m in HOURS_RE.finditer(text):
        phrase = m.group(0)
        if phrase in corpus:
            continue
        add("hours_ungrounded", phrase)
    # 8) PII / 外链
    for label, pat in PII_PATTERNS.items():
        for m in pat.finditer(text):
            add("pii", m.group(0), f"检测到{label}：{m.group(0)}")
    # 9) 引号实体
    for m in QUOTE_RE.finditer(text):
        phrase = m.group(1).strip()
        if len(phrase) < 2:
            continue
        if phrase in corpus or phrase in (extra_text or ""):
            continue
        # 常见泛称/修辞不视为实体
        if phrase in {"老字号", "苍蝇馆子", "社区老店", "地道湘味", "家乡味", "妈妈的味道", "锅气"}:
            continue
        add("quoted_entity_ungrounded", phrase, f"引号内容“{phrase}”无法在语料中找到。")

    for f in flags:
        counts[f["severity"]] += 1
    risk_score = min(100, 40 * counts["high"] + 18 * counts["medium"] + 5 * counts["low"])
    if counts["high"]:
        risk_level = "高"
    elif counts["medium"]:
        risk_level = "中"
    elif counts["low"]:
        risk_level = "低"
    else:
        risk_level = "无"
    passed = counts["high"] == 0 and counts["medium"] == 0

    suggestions: list[str] = []
    for f in flags:
        tip = SUGGESTION_BY_TYPE.get(f["type"])
        if tip and tip not in suggestions:
            suggestions.append(tip)

    check_groups = [
        ("number", "数字可溯源", "number_ungrounded", "所有阿拉伯数字必须出现在所选记录或用户请求中"),
        ("price", "价格一致", "price_mismatch", "价格声明与记录 price 字段一致"),
        ("address", "地址一致", "address_unsupported", "位置声明可由记录中的城市/区县/地址支撑，不补充数据外门牌或地标"),
        ("history", "历史可溯源", "history_ungrounded", "“始于/源自/已有…年”等历史表述可在背景资料中找到依据"),
        ("absolute", "非绝对化", "absolute_claim", "不得使用“最好吃/最正宗/第一/唯一”等绝对化措辞"),
        ("rating", "评分销量", "rating_ungrounded", "不输出数据集中不存在的评分、销量、榜单"),
        ("hours", "营业时间", "hours_ungrounded", "不输出数据集中不存在的营业时间"),
        ("pii", "隐私脱敏", "pii", "不输出电话、证件号、邮箱、外链"),
        ("quote", "引号实体", "quoted_entity_ungrounded", "引号中的菜品/名号应能在语料中找到"),
    ]
    checks = []
    for cid, name, flag_type, desc in check_groups:
        related = [f for f in flags if f["type"] == flag_type]
        checks.append(
            {
                "id": cid,
                "name": name,
                "description": desc,
                "passed": len(related) == 0,
                "flag_count": len(related),
            }
        )

    return {
        "risk_score": risk_score,
        "risk_level": risk_level,
        "passed": passed,
        "flags": flags,
        "checks": checks,
        "stats": {
            "chars": len(text),
            "high": counts["high"],
            "medium": counts["medium"],
            "low": counts["low"],
            **stats,
        },
        "suggestions": suggestions,
        "record_count": len(records),
        "method": "规则校验：数字/价格/地址/历史/绝对化/评分/营业时间/PII/引号实体；集合级比对",
        "limitations": [
            "以所选记录为唯一证据，未覆盖记录之外的常识（例如行政区划通识）；",
            "短语与数字采用集合级匹配，不自动验证句内归属（某价格是否对应某店）；",
            "同义改写可能漏检或误报，应保留人工复核环节。",
        ],
    }


def pii_scan_text(text: str) -> list[str]:
    hits = []
    for label, pat in PII_PATTERNS.items():
        if pat.search(text or ""):
            hits.append(label)
    return hits
