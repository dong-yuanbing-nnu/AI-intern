# -*- coding: utf-8 -*-
"""
Day 8 · RAG 第一步：把「检索」跑通

目标：给一段资料 + 一个问题，找出资料里最相关的几段文字。
今天不调用任何大模型、不装任何第三方库，只用 Python 标准库。

RAG = Retrieval（检索）+ Augmented（增强）+ Generation（生成）
今天的任务就是搞清楚 R 这一步——没有它，后面全是瞎编。

运行方式：
    python day8_retrieval.py
"""
import math
import re
import sys

# ============ 第 1 块：读语料 ============

def load_text(path: str) -> str:
    """把整个文件读成一个长字符串。"""
    with open(path, "r", encoding="utf-8") as f:
        return f.read()

# ============ 第 2 块：切块（chunking） ============

def split_chunks(text: str, size: int = 300, overlap: int = 60,
                 min_size: int = 60) -> list[str]:

    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]

    chunks: list[str] = []
    buf = ""
    for p in paras:
        # 段落比单块还长时，直接按字数硬切
        if len(p) > size:
            if buf:
                chunks.append(buf)
                buf = ""
            for i in range(0, len(p), size - overlap):
                chunks.append(p[i:i + size])
            continue

        if len(buf) + len(p) + 1 <= size:
            buf = (buf + "\n" + p).strip()
        else:
            chunks.append(buf)
            # 新段落开头带上上一段结尾的 overlap 个字，保证语义连贯
            tail = buf[-overlap:] if overlap else ""
            buf = (tail + "\n" + p).strip()

    if buf:
        chunks.append(buf)

    # 把过短的碎片块并进前一块
    merged = []
    for c in chunks:
        if merged and len(c) < min_size:
            merged[-1] = merged[-1] + "\n" + c
        else:
            merged.append(c)
    return merged


# ============ 第 3 块：向量化（把文字变成数字） ============

def tokenize(text: str) -> list[str]:
    """
    中文没有空格，不能像英文那样按空格切词。
    这里用最简单的办法：相邻两个字组成一个「二元组」。
      例：「寒假实习」→ ['寒假', '假实', '实习']
    不用装 jieba，也不慢，对检索够用。
    """
    text = re.sub(r"\s+", "", text)          # 去掉所有空白
    if len(text) < 2:
        return [text] if text else []
    return [text[i:i + 2] for i in range(len(text) - 1)]


def to_vector(text: str) -> dict[str, float]:
    """
    把一段文字变成「词 → 权重」的字典，并做 L2 归一化。
    归一化是为了让长文本和短文本在同一个尺度上比较，不然长的一律占优。
    """
    counts: dict[str, float] = {}
    for tok in tokenize(text):
        counts[tok] = counts.get(tok, 0.0) + 1.0

    norm = math.sqrt(sum(v * v for v in counts.values()))
    if norm == 0:
        return {}
    return {k: v / norm for k, v in counts.items()}


# ============ 第 4 块：余弦相似度 ============

def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    """
    两个归一化向量的点积，就是余弦相似度，范围 0~1，越大越像。
    直观理解：看两段文字「用词的分布」有多接近。
    """
    # 只遍历较短的那个，省时间
    if len(a) > len(b):
        a, b = b, a
    return sum(v * b.get(k, 0.0) for k, v in a.items())


# ============ 第 5 块：主流程 ============

def retrieve(question: str, chunks: list[str], vectors: list[dict], top_k: int = 3):
    """把问题向量化，和每一块算相似度，取出最高的 top_k 块。"""
    q_vec = to_vector(question)
    scored = [(cosine(q_vec, v), i) for i, v in enumerate(vectors)]
    scored.sort(reverse=True)
    return [(score, chunks[i]) for score, i in scored[:top_k]]


def main():
    corpus_path = sys.argv[1] if len(sys.argv) > 1 else "corpus.txt"
    try:
        raw = load_text(corpus_path)
    except FileNotFoundError:
        print(f"找不到语料文件：{corpus_path}")
        print("用法：python day8_retrieval.py 你的文件.txt")
        return

    chunks = split_chunks(raw, size=300, overlap=60)
    vectors = [to_vector(c) for c in chunks]

    print(f"语料：{corpus_path}")
    print(f"总字数：{len(raw)}　切块数：{len(chunks)}")
    print("=" * 60)

    # 交互式提问：输入问题回车，看检索结果；输入 q 退出
    while True:
        try:
            question = input("\n输入你的问题（q 退出）：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question or question.lower() == "q":
            break

        results = retrieve(question, chunks, vectors, top_k=3)
        for rank, (score, chunk) in enumerate(results, 1):
            preview = re.sub(r"\s+", " ", chunk)[:120]
            print(f"\n[第 {rank} 名] 相似度 {score:.3f}")
            print(f"  {preview}…")


if __name__ == "__main__":
    main()