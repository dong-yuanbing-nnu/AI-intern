# -*- coding: utf-8 -*-
"""
Day 11 · RAG 网页版：上传文档 → 提问 → 带引用的回答

和 Day 10 的区别：
  Day 10 是命令行，语料写死在 corpus_clean.txt
  Day 11 是网页，用户自己上传文件，参数可调

三个 Streamlit 专属的坑，代码里都处理了：
  ① 网页每次交互都会重跑整个脚本 → 索引必须放 session_state / cache
  ② 上传的文件是二进制 → 要 decode 成文本
  ③ 重建索引要花钱 → 用 hash 判断内容是否真的变了

运行：
    python -m streamlit run rag\\app_rag.py
"""
import hashlib

import streamlit as st

# 复用前几天的函数
from day8_retrieval import split_chunks
from day9_embedding import embed_batch, get_api_key, normalize
from day10_rag import ask_llm, build_prompt

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None


st.set_page_config(page_title="文档问答助手", page_icon="📄", layout="wide")


# ============ 工具函数 ============

def get_key() -> str:
    """优先用 Streamlit secrets（线上），其次环境变量 / 本地 secrets.toml。"""
    try:
        return st.secrets["API_KEY"]
    except Exception:
        return get_api_key()


def read_uploaded(file) -> str:
    """把上传的文件变成纯文本。"""
    name = file.name.lower()

    if name.endswith(".pdf"):
        if PdfReader is None:
            raise RuntimeError("读取 PDF 需要 pypdf：pip install pypdf")
        reader = PdfReader(file)
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)

    data = file.read()
    for enc in ("utf-8", "gbk"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="ignore")


@st.cache_data(show_spinner=False)
def build_index(text: str, size: int, overlap: int, api_key: str):
    """
    切块 + 向量化。

    @st.cache_data 会自动缓存：只要 text / size / overlap / api_key 没变，
    下次重跑就直接拿结果，不会重复调接口花钱。
    """
    chunks = split_chunks(text, size=size, overlap=overlap)
    vectors = []
    progress = st.progress(0.0, text="正在向量化…")
    batch = 32
    for i in range(0, len(chunks), batch):
        part = chunks[i:i + batch]
        vectors.extend(embed_batch(part, api_key))
        progress.progress(min((i + batch) / len(chunks), 1.0),
                          text=f"正在向量化… {min(i + batch, len(chunks))}/{len(chunks)}")
    progress.empty()
    return chunks, [[round(x, 5) for x in v] for v in vectors]


def retrieve(question: str, chunks, vectors, api_key: str, top_k: int):
    q_vec = normalize(embed_batch([question], api_key)[0])
    scored = []
    for i, v in enumerate(vectors):
        scored.append((sum(x * y for x, y in zip(q_vec, v)), i))
    scored.sort(reverse=True)
    return [(s, chunks[i]) for s, i in scored[:top_k]]


# ============ 页面 ============

st.title("📄 文档问答助手")
st.caption("上传一份文档，它会先检索相关段落，再基于这些段落回答，并标出依据。")

api_key = get_key()

with st.sidebar:
    st.subheader("参数")
    size = st.slider("切块大小（字）", 200, 800, 300, 50)
    overlap = st.slider("重叠字数", 0, 150, 60, 10)
    top_k = st.slider("引用片段数", 1, 6, 3)
    threshold = st.slider("拒答阈值", 0.0, 0.9, 0.40, 0.05)
    st.caption("相似度低于阈值时直接说“没找到”，不调用模型。")

    st.divider()
    if st.button("清空对话"):
        st.session_state.messages = []
        st.rerun()

types = ["txt", "md", "pdf"] if PdfReader else ["txt", "md"]
uploaded = st.file_uploader("上传文档（txt / md" + (" / pdf" if PdfReader else "") + "）",
                            type=types)

if not api_key:
    st.warning("没有配置 API Key：本地放 `.streamlit/secrets.toml`，线上在 Secrets 里配。")
    st.stop()

if uploaded is None:
    st.info("先上传一个文件。第一次建索引需要调用 embedding 接口（按字数计费，一般几分钱）。")
    st.stop()

text = read_uploaded(uploaded)
if len(text) > 60000:
    st.error(f"文档太大（{len(text)} 字），演示版限制 6 万字，请换小一点的。")
    st.stop()
file_hash = hashlib.md5(text.encode("utf-8")).hexdigest()[:8]

st.success(f"已读取：{uploaded.name}　{len(text)} 字　指纹 {file_hash}")

# 一行提示，让你知道这次花了多少
est = len(text) / 1.5 / 1_000_000 * 0.5
st.caption(f"预计向量化成本约 ¥{est:.3f}（embedding-3，¥0.5/百万 tokens）")

if "messages" not in st.session_state:
    st.session_state.messages = []

with st.spinner("准备索引…"):
    chunks, vectors = build_index(text, size, overlap, api_key)
st.caption(f"索引已就绪：{len(chunks)} 块 × {len(vectors[0])} 维")

# ---- 画历史对话 ----
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("sources"):
            with st.expander("查看引用的原文片段"):
                for i, (score, chunk) in enumerate(msg["sources"], 1):
                    st.markdown(f"**[片段{i}]**　相似度 `{score:.3f}`")
                    st.text(chunk[:600])

# ---- 输入 ----
question = st.chat_input("基于这份文档提问…")
if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("检索中…"):
            hits = retrieve(question, chunks, vectors, api_key, top_k)
        best = hits[0][0] if hits else 0.0

        if best < threshold:
            answer = f"文档中没有找到相关内容（最高相似度 {best:.3f}，低于阈值 {threshold:.2f}）。"
            st.warning(answer)
            st.session_state.messages.append({"role": "assistant", "content": answer})
        else:
            with st.spinner("生成回答…"):
                answer = ask_llm(build_prompt(question, hits), api_key)
            st.markdown(answer)
            st.caption(f"最高相似度 {best:.3f}") 
            with st.expander("查看引用的原文片段"):
                for i, (score, chunk) in enumerate(hits, 1):
                    st.markdown(f"**[片段{i}]**　相似度 `{score:.3f}`")
                    st.text(chunk[:600])
            st.session_state.messages.append(
                {"role": "assistant", "content": answer, "sources": hits})
            st.caption("演示项目：请勿上传敏感或涉密文件；单次上传限 6 万字。")