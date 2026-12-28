# -*- coding: utf-8 -*-
"""Build the short Chinese final-project deck for WuTalk."""
from __future__ import annotations
import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "docs", "WuTalk_Final_Project.pptx")
SHOT = os.path.join(ROOT, "docs", "screenshots", "app-live-llm.png")

INK      = RGBColor(0x22, 0x1B, 0x18)
MAROON   = RGBColor(0x7A, 0x2E, 0x2A)
DEEP     = RGBColor(0x2B, 0x15, 0x13)
MAROON_L = RGBColor(0x8F, 0x3B, 0x35)
CREAM    = RGBColor(0xF8, 0xF2, 0xE8)
CREAM_D  = RGBColor(0xEF, 0xE6, 0xD8)
WHITE    = RGBColor(0xFF, 0xFF, 0xFF)
TEAL     = RGBColor(0x2F, 0x6F, 0x62)
TEAL_L   = RGBColor(0xE4, 0xEF, 0xEB)
TEAL_M   = RGBColor(0x4C, 0x8A, 0x7B)
GOLD     = RGBColor(0xC9, 0x97, 0x3F)
GOLD_D   = RGBColor(0x9C, 0x6D, 0x22)
MUTED    = RGBColor(0x6E, 0x62, 0x5B)
LINE     = RGBColor(0xE3, 0xD7, 0xC7)
MAROON_T = RGBColor(0xF5, 0xE6, 0xE2)
TEAL_T   = RGBColor(0xE7, 0xF0, 0xEC)

SERIF = "STZhongsong"      # 华文中宋
SANS = "Microsoft YaHei"   # 微软雅黑

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]
TOTAL = 10


def set_run_font(run, name):
    run.font.name = name
    rPr = run._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        rPr.append(ea)
    ea.set("typeface", name)


def add_rect(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE,
             radius=0.08, line_w=0.75, dash=None):
    shp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        try:
            shp.adjustments[0] = radius
        except Exception:
            pass
    shp.fill.solid()
    shp.fill.fore_color.rgb = fill
    if line is None:
        shp.line.fill.background()
    else:
        shp.line.color.rgb = line
        shp.line.width = Pt(line_w)
    shp.shadow.inherit = False
    return shp


def add_circle(slide, x, y, d, fill, line=None):
    return add_rect(slide, x, y, d, d, fill, line=line, shape=MSO_SHAPE.OVAL)


def _fill_paragraph_runs(p, runs_opt):
    for text, opt in runs_opt:
        r = p.add_run()
        r.text = text
        f = r.font
        set_run_font(r, opt.get("font", SANS))
        f.size = Pt(opt.get("size", 13))
        f.bold = opt.get("bold", False)
        f.italic = opt.get("italic", False)
        f.color.rgb = opt.get("color", INK)


def add_text(slide, text, x, y, w, h, *, size=13, color=INK, bold=False, italic=False,
             font=SANS, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP,
             line_spacing=1.1, space_after=0, margin=0.0):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(margin)
    tf.vertical_anchor = valign
    for i, line in enumerate(text.split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)
        p.space_before = Pt(0)
        _fill_paragraph_runs(p, [(line, {
            "size": size, "color": color, "bold": bold, "italic": italic, "font": font
        })])
    return box


def add_runs(slide, runs, x, y, w, h, *, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP,
             line_spacing=1.1, space_after=0, margin=0.0):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(margin)
    tf.vertical_anchor = valign
    for i, para in enumerate(runs):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)
        p.space_before = Pt(0)
        _fill_paragraph_runs(p, para)
    return box


def wave_motif(slide, x, y, *, dark=False, scale=1.0, color=None):
    heights = [0.22, 0.42, 0.62, 0.38, 0.26]
    colors = color or ([GOLD, CREAM, TEAL_M, GOLD, CREAM] if dark else [MAROON, TEAL, GOLD, TEAL, MAROON])
    for i, h in enumerate(heights):
        add_rect(slide, x + i * 0.11 * scale, y + (0.62 - h) * scale, 0.055 * scale,
                 h * scale, colors[i], shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.5)


def add_footer(slide, page, *, dark=False):
    c = CREAM if dark else MUTED
    add_text(slide, "WuTalk 沪语通 · 期末项目汇报", 0.78, 7.08, 5.0, 0.22, size=8.8, color=c)
    add_text(slide, f"{page:02d} / {TOTAL:02d}", 11.85, 7.08, 0.75, 0.22, size=8.8, color=c,
             align=PP_ALIGN.RIGHT)


