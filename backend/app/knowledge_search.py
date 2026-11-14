"""Small Korean lexical BM25 retriever. Returns excerpts, never generated claims."""

import math
import re
import unicodedata
from collections import Counter
from html.parser import HTMLParser

STOP = {
    "어떻게",
    "왜",
    "무엇",
    "뭐",
    "어떤",
    "알려줘",
    "알려주세요",
    "궁금",
    "있나요",
    "합니다",
    "해주세요",
    "해줘",
    "방법",
    "정보",
    "대해",
    "대해서",
    "관련",
    "하는",
    "하면",
    "인가요",
    "오면",
}
SUFFIXES = (
    "에서는",
    "으로는",
    "인가요",
    "에게",
    "에서",
    "에는",
    "으로",
    "처럼",
    "하고",
    "하는",
    "하면",
    "나요",
    "까요",
    "인가",
    "인지",
    "이야",
    "예요",
    "해요",
    "을",
    "를",
    "은",
    "는",
    "이",
    "가",
    "의",
    "에",
    "도",
    "와",
    "과",
)
SINGLES = {"비", "잎", "약", "물", "균"}
CANONICAL = {
    "예방법": "예방",
    "방제방법": "방제",
    "발생조건": "발생",
    "발생생태": "발생",
    "비오면": "비",
    "비올때": "비",
    "반점": "반점",
    "증세": "증상",
}
ALIASES = {
    "비": {"비", "강우", "빗물", "장마"},
    "강우": {"비", "강우", "빗물", "장마"},
    "예방": {"예방", "방제"},
    "방제": {"방제", "예방"},
    "증상": {"증상", "병징"},
    "열매": {"열매", "과실"},
}


class Extractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.hidden += 1
        if not self.hidden and tag in {"br", "p", "li", "div", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"}:
            self.hidden = max(0, self.hidden - 1)
        if not self.hidden and tag in {"p", "li", "div"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain(value):
    parser = Extractor()
    parser.feed(value)
    return "\n".join(
        line.strip() for line in "".join(parser.parts).replace("\r", "").splitlines()
    ).strip()


def split_sections(sections):
    chunks = []
    for section, locator, content in sections:
        content = plain(content)
        for paragraph_no, paragraph in enumerate(re.split(r"\n\s*\n", content), 1):
            paragraph = paragraph.strip()
            if len(paragraph) < 5:
                continue
            start = 0
            while start < len(paragraph):
                stop = min(start + 700, len(paragraph))
                piece = paragraph[start:stop]
                chunks.append(
                    (section, f"{locator} · 문단 {paragraph_no} · 문자 {start + 1}~{stop}", piece)
                )
                if len(chunks) > 400:
                    raise ValueError("문서가 너무 큽니다. 고추 탄저병 부분만 나누어 가져오세요.")
                if stop == len(paragraph):
                    break
                start = stop - 80
    if not chunks:
        raise ValueError("검색할 본문 문단이 없습니다.")
    return chunks


def words(value):
    value = unicodedata.normalize("NFKC", value).casefold()
    value = value.replace("anthracnose", "탄저병").replace("고추", " ").replace("탄저병", " ")
    result = []
    for word in re.findall(r"[가-힣]+|[a-z0-9]+", value):
        word = CANONICAL.get(word, word)
        for suffix in SUFFIXES:
            stem = word[: -len(suffix)] if word.endswith(suffix) else ""
            if len(stem) >= 2 or stem in SINGLES:
                word = stem
                break
        word = CANONICAL.get(word, word)
        if word not in STOP and (len(word) >= 2 or word in SINGLES):
            result.append(word)
    return result


def tokens(terms):
    result = []
    for term in terms:
        result.append("w:" + term)
        if re.fullmatch(r"[가-힣]+", term):
            result.extend("b:" + term[i : i + 2] for i in range(len(term) - 1))
    return result


def out_of_scope(query):
    other = any(
        term in query
        for term in (
            "사과",
            "배추",
            "포도",
            "감귤",
            "시금치",
            "토마토",
            "딸기",
            "역병",
            "흰가루병",
            "노균병",
            "화상병",
            "풋마름병",
        )
    )
    rice = re.search(r"(?:^|[^가-힣])벼(?:$|[^가-힣]|의|에|는|가|도열병|재배)", query)
    return other or bool(rice)


def rank(query, passages):
    concepts = words(query)
    if not concepts:
        return []
    expanded = set(concepts)
    for term in concepts:
        expanded.update(ALIASES.get(term, set()))
    query_tokens = set(tokens(sorted(expanded)))
    counts = [Counter(p.terms) for p in passages]
    lengths = [sum(c.values()) for c in counts]
    average = sum(lengths) / len(lengths) if lengths else 1
    df = Counter(term for count in counts for term in query_tokens if term in count)
    ranked = []
    for passage, count, length in zip(passages, counts, lengths, strict=True):
        # At least one meaningful word must occur, not only an incidental bigram.
        normalized = unicodedata.normalize(
            "NFKC", passage.section + " " + passage.content
        ).casefold()
        if not any(term in normalized for term in expanded):
            continue
        score = 0.0
        for term in query_tokens:
            frequency = count[term]
            if frequency:
                idf = math.log(1 + (len(passages) - df[term] + 0.5) / (df[term] + 0.5))
                score += (
                    idf
                    * frequency
                    * 2.5
                    / (frequency + 1.5 * (0.25 + 0.75 * length / (average or 1)))
                )
        if score > 0:
            ranked.append((score, passage))
    return sorted(ranked, key=lambda item: (-item[0], item[1].document_id, item[1].ordinal))
