"""文档摘要预处理脚本。

读取纯文本文件，完成去噪、分句、关键词与数值指标抽取，输出结构化中间结果，
供上层模型或人工据此撰写摘要。仅依赖 Python 标准库。

用法：
    python scripts/summarize.py --input path/to/doc.txt
    python scripts/summarize.py --input doc.txt --max-sentences 8 --format json
    python scripts/summarize.py --input doc.txt --format markdown --output out.md
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections import Counter
from typing import Iterable

# ---------------------------------------------------------------- 常量与规则

# 常见英文停用词：避免 "the / of / and" 等占据关键词名额
EN_STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "than", "that", "this",
    "these", "those", "is", "are", "was", "were", "be", "been", "being", "to",
    "of", "in", "on", "at", "by", "for", "with", "from", "as", "it", "its",
    "we", "you", "they", "he", "she", "our", "your", "their", "not", "no",
    "can", "could", "should", "would", "may", "might", "will", "shall", "have",
    "has", "had", "do", "does", "did", "which", "who", "whom", "what", "when",
    "where", "why", "how", "there", "here", "also", "such", "into", "about",
}

# 中文停用词：同样用于过滤无区分度的词
ZH_STOPWORDS = {
    "的", "了", "和", "是", "在", "我", "有", "就", "不", "人", "都", "一",
    "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "没有", "看",
    "好", "自己", "这", "那", "他", "她", "它", "我们", "你们", "他们",
    "以及", "但是", "因为", "所以", "如果", "可以", "进行", "对于", "通过",
    "其中", "并且", "或者", "一个", "这个", "那个", "这些", "那些", "已经",
}

# 虚词与连接词：n-gram 若以这些字开头或结尾，通常是截断产生的碎片
EDGE_NOISE_CHARS = set(
    "的了为在和与是到上下中以及或此该被把将对从向由并而但也都很需要会能可着过"
    "其之则于因即如若虽且"
)

# 页眉页脚、页码等噪声行
NOISE_PATTERNS = [
    re.compile(r"^\s*第?\s*\d+\s*页(\s*/?\s*共\s*\d+\s*页)?\s*$"),
    re.compile(r"^\s*page\s*\d+(\s*(of|/)\s*\d+)?\s*$", re.IGNORECASE),
    re.compile(r"^\s*[-—_=*·.\s]{3,}\s*$"),
    re.compile(r"^\s*目\s*录\s*$"),
]

# 关键数值：百分比、金额、纯数字带单位、日期
NUMBER_PATTERNS = [
    re.compile(r"\d+(?:\.\d+)?\s*%"),
    re.compile(r"[¥￥$]\s*\d+(?:[,\d]{0,12})(?:\.\d+)?"),
    re.compile(r"\d+(?:[,\d]{0,12})(?:\.\d+)?\s*(?:万|亿|千|百|元|美元|人|次|个|份|台|天|月|年|步|位|分|倍|条|项|名)"),
    re.compile(r"\d{4}\s*[-/年]\s*\d{1,2}\s*(?:[-/月]\s*\d{1,2}\s*日?)?"),
]

# 句子终止符；保留终止符以便还原
SENT_SPLIT_RE = re.compile(r"(?<=[。！？；!?;])\s*|(?<=[.])\s+(?=[A-Z0-9])")

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
EN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]{2,}")

# 章节标题：中文序号、"一、"、纯数字编号、Markdown 标题、短横线小标题
HEADING_PATTERNS = [
    re.compile(r"^[一二三四五六七八九十百]+\s*[、.．]"),
    re.compile(r"^\d+(?:\.\d+)*\s*[、.．)）]\s*\S"),
    re.compile(r"^#{1,6}\s+\S"),
    re.compile(r"^第\s*[一二三四五六七八九十百\d]+\s*[章节部分]"),
]


# ---------------------------------------------------------------- 文本处理


def read_text(path: str) -> str:
    """按常见编码顺序尝试读取文本，尽量避免中文乱码。"""
    if not os.path.isfile(path):
        raise FileNotFoundError(f"文件不存在：{path}")

    for encoding in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            with open(path, "r", encoding=encoding) as handle:
                return handle.read()
        except (UnicodeDecodeError, UnicodeError):
            continue
    # 最后兜底：忽略无法解码的字符，保证流程不中断
    with open(path, "r", encoding="utf-8", errors="ignore") as handle:
        return handle.read()


def clean_lines(raw: str) -> list[str]:
    """去掉页眉页脚、空白行与重复行，保留有效正文行。"""
    lines: list[str] = []
    seen: set[str] = set()
    for line in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        stripped = line.strip()
        if not stripped:
            continue
        if any(pattern.match(stripped) for pattern in NOISE_PATTERNS):
            continue
        if stripped in seen:  # 完全重复的行通常是页眉残留
            continue
        seen.add(stripped)
        lines.append(re.sub(r"[ \t]{2,}", " ", stripped))
    return lines


def is_heading(line: str) -> bool:
    """判断是否为章节标题：命中编号规则且长度较短。"""
    if len(line) > 40:
        return False
    return any(pattern.match(line) for pattern in HEADING_PATTERNS)


def split_sentences(text: str) -> list[str]:
    """按中英文标点分句，过滤过短片段。逐行处理，避免标题行被并入下一句。"""
    sentences: list[str] = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        pieces = [seg.strip() for seg in SENT_SPLIT_RE.split(line) if seg and seg.strip()]
        # 只在行内合并过短片段，跨行不合并，保证标题与正文分离
        buffer = ""
        for piece in pieces:
            buffer = f"{buffer} {piece}".strip() if buffer else piece
            if len(buffer) >= 12:
                sentences.append(buffer)
                buffer = ""
        if buffer:
            sentences.append(buffer)
    return sentences


def has_noisy_edge(word: str) -> bool:
    """中文候选词若以虚词开头或结尾，判定为截断碎片（英文词不受影响）。"""
    if not CJK_RE.search(word):
        return False
    return word[0] in EDGE_NOISE_CHARS or word[-1] in EDGE_NOISE_CHARS


def extract_keywords(text: str, top_n: int = 12) -> list[str]:
    """标准库实现的双语关键词抽取。

    中文按 2-4 字切片统计，优先保留**重复出现**且更长的片段，并剔除被已选词
    包含的碎片，避免出现 "营复盘报" 这类无意义切分。
    """
    # 中文候选计数：按 n-gram 长度分别统计
    zh_counter: Counter[str] = Counter()
    for segment in re.split(r"[^\u4e00-\u9fff]+", text):
        if len(segment) < 2:
            continue
        for size in (2, 3, 4):
            for start in range(0, len(segment) - size + 1):
                gram = segment[start:start + size]
                if gram in ZH_STOPWORDS:
                    continue
                zh_counter[gram] += 1

    # 英文候选计数
    en_counter: Counter[str] = Counter()
    for word in EN_WORD_RE.findall(text):
        lower = word.lower()
        if lower not in EN_STOPWORDS:
            en_counter[lower] += 1

    def ranked_items(min_freq: int) -> list[tuple[str, int]]:
        """按「频次 × 长度权重」排序，让有信息量的长片段排在碎片前面。"""
        pool = [
            (word, freq)
            for word, freq in list(zh_counter.items()) + list(en_counter.items())
            if freq >= min_freq and not has_noisy_edge(word)
        ]
        pool.sort(key=lambda item: (-(item[1] * (len(item[0]) - 1)), -len(item[0]), item[0]))
        return pool

    def select(pool: list[tuple[str, int]], chosen: list[str], capacity: int) -> None:
        for word, _freq in pool:
            if len(chosen) >= capacity:
                return
            # 剔除与已选词互相包含的碎片，保留更长、更完整的表达
            if any(word in other or other in word for other in chosen):
                continue
            chosen.append(word)

    keywords: list[str] = []
    # 第一轮：只取重复出现的片段，这是真正意义上的"关键词"
    select(ranked_items(2), keywords, top_n)
    # 第二轮：仅当重复片段明显不足时才补位，且补位数量不超过半数，
    # 避免单次出现的长片段（多为切分碎片）挤占关键词名额
    if len(keywords) < top_n // 2:
        select(
            [item for item in ranked_items(1) if len(item[0]) >= 3],
            keywords,
            max(len(keywords), top_n // 2),
        )
    return keywords


def extract_numbers(text: str) -> list[str]:
    """抽取百分比、金额、带单位数值与日期，按出现顺序去重。"""
    found: list[str] = []
    for pattern in NUMBER_PATTERNS:
        for match in pattern.findall(text):
            value = match.strip() if isinstance(match, str) else str(match)
            value = re.sub(r"\s+", "", value)
            if value and value not in found:
                found.append(value)
    return found


def score_sentence(sentence: str, keywords: Iterable[str]) -> float:
    """句子信息密度：关键词命中 + 数值命中 + 长度归一。"""
    keyword_hits = sum(1 for word in keywords if word in sentence)
    number_hits = sum(1 for pattern in NUMBER_PATTERNS if pattern.search(sentence))
    length_bonus = min(len(sentence), 120) / 120.0
    return keyword_hits * 2.0 + number_hits * 1.5 + length_bonus


def pick_top_sentences(sentences: list[str], keywords: list[str], limit: int) -> list[str]:
    """按得分选出代表句，并按原文顺序还原，保证阅读通顺。"""
    scored = [(score_sentence(sentence, keywords), index, sentence)
              for index, sentence in enumerate(sentences)]
    scored.sort(key=lambda item: (-item[0], item[1]))
    chosen = sorted(scored[:limit], key=lambda item: item[1])
    return [sentence for _score, _index, sentence in chosen]


def guess_title(lines: list[str], path: str) -> str:
    """优先取首个非标题的短行，否则回退到文件名。"""
    for line in lines:
        if is_heading(line):
            continue
        if 2 <= len(line) <= 40:
            return line
        break
    return os.path.splitext(os.path.basename(path))[0]


# ---------------------------------------------------------------- 输出渲染


def build_result(path: str, raw: str, max_sentences: int) -> dict:
    lines = clean_lines(raw)
    # 标题行单独收集，既作为「章节结构」输出，也避免其参与代表句打分
    headings = [line for line in lines if is_heading(line)]
    body_lines = [line for line in lines if not is_heading(line)]
    body = "\n".join(body_lines)
    sentences = split_sentences(body)
    keywords = extract_keywords(body)
    return {
        "source": os.path.abspath(path),
        "title": guess_title(lines, path),
        "word_count": len(CJK_RE.findall(body)) + len(EN_WORD_RE.findall(body)),
        "sentence_count": len(sentences),
        "headings": headings[:20],
        "keywords": keywords,
        "numbers": extract_numbers(body),
        "top_sentences": pick_top_sentences(sentences, keywords, max_sentences),
    }


def render_markdown(result: dict) -> str:
    out: list[str] = []
    out.append(f"# 摘要预处理结果：{result['title']}")
    out.append("")
    out.append(f"- 源文件：`{result['source']}`")
    out.append(f"- 字数（词数）：{result['word_count']}")
    out.append(f"- 句子数：{result['sentence_count']}")
    out.append("")
    out.append("## 章节结构")
    out.append("")
    if result["headings"]:
        for heading in result["headings"]:
            out.append(f"- {heading}")
    else:
        out.append("（未识别到编号标题，文档可能为连续段落）")
    out.append("")
    out.append("## 关键词")
    out.append("")
    out.append("、".join(result["keywords"]) if result["keywords"] else "（未抽取到关键词）")
    out.append("")
    out.append("## 关键数值")
    out.append("")
    if result["numbers"]:
        for value in result["numbers"]:
            out.append(f"- {value}")
    else:
        out.append("（未发现数值指标）")
    out.append("")
    out.append("## 代表句")
    out.append("")
    for index, sentence in enumerate(result["top_sentences"], start=1):
        out.append(f"{index}. {sentence}")
    out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="对纯文本文档做摘要预处理：去噪、分句、关键词与数值抽取。",
    )
    parser.add_argument("--input", required=True, help="输入纯文本文件路径（.txt/.md）")
    parser.add_argument("--max-sentences", type=int, default=6, help="输出的代表句数量，默认 6")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown", help="输出格式")
    parser.add_argument("--output", default="", help="写入文件路径；留空则打印到标准输出")
    args = parser.parse_args(argv)

    if args.max_sentences < 1:
        parser.error("--max-sentences 必须为正整数")

    try:
        raw = read_text(args.input)
    except FileNotFoundError as error:
        print(f"[错误] {error}", file=sys.stderr)
        return 1

    if not raw.strip():
        print(f"[错误] 输入文件为空：{args.input}", file=sys.stderr)
        return 1

    result = build_result(args.input, raw, args.max_sentences)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) if args.format == "json" \
        else render_markdown(result)

    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered + "\n")
        print(f"已写入：{os.path.abspath(args.output)}")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
