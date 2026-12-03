# 公网部署 · Streamlit Community Cloud

仓库：https://github.com/yuanyiqi422-byte/dieci-sentiment-demo  
入口：`app.py` · 分支：`main`  
公网示例：https://yuanyiqi422-byte-dieci-sentiment-demo-app-cdfgg5.streamlit.app/

`.env` / `.streamlit/secrets.toml` **不要**提交进 Git。

## 访客怎么用

- **离线缓存演示（推荐）**：不用 Key，看板数字与 Badcase 完整可点。
- **在线打分**：演示方在 Cloud **Secrets** 配好 `DEEPSEEK_API_KEY` 后，访客**无需填写 Key**即可试评；侧栏会显示「演示方已配置」。

## 本人：把 Key 配进 Cloud（只需做一次）

1. 打开 https://share.streamlit.io/ → 选中本 App  
2. **⋯ / Settings → Secrets**  
3. 粘贴（把引号里换成你的 Key，**不要发到聊天**）：

```toml
DEEPSEEK_API_KEY = "sk-你的密钥"
# 可选：
# DEEPSEEK_BASE_URL = "https://api.deepseek.com"
# DEEPSEEK_MODEL = "deepseek-chat"
```

4. Save → 等 App 自动重启变绿  
5. 打开公网页 → 侧栏切「在线打分」→ 应看到「演示方已配置 Key，访客无需填写」

## 验收

- 离线模式：顶栏 **14,987** / Exact Match **97.11%** / **43** 分歧，表格有数据  
- 在线模式：侧栏**没有**强制访客填 Key；有 Secrets 时可真实打分  

## 本地对照

```bash
cd "/Users/yuan/Library/CloudStorage/OneDrive-个人/Desktop/个人项目合集/叠词评测demo"
# 可选：根目录 .env 写 DEEPSEEK_API_KEY=...
bash ./start_demo.sh
# http://127.0.0.1:8501
```
