# -*- coding: utf-8 -*-
"""
Day 8 · 语料清洗
把 Markdown 对话记录里「不属于正文」的东西删掉：
  - <details>…</details>  里的思考过程
  - 以 > 开头的引用行（联网搜索、打开网页、附件提示）
  - 分隔线 --- 和二级标题 ##
为什么？因为这些内容会和提问词重合，把真正有用的段落挤出 top-3。
清洗是 RAG 里最不起眼、但最影响效果的一步。
用法：
    python clean_corpus.py 原始.md 清洗后.txt
"""
import re
import sys
def clean(text: str) -> str:
    # 1. 删掉 <details>…</details> 整块（非贪婪匹配，跨行）
    text = re.sub(r"<details>.*?</details>", "", text, flags=re.S)
    # 2. 删掉以 > 开头的引用行
    text = re.sub(r"^[ \t]*>.*$", "", text, flags=re.M)
    # 3. 删掉分隔线和二级标题
    text = re.sub(r"^[ \t]*---+[ \t]*$", "", text, flags=re.M)
    text = re.sub(r"^[ \t]*##.*$", "", text, flags=re.M)
    # 4. 删掉一级标题和元信息（Day 9 新增）
    text = re.sub(r"^#\s.*$", "", text, flags=re.M)                       # 👈 新增
    text = re.sub(r"^-\s(对话 ID|时间|轮次|字数)：.*$", "", text, flags=re.M)  # 👈 新增
    # 5. 压掉连续空行
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()
def main():
    if len(sys.argv) < 3:
        print("用法：python clean_corpus.py 原始文件 输出文件")
        return
    src, dst = sys.argv[1], sys.argv[2]
    with open(src, encoding="utf-8") as f:
        raw = f.read()
    out = clean(raw)
    with open(dst, "w", encoding="utf-8") as f:
        f.write(out)
    print(f"原始：{len(raw)} 字")
    print(f"清洗后：{len(out)} 字（减少了 {len(raw) - len(out)} 字）")
    print(f"已写入：{dst}")
if __name__ == "__main__":
    main()
 