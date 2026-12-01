# 公网部署 · Streamlit Community Cloud

仓库已公开：https://github.com/yuanyiqi422-byte/dieci-sentiment-demo  
入口文件：`app.py` · 默认分支：`main` · **演示免 Key**（侧边栏保持「演示模式」）。  
`.env` / `.streamlit/secrets.toml` **不要**提交；访客无需 DeepSeek Key。

## 一键 Deploy（本人只需完成登录这一步）

1. 打开：https://share.streamlit.io/
2. 用 **GitHub 账号 `yuanyiqi422-byte`** 登录（若弹 OAuth，点 Authorize / 允许访问仓库）
3. **Create app** / New app，填写：
   - Repository：`yuanyiqi422-byte/dieci-sentiment-demo`
   - Branch：`main`
   - Main file path：`app.py`
   - App URL（建议）：`dieci-sentiment-demo`  
     → 预期公网链接：`https://dieci-sentiment-demo.streamlit.app`
4. Deploy（无需填 Secrets；离线缓存演示即可）
5. 等状态变绿后，把完整 `https://….streamlit.app` 链接贴回对话

## 验收

- 打开公网 URL，顶栏可见 **14,987** / Exact Match **97.11%** / **43** 分歧
- 侧边栏为「演示模式（本地缓存，不用 Key）」且表格有数据
- 页面不要求访客输入 API Key

## 本地对照

```bash
cd "/Users/yuan/Library/CloudStorage/OneDrive-Personal/Desktop/个人项目合集/叠词评测demo"
bash ./start_demo.sh
# 浏览器打开 http://127.0.0.1:8501
```
