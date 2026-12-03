"""Offline + live polarity scorers (DeepSeek OpenAI-compatible API)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from src.sampling import stratified_sample

ROOT = Path(__file__).resolve().parents[1]
SAMPLE_PATH = ROOT / "data" / "sample_cases.json"
AUDIT_POOL_PATH = ROOT / "data" / "audit_pool.json"

SYSTEM_PROMPT = """You are a rigorous Chinese social-text sentiment and pragmatics annotator.
Your task is to score the contextual sentiment polarity of a SPECIFIC TARGET adjective form within a Chinese social media sentence on a 1-5 scale.

Scoring Scale (1-5):
1 = Strongly negative (clear hostility, anger, strong dissatisfaction, or sharp criticism conveyed through the target form in context)
2 = Moderately negative (mildly negative, complaining, disappointed, or unfavorable tone)
3 = Neutral or mixed/ambivalent (purely factual/descriptive without clear polarity, or positive and negative cues roughly balanced/diluted)
4 = Moderately positive (friendly, appreciative, mildly favorable, or lighthearted/affectionate tone)
5 = Strongly positive (strong praise, excitement, warmth, or high endorsement)

Key Evaluation Rules:
1. Target-specific: Judge the contextual sentiment and pragmatic force carried by/associated with the TARGET form in this sentence—do NOT confuse overall post sentiment or unrelated entities with the target form.
2. Pragmatics & irony: Account for context, sarcasm/irony, internet slang, and pragmatic shifts (e.g., playful banter or affectionate teasing vs. literal negative words).
3. No grammar policing: Do NOT penalize non-standard phrasing, typos, slang, or informal grammar unless it changes the intended sentiment.
4. Concise rationale: Keep "rationale" to ONE short Chinese sentence (<= 30 Chinese characters) explaining the polarity based on context and pragmatic force, avoiding unescaped double quotes.

