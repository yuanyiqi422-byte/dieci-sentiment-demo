#!/usr/bin/env python3
"""Offline smoke: Exact Match + slices + hard locks (no API Key required)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.metrics import (  # noqa: E402
    failure_type_counts,
    score_case_rows,
    slice_exact_match,
    thesis_hard_locks,
)
from src.sampling import strata_coverage, stratified_sample  # noqa: E402
from src.scoring import (  # noqa: E402
    load_audit_pool,
    load_display_bundle,
    load_sample_bundle,
    score_case,
)


def _score_rows(cases: list) -> list[dict]:
    rows = []
    for case in cases:
        out = score_case(case, "offline")
        gold = int(case["gold_majority"])
        ms = int(out["score"])
        rows.append(
            {
                **case,
                "model_score": ms,
                "exact_match": ms == gold,
            }
        )
    return rows


def main() -> int:
    locks = thesis_hard_locks()
    assert locks["n_analysis"] == 14987
    assert "97.11%" in locks["exact_match_study"]
    assert locks["discordant_study"] == 43

    # Mini curated sample still works
    mini = load_sample_bundle()["cases"]
    assert len(mini) >= 8
    mini_rows = _score_rows(mini)
    mini_sum = score_case_rows(mini_rows, "model_score")
    assert mini_sum["n_discordant"] >= 1
    assert any(
        r["failure_tag"] == "irony_playful" for r in mini_rows if not r["exact_match"]
    )

    # Audit pool + stratified display
    pool = load_audit_pool()
    pool_cases = pool.get("cases") or []
    assert len(pool_cases) == 1486, f"audit pool size {len(pool_cases)}"
    pool_rows = _score_rows(pool_cases)
    pool_sum = score_case_rows(pool_rows, "model_score")
    assert pool_sum["n_exact"] == 1443
    assert abs(pool_sum["exact_match"] - 0.9711) < 1e-4

    disp = load_display_bundle(n=200, strata_key="morph", seed=42)
    disp_cases = disp["cases"]
    assert len(disp_cases) == 200
    disp_rows = _score_rows(disp_cases)
    form_slices = slice_exact_match(disp_rows, "form")
    fail = failure_type_counts(disp_rows)
    sample = stratified_sample(disp_cases, n=6, strata_key="morph", seed=7)
    cov = strata_coverage(sample, "morph")

    print("smoke_offline OK")
    print(f"  hard_locks: N={locks['n_analysis']} EM={locks['exact_match_study']}")
    print(
        f"  mini_EM: {mini_sum['exact_match_pct']}% "
        f"({mini_sum['n_exact']}/{mini_sum['n']}); discordant={mini_sum['n_discordant']}"
    )
    print(
        f"  audit_pool_EM: {pool_sum['exact_match_pct']}% "
        f"({pool_sum['n_exact']}/{pool_sum['n']}) == hard lock 97.11%"
    )
    print(f"  display_sample: n={len(disp_cases)}")
    print(f"  form_slices: {form_slices}")
    print(f"  failure_tags: {fail}")
    print(f"  stratified_spotcheck: n={len(sample)} coverage={cov}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