def header(slide, kicker, title, subtitle=None, *, page=None, size=27):
    add_text(slide, kicker, 0.78, 0.42, 8.5, 0.28, size=10, color=MAROON, bold=True)
    add_text(slide, title, 0.78, 0.68, 11.95, 0.62, size=size, color=INK, bold=True,
             font=SERIF, line_spacing=1.0)
    if subtitle:
        add_text(slide, subtitle, 0.78, 1.28, 11.85, 0.34, size=11.6, color=MUTED,
                 line_spacing=1.05)
    if page is not None:
        add_footer(slide, page)


def num_badge(slide, x, y, label, fill, size=0.44, color=CREAM, font_size=10):
    add_circle(slide, x, y, size, fill)
    add_text(slide, label, x, y + 0.005, size, size - 0.01, size=font_size, color=color,
             bold=True, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, font=SERIF)


def bullet_dot(slide, x, y, color, d=0.09):
    add_circle(slide, x, y, d, color)


# =============================================================== slide 1 封面
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = DEEP
add_text(s, "课程期末项目汇报 · FINAL PROJECT", 0.85, 0.85, 6.5, 0.3, size=10, color=GOLD, bold=True)
add_text(s, "WuTalk 沪语通", 0.80, 1.42, 7.4, 1.40, size=60, color=CREAM, bold=True,
         font=SERIF, line_spacing=0.95)
add_text(s, "听懂 · 理解 · 回应", 0.85, 2.95, 7.0, 0.62, size=26, color=GOLD, font=SERIF)
add_text(s, "面向沪语—普通话双向沟通的\n场景感知智能助手", 0.85, 3.78, 7.0, 1.1,
         size=19, color=CREAM, line_spacing=1.18)
wave_motif(s, 0.88, 5.10, dark=True, scale=1.9)
add_text(s, "汇报人：徐雨翔（2452499）  ｜  Team WuTalk  ｜  2026", 0.85, 6.62, 7.6, 0.3,
         size=11, color=CREAM)

# 右侧卡片
add_rect(s, 8.55, 1.05, 3.95, 4.65, RGBColor(0x3B, 0x23, 0x20), line=GOLD, radius=0.06, line_w=0.9)
add_text(s, "我们的思路", 8.88, 1.38, 3.3, 0.28, size=10, color=GOLD, bold=True)
steps = [
    ("01", "听见", "带置信度的沪语识别"),
    ("02", "理解", "读音证据 + 场景 + LLM"),
    ("03", "回应", "固定角色的回复与沪语语音"),
]
for i, (num, name, desc) in enumerate(steps):
    yy = 1.92 + i * 1.17
    add_circle(s, 8.88, yy, 0.46, GOLD if i == 2 else MAROON_L)
    add_text(s, num, 8.88, yy + 0.01, 0.46, 0.44, size=10, color=CREAM, bold=True,
             align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, font=SERIF)
    add_text(s, name, 9.52, yy - 0.02, 2.7, 0.30, size=14, color=CREAM, bold=True, font=SERIF)
    add_text(s, desc, 9.52, yy + 0.32, 2.72, 0.55, size=10.2, color=CREAM_D, line_spacing=1.05)
add_text(s, "本地服务 · 4 个模块 · 60 项自动化测试", 8.88, 5.18, 3.4, 0.25,
         size=9.3, color=GOLD)

# =============================================================== slide 2 实际问题
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "01 · 实际问题",
       "问题不在“听不懂”，而在“理解错”",
       "同音字写法加上缺少读音与场景证据，会让 LLM 自信地给出字面但错误的解释。",
       page=2)

# hero case flow
add_rect(s, 0.78, 1.76, 11.78, 1.62, WHITE, line=LINE, radius=0.06)
add_text(s, "真实案例：同音字如何把 LLM 带偏", 1.04, 1.88, 5.2, 0.26, size=9.8, color=MAROON, bold=True)
flow = [
    (1.04, "上海话原词", "克勒 /kheh leh/", "意思是“时髦、有派头”", CREAM_D, INK),
    (3.78, "ASR 写成同音字", "客乐", "读音接近，字形更常见", MAROON_T, INK),
    (6.52, "LLM 按普通话字面理解", "“客人很高兴”", "❌ 语气自信，但意思是错的", MAROON_T, MAROON),
    (9.26, "期望的正确理解", "克勒 = 时髦、有派头", "✅ 需要读音 / 词典证据", TEAL_L, TEAL),
]
for xx, small, main, sub, fill, col in flow:
    add_rect(s, xx, 2.18, 2.44, 0.98, fill, line=None, radius=0.08)
    add_text(s, small, xx + 0.16, 2.27, 2.12, 0.20, size=8.3, color=MUTED, bold=True)
    add_text(s, main, xx + 0.16, 2.48, 2.14, 0.30, size=13.2, color=col, bold=True, font=SERIF)
    add_text(s, sub, xx + 0.16, 2.80, 2.12, 0.26, size=8.8, color=col if col != INK else MUTED)
