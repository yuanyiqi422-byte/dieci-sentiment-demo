"""叠词评测 Demo — 中文叠词情感极性评测工作台。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.io_cases import parse_uploaded_bytes, sample_upload_template_csv  # noqa: E402
from src.metrics import (  # noqa: E402
    ATTR_CAT_MODEL,
    ATTR_CAT_NOISE,
    ATTR_CAT_RULE,
    attr_board_short,
    bias_type_counts,
    bias_type_zh,
    case_cause,
    disposition_board_counts,
    form_zh,
    iteration_hint,
    localize_bias_counts,
    localize_slice_rows,
    resolve_error_attr,
    score_case_rows,
    slice_exact_match,
    thesis_hard_locks,
)
from src.sampling import strata_coverage, stratified_sample  # noqa: E402
from src.scoring import (  # noqa: E402
    has_api_key,
    load_audit_pool,
    load_display_bundle,
    load_sample_bundle,
    score_case,
)

st.set_page_config(
    page_title="叠词情感一致性评测",
    page_icon="📊",
    layout="wide",
)

# —— 顶栏全量指标（数字勿改）——
locks = thesis_hard_locks()
st.title("叠词 · 情感一致性评测")
st.caption(
    "中文叠词情感极性评测工作台 · 覆盖全量基线统计、Badcase 归因审计与构词语义偏移分析"
)
st.info(
    "核心结论：模型在 14,987 条中文叠词情感评测中整体表现稳定"
    "（1,486 条人工三人多数票复核 Exact Match 97.11%），但在 43 条分歧样本"
    "与 22 组词对偏移中，集中暴露出反讽语境误判、否定词反转漏判及贬词褒用三类盲区。"
)

# 顶栏 5 KPI：标题 / 数值 / 副标或 help（口径靠 tooltip，勿口语硬锁说明）
kpi1, kpi2, kpi3, kpi4, kpi5 = st.columns(5)
with kpi1:
    st.metric(
        "全量分析语料",
        f"{locks['n_analysis']:,}",
        help="清洗后全量社媒叠词语料规模",
    )
with kpi2:
    st.metric(
        "Exact Match（人工复核）",
        "97.11%",
        delta="1,443 / 1,486 一致",
        delta_color="off",
    )
with kpi3:
    st.metric(
        "复核分歧（Badcase）",
        f"{locks['discordant_study']}",
        delta="占比 2.89%",
        delta_color="off",
    )
with kpi4:
    st.metric(
        "构词偏移检验 (Welch p)",
        "≈ 0.013",
        help="基式与叠词情感均分差异显著性检验",
    )
with kpi5:
    st.metric(
        "效应量 (|d|)",
        "≈ 0.04",
        help="统计显著但整体效应量极小，说明偏移呈词对分化",
    )

# —— 侧边栏：离线默认 + 口径说明 + 高级参数（只渲染一次）——
MODE_OFF = "offline"
MODE_LIVE = "live"

mode = st.sidebar.radio(
    "运行模式",
    options=[MODE_OFF, MODE_LIVE],
    index=0,
    format_func=lambda m: (
        "离线缓存演示（推荐）" if m == MODE_OFF else "在线打分"
    ),
    key="sidebar_mode",
)

# 优先用演示方配置的 Key（Streamlit Secrets / .env），访客不必填写
try:
    _secret_key = str(st.secrets.get("DEEPSEEK_API_KEY", "")).strip()
except Exception:
    _secret_key = ""
if _secret_key and not os.getenv("DEEPSEEK_API_KEY", "").strip():
    os.environ["DEEPSEEK_API_KEY"] = _secret_key
try:
    _secret_base = str(st.secrets.get("DEEPSEEK_BASE_URL", "")).strip()
    _secret_model = str(st.secrets.get("DEEPSEEK_MODEL", "")).strip()
except Exception:
    _secret_base, _secret_model = "", ""
if _secret_base:
    os.environ.setdefault("DEEPSEEK_BASE_URL", _secret_base)
if _secret_model:
    os.environ.setdefault("DEEPSEEK_MODEL", _secret_model)

host_key_ok = has_api_key()
ui_api_key = ""
if mode == MODE_LIVE:
    if host_key_ok:
        st.sidebar.success("在线打分：演示方已配置 Key，访客无需填写")
        with st.sidebar.expander("高级：自备 Key（可选覆盖）", expanded=False):
            ui_api_key = st.text_input(
                "临时覆盖 API Key",
                type="password",
                value="",
                placeholder="一般留空即可",
                help="仅当你要用自己的额度覆盖演示方 Key 时填写。",
                key="sidebar_api_key",
            ).strip()
            if ui_api_key:
                os.environ["DEEPSEEK_API_KEY"] = ui_api_key
    else:
        st.sidebar.warning(
            "未检测到演示方 Key。请在 Streamlit Cloud → Settings → Secrets 配置 "
            "`DEEPSEEK_API_KEY`，或暂时使用离线缓存演示。"
        )
        with st.sidebar.expander("临时填写 API Key", expanded=True):
            ui_api_key = st.text_input(
                "API Key",
                type="password",
                value="",
                placeholder="本地调试可填；公网请改用 Secrets",
                key="sidebar_api_key",
            ).strip()
            if ui_api_key:
                os.environ["DEEPSEEK_API_KEY"] = ui_api_key

api_ok = has_api_key()
if mode == MODE_LIVE and not api_ok:
    st.sidebar.info("当前回退为本地缓存结果演示")

# 无 Key 时在线模式回落到离线缓存，保证默认可完整交互
scoring_mode = mode if (mode == MODE_OFF or api_ok) else MODE_OFF

with st.sidebar.expander("评测口径说明", expanded=False):
    st.markdown(
        "- **金标准**：三人多数票\n"
        "- **模型分**：大模型情感 1–5 分\n"
        "- **Exact Match**：与金标准完全一致"
    )

# 高级参数只在此处渲染一次：全局仅 1 个「展示抽样条数」+ 1 个「抽样种子」
with st.sidebar.expander("高级参数", expanded=False):
    pool_bundle = load_audit_pool()
    pool_n = len(pool_bundle.get("cases") or [])
    pool_max = max(pool_n, 1)
    default_n = min(200, pool_max)
    display_n = st.number_input(
        "展示抽样条数",
        min_value=1,
        max_value=pool_max,
        value=default_n,
        step=1,
        help="从人工复核池按构词形态分层抽取，用于下方表格与切片；顶栏 KPI 仍为全量口径。",
        key="sidebar_display_n",
    )
    seed = st.number_input(
        "抽样种子",
        min_value=0,
        max_value=9999,
        value=42,
        step=1,
        help="同一种子每次刷新抽出同一批样本，便于复现对照；改种子可换一批展示。",
        key="sidebar_seed",
    )

# —— session：展示抽样随侧边栏 N/种子刷新；上传/迷你样本不被覆盖 ——
load_key = f"display:{display_n}:{seed}"
kind = st.session_state.get("cases_source_kind")
need_reload = "cases" not in st.session_state or kind in (None, "display")
if need_reload and st.session_state.get("load_key") != load_key:
    try:
        bundle = load_display_bundle(n=int(display_n), strata_key="morph", seed=int(seed))
    except Exception as exc:  # noqa: BLE001
        bundle = {"cases": [], "_load_error": str(exc), "display_note": str(exc)}
    st.session_state.cases = list(bundle.get("cases") or [])
    st.session_state.load_key = load_key
    st.session_state.cases_source = bundle.get("display_note") or (
        f"当前抽样 {len(st.session_state.cases)} 条"
    )
    st.session_state.cases_source_kind = "display"
    st.session_state.last_batch_df = None
    st.session_state.did_autorun_offline = False
elif "cases" not in st.session_state:
    st.session_state.cases = []
    st.session_state.cases_source = "无语料"
    st.session_state.cases_source_kind = "display"
    st.session_state.load_key = load_key

if "last_batch_df" not in st.session_state:
    st.session_state.last_batch_df = None
if "did_autorun_offline" not in st.session_state:
    st.session_state.did_autorun_offline = False
if "probe_case" not in st.session_state:
    st.session_state.probe_case = None  # Tab 4 默认填经典反讽例

# 旧 session 表缺两层归因列时，强制演示模式重跑一遍
_old_df = st.session_state.get("last_batch_df")
if isinstance(_old_df, pd.DataFrame) and not _old_df.empty:
    if "偏差类型" not in _old_df.columns or "归因大类" not in _old_df.columns:
        st.session_state.last_batch_df = None
        st.session_state.did_autorun_offline = False


def run_batch(cases: list, scoring_mode: str, show_progress: bool = True) -> pd.DataFrame:
    rows = []
    progress = st.progress(0.0) if show_progress else None
    for i, case in enumerate(cases):
        try:
            out = score_case(case, scoring_mode)
            err = None
        except Exception as exc:  # noqa: BLE001
            out = {"score": None, "rationale": str(exc), "mode": scoring_mode}
            err = str(exc)
        model_score = out["score"]
        gold = int(case["gold_majority"])
        exact = (model_score is not None) and (int(model_score) == gold)
        tag = case.get("failure_tag")
        bias = bias_type_zh(model_score, gold, tag)
        attr_cat, attr_detail = resolve_error_attr(
            case.get("id"), tag, exact_match=exact
        )
        rows.append(
            {
                "id": case["id"],
                "目标词": case["target"],
                "词形": form_zh(case.get("form", "")),
                "构词形态": (
                    "基式"
                    if case.get("morph") in ("base", None, "")
                    else case.get("morph")
                ),
                "原句": case["text"],
                "金标准": gold,
                "模型分": model_score,
                "精确匹配": exact,
                "偏差类型": bias,
                "归因大类": attr_cat,
                "具体错因与处置动作": attr_detail,
                "_failure_tag": tag,
                "说明": out.get("rationale"),
                "error": err,
            }
        )
        if progress is not None:
            progress.progress((i + 1) / max(len(cases), 1))
    return pd.DataFrame(rows)


# 离线（或在线无 Key 回落）首屏自动跑一遍
if (
    not st.session_state.did_autorun_offline
    and st.session_state.last_batch_df is None
    and scoring_mode == MODE_OFF
    and st.session_state.cases
):
    try:
        st.session_state.last_batch_df = run_batch(
            st.session_state.cases, MODE_OFF, show_progress=False
        )
    except Exception as exc:  # noqa: BLE001
        st.warning(f"自动评测未完成：{exc}")
        st.session_state.last_batch_df = None
    st.session_state.did_autorun_offline = True
elif not st.session_state.did_autorun_offline and not st.session_state.cases:
    st.session_state.did_autorun_offline = True


def _records_for_metrics(df: pd.DataFrame) -> list[dict]:
    records = []
    for _, r in df.iterrows():
        tag = r.get("_failure_tag")
        records.append(
            {
                "model_score": r["模型分"],
                "gold_majority": r["金标准"],
                "exact_match": r["精确匹配"],
                "form": r.get("词形"),
                "morph": r.get("构词形态"),
                "failure_tag": tag,
                "bias_type": r.get("偏差类型")
                or bias_type_zh(r["模型分"], r["金标准"], tag),
                "归因大类": r.get("归因大类"),
                "id": r.get("id"),
            }
        )
    return records


def _detail_view(df: pd.DataFrame, errors_only: bool) -> pd.DataFrame:
    view = df.copy()
    if errors_only:
        view = view[view["精确匹配"] == False]  # noqa: E712
    else:
        # 错例排前
        view = view.sort_values(by="精确匹配", ascending=True)
    show_cols = [
        "id",
        "目标词",
        "构词形态",
        "金标准",
        "模型分",
        "精确匹配",
        "偏差类型",
        "归因大类",
        "具体错因与处置动作",
        "原句",
    ]
    out = view[[c for c in show_cols if c in view.columns]].copy()
    if "精确匹配" in out.columns:
        out["精确匹配"] = out["精确匹配"].map(lambda x: "是" if bool(x) else "否")
    return out


# —— 经典案例（单条试评一键填入）——
CLASSIC_CASES = [
    {
        "btn": "冷冰冰 · 反讽/俏皮",
        "case": {
            "id": "classic_irony",
            "text": "冷冰冰的粉色人民币一下子变成了暖乎乎的粉色美乐蒂，好萌吧。",
            "target": "冷冰冰",
            "form": "reduplicated",
            "morph": "ABB",
            "gold_majority": 4,
            "offline_model_score": 2,
            "failure_tag": "irony_playful",
            "note": "反讽/俏皮：字面偏冷，语境实为萌趣正向。",
        },
    },
    {
        "btn": "傻乎乎 · 极性稀释",
        "case": {
            "id": "classic_dilution",
            "text": "这人傻乎乎的，但大家反而更喜欢跟他玩。",
            "target": "傻乎乎",
            "form": "reduplicated",
            "morph": "ABB",
            "gold_majority": 4,
            "offline_model_score": 2,
            "failure_tag": "polarity_dilution",
            "note": "极性稀释：表面贬义，语境为亲昵正向。",
        },
    },
    {
        "btn": "痛快 · 高估",
        "case": {
            "id": "classic_over",
            "text": "多少场不公布一下还有你的大名单呢 让我死个痛快吧",
            "target": "痛快",
            "form": "base",
            "morph": "base",
            "gold_majority": 2,
            "offline_model_score": 4,
            "failure_tag": "over_rate",
            "note": "高估：表面褒义词落在负面宣泄语境。",
        },
    },
]


FEATURED_IDS = ("audit_0545", "audit_0650", "audit_1202", "audit_1243")
HIGH_VALUE_TAGS = ("irony_playful", "polarity_dilution", "irony")


def _pool_case_row(case: dict) -> dict:
    gold = int(case["gold_majority"])
    model = case.get("offline_model_score")
    exact = (model is not None) and (int(model) == gold)
    tag = case.get("failure_tag")
    bias = bias_type_zh(model, gold, tag)
    attr_cat, attr_detail = resolve_error_attr(case["id"], tag, exact_match=exact)
    return {
        "id": case["id"],
        "目标词": case["target"],
        "词形": form_zh(case.get("form", "")),
        "构词形态": (
            "基式" if case.get("morph") in ("base", None, "") else case.get("morph")
        ),
        "原句": case["text"],
        "金标准": gold,
        "模型分": model,
        "精确匹配": exact,
        "偏差类型": bias,
        "归因大类": attr_cat,
        "具体错因与处置动作": attr_detail,
        "_failure_tag": tag,
        "说明": case.get("note") or "",
    }


def _morph_zh(morph) -> str:
    if morph in ("base", None, ""):
        return "基式"
    return str(morph)


def _render_probe_context(case: dict, *, heading: str = "当前选中样本") -> None:
    """醒目展示试评/选样后的原句全文与关键元数据。"""
    text = (case.get("text") or case.get("sentence") or case.get("原句") or "").strip()
    target = case.get("target") or case.get("目标词") or ""
    gold = case.get("gold_majority", case.get("金标准", ""))
    morph = _morph_zh(case.get("morph", case.get("构词形态")))
    form = form_zh(case.get("form", case.get("词形", "")))
    cid = case.get("id") or ""
    st.markdown(f"**{heading}**" + (f" · `{cid}`" if cid else ""))
    if text:
        st.info(text)
    else:
        st.error("该样本缺少原句字段（text / sentence）。")
    m1, m2, m3, m4 = st.columns(4)
    m1.markdown(f"目标词：**{target or '—'}**")
    m2.markdown(f"金标准：**{gold if gold != '' else '—'}**")
    m3.markdown(f"构词形态：**{morph}**")
    m4.markdown(f"词形：**{form or '—'}**")


def _render_bad_card(row, expanded: bool) -> None:
    cid = row["id"]
    tag = row.get("_failure_tag")
    exact = bool(row.get("精确匹配"))
    attr_cat = row.get("归因大类")
    attr_detail = row.get("具体错因与处置动作")
    if not attr_cat or attr_cat == "—":
        attr_cat, attr_detail = resolve_error_attr(cid, tag, exact_match=exact)
    bias = row.get("偏差类型") or bias_type_zh(row.get("模型分"), row.get("金标准"), tag)
    board = attr_board_short(attr_cat) if attr_cat and attr_cat != "—" else ""
    title = (
        f"{cid} · {row['目标词']} · "
        f"金标准={row['金标准']} 模型分={row['模型分']} · {attr_detail}"
    )
    with st.expander(title, expanded=expanded):
        # 原句置顶全宽，避免挤在四列里看不见
        st.markdown("**原句**")
        text = (row.get("原句") or "").strip()
        if text:
            st.info(text)
        else:
            st.error("该行缺少原句。")
        meta = st.columns(4)
        meta[0].markdown(f"目标词：**{row.get('目标词', '—')}**")
        meta[1].markdown(f"构词形态：**{row.get('构词形态', '—')}**")
        meta[2].markdown(f"金标准：**{row.get('金标准', '—')}**")
        meta[3].markdown(f"模型分：**{row.get('模型分', '—')}**")
        c2, c3, c4 = st.columns(3)
        with c2:
            st.markdown("**金标准 vs 模型分**")
            st.write(f"金标准 **{row['金标准']}**　模型分 **{row['模型分']}**")
            st.caption(f"偏差类型：{bias}")
            st.caption("不一致" if not exact else "精确匹配")
        with c3:
            st.markdown("**归因大类**")
            st.write(attr_cat)
            if board:
                st.caption(f"治理去向：{board}")
            st.markdown("**具体错因与处置动作**")
            st.write(attr_detail)
            extra = case_cause(cid, fallback=str(row.get("说明") or ""))
            if extra:
                st.caption(extra)
        with c4:
            st.markdown("**可迭代方向**")
            # 文案本身不含「可迭代方向：」前缀，避免与标题重复
            st.write(iteration_hint(tag, case_id=cid))


tab_overview, tab_bad, tab_delta, tab_lab = st.tabs(
    ["评测总览与切片", "Badcase 审计台", "语义洞察：词对偏移", "在线试评实验室"]
)

# ========== Tab 1：评测总览与切片 ==========
with tab_overview:
    run = st.button("重新评测", type="primary", disabled=not st.session_state.cases)

    if not st.session_state.cases:
        st.warning("没有可展示的语料。请检查 data/audit_pool.json，或到「在线试评实验室」上传。")
    elif run:
        try:
            df = run_batch(st.session_state.cases, scoring_mode)
            st.session_state.last_batch_df = df
        except Exception as exc:  # noqa: BLE001
            st.error(f"评测失败：{exc}")

    df = st.session_state.last_batch_df
    if df is not None:
        records = _records_for_metrics(df)
        scored = [r for r in records if r["model_score"] is not None]
        if not scored:
            st.warning("没有成功打分的行。")
        else:
            summary = score_case_rows(scored, score_key="model_score")
            mode_zh = (
                "离线缓存演示" if scoring_mode == MODE_OFF else "在线打分"
            )
            st.caption(
                f"当前抽样 n={summary['n']} · "
                f"精确匹配率 {summary['exact_match_pct']}% · "
                f"分歧 {summary['n_discordant']} · {mode_zh}"
                f"（种子={int(seed)}）"
            )

            dim = st.selectbox(
                "切片维度",
                options=["构词形态", "词形", "偏差类型"],
                index=0,
                key="overview_slice_dim",
            )
            key_map = {"构词形态": "morph", "词形": "form", "偏差类型": "bias_type"}
            slice_key = key_map[dim]
            slice_rows = slice_exact_match(scored, slice_key=slice_key)
            if slice_key == "form":
                for row in slice_rows:
                    row["slice"] = form_zh(
                        None if row["slice"] in ("（无标签）",) else row["slice"]
                    )
            st.dataframe(
                pd.DataFrame(localize_slice_rows(slice_rows)),
                width="stretch",
                hide_index=True,
            )

        errors_only = st.checkbox("仅看错例", value=True, key="overview_errors_only")
        detail = _detail_view(df, errors_only)
        if detail.empty:
            st.success("当前筛选下无错例。" if errors_only else "当前表为空。")
        else:
            st.dataframe(detail, width="stretch", hide_index=True)
        st.download_button(
            "导出本表 CSV",
            data=df.drop(columns=["_failure_tag"], errors="ignore")
            .to_csv(index=False)
            .encode("utf-8-sig"),
            file_name="叠词评测_展示抽样.csv",
            mime="text/csv",
        )

# ========== Tab 2：Badcase 审计台 ==========
with tab_bad:
    st.caption(
        "处置分流：模型能力盲区 → 算法/SFT；金标准噪声 → 清洗；"
        "规则边界争议 → Guideline 重标。典型例置顶，不随抽样种子变化。"
    )
    pool_cases = {c["id"]: c for c in (pool_bundle.get("cases") or [])}
    featured_rows = []
    for fid in FEATURED_IDS:
        src = pool_cases.get(fid)
        if src:
            featured_rows.append(_pool_case_row(src))

    # 处置分流看板：优先用当前抽样分歧；若尚未评测则用审核池全量 43 条分歧
    df = st.session_state.last_batch_df
    board_source_rows: list[dict] = []
    if df is not None:
        board_source_rows = _records_for_metrics(df)
    else:
        for c in pool_bundle.get("cases") or []:
            model = c.get("offline_model_score")
            gold = c.get("gold_majority")
            if model is None or gold is None:
                continue
            exact = int(model) == int(gold)
            if exact:
                continue
            tag = c.get("failure_tag")
            cat, detail = resolve_error_attr(c["id"], tag, exact_match=False)
            board_source_rows.append(
                {
                    "id": c["id"],
                    "model_score": model,
                    "gold_majority": gold,
                    "exact_match": False,
                    "failure_tag": tag,
                    "归因大类": cat,
                    "具体错因与处置动作": detail,
                }
            )

    board = disposition_board_counts(board_source_rows)
    total_disc = sum(int(x["条数"]) for x in board) or 1
    st.markdown("##### 处置分流看板")
    bcols = st.columns(3)
    for col, item in zip(bcols, board):
        with col:
            pct = round(100.0 * int(item["条数"]) / total_disc, 1)
            st.metric(
                label=item["看板名"],
                value=f"{item['条数']} 条",
                delta=f"{pct}%",
                delta_color="off",
            )
            st.caption(item["归因大类"])

    cat_options = [ATTR_CAT_MODEL, ATTR_CAT_NOISE, ATTR_CAT_RULE]
    pick_cats = st.multiselect(
        "按归因大类筛选",
        options=cat_options,
        default=cat_options,
        key="bad_attr_cat_pick",
        format_func=lambda c: f"{attr_board_short(c)} · {c}",
    )

    if featured_rows:
        st.markdown("##### 典型错例")
        for i, row in enumerate(featured_rows):
            if row.get("归因大类") not in pick_cats:
                continue
            _render_bad_card(row, expanded=i < 2)

    if df is None:
        st.info("当前抽样尚未评测。可先看上方典型错例，或回「评测总览与切片」。")
    else:
        disc = df[df["精确匹配"] == False].copy()  # noqa: E712
        if disc.empty:
            st.success("当前抽样无其余分歧行。")
        else:
            # 补齐旧 session 可能缺失的列
            if "偏差类型" not in disc.columns:
                disc["偏差类型"] = disc.apply(
                    lambda r: bias_type_zh(
                        r["模型分"], r["金标准"], r.get("_failure_tag")
                    ),
                    axis=1,
                )
            if "归因大类" not in disc.columns or "具体错因与处置动作" not in disc.columns:
                cats, details = [], []
                for _, r in disc.iterrows():
                    cat, detail = resolve_error_attr(
                        r.get("id"), r.get("_failure_tag"), exact_match=False
                    )
                    cats.append(cat)
                    details.append(detail)
                disc["归因大类"] = cats
                disc["具体错因与处置动作"] = details

            records = _records_for_metrics(df)
            bias_zh = localize_bias_counts(bias_type_counts(records))
            st.markdown("##### 本抽样偏差类型汇总")
            st.dataframe(pd.DataFrame(bias_zh), width="stretch", hide_index=True)

            featured_set = set(FEATURED_IDS)
            rest = disc[~disc["id"].isin(featured_set)].copy()
            rest = rest[rest["归因大类"].isin(pick_cats)].copy()
            if not rest.empty:
                st.markdown("##### 本抽样其余分歧")

                def _rank(row) -> int:
                    raw = row.get("_failure_tag")
                    if raw in HIGH_VALUE_TAGS:
                        return 0
                    if raw in ("over_rate", "under_rate"):
                        return 1
                    return 2

                rest["_rank"] = rest.apply(_rank, axis=1)
                rest = rest.sort_values(by=["_rank", "id"])
                st.caption(f"其余分歧 {len(rest)} 条（已按归因大类筛选）")
                for _, row in rest.iterrows():
                    _render_bad_card(row, expanded=False)
            elif pick_cats:
                st.info("当前筛选下无其余分歧。")

# ========== Tab 3：语义洞察：词对偏移 ==========
with tab_delta:
    delta_path = ROOT / "data" / "delta_pairs.csv"
    if not delta_path.is_file():
        st.warning("缺少词对数据文件。")
    else:
        try:
            df_delta = pd.read_csv(delta_path)
            st.caption("22 词对情感偏移（总体效应小，方向可相反）。")
            plot_df = df_delta.copy()
            if "pair" in plot_df.columns and "delta" in plot_df.columns:
                plot_df = plot_df.sort_values("delta")
                plot_df["色"] = plot_df["delta"].apply(
                    lambda x: "正向 Δ" if x >= 0 else "负向 Δ"
                )
                tip_df = plot_df.rename(
                    columns={
                        "pair": "词对",
                        "delta": "Δ",
                        "shift_type": "偏移类型",
                        "morph": "构词形态",
                    }
                )
                tip_df["色"] = plot_df["色"].values
                chart = (
                    alt.Chart(tip_df)
                    .mark_bar()
                    .encode(
                        x=alt.X("Δ:Q", title="Δ（叠词均分 − 基式均分）"),
                        y=alt.Y(
                            "词对:N",
                            sort=list(tip_df["词对"]),
                            title="词对",
                            axis=alt.Axis(labelOverlap=False, labelLimit=280),
                        ),
                        color=alt.Color(
                            "色:N",
                            scale=alt.Scale(
                                domain=["正向 Δ", "负向 Δ"],
                                range=["#2a9d8f", "#e76f51"],
                            ),
                            legend=alt.Legend(title=None),
                        ),
                        tooltip=["词对", "Δ", "偏移类型", "构词形态"],
                    )
                    .properties(height=600)
                    .configure_axis(labelOverlap=False)
                )
                st.altair_chart(chart, width="stretch")

            table = df_delta.rename(
                columns={
                    "pair": "词对",
                    "delta": "Δ",
                    "shift_type": "偏移类型",
                    "morph": "构词形态",
                    "base_mean": "基式均分",
                    "redup_mean": "叠词均分",
                }
            )
            st.dataframe(table, width="stretch", hide_index=True)
        except Exception as exc:  # noqa: BLE001
            st.error(f"读取失败：{exc}")

# ========== Tab 4：在线试评实验室 ==========
with tab_lab:
    st.markdown("##### 单条试评")
    st.caption("先选样本（或点经典案例）→ 下方会立刻显示原句全文 → 再点试评打分。")
    fill_cols = st.columns(len(CLASSIC_CASES))
    for col, item in zip(fill_cols, CLASSIC_CASES):
        with col:
            if st.button(item["btn"], key=f"fill_{item['case']['id']}"):
                st.session_state.probe_case = dict(item["case"])
                # 经典案例优先；若 id 在当前抽样中则对齐下拉，否则暂不同步选样框
                st.session_state.lab_from_classic = True
                cid = item["case"]["id"]
                if any(c.get("id") == cid for c in (st.session_state.cases or [])):
                    st.session_state.lab_pick_case = cid
                elif "lab_pick_case" in st.session_state:
                    del st.session_state.lab_pick_case

    if st.session_state.probe_case is None:
        featured = next(
            (c for c in (pool_bundle.get("cases") or []) if c.get("id") == "audit_0545"),
            None,
        )
        _cases0 = st.session_state.cases or []
        if featured and any(c.get("id") == featured.get("id") for c in _cases0):
            st.session_state.probe_case = dict(featured)
        elif _cases0:
            # 与下拉默认第一项对齐，避免「选中 id ≠ 上方原句」
            st.session_state.probe_case = dict(_cases0[0])
        else:
            st.session_state.probe_case = dict(
                featured or CLASSIC_CASES[0]["case"]
            )
        st.session_state.lab_from_classic = False

    cases = st.session_state.cases
    if cases:
        case_by_id = {c["id"]: c for c in cases}
        case_ids = list(case_by_id.keys())

        # 兼容旧 session：曾存「id · target」/「id·target」标签或 index
        raw_pick = st.session_state.get("lab_pick_case")
        if raw_pick is not None and raw_pick not in case_by_id:
            cleaned = None
            if isinstance(raw_pick, int) and 0 <= raw_pick < len(cases):
                cleaned = cases[raw_pick]["id"]
            elif isinstance(raw_pick, str):
                s = raw_pick.strip()
                if s.isdigit():
                    i = int(s)
                    if 0 <= i < len(cases):
                        cleaned = cases[i]["id"]
                else:
                    for sep in (" · ", "·", " - ", "|"):
                        if sep in s:
                            maybe_id = s.split(sep, 1)[0].strip()
                            if maybe_id in case_by_id:
                                cleaned = maybe_id
                            break
                    if cleaned is None and s in case_by_id:
                        cleaned = s
            if cleaned is not None:
                st.session_state.lab_pick_case = cleaned
            else:
                del st.session_state.lab_pick_case

        # 默认选中与当前 probe 同 id（若在抽样中），否则第一项
        if "lab_pick_case" not in st.session_state:
            probe_id = (st.session_state.probe_case or {}).get("id")
            st.session_state.lab_pick_case = (
                probe_id if probe_id in case_by_id else case_ids[0]
            )

        def _on_lab_pick() -> None:
            st.session_state.lab_from_classic = False
            cid = st.session_state.get("lab_pick_case")
            if isinstance(cid, int) and 0 <= cid < len(st.session_state.cases):
                st.session_state.probe_case = dict(st.session_state.cases[cid])
                return
            if isinstance(cid, str):
                for sep in (" · ", "·", " - ", "|"):
                    if sep in cid:
                        cid = cid.split(sep, 1)[0].strip()
                        break
            hit = next(
                (c for c in st.session_state.cases if c.get("id") == cid),
                None,
            )
            if hit is not None:
                st.session_state.probe_case = dict(hit)

        picked_id = st.selectbox(
            "从当前抽样选择",
            options=case_ids,
            format_func=lambda cid: (
                f"{cid} · {case_by_id[cid].get('target', '')}"
                f" · {(case_by_id[cid].get('text') or '')[:28]}"
            ),
            key="lab_pick_case",
            on_change=_on_lab_pick,
        )
        # 非经典锁定时：每轮按选样框同步，保证选了 audit_xxxx 立刻看到该句原文
        if not st.session_state.get("lab_from_classic"):
            hit = case_by_id.get(picked_id)
            if hit is not None:
                st.session_state.probe_case = dict(hit)
        elif (st.session_state.probe_case or {}).get("id") == picked_id:
            # 经典案例刚好在抽样里且下拉已对齐：解除锁定，后续改选可刷新
            st.session_state.lab_from_classic = False
            hit = case_by_id.get(picked_id)
            if hit is not None:
                st.session_state.probe_case = dict(hit)

    probe = st.session_state.probe_case
    if probe is None:
        st.info("暂无语料。可点上方经典案例，或在下方上传。")
    else:
        _render_probe_context(probe, heading="当前选中样本（原句）")
        _p_tag = probe.get("failure_tag")
        _p_cat, _p_detail = resolve_error_attr(
            probe.get("id"),
            _p_tag,
            exact_match=False,
        )
        st.caption(f"归因大类：{_p_cat}　｜　具体错因：{_p_detail}")

        if st.button("试评打分", type="primary", key="lab_score"):
            probe = st.session_state.probe_case or probe
            try:
                out = score_case(probe, scoring_mode)
                st.success(
                    f"模型分（情感 1–5）：**{out['score']}**"
                    f"{' · 离线缓存' if out['mode'] == 'offline' else ' · 在线'}"
                )
                exact = int(out["score"]) == int(probe["gold_majority"])
                st.write(
                    f"对照金标准 {probe['gold_majority']}："
                    f"{'精确匹配' if exact else '不一致'}"
                )
                # 打分结果旁再次对照原句，避免只看分数忘了句子
                _render_probe_context(probe, heading="打分对照原句")
                if not exact:
                    st.caption(
                        iteration_hint(
                            probe.get("failure_tag"), case_id=probe.get("id")
                        )
                    )
                if out.get("rationale"):
                    st.caption(out["rationale"])
            except Exception as exc:  # noqa: BLE001
                st.error(f"打分失败：{exc}")

    with st.expander("上传语料与分层再抽检", expanded=False):
        st.markdown("###### 上传语料")
        st.download_button(
            "下载 CSV 模板",
            data=sample_upload_template_csv(),
            file_name="叠词评测_upload_template.csv",
            mime="text/csv",
            key="lab_dl_template",
        )
        up = st.file_uploader("CSV / JSON", type=["csv", "json"], key="lab_uploader")
        b1, b2, b3 = st.columns(3)
        with b1:
            if st.button("加载上传", type="primary", key="lab_load_up") and up is not None:
                try:
                    loaded = parse_uploaded_bytes(up.name, up.getvalue())
                    if not loaded:
                        st.error("文件为空。")
                    else:
                        st.session_state.cases = loaded
                        st.session_state.cases_source = f"上传 {up.name}（{len(loaded)} 条）"
                        st.session_state.cases_source_kind = "upload"
                        st.session_state.load_key = f"upload:{up.name}:{len(loaded)}"
                        st.session_state.last_batch_df = None
                        st.session_state.did_autorun_offline = False
                        st.success(f"已加载 {len(loaded)} 条。")
                except Exception as exc:  # noqa: BLE001
                    st.error(f"解析失败：{exc}")
        with b2:
            if st.button("恢复展示抽样", key="lab_restore"):
                bundle = load_display_bundle(
                    n=int(display_n), strata_key="morph", seed=int(seed)
                )
                st.session_state.cases = list(bundle.get("cases") or [])
                st.session_state.cases_source = bundle.get("display_note") or ""
                st.session_state.cases_source_kind = "display"
                st.session_state.load_key = load_key
                st.session_state.last_batch_df = None
                st.session_state.did_autorun_offline = False
                st.success(f"已恢复 {len(st.session_state.cases)} 条展示抽样。")
        with b3:
            if st.button("迷你样本（12）", key="lab_mini"):
                mini = load_sample_bundle()
                loaded = list(mini.get("cases") or [])
                st.session_state.cases = loaded
                st.session_state.cases_source = f"迷你样本 {len(loaded)} 条"
                st.session_state.cases_source_kind = "mini"
                st.session_state.load_key = f"mini:{len(loaded)}"
                st.session_state.last_batch_df = None
                st.session_state.did_autorun_offline = False
                st.success(f"已加载迷你样本 {len(loaded)} 条。")

        st.markdown("###### 分层再抽检")
        pool = st.session_state.cases
        if pool:
            n_draw = st.slider(
                "再抽条数",
                1,
                max(len(pool), 1),
                min(30, max(len(pool), 1)),
                key="lab_n_draw",
            )
            if st.button("生成抽检子集", key="lab_spot"):
                drawn = stratified_sample(
                    pool, n=int(n_draw), strata_key="morph", seed=int(seed)
                )
                st.session_state.cases = drawn
                st.session_state.cases_source = f"二次抽检 {len(drawn)} 条"
                st.session_state.cases_source_kind = "spot"
                st.session_state.load_key = f"spot:{len(drawn)}:{seed}"
                st.session_state.last_batch_df = None
                st.session_state.did_autorun_offline = False
                st.success(f"已替换为 {len(drawn)} 条。")
                cov = pd.DataFrame(strata_coverage(drawn, "morph")).rename(
                    columns={"stratum": "构词形态", "n": "条数"}
                )
                st.dataframe(cov, hide_index=True)
