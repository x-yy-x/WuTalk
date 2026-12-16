# -*- coding: utf-8 -*-
"""Heuristic lexicon analysis of WenetSpeech-Wu-Bench ASR test transcriptions.

NOTE: these categories are OUR OWN approximations. The official benchmark only
ships (task, utt_id, audio, label); it has no sub-dialect / code-switch tag.
"""
import re, csv, sys

# Multi-char Shanghainese / Wu-dialect-specific words (written in dialect characters)
WU_WORDS = [
    "阿拉", "伊拉", "侬", "搿", "勿", "畀", "辣海", "辣辣", "辰光", "事体", "物事",
    "哪能", "哪能介", "哪能办", "啥个", "啥物事", "为啥", "做啥", "啥体", "呒没", "呒得",
    "浪向", "里向", "高头", "下头", "夜到", "老早", "后首来", "适意", "邪气", "交关",
    "葛末", "葛侬", "勿要", "勿是", "勿会", "勿晓得", "晓得", "来三", "不来三", "好唻",
    "是伐", "对伐", "好伐", "晓得伐", "老多", "老好", "老早", "迭个", "迭能", "迭搭",
    "搿能", "搿搭", "搿种", "搿只", "搿个", "一眼", "有眼", "老凶", "忒", "特个",
    "伲", "俚", "侇", "拨", "拨我", "拨伊", "帮", "搭", "蹲辣", "蹲了", "辣盖", "辣该",
    "一塌刮子", "老老实实", "慢慢叫", "讲讲", "看看", "想想", "吃吃", "坐坐",
    "今朝", "昨日", "明朝", "上趟", "格趟", "迭趟", "埃个", "伊面", "搿面",
]
# single Wu-dialect characters (high precision)
WU_CHARS = set("侬搿呒侇伲俚畀唻呃伐侪")
# Mandarin-leaning function/content words: presence alongside Wu markers => code-mixed
MAND_WORDS = [
    "我们", "你们", "他们", "她们", "这个", "那个", "这些", "那些", "什么", "怎么",
    "为什么", "因为", "所以", "但是", "可是", "然而", "如果", "虽然", "不过", "然后",
    "就是", "还是", "或者", "已经", "正在", "应该", "可以", "能够", "没有", "知道",
    "觉得", "认为", "希望", "喜欢", "需要", "时候", "现在", "今天", "明天", "昨天",
    "问题", "老师", "同学", "学校", "工作", "朋友", "生活", "时间", "事情", "东西",
    "非常", "特别", "比较", "真的", "其实", "比如", "例如", "而且", "并且", "关于",
    "一个", "一样", "一直", "一定", "一起", "一下", "一点", "有点", "很多", "许多",
    "自己", "大家", "别人", "孩子", "父母", "爸爸", "妈妈", "家里", "公司", "社会",
    "国家", "中国", "上海", "东西", "第一", "第二", "开始", "结束", "出来", "起来",
    "下去", "过来", "上去", "下去", "认识", "感受", "感受到", "实际", "成绩", "广播",
]
MAND_CHARS = set("我你他她它这那们么吗呢吧啊呀哦嗯")

def analyze_label(text):
    wu_hits = []
    for w in sorted(WU_WORDS, key=len, reverse=True):
        n = text.count(w)
        if n:
            wu_hits.append((w, n))
    wu_chars = sorted(set(text) & WU_CHARS)
    mand_hits = [(w, text.count(w)) for w in sorted(MAND_WORDS, key=len, reverse=True) if w in text]
    # avoid double counting: '侬' also in WU_WORDS
    wu_score = sum(n for _, n in wu_hits) + len([c for c in text if c in WU_CHARS and c not in "侬"])
    mand_score = sum(n for _, n in mand_hits)
    has_wu = wu_score > 0
    has_mand = mand_score > 0
    if has_wu and has_mand:
        cat = "code_mixed"
    elif has_wu:
        cat = "wu_dominant"
    elif has_mand:
        cat = "mandarin_only"
    else:
        cat = "neutral"
    return cat, wu_score, mand_score, wu_hits, wu_chars, mand_hits

if __name__ == "__main__":
    rows = list(csv.DictReader(open("work/bench_asr_labels.csv", encoding="utf-8-sig")))
    from collections import Counter
    cats = Counter()
    out = []
    for r in rows:
        cat, ws, ms, wh, wc, mh = analyze_label(r["label"])
        cats[cat] += 1
        out.append({**r, "cat": cat, "wu_score": ws, "mand_score": ms})
    print("total", len(rows), dict(cats))
    for c in ["wu_dominant", "code_mixed", "mandarin_only", "neutral"]:
        sub = [o for o in out if o["cat"] == c]
        print(f"\n== {c}: {len(sub)} utts")
        for o in sub[:3]:
            print("  ", o["utt_id"], "|", o["label"][:70])
    with open("work/bench_asr_categories.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader(); w.writerows(out)
