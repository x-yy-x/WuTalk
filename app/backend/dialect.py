# -*- coding: utf-8 -*-
"""Dialect resources for the speech module (Member A).

- Wu-specific lexicon (used for language tagging & heuristic grouping)
- Rule-based Wu -> Mandarin / Mandarin -> Wu baseline translation
- Orthographic normalization helpers (display cleaning + variant canonicalization)

NOTE: The translation here is a lightweight rule-based baseline so that the
ASR endpoint can return something useful before the LLM module (Member B) is
connected. The schema allows `understanding` / `generation` blocks to be
replaced by B's LLM output.
"""
import csv
import os
import re
from functools import lru_cache

# ---------------------------------------------------------------- lexicon ----
WU_WORDS = [
    "阿拉", "伊拉", "侬", "搿", "勿", "畀", "辣海", "辣辣", "辰光", "事体", "物事",
    "哪能", "哪能介", "哪能办", "啥个", "啥物事", "为啥", "做啥", "呒没", "呒得",
    "浪向", "里向", "高头", "下头", "夜到", "老早", "后首来", "适意", "邪气", "交关",
    "葛末", "勿要", "勿是", "勿会", "勿晓得", "晓得", "来三", "不来三", "好唻",
    "是伐", "对伐", "好伐", "老多", "老好", "迭个", "迭能", "迭搭", "搿能", "搿搭",
    "搿种", "搿只", "搿个", "一眼", "有眼", "忒", "伲", "俚", "拨", "蹲辣", "辣盖",
    "今朝", "昨日", "明朝", "上趟", "葛侬", "埃个", "白相", "几钿", "欢喜", "覅",
]
WU_CHARS = set("侬搿呒侇伲俚畀唻呃伐侪覅")
MAND_WORDS = [
    "我们", "你们", "他们", "她们", "这个", "那个", "这些", "那些", "什么", "怎么",
    "为什么", "因为", "所以", "但是", "可是", "然而", "如果", "虽然", "不过", "然后",
    "就是", "还是", "或者", "已经", "正在", "应该", "可以", "能够", "没有", "知道",
    "觉得", "认为", "希望", "喜欢", "需要", "时候", "现在", "今天", "明天", "昨天",
    "问题", "老师", "同学", "学校", "工作", "朋友", "生活", "时间", "事情", "东西",
    "非常", "特别", "比较", "真的", "其实", "比如", "例如", "而且", "并且", "关于",
    "一个", "一样", "一直", "一定", "一起", "一下", "一点", "有点", "很多", "许多",
    "自己", "大家", "别人", "孩子", "父母", "爸爸", "妈妈", "家里", "公司", "社会",
    "国家", "中国", "上海", "第一", "第二", "开始", "结束", "出来", "起来",
    "认识", "感受", "实际", "成绩", "广播",
]

PUNCT_RE = re.compile(r"[\s，。！？、；：,.!?;:\"'“”‘’（）()《》〈〉…—\-~·]+")


def clean_text(text: str) -> str:
    """Remove punctuation / whitespace; used before CER and in normalized_text."""
    return PUNCT_RE.sub("", text or "")


@lru_cache(maxsize=1)
def _lexicon_terms() -> tuple:
    """沪语词表里的词（生煎/小笼/晓得…）也当作方言线索，避免含本地词的句子被判成纯普通话。"""
    path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "data", "lexicon", "shanghai.csv"))
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return tuple(r["term"] for r in csv.DictReader(f) if r.get("term") and len(r["term"]) >= 2)
    except OSError:
        return ()


def detect_language(text: str) -> str:
    """Heuristic language tag: shanghainese | mandarin | code_mixed."""
    t = text or ""
    wu = sum(t.count(w) for w in WU_WORDS) + len(set(t) & WU_CHARS)
    wu += sum(1 for term in _lexicon_terms() if term in t)
    mand = sum(t.count(w) for w in MAND_WORDS)
    if wu > 0 and mand > 0:
        return "code_mixed"
    if wu > 0:
        return "shanghainese"
    return "mandarin"


