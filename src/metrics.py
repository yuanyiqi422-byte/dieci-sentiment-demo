"""Exact Match, discordant helpers, and slice summaries vs majority-vote gold."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable, Mapping, Sequence

# —— UI 展示用中文映射（内部字段名不变，勿把英文列名直接示人）——
FAILURE_TAG_ZH: dict[str | None, str] = {
    None: "未标注",
    "": "未标注",
    "irony_playful": "反讽/俏皮",
    "irony": "反讽",
    "polarity_dilution": "极性稀释",
    "over_rate": "高估",
    "under_rate": "低估",
    "borderline": "临界模糊",
    "slang_drift": "用语偏移",
    "untyped_discordant": "未标注",
}

# —— 第一层：偏差类型（数值方向）——
BIAS_AGREE = "一致（未偏离）"
BIAS_OVER = "高估（模型分 > 金标准）"
BIAS_UNDER = "低估（模型分 < 金标准）"
BIAS_DILUTE = "极性稀释（趋向中性3分）"

# —— 第二层：归因大类（治理去向）——
ATTR_CAT_MODEL = "模型理解盲区（→ 派发算法/SFT训练优化）"
ATTR_CAT_NOISE = "金标准标注噪声（→ 清洗剔除脏数据）"
ATTR_CAT_RULE = "规则边界争议（→ 迭代标注规范 Guideline 并重标）"

# 处置分流看板短名（与归因大类一一对应）
ATTR_BOARD_SHORT: dict[str, str] = {
    ATTR_CAT_MODEL: "模型能力盲区",
    ATTR_CAT_NOISE: "金标准噪声清洗",
    ATTR_CAT_RULE: "规则迭代重标",
}

# 具体错因（子类）
DETAIL_IRONY = "反讽语境误判"
DETAIL_NEGATION = "否定词反转漏判"
DETAIL_SLANG = "贬词褒用/网络梗漂移"
DETAIL_MISLABEL = "人工误标/语义明显偏离"
DETAIL_INCOMPLETE = "上下文残缺无法判断"
DETAIL_MAJORITY = "2:1多数票强主观争议"
DETAIL_SCALE = "新语境评分尺度未对齐"

# 可辩护的可迭代方向（基于已有错因，勿写成已上线 SFT；展示时勿再加「可迭代方向：」前缀）
ITERATION_HINTS: dict[str | None, str] = {
    None: "先补错因标注，再按反讽 / 否定反转 / 贬词褒用等类型分层复盘。",
    "": "先补错因标注，再按反讽 / 否定反转 / 贬词褒用等类型分层复盘。",
    "irony_playful": "Prompt 约束：整句语用极性优先于局部词字面极性。",
    "irony": "Prompt 约束：整句语用极性优先于局部词字面极性。",
    "polarity_dilution": "把亲昵、软化、爱称用法与字面贬义分开打分。",
    "over_rate": "表面褒义词先看整句是不是反讽/自嘲，再给分。",
    "under_rate": "先解析否定、转折辖域，再决定贬义词是否真贬。",
    "borderline": "临界样本可加短说明或多人复核，降低量表边界噪声。",
    "slang_drift": "补充网络用语/梗义示例，缩小词典义与社区义落差。",
    "untyped_discordant": "先补错因标签，再按类型设计针对性改进。",
}

# 金牌个案：真实归因（优先于笼统 tag）；兼容旧字段 taxonomy/cause/next
CASE_ATTRIBUTION: dict[str, dict[str, str]] = {
    "audit_0545": {
        "taxonomy": "反讽语境误判",
        "cause": "「高高兴兴」字面正向，整句是倒贴、自嘲式送人头。模型跟了局部褒义。",
        "next": "Prompt 约束：整句语用极性优先于局部词字面极性。可补反讽负样本做对照试验。",
        "attr_cat": ATTR_CAT_MODEL,
        "attr_detail": DETAIL_IRONY,
    },
    "audit_0650": {
        "taxonomy": "否定词反转漏判",
        "cause": "「不是傻」是否定，后文「聪慧过人」是转折夸赞。模型抓住「傻」，没吃到否定辖域。",
        "next": "打分前解析「不是 X，而是 Y」的极性翻转；否定词辖域优先于目标词字面义。",
        "attr_cat": ATTR_CAT_MODEL,
        "attr_detail": DETAIL_NEGATION,
    },
    "audit_1202": {
        "taxonomy": "贬词褒用",
        "cause": "「脏兮兮小孩」是粉圈反差爱称，不是嫌弃脏。",
        "next": "社区语境下贬义叠词可作亲昵；提示词加入反差爱称示例。",
        "attr_cat": ATTR_CAT_MODEL,
        "attr_detail": DETAIL_SLANG,
    },
    "audit_1243": {
        "taxonomy": "贬词褒用",
        "cause": "「看着凶巴巴的实则…」是反差萌。模型停在字面「凶」。",
        "next": "对「看着 X、其实 Y」以后半句极性为准做约束试验。",
        "attr_cat": ATTR_CAT_MODEL,
        "attr_detail": DETAIL_SLANG,
    },
}

# 全量 43 条分歧的处置归因（演示可辩护；未单列者走 tag 默认）
CASE_ERROR_ATTR: dict[str, tuple[str, str]] = {
    # 模型理解盲区 · 反讽
    "audit_0014": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0102": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0376": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0392": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0545": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0654": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0826": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0854": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0888": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0949": (ATTR_CAT_MODEL, DETAIL_IRONY),
    "audit_0957": (ATTR_CAT_MODEL, DETAIL_IRONY),
    # 模型理解盲区 · 否定反转
    "audit_0650": (ATTR_CAT_MODEL, DETAIL_NEGATION),
    # 模型理解盲区 · 贬词褒用 / 极性稀释类亲昵
    "audit_0229": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_0280": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_0372": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_0383": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_0423": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_0456": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_0466": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_0565": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_0582": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_0603": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_1202": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_1243": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_1251": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_1255": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_1261": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_1321": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_1322": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_1358": (ATTR_CAT_MODEL, DETAIL_SLANG),
    "audit_1360": (ATTR_CAT_MODEL, DETAIL_SLANG),
    # 金标准标注噪声
    "audit_0008": (ATTR_CAT_NOISE, DETAIL_INCOMPLETE),
    "audit_0031": (ATTR_CAT_NOISE, DETAIL_INCOMPLETE),
    "audit_0774": (ATTR_CAT_NOISE, DETAIL_INCOMPLETE),
    "audit_1389": (ATTR_CAT_NOISE, DETAIL_MISLABEL),
    "audit_1390": (ATTR_CAT_NOISE, DETAIL_MISLABEL),
    # 规则边界争议
    "audit_0105": (ATTR_CAT_RULE, DETAIL_SCALE),
    "audit_0557": (ATTR_CAT_RULE, DETAIL_SCALE),
    "audit_0778": (ATTR_CAT_RULE, DETAIL_MAJORITY),
    "audit_0992": (ATTR_CAT_RULE, DETAIL_SCALE),
    "audit_1004": (ATTR_CAT_RULE, DETAIL_SCALE),
    "audit_1410": (ATTR_CAT_RULE, DETAIL_MAJORITY),
    "audit_1455": (ATTR_CAT_RULE, DETAIL_SCALE),
}

SLICE_COL_ZH: dict[str, str] = {
    "slice": "切片",
    "n": "条数",
    "n_exact": "精确匹配数",
    "n_discordant": "分歧数",
    "exact_match_pct": "精确匹配率",
}

FORM_ZH: dict[str, str] = {
    "base": "基式",
    "reduplicated": "叠词",
}


def failure_tag_zh(tag: Any) -> str:
    if tag in (None, "") or (isinstance(tag, float) and tag != tag):  # NaN
        return "未标注"
    key = str(tag)
    return FAILURE_TAG_ZH.get(key, key)


def bias_type_zh(model_score: Any, gold: Any, failure_tag: Any = None) -> str:
    """数值偏差方向（第一层）；极性稀释优先看既有 failure_tag。"""
    if model_score is None or (isinstance(model_score, float) and model_score != model_score):
        return "未标注"
    if gold is None or (isinstance(gold, float) and gold != gold):
        return "未标注"
    m, g = int(model_score), int(gold)
    if m == g:
        return BIAS_AGREE
    tag = None if failure_tag in (None, "") or (
        isinstance(failure_tag, float) and failure_tag != failure_tag
    ) else str(failure_tag)
    if tag == "polarity_dilution":
        return BIAS_DILUTE
    if m > g:
        return BIAS_OVER
    return BIAS_UNDER


def _default_error_attr(failure_tag: Any) -> tuple[str, str]:
    tag = None if failure_tag in (None, "") or (
        isinstance(failure_tag, float) and failure_tag != failure_tag
    ) else str(failure_tag)
    if tag in ("irony_playful", "irony"):
        return ATTR_CAT_MODEL, DETAIL_IRONY
    if tag == "polarity_dilution":
        return ATTR_CAT_MODEL, DETAIL_SLANG
    if tag == "slang_drift":
        return ATTR_CAT_MODEL, DETAIL_SLANG
    if tag == "over_rate":
        return ATTR_CAT_MODEL, DETAIL_IRONY
    if tag == "under_rate":
        return ATTR_CAT_MODEL, DETAIL_SLANG
    if tag == "borderline":
        return ATTR_CAT_RULE, DETAIL_MAJORITY
    return ATTR_CAT_RULE, DETAIL_MAJORITY


def resolve_error_attr(
    case_id: Any = None,
    failure_tag: Any = None,
    *,
    exact_match: bool | None = None,
) -> tuple[str, str]:
    """返回 (归因大类, 具体错因与处置动作)。一致样本用破折号。"""
    if exact_match is True:
        return "—", "—"
    cid = None if case_id is None else str(case_id)
    if cid and cid in CASE_ATTRIBUTION:
        meta = CASE_ATTRIBUTION[cid]
        return (
            meta.get("attr_cat") or ATTR_CAT_MODEL,
            meta.get("attr_detail") or meta.get("taxonomy") or DETAIL_IRONY,
        )
    if cid and cid in CASE_ERROR_ATTR:
        return CASE_ERROR_ATTR[cid]
    return _default_error_attr(failure_tag)


def attr_board_short(attr_cat: str) -> str:
    return ATTR_BOARD_SHORT.get(attr_cat, attr_cat)


def disposition_board_counts(
    rows: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """分歧样本按治理去向计数（看板用）。"""
    counts = {ATTR_CAT_MODEL: 0, ATTR_CAT_NOISE: 0, ATTR_CAT_RULE: 0}
    for row in rows:
        if row.get("exact_match") is True:
            continue
        if row.get("model_score") is None and row.get("模型分") is None:
            continue
        cat = row.get("归因大类") or row.get("attr_cat")
        if not cat or cat == "—":
            cid = row.get("id")
            tag = row.get("failure_tag", row.get("_failure_tag"))
            cat, _ = resolve_error_attr(cid, tag, exact_match=False)
        if cat in counts:
            counts[cat] += 1
    out: list[dict[str, Any]] = []
    for cat in (ATTR_CAT_MODEL, ATTR_CAT_NOISE, ATTR_CAT_RULE):
        out.append(
            {
                "归因大类": cat,
                "看板名": ATTR_BOARD_SHORT[cat],
                "条数": counts[cat],
            }
        )
    return out


def iteration_hint(tag: Any, case_id: Any = None) -> str:
    if case_id is not None and str(case_id) in CASE_ATTRIBUTION:
        return CASE_ATTRIBUTION[str(case_id)]["next"]
    if tag in (None, "") or (isinstance(tag, float) and tag != tag):
        return ITERATION_HINTS[None]
    key = str(tag)
    return ITERATION_HINTS.get(key, "结合该错因做个案复盘，再试规则或提示词微调。")


def case_taxonomy(case_id: Any, tag: Any = None) -> str:
    """兼容旧调用：优先返回具体错因子类。"""
    if case_id is not None and str(case_id) in CASE_ATTRIBUTION:
        return CASE_ATTRIBUTION[str(case_id)]["taxonomy"]
    _, detail = resolve_error_attr(case_id, tag, exact_match=False)
    if detail and detail != "—":
        return detail
    return failure_tag_zh(tag)


def case_cause(case_id: Any, fallback: str = "") -> str:
    if case_id is not None and str(case_id) in CASE_ATTRIBUTION:
        return CASE_ATTRIBUTION[str(case_id)]["cause"]
    return fallback or ""


def form_zh(value: Any) -> str:
    if value in (None, "") or (isinstance(value, float) and value != value):
        return "未标注"
    key = str(value)
    return FORM_ZH.get(key, key)


def localize_slice_rows(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Turn slice_exact_match output into Chinese column headers for UI tables."""
    out: list[dict[str, Any]] = []
    for row in rows:
        item: dict[str, Any] = {}
        for k, v in row.items():
            zh = SLICE_COL_ZH.get(k, k)
            if k == "slice" and (v in (None, "", "（无标签）") or str(v) in ("None", "nan")):
                item[zh] = "未标注"
            elif k == "exact_match_pct":
                try:
                    item[zh] = f"{float(v):.2f}%"
                except (TypeError, ValueError):
                    item[zh] = v
            else:
                item[zh] = v
        out.append(item)
    return out


