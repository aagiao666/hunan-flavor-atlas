# -*- coding: utf-8 -*-
"""美食文化介绍生成：本地 LLM 优先，证据模板兜底，逐站与整体双重校验。"""
from __future__ import annotations

import json
import os
import re
from typing import Any

from .hallucination import audit_text
from .llm import LLMClient
from .profile import parse_taste, profile_compact, taste_summary_display

MAX_STATIONS = 8
MAX_TOTAL_CHARS = 6000

SYSTEM_PROMPT = """你是湖南地方饮食文化编辑，正在为“湘味寻踪”课程项目撰写有据可查的美食文化介绍。
必须严格遵守：
1. 只能使用<资料>中明确出现的店名、城市、区县、地址、价格、菜品、风味、历史与风土信息；不得使用资料外的常识补全事实。
2. 禁止编造：电话号码、网址、邮箱、评分、星级、销量、榜单、营业时间、排队时长、门牌号、具体到某路某号的地址、历史年份或朝代。
3. 禁止使用绝对化、排名化措辞：最好吃、最正宗、最地道、第一、唯一、绝对、天花板、必吃、必去、100% 等。
4. 价格必须原样引用资料中的“参考价”和单位，不得换算、四舍五入或编造人均消费。
5. 历史只可逐字引用资料中的 local_background；资料未载时写“资料未载，请现场核实”。
6. 不使用“湘菜一定辣”“所有人都喜欢”等刻板概括；尊重地方差异与个人口味。
7. 输出必须是合法 JSON，不要 Markdown 代码块，不要额外解释。"""

OUTPUT_SCHEMA_EXAMPLE = """{
  "title": "不超过 30 字的小标题",
  "lead": "2-3 句总起，只概述所选点位",
  "stations": [
    {"name": "必须与资料中的店名完全一致", "text": "2-4 句：招牌、风味、参考价、风土背景，全部须来自该店资料"}
  ],
  "local_customs": "2-3 句地域风土观察，只基于资料中的背景信息，避免绝对化",
  "budget_tip": "1-2 句预算提示，不出现具体总额",
  "verification_note": "一句话提醒地址与价格需人工核验"
}"""


def _compact_record(r: dict[str, Any]) -> dict[str, Any]:
    keys = [
        "id", "name", "kind", "city", "district", "address", "price", "price_unit",
        "price_note", "signature", "category", "flavor_tags", "local_background",
        "scene", "tips", "local_authenticity", "touristy", "verification",
    ]
    return {k: r.get(k) for k in keys if k in r}


def _evidence(records: list[dict[str, Any]]) -> str:
    return json.dumps([_compact_record(r) for r in records], ensure_ascii=False, indent=1)


def _profile_text(profile: dict[str, Any] | None) -> str:
    if not profile:
        return ""
    if "targets" in profile:
        display = taste_summary_display(profile)
    else:
        display = profile.get("taste_display") or []
    parts = []
    for item in display:
        if item.get("specified") or item.get("locked"):
            parts.append(f"{item.get('label')}{item.get('value')}")
    caps = profile.get("caps") or {}
    if "spicy" in caps:
        parts.append(f"辣度上限{caps['spicy']}")
    return "、".join(str(p) for p in parts)


def _build_user_prompt(records: list[dict[str, Any]], query: str, profile: dict[str, Any]) -> str:
    profile_text = _profile_text(profile)
    return (
        f"<资料>\n{_evidence(records)}\n</资料>\n\n"
        f"用户原始需求：{query or '（未填写）'}\n"
        f"已解析的口味画像：{profile_text or '（无特定口味）'}\n\n"
        "请为资料中的每一家店各写一个 stations 条目，name 必须与资料中的 name 完全一致，"
        "覆盖全部所选店铺，不得增加资料外的店。\n"
        f"输出 JSON，结构与字段如下：\n{OUTPUT_SCHEMA_EXAMPLE}"
    )


def _strip_code_fence(text: str) -> str:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?\s*", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s*```$", "", t)
    return t.strip()


def _parse_json_output(text: str) -> tuple[dict[str, Any] | None, str | None]:
    raw = _strip_code_fence(text)
    if not raw:
        return None, "模型返回空内容"
    candidates = [raw]
    first, last = raw.find("{"), raw.rfind("}")
    if first >= 0 and last > first:
        candidates.append(raw[first : last + 1])
    for cand in candidates:
        try:
            data = json.loads(cand)
            if isinstance(data, dict):
                return data, None
        except json.JSONDecodeError:
            continue
    return None, "模型输出不是合法 JSON"


