"""Load / normalize case rows from built-in JSON or uploaded CSV/JSON."""

from __future__ import annotations

import json
from io import BytesIO
from typing import Any

import pandas as pd

REQUIRED = ("text", "target", "gold_majority")


def _normalize_row(raw: dict[str, Any], idx: int) -> dict[str, Any]:
    text = str(raw.get("text", "")).strip()
    target = str(raw.get("target", "")).strip()
    if not text or not target:
        raise ValueError(f"Row {idx}: text and target are required")
    gold = int(raw["gold_majority"])
    if gold < 1 or gold > 5:
        raise ValueError(f"Row {idx}: gold_majority must be 1–5")

    offline = raw.get("offline_model_score", raw.get("model_score"))
    offline_score = int(offline) if offline not in (None, "") else gold

    failure = raw.get("failure_tag")
    if failure in ("", "null", "None"):
        failure = None

    return {
        "id": str(raw.get("id") or f"up_{idx:03d}"),
        "text": text,
        "target": target,
        "base": str(raw.get("base") or ""),
        "morph": str(raw.get("morph") or ""),
        "form": str(raw.get("form") or ""),
        "gold_majority": gold,
        "offline_model_score": offline_score,
        "failure_tag": failure,
        "note": str(raw.get("note") or ""),
    }


def cases_from_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [_normalize_row(r, i) for i, r in enumerate(records)]


def parse_uploaded_bytes(name: str, data: bytes) -> list[dict[str, Any]]:
    name_l = name.lower()
    if name_l.endswith(".json"):
        payload = json.loads(data.decode("utf-8"))
        if isinstance(payload, dict) and "cases" in payload:
            records = payload["cases"]
        elif isinstance(payload, list):
            records = payload
        else:
            raise ValueError("JSON must be a list of cases or an object with key 'cases'")
        return cases_from_records(records)

    if name_l.endswith(".csv"):
        df = pd.read_csv(BytesIO(data))
        missing = [c for c in REQUIRED if c not in df.columns]
        if missing:
            raise ValueError(f"CSV missing columns: {missing}")
        records = df.to_dict(orient="records")
        return cases_from_records(records)

    raise ValueError("Only .json or .csv uploads are supported")


def sample_upload_template_csv() -> str:
    return (
        "id,text,target,form,morph,gold_majority,offline_model_score,failure_tag,note\n"
        "demo_01,今天天气热乎乎的。,热乎乎,reduplicated,ABB,4,4,,clear positive\n"
        "demo_02,冷冰冰的玩笑其实是夸他。,冷冰冰,reduplicated,ABB,4,2,irony,playful not literal\n"
    )
