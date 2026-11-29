"""Thin Groq wrapper with ONE fixed model per run (no silent fallback) and the model id the API reports."""
from __future__ import annotations
import json, os, time
from typing import Any, Dict, Optional, Tuple

_client = None

def client():
    global _client
    if _client is None:
        from groq import Groq
        key = os.environ.get("GROQ_API_KEY", "")
        if not key:
            raise RuntimeError("GROQ_API_KEY is not set")
        _client = Groq(api_key=key)
    return _client

def complete(prompt: str, model: str, temperature: float = 0.0,
             max_tokens: int = 1500, retries: int = 3) -> Tuple[str, str, float]:
    """Return (text, model_id_reported_by_api, latency_seconds). Raises after `retries` failures."""
    last: Optional[Exception] = None
    for i in range(retries):
        try:
            t0 = time.time()
            r = client().chat.completions.create(
                model=model, temperature=temperature, max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}])
            return (r.choices[0].message.content or "").strip(), getattr(r, "model", model), time.time() - t0
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 ** i)
    raise last  # type: ignore[misc]

def parse_json(raw: str) -> Optional[Dict[str, Any]]:
    if "```json" in raw:
        raw = raw.split("```json")[1].split("```")[0]
    elif "```" in raw:
        raw = raw.split("```")[1].split("```")[0]
    s, e = raw.find("{"), raw.rfind("}")
    if s == -1 or e <= s:
        return None
    try:
        return json.loads(raw[s:e + 1])
    except json.JSONDecodeError:
        return None