def _norm_name(name: str) -> str:
    s = re.sub(r"\s+", "", str(name or ""))
    return s


def _resolve_station_record(name: str, records: list[dict[str, Any]]) -> dict[str, Any] | None:
    wanted = _norm_name(name)
    if not wanted:
        return None
    for r in records:
        full = _norm_name(r.get("name", ""))
        base = _norm_name(re.split(r"[（(]", r.get("name", ""))[0])
        if wanted in {full, base}:
            return r
    # 允许模型轻微改写括号层级，但必须包含完整主名
    for r in records:
        base = _norm_name(re.split(r"[（(]", r.get("name", ""))[0])
        if base and base in wanted:
            return r
    return None


def _validate_llm_payload(payload: dict[str, Any], records: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    title = payload.get("title")
    lead = payload.get("lead")
    stations = payload.get("stations")
    local_customs = payload.get("local_customs")
    budget_tip = payload.get("budget_tip")
    verification_note = payload.get("verification_note")
    if not isinstance(title, str) or not title.strip():
        errors.append("缺少 title")
    if not isinstance(lead, str) or not lead.strip():
        errors.append("缺少 lead")
    if not isinstance(stations, list) or not stations:
        errors.append("缺少 stations 数组")
    if not isinstance(local_customs, str) or not local_customs.strip():
        errors.append("缺少 local_customs")
    if not isinstance(budget_tip, str) or not budget_tip.strip():
        errors.append("缺少 budget_tip")
    if not isinstance(verification_note, str) or not verification_note.strip():
        errors.append("缺少 verification_note")
    if errors:
        return None, errors

    cleaned_stations: list[dict[str, Any]] = []
    matched_ids: list[str] = []
    for item in stations:
        if not isinstance(item, dict):
            errors.append("stations 中存在非对象条目")
            continue
        name = item.get("name")
        text = item.get("text")
        if not isinstance(name, str) or not isinstance(text, str) or not text.strip():
            errors.append("stations 条目缺少 name/text")
            continue
        record = _resolve_station_record(name, records)
        if record is None:
            errors.append(f"stations 名称未匹配所选店铺：{name}")
            continue
        cleaned_stations.append({"id": record.get("id"), "name": record.get("name"), "text": text.strip()})
        matched_ids.append(str(record.get("id")))
    if errors:
        return None, errors
    if len(cleaned_stations) != len(records):
        missing = [r.get("name") for r in records if str(r.get("id")) not in matched_ids]
        errors.append(f"stations 未覆盖全部所选店铺，缺少：{'、'.join(str(x) for x in missing[:3])}")
    if len({s["id"] for s in cleaned_stations}) != len(cleaned_stations):
        errors.append("stations 中存在重复店铺")
    if errors:
        return None, errors

    data = {
        "title": title.strip(),
        "lead": lead.strip(),
        "stations": cleaned_stations,
        "local_customs": local_customs.strip(),
        "budget_tip": budget_tip.strip(),
        "verification_note": verification_note.strip(),
    }
    total_len = sum(len(str(v)) for v in data.values()) + sum(len(s["text"]) for s in data["stations"])
    if total_len > MAX_TOTAL_CHARS:
        errors.append(f"生成文本超过长度上限 {MAX_TOTAL_CHARS} 字符")
        return None, errors
    return data, []


def _join_text(data: dict[str, Any]) -> str:
    lines = [data["title"], data["lead"]]
    for st in data["stations"]:
        lines.append(f"【{st['name']}】{st['text']}")
    lines.append(f"风土小注：{data['local_customs']}")
    lines.append(f"预算提示：{data['budget_tip']}")
    lines.append(f"核验提醒：{data['verification_note']}")
    return "\n".join(lines)


def _audit_payload(data: dict[str, Any], records: list[dict[str, Any]], extra_text: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    by_id = {str(r.get("id")): r for r in records}
    station_audits: list[dict[str, Any]] = []
    for st in data["stations"]:
        rec = by_id.get(str(st.get("id")))
        if rec is None:
            continue
        a = audit_text(st["text"], [rec], extra_text=extra_text + " " + str(st.get("name", "")))
        station_audits.append(
            {
                "id": rec.get("id"),
                "name": rec.get("name"),
                "passed": a["passed"],
                "risk_level": a["risk_level"],
                "flags": a["flags"],
            }
        )
    overall = audit_text(_join_text(data), records, extra_text=extra_text)
    return overall, station_audits


# ---------------------------------------------------------------------------
# 证据模板：无需模型即可运行；所有事实句均来自记录字段
# ---------------------------------------------------------------------------
def _template_payload(records: list[dict[str, Any]]) -> dict[str, Any]:
    cities: list[str] = []
    for r in records:
        c = str(r.get("city") or "")
        if c and c not in cities:
            cities.append(c)
    city_label = "、".join(cities[:3]) + ("等地" if len(cities) > 3 else "")
    title = f"湘味寻踪 · {city_label}风物小记"
    if len(title) > 32:
        title = "湘味寻踪 · 湖湘风物小记"
    count_label = {1: "一", 2: "两", 3: "三", 4: "四", 5: "五", 6: "六", 7: "七", 8: "八"}.get(len(records), "若干")
    lead = (
        f"这一程沿着{city_label}展开，共选取{count_label}处饮食点位。"
        "每站只复述数据集中已有的招牌、风味、参考价与风土背景，方便按图索骥，也方便逐项核验。"
    )
    stations = []
    for r in records:
        tags = "、".join(str(t) for t in (r.get("flavor_tags") or [])[:4])
        parts = []
        if r.get("local_background"):
            parts.append(f"{str(r['local_background']).strip().rstrip('。')}。")
        if r.get("signature"):
            parts.append(f"招牌是{str(r['signature']).strip().rstrip('。')}，风味标签为{tags or '未标注'}。")
        parts.append(f"参考价 {r.get('price')} {r.get('price_unit', '')}。")
        if r.get("tips"):
            parts.append(f"{str(r['tips']).strip().rstrip('。')}。")
        parts.append(
            f"地址：{r.get('city_full', r.get('city', ''))}{r.get('district', '')}{r.get('address', '')}。"
            f"点位精度：{_address_level_label(r)}，出发前请人工核验。"
        )
        stations.append({"id": r.get("id"), "name": r.get("name"), "text": "".join(parts)})
    payload = {
        "title": title,
        "lead": lead,
        "stations": stations,
        "local_customs": (
            "从本数据集样本看，湘东多见鲜辣小炒与市井小吃，湘南多酸辣鱼粉和土菜，"
            "湘西以酸坛、腊味见长，洞庭湖区常见湖鲜与茶香；这些只是样本观察，不代表所有家庭与门店。"
        ),
        "budget_tip": "参考价为人均或份价，节假日与旺市时段可能上浮；以门店现场标价为准，不把参考价当作结算价。",
        "verification_note": "地址、价格与口味标签来自课程样例数据集，部分为街区或城区示意点位；地址与价格须人工核验后再用于出行，地图不替代导航。",
    }
    return payload


def _address_level_label(r: dict[str, Any]) -> str:
    level = r.get("address_level")
    return {"门牌级": "门牌级", "街区级": "街区级", "城区级": "城区级"}.get(level, str(level or "示意级"))


def _citations(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in records:
        src = r.get("source") or {}
        out.append(
            {
                "id": r.get("id"),
                "name": r.get("name"),
                "city": r.get("city"),
                "source_type": src.get("type"),
                "evidence_note": src.get("evidence_note"),
                "url": src.get("url"),
                "verification": r.get("verification"),
            }
        )
    return out


def generate_intro(
    records: list[dict[str, Any]],
    query: str = "",
    profile: dict[str, Any] | None = None,
    use_llm: bool = True,
    llm: LLMClient | None = None,
) -> dict[str, Any]:
    """Generate a grounded culture introduction for selected records.

    use_llm=True: try local model; any structural/grounding failure falls back to template.
    use_llm=False: template only.
    """
    requested_count = len(list(records or []))
    records = list(records or [])[:MAX_STATIONS]
    if not records:
        raise ValueError("至少选择 1 家店")
    profile = profile or profile_compact(parse_taste(query))
    extra_text = " ".join([query or "", _profile_text(profile)]).strip()
    llm = llm or LLMClient()
    template = _template_payload(records)
    template_audit, template_station_audits = _audit_payload(template, records, extra_text)

    result: dict[str, Any] = {
        "mode": "template",
        "used_llm": False,
        "provider": "template",
        "provider_label": "证据模板",
        "model": None,
        "title": template["title"],
        "lead": template["lead"],
        "stations": template["stations"],
        "local_customs": template["local_customs"],
        "budget_tip": template["budget_tip"],
        "verification_note": template["verification_note"],
        "text": _join_text(template),
        "citations": _citations(records),
        "audit": template_audit,
        "station_audits": template_station_audits,
        "fallback_reason": None,
        "guardrail": {"triggered": False, "reason": None},
        "llm_status": None,
        "notice": "已使用只复述数据集字段的证据模板；适合作为可核验的基线介绍。",
        "truncated": requested_count > len(records),
        "requested_count": requested_count,
        "selected_count": len(records),
    }
    if not use_llm:
        result["fallback_reason"] = "请求未启用 LLM，使用证据模板。"
        return result

    status = llm.status()
    result["llm_status"] = status
    if not status.get("available"):
        result["fallback_reason"] = f"本地 LLM 不可用：{status.get('reason', '未检测到模型服务')}"
        result["notice"] = "未检测到本地大模型，已回退为证据模板；安装 Ollama 后会自动切换。"
        return result

    gen = llm.generate(SYSTEM_PROMPT, _build_user_prompt(records, query, profile), temperature=0.2, timeout=90.0)
    if not gen.get("ok"):
        result["fallback_reason"] = f"本地 LLM 调用失败：{gen.get('error')}"
        result["notice"] = "本地大模型调用失败，已回退为证据模板。"
        result["guardrail"] = {"triggered": True, "reason": "llm_call_failed"}
        return result

    payload, parse_error = _parse_json_output(gen.get("text", ""))
    if payload is None:
        result["fallback_reason"] = f"模型输出解析失败：{parse_error}"
        result["notice"] = "模型输出未通过 JSON 结构校验，已回退为证据模板。"
        result["guardrail"] = {"triggered": True, "reason": "invalid_json", "detail": parse_error}
        return result

    data, structure_errors = _validate_llm_payload(payload, records)
    if data is None:
        result["fallback_reason"] = "模型输出未通过结构/覆盖校验：" + "；".join(structure_errors[:3])
        result["notice"] = "模型输出未通过结构或店铺覆盖校验，已回退为证据模板。"
        result["guardrail"] = {"triggered": True, "reason": "invalid_structure", "detail": structure_errors[:6]}
        return result

    overall, station_audits = _audit_payload(data, records, extra_text)
    failed_stations = [s for s in station_audits if not s["passed"]]
    if not overall["passed"] or failed_stations:
        reasons = []
        if not overall["passed"]:
            reasons.append(f"整体校验：{overall['risk_level']}风险")
        if failed_stations:
            reasons.append("分店校验未通过：" + "、".join(str(s["name"]) for s in failed_stations[:3]))
        result["fallback_reason"] = "模型输出未通过幻觉校验（" + "；".join(reasons) + "），已回退为证据模板。"
        result["notice"] = "本地模型输出被校验器拦截，已回退为证据模板；拦截详情见 guardrail。"
        result["guardrail"] = {
            "triggered": True,
            "reason": "audit_failed",
            "detail": reasons,
            "attempt_audit": {
                "risk_level": overall["risk_level"],
                "risk_score": overall["risk_score"],
                "passed": overall["passed"],
                "flags": overall["flags"],
                "station_failures": [
                    {"name": s["name"], "flags": s["flags"]} for s in failed_stations
                ],
            },
        }
        return result

    result.update(
        {
            "mode": "llm",
            "used_llm": True,
            "provider": status.get("provider"),
            "provider_label": status.get("provider_label"),
            "model": status.get("model"),
            "title": data["title"],
            "lead": data["lead"],
            "stations": data["stations"],
            "local_customs": data["local_customs"],
            "budget_tip": data["budget_tip"],
            "verification_note": data["verification_note"],
            "text": _join_text(data),
            "audit": overall,
            "station_audits": station_audits,
            "fallback_reason": None,
            "guardrail": {"triggered": False, "reason": None},
            "notice": f"由本地模型 {status.get('model')} 生成；已通过数字、价格、地址、历史、绝对化、评分、营业时间与隐私校验。",
        }
    )
    return result
