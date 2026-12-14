"""
OpenAI 兼容大模型客户端封装：
  - 统一适配 DeepSeek / 阿里云百炼 / 硅基流动 / 智谱 GLM / Gemini / OpenAI。
  - 支持 JSON Structured Output，若兼容接口报错不支持 response_format 自动优雅降级。
  - 内置指数退避重试、Token 统计与耗时埋点。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any

from openai import APIConnectionError, APITimeoutError, BadRequestError, InternalServerError, OpenAI, RateLimitError

from app.config import Settings, get_settings


@dataclass
class LLMJsonResult:
    data: dict[str, Any]
    raw_text: str
    prompt_tokens: int
    completion_tokens: int
    duration_ms: float
    model: str


def extract_json_object(text: str) -> dict[str, Any]:
    """容错解析模型输出的 JSON 对象（兼容 ```json 代码块与前后多余解释文本）。"""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("LLM 返回为空，无法解析 JSON。")

    # 1. 直接解析
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    # 2. 尝试提取 fenced code block
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        try:
            parsed = json.loads(fence_match.group(1))
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    # 3. 提取最外层花括号
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = raw[start : end + 1]
        parsed = json.loads(candidate)
        if isinstance(parsed, dict):
            return parsed

    raise ValueError(f"无法从模型输出中提取有效 JSON 对象：{raw[:240]}")


class LLMClient:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client: OpenAI | None = None

    @property
    def is_configured(self) -> bool:
        return self.settings.has_valid_llm_key

    def _get_client(self) -> OpenAI:
        if not self.is_configured:
            raise RuntimeError(
                "尚未配置有效的大模型 API Key，请在 backend/.env 中设置 LLM_API_KEY、LLM_BASE_URL 与 LLM_MODEL。"
            )
        if self._client is None:
            self._client = OpenAI(
                api_key=self.settings.llm_api_key,
                base_url=self.settings.llm_base_url,
                timeout=float(self.settings.llm_timeout_sec),
                max_retries=0,
            )
        return self._client

    def chat_json(
        self,
        messages: list[dict[str, str]],
        temperature: float | None = None,
        max_tokens: int = 1400,
    ) -> LLMJsonResult:
        client = self._get_client()
        temp = self.settings.llm_temperature if temperature is None else temperature
        use_json_mode = True
        last_exc: Exception | None = None

        t0 = time.perf_counter()
        for attempt in range(3):
            try:
                kwargs: dict[str, Any] = {
                    "model": self.settings.llm_model,
                    "messages": messages,
                    "temperature": temp,
                    "max_tokens": max_tokens,
                }
                if use_json_mode:
                    kwargs["response_format"] = {"type": "json_object"}

                resp = client.chat.completions.create(**kwargs)
                content = (resp.choices[0].message.content or "").strip()
                usage = resp.usage
                p_tok = int(getattr(usage, "prompt_tokens", 0) or 0)
                c_tok = int(getattr(usage, "completion_tokens", 0) or 0)
                data = extract_json_object(content)
                return LLMJsonResult(
                    data=data,
                    raw_text=content,
                    prompt_tokens=p_tok,
                    completion_tokens=c_tok,
                    duration_ms=round((time.perf_counter() - t0) * 1000, 2),
                    model=resp.model or self.settings.llm_model,
                )
            except BadRequestError as exc:
                # 部分兼容网关不支持 response_format=json_object，降级重试
                if use_json_mode and "response_format" in str(exc).lower():
                    use_json_mode = False
                    last_exc = exc
                    continue
                raise
            except (RateLimitError, APITimeoutError, APIConnectionError, InternalServerError, ValueError) as exc:
                last_exc = exc
                if attempt < 2:
                    time.sleep(0.8 * (2**attempt))
                    continue
                raise

        assert last_exc is not None
        raise last_exc