for xx in (3.50, 6.24, 8.98):
    ar = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(xx), Inches(2.50), Inches(0.25),
                            Inches(0.28))
    ar.fill.solid(); ar.fill.fore_color.rgb = GOLD
    ar.line.fill.background(); ar.shadow.inherit = False

# 4 example cards
add_text(s, "同一类错误，在真实对话里反复出现", 0.80, 3.58, 6.0, 0.28, size=12.5, color=INK, bold=True, font=SERIF)
examples = [
    ("孛相 → 白相", "玩、出去玩 ｜ 同音异体字，字面完全看不出“玩”"),
    ("缸头 → 豇豆", "食堂菜名 ｜ ASR 按音写成“缸头”，点餐常见"),
    ("母头 → 馒头", "主食 ｜ 近音误写，容易把菜名理解错"),
    ("嘉山河 / 解山河 → 嘎讪胡", "聊天 ｜ 文化词对模型完全陌生"),
]
for i, (head_txt, desc) in enumerate(examples):
    row, col_i = divmod(i, 2)
    xx = 0.78 + col_i * 3.57
    yy = 3.95 + row * 1.24
    add_rect(s, xx, yy, 3.43, 1.10, WHITE, line=LINE, radius=0.08)
    add_text(s, head_txt, xx + 0.20, yy + 0.18, 3.05, 0.30, size=13, color=MAROON, bold=True,
             font=SERIF)
    add_text(s, desc, xx + 0.20, yy + 0.58, 3.03, 0.40, size=9.6, color=MUTED, line_spacing=1.05)

# right callout
add_rect(s, 7.98, 3.58, 4.58, 2.74, MAROON, radius=0.06)
add_text(s, "为什么 LLM 会“自信地错”？", 8.28, 3.82, 3.95, 0.30, size=13.8, color=CREAM, bold=True, font=SERIF)
reasons = [
    "它只看到普通话字形，听不到沪语读音；",
    "文化词和长尾词不在预训练知识里，仍会按字面编释义；",
    "缺少角色与场景信息，只能做“句对句”翻译。",
]
for i, rtxt in enumerate(reasons):
    yy = 4.27 + i * 0.45
    bullet_dot(s, 8.31, yy + 0.08, GOLD, 0.075)
    add_text(s, rtxt, 8.48, yy, 3.80, 0.40, size=9.9, color=CREAM, line_spacing=1.04)
add_text(s, "传统翻译器只翻译“字”；我们希望系统先有证据，再回答。", 8.28, 5.80, 3.98, 0.34,
         size=9.2, color=GOLD, line_spacing=1.05)

# =============================================================== slide 3 背景
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "02 · 研究背景",
       "上海话很“活”，可用的数据却很少",
       "文化词、语码转换与英文借词叠加书写不统一，让真实对话成为典型的长尾问题。",
       page=3)

# left card
add_rect(s, 0.78, 1.76, 7.02, 3.78, WHITE, line=LINE, radius=0.05)
add_text(s, "语言文化：为什么上海话难写、难懂？", 1.06, 1.98, 6.1, 0.32, size=13.8, color=INK, bold=True, font=SERIF)
lang = [
    ("书写不统一",
     "上海话缺乏统一正字：本字、俗写、同音替代并存（白相 / 孛相、克勒 / 客乐、嘎讪胡 / 茄山河）；尖团音消失、声调简化让同音冲突更多。", MAROON),
    ("沪普混说 + 英文借词",
     "沪语与普通话自然混说，还夹带历史英文借词与现代英文词：on sale → 盎三、cement → 水门汀、chance → 混枪势等。", TEAL),
    ("长尾文化词密集",
     "称谓、小吃与里弄生活词高度依赖本地经验：爷叔、阿婆、腌笃鲜、四大金刚、扎台型……通用语料与 LLM 都很难覆盖。", GOLD_D),
]
for i, (head_txt, desc, col) in enumerate(lang):
    yy = 2.48 + i * 1.02
    bullet_dot(s, 1.09, yy + 0.08, col, 0.095)
    add_text(s, head_txt, 1.30, yy - 0.02, 6.0, 0.26, size=11.8, color=col, bold=True)
    add_text(s, desc, 1.30, yy + 0.25, 6.18, 0.62, size=9.9, color=MUTED, line_spacing=1.08)

