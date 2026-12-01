# 叠词 · 情感一致性评测 Demo

给 HR / 面试官看的展示页：顶栏全量指标 **14,987** · Exact Match **97.11%**（1443/1486）· **43** 分歧；表内是分层展示抽样（默认 200，侧边栏 number_input 可手填 1–池大小）。

**术语：** 金标准 = 三人标注多数票；模型分 = 大模型给句子情感 1–5；Exact Match = 两者完全一致。

## HR 怎么点（5 步）

1. 终端进入本目录，执行 `bash ./start_demo.sh`
2. 浏览器打开 **http://127.0.0.1:8501**（不要用 localhost）
3. 侧边栏保持「演示模式（本地缓存，不用 Key）」——打开即有数字 + 表
4. 需要更大表：侧边栏「展示抽样条数」直接手填（如 300 / 1486）
5. 看「分歧案例」Tab；需要在线打分时再配 Key（见下）

冒烟（无浏览器）：`.venv/bin/python scripts/smoke_offline.py`

## 在线打分（可选 · Key 只放 `.env`）

1. 复制 `.env.example` → `.env`
2. 在 `.env` 写入 `DEEPSEEK_API_KEY=你的key`
3. 侧边栏改「在线打分（需 Key）」

**禁止把 API Key 发给 AI 聊天或贴进对话。** 只写进本项目 `.env`（已 gitignore）。

## 全量指标（勿编造）

语料 **14,987** · Exact Match **97.11%** = **1443/1486** · **43** discordant · Welch *p*≈0.013 · |*d*|≈0.04

## 公网（Streamlit Community Cloud）

- GitHub（已公开）：https://github.com/yuanyiqi422-byte/dieci-sentiment-demo
- 部署步骤（含 OAuth 一步）：见 [`SHARE_Streamlit_Cloud.md`](./SHARE_Streamlit_Cloud.md)
- 预期 URL：`https://dieci-sentiment-demo.streamlit.app`（需本人在 share.streamlit.io 用 GitHub 登录后 Create app）

## 入口

| 路径 | 作用 |
|------|------|
| `start_demo.sh` | 一键启动 |
| `app.py` | 页面 |
| `data/audit_pool.json` | 审核池 1486（展示抽样来源） |
| `data/sample_cases.json` | 迷你 12 条 |
| `.env.example` | Key 模板（无密钥） |
| `SHARE_Streamlit_Cloud.md` | Community Cloud 部署说明 |
