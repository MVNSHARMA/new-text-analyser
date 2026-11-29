"""LLM access. One configured model (GROQ_MODEL) with optional fallbacks; the model that answered is always returned."""
from __future__ import annotations
import json, logging, os
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Protocol
from .config import Settings, get_settings

log = logging.getLogger("lexanalyze.rag")

class LLMUnavailable(RuntimeError): pass

@dataclass
class LLMResult:
    text: str
    model: str

class LLM(Protocol):
    def complete(self, messages: List[Dict[str, str]], max_tokens: int = 800, temperature: float = 0.0) -> LLMResult: ...

class GroqLLM:
    def __init__(self, settings: Optional[Settings] = None, client: Any = None):
        self.settings = settings or get_settings(); self._client = client
    def _get_client(self):
        if self._client is None:
            key = os.environ.get("GROQ_API_KEY", "")
            if not key: raise LLMUnavailable("GROQ_API_KEY is not configured on the server")
            from groq import Groq
            self._client = Groq(api_key=key)
        return self._client
    def complete(self, messages, max_tokens: int = 800, temperature: float = 0.0) -> LLMResult:
        models = [self.settings.groq_model, *self.settings.groq_fallback_models]
        last: Optional[Exception] = None
        for m in models:
            try:
                r = self._get_client().chat.completions.create(model=m, messages=messages, max_tokens=max_tokens, temperature=temperature)
                text = (r.choices[0].message.content or "").strip()
                if text: return LLMResult(text, getattr(r, "model", None) or m)
            except LLMUnavailable: raise
            except Exception as exc:  # noqa: BLE001
                log.warning("LLM call failed with model %s: %s", m, exc); last = exc
        raise LLMUnavailable(f"All configured models failed ({', '.join(models)}); last error: {last}")

def parse_json_object(raw: str) -> Optional[Dict[str, Any]]:
    if "```json" in raw: raw = raw.split("```json")[1].split("```")[0]
    elif "```" in raw: raw = raw.split("```")[1].split("```")[0]
    s, e = raw.find("{"), raw.rfind("}")
    if s == -1 or e <= s: return None
    try: return json.loads(raw[s:e + 1])
    except json.JSONDecodeError: return None