# right card stats
add_rect(s, 8.05, 1.76, 4.50, 3.78, WHITE, line=LINE, radius=0.05)
add_text(s, "数据与模型：现实约束", 8.33, 1.98, 3.9, 0.32, size=13.8, color=INK, bold=True, font=SERIF)
stats = [
    ("22.2 h", "公开吴语 Bench 总时长"),
    ("4,851 条", "公开 ASR 评测集（9.75 h）\n沪语 + 沪普混说"),
    ("≈4.2 h", "此前公开上海话语音资源"),
    ("8,000 h", "论文训练语料（官方尚未公开）"),
]
for i, (big, label) in enumerate(stats):
    yy = 2.47 + i * 0.64
    add_text(s, big, 8.34, yy - 0.02, 1.80, 0.30, size=15.5, color=MAROON, bold=True, font=SERIF)
    add_text(s, label, 10.12, yy + 0.03, 2.18, 0.28, size=8.9, color=MUTED, line_spacing=1.0)
add_text(s, "长尾词稀疏 → ASR 倾向写成常见同音字 → LLM 缺少读音证据 → 实际对话失败。",
         8.34, 5.04, 3.95, 0.34, size=9.0, color=MUTED, line_spacing=1.02)

# bottom strip
add_rect(s, 0.78, 5.82, 11.78, 0.78, DEEP, radius=0.08)
add_text(s, "关键矛盾：真实上海话既“混”又“长尾”，而模型既缺数据，也缺读音与场景证据。",
         1.08, 6.05, 11.2, 0.32, size=11.5, color=CREAM)

# =============================================================== slide 4 相关工作一
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = WHITE
header(s, "03 · 相关工作（一）",
       "让 LLM 纠错更克制，也更有上下文",
       "三条研究线索直接启发了我们的置信度门控、候选词注入与“先判断、再偏置”的设计。",
       page=4)

papers = [
    (TEAL, "01", "Naderi et al. · Interspeech 2024",
     "ASR 置信度 →\n决定是否让 LLM 纠错",
     "ASR 已经给出文本后，怎样避免 LLM 把本来正确的句子改坏？",
     "用句子级 / 最低词级置信度过滤后再交给 LLM 纠错；弱 ASR 上 WER 明显下降，强 ASR 上反而可能变差。",
     "→ 只让低置信片段进入纠错或澄清，高置信文本不盲改；置信度是门控信号。"),
    (MAROON, "02", "Wang et al. · IEEE/ACM TASLP 2022",
     "领域词表、人名与专有名词\n的后处理上下文偏置",
     "如果事先知道某些领域词、人名或专有名词，怎样让后处理模型利用这些上下文知识？",
     "在端到端 ASR 后接上下文拼写纠错模型，共享上下文编码器；配合大词表过滤与偏置强度控制，相对 WER 最多降 51%。",
     "→ 把沪语词典、场景词、个人词表作为候选上下文；本项目不重训端到端模型，而是放在后处理层。"),
    (GOLD_D, "03", "Yolwas et al. · Scientific Reports 2025",
     "Adaptive Context Biasing：\n先判断，再偏置",
     "上下文词表越大，干扰越多——怎样控制词表对识别结果的影响？",
     "加入 Bias Detector：先判断句子里是否真的出现偏置词，再激活偏置层；减少误触发与过度偏置。",
     "→ 词表不是越多越好：用读音相似度、语料先验与证据门控筛候选，避免“大词表把结果带偏”。"),
]
cw = 3.82
for i, (col, num, cite, head_txt, question, method, insp) in enumerate(papers):
    xx = 0.78 + i * (cw + 0.16)
    add_rect(s, xx, 1.76, cw, 4.78, CREAM, line=LINE, radius=0.06)
    num_badge(s, xx + 0.22, 1.98, num, col, size=0.38, font_size=9)
    add_text(s, head_txt, xx + 0.68, 1.94, cw - 0.86, 0.60, size=12.8, color=INK, bold=True,
             font=SERIF, line_spacing=1.02)
    add_text(s, cite, xx + 0.24, 2.56, cw - 0.44, 0.22, size=8.0, color=MUTED)
    add_text(s, "它回答的问题", xx + 0.24, 2.93, 2.6, 0.22, size=8.4, color=col, bold=True)
    add_text(s, question, xx + 0.24, 3.15, cw - 0.46, 0.66, size=9.4, color=INK, line_spacing=1.06)
    add_text(s, "做法与结果", xx + 0.24, 3.92, 2.2, 0.22, size=8.4, color=col, bold=True)
    add_text(s, method, xx + 0.24, 4.14, cw - 0.46, 0.94, size=9.4, color=MUTED, line_spacing=1.06)
    add_rect(s, xx + 0.20, 5.18, cw - 0.40, 1.14, WHITE, line=LINE, radius=0.10)
    add_text(s, "对本项目的启发", xx + 0.36, 5.28, 2.6, 0.22, size=8.4, color=col, bold=True)
    add_text(s, insp, xx + 0.36, 5.50, cw - 0.72, 0.72, size=9.2, color=INK, line_spacing=1.06)

