"""Thin Groq wrapper: ONE fixed model per run (no silent fallback), the model id the API reports,
patient handling of rate limits, and a usage log.

Environment variables (all optional):
  LEXEVAL_MAX_TOKENS        output token limit per call (default 1500; reasoning models need more, e.g. 6000)
  LEXEVAL_REASONING_EFFORT  low | medium | high  (sent only if set)
  LEXEVAL_MAX_WAIT_S        longest single wait for a rate limit, in seconds (default 1800); a longer wait stops the run
  LEXEVAL_SESSION_TOKENS    stop cleanly after this many tokens in THIS run (default: no cap)
  LEXEVAL_STOP_AT_DAILY     set to 1 to stop at the daily token limit instead of waiting for it to roll over
  LEXEVAL_CACHE             folder for saved answers and the usage log (default eval_cache)
"""
from __future__ import annotations
import json, os, re, sys, time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

_client = None
LAST: Dict[str, Any] = {}   # details of the most recent call (finish_reason, token usage)
TRUNCATED_CALLS = 0         # calls whose output hit the token limit
SESSION_TOKENS_USED = 0

class DailyLimitReached(RuntimeError):
    """The provider's token limit (or our own session cap) was reached; finished work is saved."""

def client():
    global _client
    if _client is None:
        from groq import Groq
        key = os.environ.get("GROQ_API_KEY", "")
        if not key:
            raise RuntimeError("GROQ_API_KEY is not set")
        _client = Groq(api_key=key)
    return _client

def wait_seconds(msg: str) -> Optional[float]:
    """Parse 'Please try again in 2m26.4s' / '7.5s' / '645ms' / '1h2m3s' from a rate-limit message."""
    m = re.search(r"try again in\s+([0-9hms.]+)", msg)
    if not m:
        return None
    total, found = 0.0, False
    for num, unit in re.findall(r"([\d.]+)(ms|h|m|s)", m.group(1)):
        found = True
        total += float(num) * {"h": 3600, "m": 60, "s": 1, "ms": 0.001}[unit]
    return total if found else None

def _log_usage(model: str, usage: Any) -> None:
    try:
        d = Path(os.environ.get("LEXEVAL_CACHE", "eval_cache")); d.mkdir(parents=True, exist_ok=True)
        rec = {"t": time.time(), "model": model, "prompt_tokens": getattr(usage, "prompt_tokens", None),
               "completion_tokens": getattr(usage, "completion_tokens", None), "total_tokens": getattr(usage, "total_tokens", None)}
        with open(d / "usage.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
    except Exception:  # noqa: BLE001  logging must never break a run
        pass

def complete(prompt: str, model: str, temperature: float = 0.0,
             max_tokens: Optional[int] = None, retries: int = 3) -> Tuple[str, str, float]:
    """Return (text, model_id_reported_by_api, latency_seconds)."""
    global TRUNCATED_CALLS, SESSION_TOKENS_USED
    max_tokens = max_tokens or int(os.environ.get("LEXEVAL_MAX_TOKENS", "1500"))
    max_wait = float(os.environ.get("LEXEVAL_MAX_WAIT_S", "1800"))
    cap = os.environ.get("LEXEVAL_SESSION_TOKENS", "").strip()
    extra = {}
    effort = os.environ.get("LEXEVAL_REASONING_EFFORT", "").strip()
    if effort:
        extra["extra_body"] = {"reasoning_effort": effort}
    attempt, waits, last = 0, 0, None
    while attempt < retries:
        if cap and SESSION_TOKENS_USED >= int(cap):
            raise DailyLimitReached(f"session token cap reached ({SESSION_TOKENS_USED} >= {cap})")
        try:
            t0 = time.time()
            r = client().chat.completions.create(
                model=model, temperature=temperature, max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}], **extra)
            ch = r.choices[0]
            text = (ch.message.content or "").strip()
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
            usage = getattr(r, "usage", None)
            LAST.update(finish_reason=getattr(ch, "finish_reason", None), usage=usage, chars=len(text))
            SESSION_TOKENS_USED += int(getattr(usage, "total_tokens", 0) or 0)
            _log_usage(model, usage)
            if getattr(ch, "finish_reason", None) == "length":
                TRUNCATED_CALLS += 1
                print(f"WARNING: output hit the token limit ({max_tokens}); raise LEXEVAL_MAX_TOKENS", file=sys.stderr)
            return text, getattr(r, "model", model), time.time() - t0
        except Exception as e:  # noqa: BLE001
            last, msg = e, str(e)
            if type(e).__name__ == "RateLimitError" or "rate limit" in msg.lower() or "rate_limit" in msg.lower():
                if "tokens per day" in msg.lower() and os.environ.get("LEXEVAL_STOP_AT_DAILY") == "1":
                    raise DailyLimitReached(msg) from e       # stop instead of waiting for the daily limit to roll over
                w = wait_seconds(msg)
                if w is None:
                    w = 20.0
                waits += 1
                if w > max_wait or waits > 500:
                    raise DailyLimitReached(msg) from e
                print(f"rate limit: waiting {w + 2:.0f}s, then retrying (nothing is lost)", file=sys.stderr, flush=True)
                time.sleep(w + 2)
                continue                      # a rate-limit wait does not use up a retry
            attempt += 1
            time.sleep(2 ** attempt)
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