# --------------------------------------------------- Wu -> Mandarin baseline --
# longest-match first; values are standard Mandarin equivalents.
WU2MAND = {
    # pronouns / function words
    "阿拉": "我们", "伊拉": "他们", "侬": "你", "伊": "他", "搿": "这",
    "迭个": "这个", "搿个": "这个", "搿种": "这种", "搿只": "这只", "搿搭": "这里",
    "搿能": "这样", "迭能": "这样", "迭搭": "这里", "埃个": "那个",
    "勿要": "不要", "覅": "不要", "勿是": "不是", "勿会": "不会", "勿晓得": "不知道",
    "勿": "不", "呒没": "没有", "呒得": "没有", "呒": "没",
    "哪能办": "怎么办", "哪能介": "怎么样", "哪能": "怎么", "啥物事": "什么东西",
    "啥个": "什么", "啥": "什么", "为啥": "为什么", "做啥": "做什么",
    "葛末": "那么", "葛侬": "那么你", "侪": "都", "拨": "给", "畀": "给",
    "辣海": "在", "辣辣": "在", "辣盖": "在", "蹲辣": "在", "辣": "在",
    "里向": "里面", "浪向": "上面", "高头": "上面", "下头": "下面",
    "辰光": "时候", "事体": "事情", "物事": "东西", "夜到": "晚上",
    "今朝": "今天", "昨日": "昨天", "明朝": "明天", "老早": "以前",
    "后首来": "后来", "适意": "舒服", "邪气": "非常", "交关": "很多",
    "一眼": "一点", "有眼": "有点", "忒": "太", "老多": "很多", "老好": "很好",
    "晓得": "知道", "勿晓得": "不知道", "来三": "行", "不来三": "不行",
    "对伐": "对吧", "好伐": "好吗", "是伐": "是吗", "好唻": "好了",
    "唻": "了", "伐": "吧", "搭": "和", "白相": "玩", "几钿": "多少钱",
    "欢喜": "喜欢", "帮": "帮", "仔": "了", "末": "嘛",
}

# ----------------------------------------------- Mandarin -> Wu text baseline --
CMN2WU = {
    "多少钱一份": "几钿一份", "多少钱": "几钿", "为什么": "为啥", "什么时候": "啥辰光",
    "什么时候": "啥辰光", "有没有": "有勿有", "没有": "呒没", "知道": "晓得",
    "不知道": "勿晓得", "这一个": "搿只", "这个": "搿个", "这里": "搿搭",
    "这种": "搿种", "这样": "搿能", "这里": "搿搭", "那边": "埃面", "那边": "埃面",
    "我们": "阿拉", "你们": "侬拉", "他们": "伊拉", "她们": "伊拉", "我们": "阿拉",
    "什么": "啥", "怎么": "哪能", "为什么": "为啥", "什么时候": "啥辰光",
    "今天": "今朝", "昨天": "昨日", "明天": "明朝", "现在": "现在",
    "时候": "辰光", "事情": "事体", "东西": "物事", "里面": "里向",
    "上面": "高头", "下面": "下头", "晚上": "夜到", "以前": "老早",
    "很": "老", "非常": "邪气", "太": "忒", "很多": "交关", "一点": "一眼",
    "有点": "有眼", "不要": "覅", "不用": "覅", "给": "拨", "在": "辣",
    "玩": "白相", "喜欢": "欢喜", "舒服": "适意", "他": "伊", "她": "伊",
    "这": "搿", "不": "勿", "没": "呒没", "你": "侬", "吗": "伐", "吧": "伐",
    "好的": "好个", "是的": "是额", "谢谢": "谢谢侬", "再见": "再会",
}


def _replace_longest(text: str, mapping: dict) -> str:
    keys = sorted(mapping.keys(), key=len, reverse=True)
    if not keys:
        return text
    pat = re.compile("|".join(re.escape(k) for k in keys))
    return pat.sub(lambda m: mapping[m.group(0)], text)


def wu_to_mandarin(text: str) -> str:
    """Rule-based Wu -> Mandarin baseline translation."""
    return _replace_longest(text or "", WU2MAND)


def mandarin_to_wu(text: str) -> str:
    """Rule-based Mandarin -> Wu text baseline (demo level; LLM will refine)."""
    return _replace_longest(text or "", CMN2WU)


# ------------------------------------------- orthographic canonicalization ---
# Used for evaluation / optional display normalization: collapse common
# character variants that differ only in writing convention.
CANON_MAP = [
    ("呒没", "没"), ("覅", "不要"), ("勿要", "不要"), ("勿", "不"),
    ("搿", "这"), ("唻", "了"), ("辣辣", "在"), ("辣海", "在"), ("辣盖", "在"),
    ("忒", "太"), ("阿拉", "我们"), ("侬", "你"), ("伊拉", "他们"), ("伊", "他"),
    ("葛末", "那么"), ("啥物事", "什么"), ("啥个", "什么"), ("哪能", "怎么"),
    ("事体", "事情"), ("辰光", "时候"), ("物事", "东西"),
]


def canonicalize(text: str) -> str:
    """Orthographic-variant-tolerant normal form (for CER analysis)."""
    s = clean_text(text)
    for a, b in CANON_MAP:
        s = s.replace(a, b)
    return s