# =============================================================== slide 5 相关工作二
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "04 · 相关工作（二）",
       "方言语音与语言学视角：为什么会难？",
       "除了模型方法，还需要理解上海话的书写、语码转换与借词，才能设计贴近真实对话的系统。",
       page=5)

# left card
add_rect(s, 0.78, 1.76, 5.88, 3.70, WHITE, line=LINE, radius=0.06)
add_text(s, "WenetSpeech-Wu（ACL 2026 Findings）", 1.06, 1.96, 5.4, 0.32, size=13.2, color=MAROON,
         bold=True, font=SERIF)
wenet = [
    ("首个大规模多维度吴语语音生态", "约 8,000 h 标注语料、覆盖 8 个吴语次方言；但训练集目前尚未公开，个人/小团队难以完整复现训练。"),
    ("公开 Bench：22.2 h", "含沪语、苏州话与沪普混说；ASR 评测 4,851 条 / 9.75 h，Conformer-U2pp-Wu 15.14% CER，Step-Audio2-Wu-ASR 12.85%。"),
    ("评测口径的空白", "论文只报告总体 CER，没有官方拆分“沪语专门词汇识别率 / 混说识别率”，也不衡量对话是否成功。"),
]
for i, (head_txt, desc) in enumerate(wenet):
    yy = 2.45 + i * 0.96
    bullet_dot(s, 1.08, yy + 0.07, MAROON, 0.085)
    add_text(s, head_txt, 1.27, yy - 0.02, 4.9, 0.24, size=10.5, color=INK, bold=True)
    add_text(s, desc, 1.27, yy + 0.23, 5.08, 0.62, size=9.2, color=MUTED, line_spacing=1.05)

# right card
add_rect(s, 6.82, 1.76, 5.74, 3.70, WHITE, line=LINE, radius=0.06)
add_text(s, "语言学视角：书写、语码转换与借词", 7.10, 1.96, 5.2, 0.32, size=13.2, color=TEAL,
         bold=True, font=SERIF)
ling = [
    ("书写规范缺位，同音替代普遍",
     "上海话缺少统一正字：本字、俗字与谐音字混用；尖团音消失、声调简化使同音冲突更突出，同一个词可能出现多种写法。"),
    ("沪普语码转换是常态",
     "日常对话中上海话与普通话频繁切换，名词和专有名词最常被替换；这要求系统按“混说”而不是单一语言来处理。"),
    ("历史借词 + 现代夹英",
     "洋泾浜英语留下 on sale（盎三）、cement（水门汀）等借词，今天又夹杂英文单词；仅靠普通话词典无法解释这些词。"),
]
for i, (head_txt, desc) in enumerate(ling):
    yy = 2.45 + i * 0.96
    bullet_dot(s, 7.12, yy + 0.07, TEAL, 0.085)
    add_text(s, head_txt, 7.31, yy - 0.02, 4.9, 0.24, size=10.5, color=INK, bold=True)
    add_text(s, desc, 7.31, yy + 0.23, 4.94, 0.62, size=9.2, color=MUTED, line_spacing=1.05)

# bottom gap strip
add_rect(s, 0.78, 5.68, 11.78, 0.92, DEEP, radius=0.08)
add_runs(s, [[("研究空白  ", {"size": 10.5, "color": GOLD, "bold": True}),
              ("现有工作分别解决“识别准”“纠错稳”“偏置可控”，但很少把读音知识、证据校验、角色与场景放进同一个真实对话系统。",
               {"size": 10.8, "color": CREAM})]], 1.06, 5.92, 11.25, 0.50, line_spacing=1.08)
add_text(s, "参考：Wang et al. (2026); Sherard (1981); Li (2019, JMMD); 朱玲 (2013); 褚半农等方言用字讨论。",
         0.82, 6.76, 11.6, 0.22, size=7.8, color=MUTED)

# =============================================================== slide 6 技术方案
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "05 · 技术方案",
       "四个服务，一条沟通闭环",
       "本地多服务架构：语音（A）· 方言知识与 LLM（B）· 应用集成（C）。",
       page=6)

# 交互层
add_rect(s, 0.78, 1.72, 11.78, 0.56, CREAM_D, line=LINE, radius=0.12)
add_runs(s, [[("交互层（C）   ", {"size": 9.3, "bold": True, "color": MAROON}),
              ("网页界面  ·  WebSocket 流式识别  ·  SQLite 会话状态  ·  双方角色与场景切换",
               {"size": 10.0, "color": INK})]], 1.02, 1.87, 11.2, 0.30)