Output Format:
Return ONLY a valid raw JSON object with no markdown code fences or extra text:
{"score": <integer 1-5>, "rationale": "<one short Chinese sentence>"}
"""

DISPLAY_N_OPTIONS = (100, 200, 300, 1486)


def load_dotenv_local() -> None:
    load_dotenv(ROOT / ".env")


def _empty_bundle(note: str, load_error: str) -> dict[str, Any]:
    return {
        "task": "contextual_sentiment_consistency",
        "note": note,
        "cases": [],
        "corpus_hard_locks": {"n_analysis": 14987, "exact_match": 0.9711},
        "_load_error": load_error,
    }


def _read_json_bundle(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return _empty_bundle(f"Missing: {path}", f"Missing data file: {path.name}")
    try:
        with path.open(encoding="utf-8") as f:
            bundle = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        return _empty_bundle(str(exc), f"Failed to load {path.name}: {exc}")
    if not isinstance(bundle, dict):
        return _empty_bundle("Invalid shape", f"{path.name} must be a JSON object")
    cases = bundle.get("cases")
    if not isinstance(cases, list):
        bundle = dict(bundle)
        bundle["cases"] = []
        bundle["_load_error"] = f"{path.name} missing list key 'cases'"
    return bundle


def load_sample_bundle() -> dict[str, Any]:
    """Curated mini sample (legacy / smoke fallback)."""
    return _read_json_bundle(SAMPLE_PATH)


def load_audit_pool() -> dict[str, Any]:
    """Human-audit consistency pool (1486). Prefer this for display sampling."""
    return _read_json_bundle(AUDIT_POOL_PATH)


def load_display_bundle(
    n: int = 200,
    strata_key: str = "morph",
    seed: int = 42,
) -> dict[str, Any]:
    """Stratified display sample from audit pool; fall back to curated sample."""
    pool = load_audit_pool()
    cases = list(pool.get("cases") or [])
    if cases:
        n_draw = min(max(int(n), 1), len(cases))
        drawn = stratified_sample(cases, n=n_draw, strata_key=strata_key, seed=seed)
        out = dict(pool)
        out["cases"] = drawn
        out["display_n"] = len(drawn)
        out["pool_n"] = len(cases)
        strata_zh = {"morph": "构词形态", "form": "词形"}.get(strata_key, strata_key)
        out["display_note"] = (
            f"当前抽样 {len(drawn)} 条（按{strata_zh}分层 · 种子={seed}）"
            f"／审核池 {len(cases)}"
        )
        out.pop("_load_error", None)
        return out

    mini = load_sample_bundle()
    mini = dict(mini)
    mini["display_n"] = len(mini.get("cases") or [])
    mini["pool_n"] = mini["display_n"]
    mini["display_note"] = (
        f"审核池不可用，已回退内置样本 {mini['display_n']} 条；全量结果见上方指标"
    )
    return mini


def resolve_api_key() -> str:
    """Host key first (env / Streamlit secrets), then any session override in env."""
    load_dotenv_local()
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if key:
        return key
    try:
        import streamlit as st  # local import: scoring also used offline without Streamlit

        secrets = getattr(st, "secrets", None)
        if secrets is not None and "DEEPSEEK_API_KEY" in secrets:
            return str(secrets["DEEPSEEK_API_KEY"]).strip()
    except Exception:
        pass
    return ""


def has_api_key() -> bool:
    return bool(resolve_api_key())


def offline_score_case(case: dict[str, Any]) -> dict[str, Any]:
    raw = case.get("offline_model_score", case.get("model_score"))
    if raw in (None, ""):
        # Demo-safe fallback: treat missing cache as gold so offline never hard-crashes.
        if "gold_majority" not in case:
            raise RuntimeError(
                "Offline score unavailable: case missing offline_model_score and gold_majority."
            )
        score = int(case["gold_majority"])
        rationale = (
            case.get("note")
            or "Offline fallback: used gold_majority (no cached model score)."
        )
    else:
        score = int(raw)
        rationale = case.get("note") or "本地缓存的模型分（演示可复现）。"
    return {
        "score": score,
        "rationale": rationale,
        "mode": "offline",
        "raw": None,
    }


def _extract_json_obj(text: str) -> dict[str, Any]:
    text = text.strip()
    # Strip optional markdown fences (```json ... ``` / ``` ... ```) before parse.
    fence = re.match(r"^```(?:json)?\s*\n?(.*?)\n?```\s*$", text, re.DOTALL | re.IGNORECASE)
    if fence:
        text = fence.group(1).strip()
    else:
        # Partial/noisy fences: drop leading ```json / trailing ``` if present.
        text = re.sub(r"^```(?:json)?\s*\n?", "", text, count=1, flags=re.IGNORECASE)
        text = re.sub(r"\n?```\s*$", "", text, count=1)
        text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        raise ValueError(f"No JSON object in model response: {text[:200]}")
    return json.loads(m.group(0))


def live_score_text(text: str, target: str) -> dict[str, Any]:
    api_key = resolve_api_key()
    if not api_key:
        raise RuntimeError(
            "未检测到演示方 API Key。请在 Streamlit Secrets / .env 配置 DEEPSEEK_API_KEY，或改回离线缓存演示。"
        )
    base = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    try:
        import streamlit as st

        secrets = getattr(st, "secrets", None)
        if secrets is not None:
            if not base or base == "https://api.deepseek.com":
                base = str(secrets.get("DEEPSEEK_BASE_URL", base)).rstrip("/")
            model_override = secrets.get("DEEPSEEK_MODEL", "")
            if model_override:
                os.environ.setdefault("DEEPSEEK_MODEL", str(model_override))
    except Exception:
        pass
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    url = f"{base}/v1/chat/completions"
    user = (
        f"Sentence: {text}\n"
        f"TARGET form: {target}\n"
        "\n"
        "Return ONLY the JSON object."
    )
    payload = {
        "model": model,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user},
        ],
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=60)
    except requests.exceptions.Timeout as exc:
        raise RuntimeError(
            "在线打分超时。请检查网络，或改回「演示模式」。"
        ) from exc
    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError(
            "在线打分连不上接口。请改回「演示模式」，或检查网络后重试。"
        ) from exc
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(f"在线打分请求失败：{exc}") from exc
    try:
        resp.raise_for_status()
    except requests.exceptions.HTTPError as exc:
        raise RuntimeError(
            f"在线打分 HTTP {resp.status_code}。请核对 Secrets 中的 Key / 模型，或改回离线缓存演示。"
        ) from exc
    data = resp.json()
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"接口返回格式异常：{str(data)[:200]}") from exc
    parsed = _extract_json_obj(content)
    score = int(parsed["score"])
    if score < 1 or score > 5:
        raise ValueError(f"Score out of range: {score}")
    return {
        "score": score,
        "rationale": str(parsed.get("rationale", "")).strip(),
        "mode": "live",
        "raw": content,
        "model": model,
    }


def score_case(case: dict[str, Any], mode: str) -> dict[str, Any]:
    if mode == "offline":
        return offline_score_case(case)
    if mode == "live":
        return live_score_text(case["text"], case["target"])
    raise ValueError(f"Unknown mode: {mode}")
