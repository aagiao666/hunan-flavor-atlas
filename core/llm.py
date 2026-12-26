# -*- coding: utf-8 -*-
"""本地开源 LLM 连接器：优先 Ollama，其次 OpenAI 兼容端点（vLLM/LM Studio 等）。

绝不调用云端付费 API；未配置/不可达时返回 available=False，由文化介绍模块回退到证据模板。
"""
from __future__ import annotations

import os
import time
from typing import Any

import requests

from .config import env_flag

OLLAMA_DEFAULT_HOST = "http://127.0.0.1:11434"
PREFERRED_MODEL_HINTS = ["qwen2.5", "qwen2", "qwen", "deepseek", "llama3", "llama", "gemma", "mistral", "phi"]


def _pick_model(models: list[str]) -> str | None:
    if not models:
        return None
    lowered = [(m, m.lower()) for m in models]
    for hint in PREFERRED_MODEL_HINTS:
        for original, low in lowered:
            if hint in low:
                return original
    return models[0]


class LLMClient:
    def __init__(self) -> None:
        self._status: dict[str, Any] | None = None
        self._checked_at = 0.0
        self.ttl = 15.0

    # ------------------------------------------------------------------ status
    def _openai_status(self) -> dict[str, Any]:
        base = os.environ.get("HUNAN_LLM_BASE_URL", "http://127.0.0.1:8000/v1").strip().rstrip("/")
        model = os.environ.get("HUNAN_LLM_MODEL", "qwen2.5-7b-instruct").strip()
        key = os.environ.get("HUNAN_LLM_API_KEY", "")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        url = base + "/models"
        try:
            resp = requests.get(url, headers=headers, timeout=(1.0, 2.0))
            if resp.status_code >= 400:
                return {
                    "available": False,
                    "provider": "openai",
                    "model": model,
                    "base_url": base,
                    "reason": f"OpenAI 兼容端点 {base} 返回 HTTP {resp.status_code}",
                }
            data = resp.json()
            models = [m.get("id") for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
            selected = model if (not models or model in models) else (models[0] if models else model)
            return {
                "available": True,
                "provider": "openai",
                "provider_label": "OpenAI 兼容本地端点",
                "model": selected,
                "base_url": base,
                "reason": "检测到本地 OpenAI 兼容端点。",
            }
        except requests.RequestException as exc:
            return {
                "available": False,
                "provider": "openai",
                "model": model,
                "base_url": base,
                "reason": f"无法连接 OpenAI 兼容端点 {base}：{type(exc).__name__}",
            }

    def _ollama_status(self) -> dict[str, Any]:
        host = os.environ.get("OLLAMA_HOST", OLLAMA_DEFAULT_HOST).strip().rstrip("/")
        want = os.environ.get("HUNAN_OLLAMA_MODEL", "").strip()
        try:
            resp = requests.get(host + "/api/tags", timeout=(1.0, 2.0))
            resp.raise_for_status()
            data = resp.json()
            models = [m.get("name") for m in data.get("models", []) if isinstance(m, dict) and m.get("name")]
            if not models:
                return {
                    "available": False,
                    "provider": "ollama",
                    "model": want or None,
                    "base_url": host,
                    "reason": "Ollama 已启动，但没有已拉取的模型。可运行：ollama pull qwen2.5:7b",
                }
            if want and want in models:
                selected = want
            elif want:
                # 允许用户指定带 :latest 或短名称；找不到时回退到自动选择并提示
                selected = _pick_model(models) or models[0]
            else:
                selected = _pick_model(models) or models[0]
            return {
                "available": True,
                "provider": "ollama",
                "provider_label": "Ollama 本地模型",
                "model": selected,
                "base_url": host,
                "reason": f"检测到 Ollama，已选模型 {selected}。",
                "all_models": models[:20],
            }
        except requests.RequestException as exc:
            return {
                "available": False,
                "provider": "ollama",
                "model": want or None,
                "base_url": host,
                "reason": f"未检测到 Ollama 服务（{host}）：{type(exc).__name__}",
            }

    def status(self, force: bool = False) -> dict[str, Any]:
        if not force and self._status is not None and time.time() - self._checked_at < self.ttl:
            return self._status
        forced = os.environ.get("HUNAN_LLM_PROVIDER", "auto").strip().lower()
        if env_flag("HUNAN_LLM_DISABLED", False) or forced in {"none", "off", "disabled", "template"}:
            result = {
                "available": False,
                "provider": "template",
                "provider_label": "证据模板",
                "model": None,
                "base_url": None,
                "reason": "已通过环境变量禁用 LLM，使用证据模板。",
            }
        elif forced == "openai" or (forced == "auto" and os.environ.get("HUNAN_LLM_BASE_URL")):
            result = self._openai_status()
            if not result["available"] and forced == "auto":
                alt = self._ollama_status()
                if alt["available"]:
                    result = alt
        elif forced == "ollama":
            result = self._ollama_status()
        else:  # auto
            result = self._ollama_status()
        self._status = result
        self._checked_at = time.time()
        return result

    # -------------------------------------------------------------- generation
    def generate(self, system: str, user: str, temperature: float = 0.2, timeout: float = 90.0) -> dict[str, Any]:
        st = self.status()
        if not st.get("available"):
            return {"ok": False, "text": "", "error": st.get("reason", "LLM 不可用"), "provider": st.get("provider")}
        provider = st.get("provider")
        model = st.get("model")
        try:
            if provider == "ollama":
                url = st["base_url"].rstrip("/") + "/api/chat"
                payload = {
                    "model": model,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "stream": False,
                    "options": {"temperature": temperature, "num_ctx": 4096, "top_p": 0.9},
                }
                resp = requests.post(url, json=payload, timeout=(2.0, timeout))
                resp.raise_for_status()
                data = resp.json()
                text = (data.get("message") or {}).get("content", "")
                return {"ok": True, "text": text, "error": None, "provider": "ollama", "model": model}
            if provider == "openai":
                url = st["base_url"].rstrip("/") + "/chat/completions"
                key = os.environ.get("HUNAN_LLM_API_KEY", "")
                headers = {"Content-Type": "application/json"}
                if key:
                    headers["Authorization"] = f"Bearer {key}"
                payload = {
                    "model": model,
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                    "temperature": temperature,
                    "stream": False,
                }
                resp = requests.post(url, json=payload, headers=headers, timeout=(2.0, timeout))
                resp.raise_for_status()
                data = resp.json()
                choices = data.get("choices") or []
                text = ""
                if choices:
                    text = (choices[0].get("message") or {}).get("content", "")
                return {"ok": True, "text": text, "error": None, "provider": "openai", "model": model}
            return {"ok": False, "text": "", "error": "未知 provider", "provider": provider}
        except requests.RequestException as exc:
            return {"ok": False, "text": "", "error": f"LLM 请求失败：{type(exc).__name__}: {exc}", "provider": provider}
        except (ValueError, KeyError, TypeError) as exc:
            return {"ok": False, "text": "", "error": f"LLM 响应解析失败：{type(exc).__name__}: {exc}", "provider": provider}
