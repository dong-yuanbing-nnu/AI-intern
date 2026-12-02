# -*- coding: utf-8 -*-
"""
Day 10 · 完整 RAG：检索 + 生成

今天的链路：
    你的问题
      → embedding（变成向量）
      → 和 739 个块比相似度
      → 取前 3 段
      → 拼进 prompt
      → 交给大模型生成答案
      → 打印答案 + 引用了哪几段

和 Day 9 的区别：不再只是"给你看 3 段原文"，而是"给你一段人话答案，并说明出处"。

用法：
    python day10_rag.py

模型：默认 glm-4-flash（免费）。
      如果你账户里有 glm-5.3-flash 的 token 包，把 MODEL 改掉即可，回答质量会更好。
"""
import json
import os
import re
import sys

try:
    import requests
except ImportError:
    print("缺少 requests，请先运行：pip install requests")
    raise SystemExit(1)

# 复用前两天的函数
from day8_retrieval import split_chunks  # noqa: F401  （保留，方便你调试切块）
from day9_embedding import embed_batch, get_api_key, normalize

CHAT_URL = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
MODEL = "glm-4-flash"          # 想用更强的模型：改成 "glm-5.3-flash"
INDEX_FILE = "rag/embeddings.json"
TOP_K = 3


# ============ 1. 检索（和 Day 9 一样）============

def retrieve(question: str, chunks: list[str], vectors: list[list[float]],
             api_key: str, top_k: int = TOP_K):
    q_vec = normalize(embed_batch([question], api_key)[0])

    scored = []
    for i, v in enumerate(vectors):
        score = sum(x * y for x, y in zip(q_vec, v))
        scored.append((score, i))
    scored.sort(reverse=True)

    return [(score, chunks[i]) for score, i in scored[:top_k]]


# ============ 2. 拼 prompt（今天最重要的部分）============

def build_prompt(question: str, hits: list[tuple[float, str]]) -> list[dict]:
    """
    把检索结果拼成 messages。

    三个设计要点，缺一不可：
      ① 明确"只能依据资料回答" → 抑制幻觉
      ② 明确"没找到就说没有"   → 避免硬编
      ③ 要求标注来源编号       → 方便你检查它有没有瞎编
    """
    context = "\n\n".join(
        f"[片段{i}] {text.strip()}" for i, (_, text) in enumerate(hits, 1)
    )

    system = (
        "你是一个严谨的资料问答助手。规则：\n"
        "1. 只根据用户提供的<资料>回答，不要使用资料之外的知识；\n"
        "2. 如果资料里没有相关信息，直接说“资料中没有提到”，不要猜测；\n"
        "3. 回答要具体，保留资料里的关键数字、时间、名词；\n"
        "4. 每个结论后面用 [片段N] 标注依据。"
        "5. 直接回答问题，不要复述上面这些规则。"
        "6. 用你自己的话总结，不要整段复制资料原文。"
    )

    user = f"<资料>\n{context}\n</资料>\n\n问题：{question}"

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


# ============ 3. 调用大模型 ============

def ask_llm(messages: list[dict], api_key: str) -> str:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {"model": MODEL, "messages": messages, "temperature": 0.3}

    resp = requests.post(CHAT_URL, headers=headers, json=payload, timeout=90)
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}：{resp.text[:300]}")

    data = resp.json()
    return data["choices"][0]["message"]["content"]


# ============ 4. 主流程 ============

def main():
    if not os.path.exists(INDEX_FILE):
        print(f"找不到 {INDEX_FILE}，先运行：python day9_embedding.py build")
        return

    with open(INDEX_FILE, encoding="utf-8") as f:
        index = json.load(f)
    chunks, vectors = index["chunks"], index["vectors"]

    api_key = get_api_key()
    if not api_key:
        print("没找到 API Key（环境变量 API_KEY 或 .streamlit/secrets.toml）")
        return

    print(f"索引：{len(chunks)} 块 × {index['dim']} 维　模型：{MODEL}")
    print("提示：输入 q 退出。想对比「检索」和「生成」，先看下面打印的检索结果。")

    while True:
        try:
            question = input("\n你的问题（q 退出）：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question or question.lower() == "q":
            break

        hits = retrieve(question, chunks, vectors, api_key)

        # 先给你看检索到了什么（调试时非常有用）
        print("\n--- 检索到的资料 ---")
        for i, (score, text) in enumerate(hits, 1):
            preview = re.sub(r"\s+", " ", text)[:60]
            print(f"[片段{i}] 相似度 {score:.3f}　{preview}…")

        # 相似度太低就直接拒答：省钱、更快，也避免模型拿无关资料硬编   
        best = hits[0][0] if hits else 0.0                                  
        if best < 0.40:                                                    
            print("\n--- 模型回答 ---")                                    
            print(f"资料中没有找到相关内容（最高相似度 {best:.3f}，低于阈值 0.40），未调用模型。")  # 新增
            continue                                                       
        # 再让模型基于这些资料回答
        print("\n--- 模型回答 ---")
        try:
            answer = ask_llm(build_prompt(question, hits), api_key)
            print(answer)
        except Exception as e:
            print(f"调用失败：{e}")


if __name__ == "__main__":
    main()