boxes = [
    ("A · 语音", TEAL, "听见 & 说出", [
        "ASR：Conformer-U2pp-Wu int8（CPU，133 MB）",
        "CTC 置信度 + 候选重打分",
        "TTS：CosyVoice2-Wu-SFT（RTX 4060）",
    ]),
    ("B · 理解", MAROON, "把话读懂", [
        "DeepSeek LLM + 规则引擎双通道",
        "读音检索：176 条规范沪语词",
        "证据校验：无依据不轻信",
    ]),
    ("B/C · 对话", GOLD_D, "把对话兜住", [
        "角色固定：我=普通话，对方=沪语",
        "五状态澄清 + 医院严格模式",
        "场景卡、事实、追问、输出卡",
    ]),
    ("A/C · 回应", DEEP, "把回应说好", [
        "给“我”的普通话建议回复",
        "把“我”的话转成沪语并合成语音",
        "历史、收藏、摘要、个人纠错词表",
    ]),
]
bx, bw, gap = 0.78, 2.66, 0.34
for i, (badge, col, title, bullets) in enumerate(boxes):
    xx = bx + i * (bw + gap)
    add_rect(s, xx, 2.46, bw, 2.34, WHITE, line=LINE, radius=0.06)
    add_text(s, badge, xx + 0.20, 2.64, bw - 0.35, 0.24, size=8.8, color=col, bold=True)
    add_text(s, title, xx + 0.20, 2.90, bw - 0.35, 0.34, size=14.8, color=INK, bold=True, font=SERIF)
    for j, b in enumerate(bullets):
        add_circle(s, xx + 0.22, 3.44 + j * 0.44, 0.055, col)
        add_text(s, b, xx + 0.37, 3.36 + j * 0.44, bw - 0.52, 0.44, size=9.2, color=MUTED,
                 line_spacing=1.04)
    if i < 3:
        ar = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(xx + bw + 0.065), Inches(3.42),
                                Inches(0.21), Inches(0.30))
        ar.fill.solid(); ar.fill.fore_color.rgb = GOLD
        ar.line.fill.background(); ar.shadow.inherit = False

add_text(s, "一轮流程：语音 → 转写与置信度 → 读音证据纠错 → 证据校验与理解 → 角色化回复 / 翻译 → 语音播放",
         0.82, 5.00, 11.7, 0.28, size=10.0, color=MUTED)

# 资源层
add_rect(s, 0.78, 5.42, 11.78, 1.02, DEEP, radius=0.06)
add_text(s, "共享资源层", 1.04, 5.61, 2.3, 0.24, size=8.8, color=GOLD, bold=True)
add_text(s, "176 条沪语词条（全部带读音、来源、置信度）  ·  1,762 条字级读音\n4,851 条转写统计的字 / 词 n-gram  ·  5 套场景配置  ·  60 项自动化测试",
         1.04, 5.88, 11.1, 0.48, size=10.0, color=CREAM, line_spacing=1.10)

# =============================================================== slide 7 关键改进
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = WHITE
header(s, "06 · 关键改进",
       "关键改进：不靠“堆提示词”，而靠机制约束",
       "四项机制把低资源 ASR 管线变成“知道自己不知道”的沟通助手。",
       page=7)

imp = [
    (TEAL, "01", "读音驱动的纠错：不枚举变体",
     "不维护“错字→正字”映射表：按吴语罗马字读音计算音节相似度，结合多音字组合与语料先验，召回并排序候选。",
     "例：嘉山河 / 解山河 → 嘎讪胡；亚索 → 爷叔；缸头 → 豇豆"),
    (MAROON, "02", "证据校验的 LLM 理解",
     "方言词释义必须能追溯到词典、读音候选或用户确认；无证据降级为“推测”，字面义与方言义冲突时主动澄清。",
     "例：客乐不是“客人很高兴”，而是“克勒：时髦、有派头”"),
    (GOLD_D, "03", "固定角色 + 场景化对话",
     "固定角色（我=普通话，对方=沪语）；5 套场景配置约束提示词、字段与语气；五状态状态机跟踪事实与待答问题。",
     "例：医院严格模式禁用参考译文语音，生成就医信息卡"),
    (DEEP, "04", "声学、流式与个人纠错闭环",
     "复用同一次 CTC logits 给候选重打分；WebSocket 增量识别；低置信片段主动追问；用户确认的纠错沉淀为个人词表。",
     "例：声学只辅助支持候选，不用模型偏见否决读音证据"),
]
cw, ch = 5.86, 2.12
for i, (col, num, title, body, example) in enumerate(imp):
    row, col_i = divmod(i, 2)
    xx = 0.78 + col_i * (cw + 0.15)
    yy = 1.76 + row * (ch + 0.18)
    add_rect(s, xx, yy, cw, ch, CREAM, line=LINE, radius=0.07)
    num_badge(s, xx + 0.24, yy + 0.22, num, col)
    add_text(s, title, xx + 0.85, yy + 0.20, cw - 1.02, 0.36, size=14.8, color=INK, bold=True,
             font=SERIF)
    add_text(s, body, xx + 0.26, yy + 0.74, cw - 0.50, 0.78, size=10.0, color=MUTED,
             line_spacing=1.08)
    add_rect(s, xx + 0.24, yy + 1.60, cw - 0.48, 0.37, WHITE, line=LINE, radius=0.2)
    add_text(s, example, xx + 0.40, yy + 1.64, cw - 0.78, 0.30, size=9.0, color=col,
             valign=MSO_ANCHOR.MIDDLE)

