# 董元兵的 AI 应用作品集

两个从零搭建、可在线体验的 AI 应用。都是我自学完成的：环境搭建、接口调用、检索算法、界面开发、密钥管理与云端部署。

| 项目 | 在线体验 | 核心技术 |
|---|---|---|
| 🤖 **AI 对话助手** | [dongyuanbing-ai.streamlit.app](https://dongyuanbing-ai.streamlit.app) | 大模型 API、上下文管理、Secrets 密钥隔离 |
| 📄 **文档问答助手（RAG）** |[dongyuanbing-rag.streamlit.app] (https://dongyuanbing-rag.streamlit.app/) | embedding 向量检索、语义切块、Prompt 约束 |

---

## 🤖 项目一：AI 对话助手

一个网页版 AI 对话应用，支持多轮上下文记忆。

**功能**

- 多轮对话记忆：用 `st.session_state` 保存历史，AI 记得前文
- Markdown 渲染：列表、加粗、代码块自动排版
- 人设可配置：通过 `SYSTEM_PROMPT` 设定 AI 身份
- 友好错误处理：Key 缺失、请求失败、API 报错都有明确提示
- 本地快捷指令：输入 `quit` 不发起请求，不浪费额度

**工程要点**

- 密钥零入库：代码中不含任何 Key，本地读 `.streamlit/secrets.toml`，线上读平台 Secrets
- 密钥轮换实践：先签发新 Key → 切换使用方 → 验证 → 吊销旧 Key

---

## 📄 项目二：文档问答助手（RAG）

上传一份文档，它会先检索相关段落，再基于这些段落回答，并标注引用来源。

**链路**

```
文档 → 清洗 → 语义切块 → embedding 向量化 → 余弦检索 top-k
     → 拼装 Prompt 约束生成 → 带 [片段N] 引用的答案
```

**功能**

- 支持 txt / md（可选 PDF）、自定义切块大小与重叠
- 回答带 `[片段N]` 引用，可展开查看原文段落
- **相似度阈值拒答**：明显跑题的问题直接回复"未找到"，不调用模型
- **参数可调**：切块大小、重叠字数、引用片段数、拒答阈值都在侧边栏
- **结果缓存**：`st.cache_data` 保证参数不变时不重复调用接口

**关键实验数据**

| 指标 | 实测值 |
|---|---|
| 语料 | 143,786 字（DeepSeek 导出对话，清洗后） |
| 切块 | 724 块（300 字 / 60 字重叠 / 最小块 60 字合并） |
| 向量 | 2048 维（embedding-3），索引 13.6 MB |
| 建索引 | 27 秒（24 次批量请求） |
| 单次查询 | < 1 秒（只算 1 个问题向量） |
| 验证集 | 10 题（7 个应回答 / 3 个应拒答）→ **10/10 正确，零编造** |

**通过实验定位并修复的三个问题**

1. **碎片块**：固定字数硬切会在末尾产生 3–15 字的残片，这类块向量方向不稳定，与任何问题都产生中等相似度，反而挤掉真正相关的长块。修复：设置最小块长，把碎片合并进相邻块（749 → 739 块，最短块 3 字 → 65 字）。
2. **元信息干扰**：文档开头的标题、ID、统计信息对任何问题都有较高相似度，属于"万能干扰项"。修复：清洗阶段用正则剔除。
3. **阈值无法判断"有没有答案"**：收集 10 个问题的相似度分布后发现，**应回答的最低分（0.39）低于应拒答的最高分（0.49）**——因为这些问题同属一个话题，embedding 只能判断"话题相关"，判断不了"资料里有没有答案"。修复：阈值只用于拦截明显跑题的提问（< 0.30），同话题的交给模型读内容判断，并在 Prompt 中给出"可以说不知道"的退路。

---

## 项目结构

```
AI-intern/
├── app.py                  # 对话助手（Streamlit 入口）
├── app_template.py         # 对话助手的密钥占位模板
├── requirements.txt
├── .gitignore
├── .streamlit/
│   └── secrets.toml        # 本地密钥（已忽略，不提交）
└── rag/
    ├── app_rag.py          # 文档问答助手（Streamlit 入口）
    ├── day8_retrieval.py   # 切块 + 余弦检索（词频版，用于对照实验）
    ├── day9_embedding.py   # embedding 建索引 / 查询
    ├── day10_rag.py        # 检索 + Prompt 拼装 + 生成（命令行版）
    ├── clean_corpus.py     # 语料清洗
    └── py_syntax_patch.py  # Python 语法练习
```

## 本地运行

```bash
pip install -r requirements.txt

# 配置 Key（二选一）
# 1) 建 .streamlit/secrets.toml，写入 API_KEY = "你的key"
# 2) 设置环境变量 $env:API_KEY="你的key"

# 对话助手
python -m streamlit run app.py

# 文档问答助手
python -m streamlit run rag/app_rag.py
```

## 踩坑记录

真实项目最值钱的部分往往在这些地方：

| 问题 | 原因 | 解决 |
|---|---|---|
| 网页白屏 | `streamlit` 不在 PATH | 改用 `python -m streamlit run` |
| 改了代码没生效 | 旧进程还在跑旧版本 | 关掉多余终端，只留一个 |
| 页面报错一片红 | `break` 在 Streamlit 里没有循环可跳出 | 网页版用 `st.stop()` |
| 密钥泄露 | Key 截图外发 / 差点提交进仓库 | `.gitignore` + Secrets + 定期轮换 |
| 检索结果答非所问 | 语料含思考过程与元信息 | 清洗语料（字数减半，命中率提升） |
| 短问题检索失败 | 查询信息量不足 | 用更具体的问句；后续可做 query rewriting |
| 拒答误伤正常问题 | 阈值拍脑袋定 | 收集分数分布后重新标定 |

## 技术栈

Python 3.12 · Streamlit · requests · 智谱 GLM-4-Flash / embedding-3 · Git / GitHub · Streamlit Community Cloud