def localize_failure_counts(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """兼容旧接口：failure_tag 计数表改中文列名（新看板优先用 bias_type_counts）。"""
    return [
        {"偏差类型": failure_tag_zh(r.get("failure_tag")), "条数": r.get("n", 0)}
        for r in rows
    ]


def localize_bias_counts(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [{"偏差类型": r.get("bias_type"), "条数": r.get("n", 0)} for r in rows]


def exact_match_rate(
    model_scores: Sequence[int | float],
    gold_scores: Sequence[int | float],
) -> dict[str, Any]:
    if len(model_scores) != len(gold_scores):
        raise ValueError("model_scores and gold_scores length mismatch")
    n = len(model_scores)
    if n == 0:
        return {
            "n": 0,
            "n_exact": 0,
            "n_discordant": 0,
            "exact_match": 0.0,
            "exact_match_pct": 0.0,
        }
    n_exact = sum(int(m) == int(g) for m, g in zip(model_scores, gold_scores))
    n_disc = n - n_exact
    rate = n_exact / n
    return {
        "n": n,
        "n_exact": n_exact,
        "n_discordant": n_disc,
        "exact_match": rate,
        "exact_match_pct": round(rate * 100, 2),
    }


def score_case_rows(cases: Iterable[Mapping[str, Any]], score_key: str) -> dict[str, Any]:
    models: list[int] = []
    golds: list[int] = []
    discordant_ids: list[str] = []
    for row in cases:
        m = int(row[score_key])
        g = int(row["gold_majority"])
        models.append(m)
        golds.append(g)
        if m != g:
            discordant_ids.append(str(row.get("id", "")))
    summary = exact_match_rate(models, golds)
    summary["discordant_ids"] = discordant_ids
    return summary


def slice_exact_match(
    rows: Sequence[Mapping[str, Any]],
    slice_key: str,
    score_key: str = "model_score",
) -> list[dict[str, Any]]:
    """Exact Match by a categorical slice (form / morph / bias_type / failure_tag / …)."""
    buckets: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get(score_key) is None:
            continue
        raw = row.get(slice_key)
        label = "（无标签）" if raw in (None, "") else str(raw)
        buckets[label].append(row)

    out: list[dict[str, Any]] = []
    for label in sorted(buckets.keys()):
        summary = score_case_rows(buckets[label], score_key=score_key)
        out.append(
            {
                "slice": label,
                "n": summary["n"],
                "n_exact": summary["n_exact"],
                "n_discordant": summary["n_discordant"],
                "exact_match_pct": summary["exact_match_pct"],
            }
        )
    return out


def failure_type_counts(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Count discordant rows by failure_tag (agree rows skipped)."""
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        if row.get("exact_match") is True:
            continue
        if row.get("model_score") is None:
            continue
        tag = row.get("failure_tag")
        label = "untyped_discordant" if tag in (None, "") else str(tag)
        counts[label] += 1
    return [
        {"failure_tag": k, "n": counts[k]}
        for k in sorted(counts.keys(), key=lambda x: (-counts[x], x))
    ]


def bias_type_counts(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Count discordant rows by bias_type."""
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        if row.get("exact_match") is True:
            continue
        if row.get("model_score") is None:
            continue
        label = row.get("bias_type") or bias_type_zh(
            row.get("model_score"),
            row.get("gold_majority"),
            row.get("failure_tag"),
        )
        counts[str(label)] += 1
    return [
        {"bias_type": k, "n": counts[k]}
        for k in sorted(counts.keys(), key=lambda x: (-counts[x], x))
    ]


def thesis_hard_locks() -> dict[str, Any]:
    """Locked study-level figures for UI context (not recomputed from demo sample)."""
    return {
        "n_analysis": 14987,
        "exact_match_study": "97.11% (1443/1486 vs majority-vote)",
        "discordant_study": 43,
        "welch": "t≈2.49, p≈0.013, |d|≈0.04",
        "delta_range": "≈ −0.66 … +0.74 (pair-level)",
        "syntax": "predicate ~35.5%→11.9%; adverbial ~13.3%→36.7%",
    }