# =============================================================== slide 8 系统功能
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "07 · 系统功能",
       "系统演示：一块屏幕完成听、解释、回应",
       "网页端协调双方角色、展示证据，并在本机保存每次会话的上下文。",
       page=8)

features = [
    ("双向角色切换",
     "一键切换“对方说沪语 / 我说普通话”，自动切换每轮输入输出。"),
    ("理解卡片",
     "场景、意图、实体与方言词卡：读音、证据、置信度一目了然。"),
    ("自然回复",
     "实时给出“我”该说的普通话；\n把“我”的话译成沪语（日常 / 礼貌）并可播放。"),
    ("安全与澄清",
     "低置信主动追问；医院严格模式禁用参考语音；\n生成就医 / 材料清单卡片。"),
    ("连续性与控制",
     "会话场景描述、流式字幕、历史收藏、摘要导出、个人纠错词表。"),
]
for i, (head_txt, desc) in enumerate(features):
    yy = 1.76 + i * 0.94
    add_circle(s, 0.82, yy + 0.04, 0.11, [TEAL, MAROON, GOLD_D, DEEP, TEAL][i])
    add_text(s, head_txt, 1.04, yy - 0.03, 4.55, 0.28, size=13.0, color=INK, bold=True)
    add_text(s, desc, 1.04, yy + 0.27, 4.64, 0.56, size=9.9, color=MUTED, line_spacing=1.06)

add_rect(s, 5.83, 1.55, 6.98, 4.88, WHITE, line=LINE, radius=0.03)
s.shapes.add_picture(SHOT, Inches(5.95), Inches(1.67), width=Inches(6.74), height=Inches(4.64))
add_text(s, "实时模式：DeepSeek + 本地 ASR/TTS；食堂场景对话与“普通话→沪语”语音播放。",
         5.96, 6.52, 6.7, 0.28, size=9.0, color=MUTED)

# =============================================================== slide 9 评测（待补）
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "08 · 评测方案",
       "评测方案：先从小规模人工测试集开始",
       "完整客观评测难以一次完成；本节先放评测设计，结果待测试集完成后补充。",
       page=9)

# left card
add_rect(s, 0.78, 1.76, 5.75, 2.48, WHITE, line=LINE, radius=0.06)
add_text(s, "为什么先做小规模人工测试？", 1.06, 1.96, 5.0, 0.30, size=13.3, color=TEAL, bold=True, font=SERIF)
why = [
    "端到端沟通质量很难用单一 CER 衡量：还要看词义、角色、场景和任务是否完成。",
    "真实沪语数据少、标注成本高；先小规模验证关键问题是否真的被解决。",
    "便于快速迭代：发现错误类型，再反推词库、读音与提示词的改进方向。",
]
for i, t in enumerate(why):
    yy = 2.42 + i * 0.56
    bullet_dot(s, 1.08, yy + 0.08, TEAL, 0.08)
    add_text(s, t, 1.26, yy, 4.95, 0.44, size=9.7, color=MUTED, line_spacing=1.05)

# right card
add_rect(s, 6.82, 1.76, 5.74, 2.48, WHITE, line=LINE, radius=0.06)
add_text(s, "计划：约 20–30 条小规模人工测试集", 7.10, 1.96, 5.1, 0.30, size=13.3, color=MAROON, bold=True, font=SERIF)
plan = [
    ("覆盖范围", "沪语 / 沪普混说 / 文化词 / 英文借词；食堂、社区、家庭、医院等场景。"),
    ("数据来源", "组员与上海本地同学录音、真实对话复现，必要时用 TTS 合成补充。"),
    ("评价方式", "人工 1–5 分 + 错误分类；看转写、释义、角色与任务完成。"),
]
for i, (head_txt, desc) in enumerate(plan):
    yy = 2.40 + i * 0.57
    bullet_dot(s, 7.12, yy + 0.08, MAROON, 0.08)
    add_runs(s, [[(head_txt + "：", {"size": 9.7, "bold": True, "color": INK}),
                  (desc, {"size": 9.5, "color": MUTED})]], 7.30, yy, 4.95, 0.48, line_spacing=1.04)

