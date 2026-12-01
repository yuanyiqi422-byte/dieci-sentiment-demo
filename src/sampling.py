"""Stratified spot-check sampling for consistency audit demos."""

from __future__ import annotations

import random
from collections import defaultdict
from typing import Any, Mapping, Sequence


def stratified_sample(
    cases: Sequence[Mapping[str, Any]],
    n: int,
    strata_key: str = "morph",
    seed: int = 42,
) -> list[dict[str, Any]]:
    """Draw up to n cases with roughly equal quota per stratum.

    Used to demonstrate spot-check / human-audit sampling over a pool,
    not grammar-error detection.
    """
    if n <= 0 or not cases:
        return []
    if n >= len(cases):
        return [dict(c) for c in cases]

    buckets: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for c in cases:
        raw = c.get(strata_key)
        label = "（无标签）" if raw in (None, "") else str(raw)
        buckets[label].append(c)

    rng = random.Random(seed)
    labels = sorted(buckets.keys())
    per = max(1, n // max(len(labels), 1))
    picked: list[dict[str, Any]] = []
    used_ids: set[str] = set()

    for label in labels:
        pool = list(buckets[label])
        rng.shuffle(pool)
        for c in pool[:per]:
            cid = str(c.get("id", ""))
            if cid in used_ids:
                continue
            picked.append(dict(c))
            used_ids.add(cid)
            if len(picked) >= n:
                return picked

    remainder = [dict(c) for c in cases if str(c.get("id", "")) not in used_ids]
    rng.shuffle(remainder)
    for c in remainder:
        if len(picked) >= n:
            break
        picked.append(c)
    return picked


def strata_coverage(
    cases: Sequence[Mapping[str, Any]],
    strata_key: str = "morph",
) -> list[dict[str, Any]]:
    counts: dict[str, int] = defaultdict(int)
    for c in cases:
        raw = c.get(strata_key)
        label = "（无标签）" if raw in (None, "") else str(raw)
        counts[label] += 1
    return [{"stratum": k, "n": counts[k]} for k in sorted(counts.keys())]
