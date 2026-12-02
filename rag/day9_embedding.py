# -*- coding: utf-8 -*-
"""
Day 9 · 把「数词频」换成 embedding

和 Day 8 的区别只有一处：to_vector 不再自己算，而是交给智谱的 embedding 模型。
其他四块（读、切、比、取）完全复用 Day 8 的代码 —— 这就是当初拆成函数的好处。

两个子命令：
    python day9_embedding.py build     # 把语料算成向量，存进 embeddings.json（只做一次）
    python day9_embedding.py query     # 加载向量，反复提问

加 --mock 可以不联网、不花钱，先跑通流程：
    python day9_embedding.py build --mock

Key 从两个地方找：环境变量 API_KEY，或者项目里的 .streamlit/secrets.toml
"""
import json
import math
import os
import re
import sys
import time

try:
    import requests
except ImportError:
    print("缺少 requests 库，请先运行：pip install requests")
    raise SystemExit(1)
# 复用 Day 8 的四个函数
from day8_retrieval import cosine, load_text, split_chunks

API_URL = "https://open.bigmodel.cn/api/paas/v4/embeddings"
MODEL = "embedding-3"
BATCH = 32                                  # 一次请求送多少块，太大容易超时
CORPUS = "rag/corpus_clean.txt"
INDEX_FILE = "rag/embeddings.json"
PRICE_PER_MILLION = 0.5                     # 元 / 百万 tokens


# ============ 1. 拿 Key ============

def get_api_key() -> str:
    key = os.getenv("API_KEY", "").strip()
    if key:
        return key

    secrets_path = os.path.join(".streamlit", "secrets.toml")
    if os.path.exists(secrets_path):
        with open(secrets_path, encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith("API_KEY"):
                    return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


# ============ 2. 调接口，把一批文字变成向量 ============

def embed_batch(texts: list[str], api_key: str, retries: int = 3) -> list[list[float]]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {"model": MODEL, "input": texts}

    for attempt in range(retries):
        resp = requests.post(API_URL, headers=headers, json=payload, timeout=60)

        if resp.status_code == 200:
            data = resp.json()
            # 返回的 data 可能乱序，用 index 排序还原
            items = sorted(data["data"], key=lambda d: d["index"])
            return [item["embedding"] for item in items]

        # 限流：等几秒再试
        if resp.status_code == 429:
            print(f"  被限流，{2 ** attempt} 秒后重试…")
            time.sleep(2 ** attempt)
            continue

        # 其他错误：把服务端的话原样打出来，方便定位
        raise RuntimeError(f"HTTP {resp.status_code}：{resp.text[:300]}")

    raise RuntimeError("重试多次仍失败，请检查网络或额度")


# ============ 3. 建索引（离线，只做一次）============

def normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0:
        return vec
    return [x / norm for x in vec]


def build(corpus_path: str, mock: bool = False):
    raw = load_text(corpus_path)
    chunks = split_chunks(raw, size=300, overlap=60)
    print(f"语料 {len(raw)} 字，切成 {len(chunks)} 块")

    vectors: list[list[float]] = []

    if mock:
        # 假向量：不联网，只为了验证后面的流程能跑通
        import hashlib
        for c in chunks:
            h = hashlib.md5(c.encode("utf-8")).digest()
            vec = [(h[i % 16] / 255.0) - 0.5 for i in range(64)]
            vectors.append(normalize(vec))
        print("【mock 模式】用假向量跑通流程，不算真实效果")
    else:
        api_key = get_api_key()
        if not api_key:
            print("没找到 API Key。两种配法：")
            print('  1. 设环境变量：$env:API_KEY="你的key"')
            print("  2. 项目里建 .streamlit/secrets.toml，写 API_KEY = \"你的key\"")
            return

        est = len(raw) / 1.5 / 1_000_000 * PRICE_PER_MILLION
        print(f"预计消耗约 {len(raw) / 1.5:.0f} tokens，约 ¥{est:.3f}")

        start = time.time()
        for i in range(0, len(chunks), BATCH):
            batch = chunks[i:i + BATCH]
            vectors.extend(embed_batch(batch, api_key))
            done = min(i + BATCH, len(chunks))
            print(f"  进度 {done}/{len(chunks)}")
            time.sleep(0.2)                     # 稍微慢一点，别把接口打爆
        print(f"耗时 {time.time() - start:.1f} 秒")

    # 保留 5 位小数就够了，能让 JSON 小一半
    vectors = [[round(x, 5) for x in v] for v in vectors]

    with open(INDEX_FILE, "w", encoding="utf-8") as f:
        json.dump({"model": MODEL if not mock else "mock",
                   "dim": len(vectors[0]),
                   "count": len(chunks),
                   "chunks": chunks,
                   "vectors": vectors}, f, ensure_ascii=False)

    size_mb = os.path.getsize(INDEX_FILE) / 1024 / 1024
    print(f"已保存 {INDEX_FILE}（{size_mb:.1f} MB，{len(vectors)} 条 × {len(vectors[0])} 维）")


# ============ 4. 查询（在线，每次提问）============

def query():
    if not os.path.exists(INDEX_FILE):
        print(f"找不到 {INDEX_FILE}，先运行：python day9_embedding.py build")
        return

    with open(INDEX_FILE, encoding="utf-8") as f:
        index = json.load(f)

    chunks = index["chunks"]
    vectors = index["vectors"]
    print(f"已加载索引：{index['count']} 块 × {index['dim']} 维（模型 {index['model']}）")

    api_key = get_api_key()
    is_mock = index["model"] == "mock"

    while True:
        try:
            question = input("\n输入你的问题（q 退出）：").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not question or question.lower() == "q":
            break

        if is_mock:
            import hashlib
            h = hashlib.md5(question.encode("utf-8")).digest()
            q_vec = normalize([(h[i % 16] / 255.0) - 0.5 for i in range(64)])
        else:
            if not api_key:
                print("没有 API Key，无法把问题变成向量")
                return
            q_vec = normalize(embed_batch([question], api_key)[0])

        # 和每一块算余弦（列表点积）
        scored = []
        for i, v in enumerate(vectors):
            score = sum(x * y for x, y in zip(q_vec, v))
            scored.append((score, i))
        scored.sort(reverse=True)

        for rank, (score, i) in enumerate(scored[:3], 1):
            preview = re.sub(r"\s+", " ", chunks[i])[:300]
            print(f"\n[第 {rank} 名] 相似度 {score:.3f}　块号 {i}　共 {len(chunks[i])} 字")
            print(f"  {preview}…")


# ============ 5. 入口 ============

def main():
    args = [a for a in sys.argv[1:] if a != "--mock"]
    mock = "--mock" in sys.argv

    cmd = args[0] if args else "build"
    if cmd == "build":
        path = args[1] if len(args) > 1 else CORPUS
        build(path, mock=mock)
    elif cmd == "query":
        query()
    else:
        print("用法：python day9_embedding.py build [语料路径] [--mock]")
        print("      python day9_embedding.py query")


if __name__ == "__main__":
    main()