# placeholder results panel
panel = add_rect(s, 0.78, 4.48, 11.78, 1.78, WHITE, line=LINE, radius=0.06, line_w=1.0)
add_text(s, "测试结果：待补充", 1.08, 4.74, 6.0, 0.34, size=15.5, color=MAROON, bold=True, font=SERIF)
add_text(s, "（本页先留空；完成小规模人工测试集后，在这里填入结果与错误分析）",
         1.08, 5.16, 7.5, 0.30, size=10.0, color=MUTED)
cols = ["测试类别", "样本数", "转写正确率", "释义正确率", "回复自然度", "任务完成率"]
cx = 1.08
for c in cols:
    add_rect(s, cx, 5.56, 1.80, 0.44, CREAM_D, radius=0.06)
    add_text(s, c, cx + 0.06, 5.66, 1.68, 0.24, size=9.0, color=INK, bold=True, align=PP_ALIGN.CENTER)
    cx += 1.84
add_text(s, "注：目前不报告完整评测数据，避免用未完成实验或小样本下结论。",
         0.82, 6.50, 11.4, 0.26, size=8.8, color=MUTED)

# =============================================================== slide 10 优势与局限
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = WHITE
header(s, "09 · 讨论与展望",
       "优势、局限与下一步",
       "当前仍是小规模原型：机制有效，但规模和真实用户反馈都还不够。",
       page=10)

pros = [
    ("直面真实错误",
     "从同音字、文化词与 LLM“自信错解”出发，做沟通助手而不是普通翻译器。"),
    ("读音机制可泛化",
     "用读音与多音字匹配替代变体枚举；补充读音资源即可覆盖新词。"),
    ("有证据的信任链",
     "词典 / 读音候选 / 用户确认 + 置信度与澄清，减少无依据释义。"),
    ("本地化完整闭环",
     "CPU ASR + 8GB GPU TTS；听、理解、回应、语音与历史全流程可本地运行。"),
]
cons = [
    ("规模仍小",
     "目前仅 176 条词条、1,762 条字音，覆盖不了海量方言词、俗写与英文借词。"),
    ("需要更多人参与",
     "需要更多同学协作开发，更需要上海本地人帮忙补词、录音、校音、释义和参与评测。"),
    ("依赖云端 LLM",
     "最佳理解效果依赖 DeepSeek API；离线规则模式更稳定但灵活性有限。"),
    ("评测与交互仍不完整",
     "小规模人工测试尚未完成；也还不是全双工，缺少说话人分离与真实用户研究。"),
]
for idx, (title, fill, hcol, items) in enumerate([
    ("优势", TEAL_T, TEAL, pros),
    ("局限", MAROON_T, MAROON, cons),
]):
    xx = 0.78 + idx * 5.93
    add_rect(s, xx, 1.78, 5.84, 3.72, fill, line=None, radius=0.07)
    add_text(s, title, xx + 0.30, 1.96, 3.5, 0.32, size=13.2, color=hcol, bold=True, font=SERIF)
    for j, (head_txt, desc) in enumerate(items):
        yy = 2.43 + j * 0.74
        add_circle(s, xx + 0.31, yy + 0.08, 0.09, hcol)
        add_text(s, head_txt, xx + 0.54, yy - 0.01, 4.98, 0.26, size=11.6, color=INK, bold=True)
        add_text(s, desc, xx + 0.54, yy + 0.25, 5.02, 0.44, size=9.4, color=MUTED, line_spacing=1.04)

add_rect(s, 0.78, 5.76, 11.77, 0.80, DEEP, radius=0.08)
add_text(s, "下一步", 1.04, 5.99, 0.9, 0.26, size=9.2, color=GOLD, bold=True)
add_text(s, "共建词库与测试集  ·  小规模人工测试与错误分析  ·  开放吴语资源  ·  本地 LLM 与全双工",
         1.86, 5.97, 8.6, 0.30, size=10.2, color=CREAM)
add_text(s, "谢谢，敬请指正！", 10.42, 5.97, 1.95, 0.30, size=10.2, color=GOLD, bold=True,
         align=PP_ALIGN.RIGHT)

prs.save(OUT)
print("saved", OUT, os.path.getsize(OUT), "bytes", len(prs.slides), "slides")
