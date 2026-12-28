# -*- coding: utf-8 -*-
"""Build the short English final-project deck for WuTalk."""
from __future__ import annotations
import os
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT = os.path.join(ROOT, "docs", "WuTalk_Final_Project.pptx")
SHOT = os.path.join(ROOT, "docs", "screenshots", "app-live-llm.png")

# ---------- palette ----------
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

SERIF = "Georgia"
SANS = "Calibri"

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]
TOTAL = 9


def rgb(hexstr: str) -> RGBColor:
    return RGBColor.from_string(hexstr)


def add_rect(slide, x, y, w, h, fill, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE,
             radius=0.08, line_w=0.75):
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


def add_text(slide, text, x, y, w, h, *, size=14, color=INK, bold=False, italic=False,
             font=SANS, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP,
             line_spacing=1.0, space_after=0, margin=0.0):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(margin)
    tf.margin_top = tf.margin_bottom = Inches(margin)
    tf.vertical_anchor = valign
    lines = text.split("\n")
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)
        p.space_before = Pt(0)
        r = p.add_run()
        r.text = line
        f = r.font
        f.name = font
        f.size = Pt(size)
        f.bold = bold
        f.italic = italic
        f.color.rgb = color
    return box


def add_runs(slide, runs, x, y, w, h, *, align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP,
             line_spacing=1.0, space_after=0, margin=0.0):
    """runs = list of paragraphs, each a list of (text, dict(size,color,bold,italic,font))."""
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
        for text, opt in para:
            r = p.add_run()
            r.text = text
            f = r.font
            f.name = opt.get("font", SANS)
            f.size = Pt(opt.get("size", 14))
            f.bold = opt.get("bold", False)
            f.italic = opt.get("italic", False)
            f.color.rgb = opt.get("color", INK)
    return box


def wave_motif(slide, x, y, *, dark=False, scale=1.0, color=None):
    """Repeating sound-wave motif (5 rounded bars)."""
    heights = [0.22, 0.42, 0.62, 0.38, 0.26]
    colors = color or ([GOLD, CREAM, TEAL_M, GOLD, CREAM] if dark else [MAROON, TEAL, GOLD, TEAL, MAROON])
    for i, h in enumerate(heights):
        add_rect(slide, x + i * 0.11 * scale, y + (0.62 - h) * scale, 0.055 * scale,
                 h * scale, colors[i], shape=MSO_SHAPE.ROUNDED_RECTANGLE, radius=0.5)


def header(slide, kicker, title, subtitle=None, *, page=None):
    add_text(slide, kicker, 0.78, 0.42, 8.5, 0.28, size=10.5, color=MAROON, bold=True)
    add_text(slide, title, 0.78, 0.68, 11.9, 0.62, size=29, color=INK, bold=True,
             font=SERIF, line_spacing=0.95)
    if subtitle:
        add_text(slide, subtitle, 0.78, 1.27, 11.8, 0.34, size=12.5, color=MUTED,
                 line_spacing=1.0)
    if page is not None:
        add_footer(slide, page)


def add_footer(slide, page, *, dark=False):
    c = CREAM if dark else MUTED
    add_text(slide, "WuTalk · Final Project", 0.78, 7.08, 4.0, 0.22, size=9, color=c)
    add_text(slide, f"{page:02d} / {TOTAL:02d}", 11.85, 7.08, 0.75, 0.22, size=9, color=c,
             align=PP_ALIGN.RIGHT)


def num_badge(slide, x, y, label, fill, size=0.44, color=CREAM, font_size=10.5):
    add_circle(slide, x, y, size, fill)
    add_text(slide, label, x, y + 0.005, size, size - 0.01, size=font_size, color=color,
             bold=True, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, font=SERIF)


# =============================================================== slide 1
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = DEEP

add_text(s, "FINAL PROJECT · COURSE PRESENTATION", 0.85, 0.85, 6.5, 0.3, size=10.5,
         color=GOLD, bold=True)
add_text(s, "WuTalk", 0.80, 1.47, 7.3, 1.35, size=78, color=CREAM, bold=True, font=SERIF,
         line_spacing=0.9)
add_text(s, "Listen. Understand. Respond.", 0.85, 2.92, 7.2, 0.6, size=27, color=GOLD,
         italic=True, font=SERIF)
add_text(s, "A scenario-aware, bidirectional communication assistant\nfor Shanghainese and Mandarin",
         0.85, 3.78, 7.0, 1.15, size=19.5, color=CREAM, line_spacing=1.12)
wave_motif(s, 0.88, 5.08, dark=True, scale=1.9)
add_text(s, "Yuxiang Xu · 2452499    |    Team WuTalk    |    2026", 0.85, 6.62, 7.4, 0.3,
         size=11.5, color=CREAM)

# right floating card
add_rect(s, 8.55, 1.05, 3.95, 4.65, rgb("3B2320"), line=GOLD, radius=0.06, line_w=0.9)
add_text(s, "HOW IT THINKS", 8.88, 1.38, 3.3, 0.28, size=9.5, color=GOLD, bold=True)
steps = [
    ("01", "HEAR", "ASR with token-level confidence"),
    ("02", "UNDERSTAND", "Reading evidence + LLM reasoning"),
    ("03", "RESPOND", "Role-fixed reply + Shanghainese voice"),
]
for i, (num, name, desc) in enumerate(steps):
    yy = 1.92 + i * 1.17
    add_circle(s, 8.88, yy, 0.46, GOLD if i == 2 else MAROON_L)
    add_text(s, num, 8.88, yy + 0.01, 0.46, 0.44, size=10, color=CREAM, bold=True,
             align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, font=SERIF)
    add_text(s, name, 9.52, yy - 0.02, 2.7, 0.28, size=12.5, color=CREAM, bold=True)
    add_text(s, desc, 9.52, yy + 0.27, 2.68, 0.55, size=10.5, color=CREAM_D, line_spacing=1.0)
add_text(s, "Local-first stack · 4 services · 60 tests", 8.88, 5.18, 3.35, 0.25,
         size=9.5, color=GOLD)

# =============================================================== slide 2
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "01 · RESEARCH PROBLEM",
       "Understanding words is not understanding people",
       "A visitor in a canteen does not only miss a word—they miss the intent, the scene, and the right way to reply.",
       page=2)

cards = [
    ("01", "ASR writes sounds as inconsistent characters",
     "Homophones and rare dialect words surface as ordinary Mandarin characters, so every downstream model reads the literal—and often wrong—meaning."),
    ("02", "Cultural words are missing from the model's world",
     "Everyday words for chatting, being stylish, or addressing an uncle are rare in training data; they get ignored, garbled, or confidently mistranslated."),
    ("03", "Generic translators ignore roles and scenes",
     "One-way sentence translation loses who I am, who I am speaking to, and whether the situation is casual, medical, or urgent."),
]
for i, (num, title, desc) in enumerate(cards):
    yy = 1.82 + i * 1.55
    add_rect(s, 0.78, yy, 7.08, 1.34, WHITE, line=LINE, radius=0.08)
    num_badge(s, 1.04, yy + 0.23, num, [TEAL, MAROON, GOLD][i])
    add_text(s, title, 1.68, yy + 0.19, 5.9, 0.34, size=15.5, color=INK, bold=True, font=SERIF)
    add_text(s, desc, 1.68, yy + 0.60, 5.85, 0.62, size=11.3, color=MUTED, line_spacing=1.05)

add_rect(s, 8.25, 1.82, 4.33, 4.66, MAROON, radius=0.06)
add_text(s, "RESEARCH QUESTION", 8.62, 2.15, 3.4, 0.28, size=10, color=GOLD, bold=True)
add_text(s, "How can a local, low-resource system turn noisy dialect speech into trustworthy, scenario-aware two-way communication?",
         8.60, 2.58, 3.62, 2.25, size=21, color=CREAM, bold=True, font=SERIF, line_spacing=1.10)
add_text(s, "4,851 utterances   ·   9.75 h   ·   5 scenes", 8.62, 5.44, 3.6, 0.28,
         size=10.5, color=CREAM_D)
add_text(s, "One assistant for listening, explaining,\nand answering in the moment.",
         8.62, 5.78, 3.45, 0.55, size=10.5, color=GOLD, italic=True, line_spacing=1.05)

# =============================================================== slide 3
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "02 · BACKGROUND & RELATED WORK",
       "Low-resource ASR — and a benchmark-to-use gap",
       "Published systems are far below everyday usability, and the benchmark itself does not measure dialogue success.",
       page=3)

# chart card
add_rect(s, 0.78, 1.78, 6.18, 4.72, WHITE, line=LINE, radius=0.05)
add_text(s, "ASR CER on the 9.75 h public benchmark (%)", 1.08, 2.02, 4.9, 0.3,
         size=12.5, color=INK, bold=True)
add_text(s, "Lower is better ↓", 5.88, 2.04, 0.82, 0.25, size=9.5, color=MUTED,
         align=PP_ALIGN.RIGHT)
bars = [
    ("Whisper-medium", 78.24, rgb("C9BCAE"), False, "78.2"),
    ("Paraformer", 64.92, rgb("C9BCAE"), False, "64.9"),
    ("Qwen3-ASR (commercial)", 29.31, rgb("C9BCAE"), False, "29.3"),
    ("Conformer-U2pp-Wu (paper)", 15.14, MAROON, True, "15.1"),
    ("WuTalk int8 reproduction", 14.17, TEAL, True, "14.2"),
    ("Step-Audio2-Wu-ASR (best)", 12.85, GOLD, True, "12.9"),
]
bar_x, max_w = 3.08, 2.62
for i, (label, val, col, strong, txt) in enumerate(bars):
    yy = 2.62 + i * 0.52
    add_text(s, label, 1.06, yy - 0.015, 1.95, 0.28, size=9.6, color=INK if strong else MUTED,
             bold=strong)
    add_rect(s, bar_x, yy + 0.015, max_w, 0.205, rgb("F0E9DE"), radius=0.45)
    add_rect(s, bar_x, yy + 0.015, max(0.12, max_w * val / 80.0), 0.205, col, radius=0.45)
    add_text(s, txt, 5.82, yy - 0.015, 0.72, 0.28, size=10, color=INK if strong else MUTED,
             bold=strong, align=PP_ALIGN.RIGHT)
add_text(s, "Paper: WenetSpeech-Wu, ACL 2026 Findings · Table 4.   Reproduction: sherpa-onnx int8, greedy CTC on all 4,851 utterances.",
         1.08, 5.96, 5.58, 0.42, size=8.4, color=MUTED, italic=True)

# right insights
insights = [
    ("Low-resource dialect ASR",
     "WenetSpeech-Wu releases a 22.2 h multi-dialect benchmark. Hybrid CTC/attention Conformer-U2++ and audio-LLM ASR reach 12.9–15.1% CER—far ahead of off-the-shelf tools."),
    ("Lexicon-grounded LLM methods",
     "Retrieval-augmented prompts, phonetic dictionaries, and structured JSON outputs help LLMs explain dialect—but unverified generations still invent literal meanings for homophones."),
    ("Open gap",
     "No official breakdown for dialect vocabulary or code-mixing; the 8,000 h training set is unreleased. Our heuristic audit measures 88.99% char accuracy on dialect words and 13.36% CER on code-mixed speech."),
]
for i, (head_txt, body) in enumerate(insights):
    yy = 1.86 + i * 1.56
    add_circle(s, 7.30, yy + 0.05, 0.14, [TEAL, MAROON, GOLD][i])
    add_text(s, head_txt, 7.56, yy - 0.03, 5.0, 0.28, size=13, color=INK, bold=True, font=SERIF)
    add_text(s, body, 7.56, yy + 0.30, 4.95, 1.05, size=10.7, color=MUTED, line_spacing=1.08)

# =============================================================== slide 4
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "03 · TECHNICAL APPROACH",
       "Four services, one conversation loop",
       "A local multi-service architecture: speech (A), knowledge & LLM (B), and application integration (C).",
       page=4)

# interaction layer
add_rect(s, 0.78, 1.72, 11.78, 0.56, CREAM_D, line=LINE, radius=0.12)
add_runs(s, [[("INTERACTION LAYER (C)   ", {"size": 9.5, "bold": True, "color": MAROON}),
              ("Web UI  ·  WebSocket streaming  ·  SQLite session state  ·  role & scene controls",
               {"size": 10.5, "color": INK})]], 1.02, 1.87, 11.2, 0.3)

boxes = [
    ("A · SPEECH", TEAL, "Hear & speak", [
        "ASR: Conformer-U2pp-Wu int8 on CPU (133 MB)",
        "CTC confidence + acoustic candidate re-scoring",
        "TTS: CosyVoice2-Wu-SFT fp16 on RTX 4060",
    ]),
    ("B · UNDERSTANDING", MAROON, "Make sense of it", [
        "DeepSeek LLM + deterministic rule engine",
        "Reading-based phonetic retrieval (176 terms)",
        "Evidence gate: no unsupported meanings",
    ]),
    ("B/C · DIALOGUE", GOLD_D, "Keep dialogue safe", [
        "Fixed roles: I speak Mandarin; other speaks Shanghainese",
        "5-state clarification machine + strict hospital mode",
        "Scene cards, facts, follow-ups, structured output cards",
    ]),
    ("A/C · RESPONSE", DEEP, "Reply & persist", [
        "Tailored Mandarin reply for me; Shanghainese line for me to say",
        "Playable TTS with reference-only gating in strict scenes",
        "History, favorites, summaries, personal correction loop",
    ]),
]
bx, bw, gap = 0.78, 2.66, 0.34
for i, (badge, col, title, bullets) in enumerate(boxes):
    xx = bx + i * (bw + gap)
    add_rect(s, xx, 2.48, bw, 2.26, WHITE, line=LINE, radius=0.06)
    add_text(s, badge, xx + 0.20, 2.66, bw - 0.35, 0.24, size=8.8, color=col, bold=True)
    add_text(s, title, xx + 0.20, 2.92, bw - 0.35, 0.34, size=15, color=INK, bold=True, font=SERIF)
    for j, b in enumerate(bullets):
        add_circle(s, xx + 0.22, 3.43 + j * 0.42, 0.055, col)
        add_text(s, b, xx + 0.37, 3.35 + j * 0.42, bw - 0.53, 0.44, size=9.6, color=MUTED,
                 line_spacing=1.02)
    if i < 3:
        ar = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW, Inches(xx + bw + 0.065), Inches(3.39),
                                Inches(0.21), Inches(0.30))
        ar.fill.solid(); ar.fill.fore_color.rgb = GOLD
        ar.line.fill.background(); ar.shadow.inherit = False

add_text(s, "One turn: speech → transcript & confidence → corrected reading evidence → role-fixed reply or translation → voice",
         0.82, 4.95, 11.7, 0.28, size=10.5, color=MUTED, italic=True)

# resource layer
add_rect(s, 0.78, 5.38, 11.78, 1.02, DEEP, radius=0.06)
add_text(s, "SHARED RESOURCE LAYER", 1.04, 5.58, 2.3, 0.24, size=8.8, color=GOLD, bold=True)
add_text(s, "176-entry Shanghainese lexicon (every entry with reading + source + confidence)  ·  1,762 character readings\ncorpus n-grams from 4,851 transcripts  ·  5 scene configurations  ·  60 automated tests",
         1.04, 5.84, 11.1, 0.48, size=10.2, color=CREAM, line_spacing=1.1)

# =============================================================== slide 5
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = WHITE
header(s, "04 · KEY IMPROVEMENTS",
       "Trustworthy by design, not by prompt alone",
       "Four mechanisms turn a small-resource ASR pipeline into an assistant that knows when it does not know.",
       page=5)

imp = [
    (TEAL, "01", "Reading-based word correction",
     "No variant table: any ASR spelling is compared with canonical words in Wu romanization using weighted syllable similarity, polyphone combinations, and corpus prior.",
     "e.g. ga-shan-wu (chat) heard as three wrong characters → corrected automatically"),
    (MAROON, "02", "Evidence-gated LLM understanding",
     "Every dialect term must trace to the lexicon, a phonetic candidate, or user confirmation. Unverified meanings drop to low confidence; literal-versus-dialect conflicts trigger clarification.",
     "e.g. a literal “guest is happy” reading is rejected in favor of the real word: “trendy, stylish”"),
    (GOLD_D, "03", "Role-fixed, scenario-aware dialogue",
     "The user is always the Mandarin speaker; the counterpart is the Shanghainese speaker. Five scene configs shape prompts, fields, warnings and tone; a five-state machine tracks facts and pending questions.",
     "e.g. strict hospital mode gates risky translations and builds a summary card"),
    (DEEP, "04", "Acoustic, streaming & personal safeguards",
     "CTC logits re-score correction candidates without an extra model pass; WebSocket ASR decodes incremental audio; low-confidence spans ask the user; confirmed fixes become personal terminology.",
     "e.g. acoustic hints boost a candidate—but never veto reading evidence"),
]
cw, ch = 5.86, 2.12
for i, (col, num, title, body, example) in enumerate(imp):
    row, col_i = divmod(i, 2)
    xx = 0.78 + col_i * (cw + 0.15)
    yy = 1.78 + row * (ch + 0.18)
    add_rect(s, xx, yy, cw, ch, CREAM, line=LINE, radius=0.07)
    num_badge(s, xx + 0.24, yy + 0.22, num, col)
    add_text(s, title, xx + 0.85, yy + 0.20, cw - 1.02, 0.34, size=15.5, color=INK, bold=True,
             font=SERIF)
    add_text(s, body, xx + 0.26, yy + 0.72, cw - 0.50, 0.86, size=10.3, color=MUTED,
             line_spacing=1.06)
    add_rect(s, xx + 0.24, yy + 1.60, cw - 0.48, 0.37, WHITE, line=LINE, radius=0.2)
    add_text(s, example, xx + 0.40, yy + 1.64, cw - 0.78, 0.30, size=9.4, color=col,
             italic=True, valign=MSO_ANCHOR.MIDDLE)

# =============================================================== slide 6
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "05 · SYSTEM IN ACTION",
       "One screen for listening, explaining, and replying",
       "The web app orchestrates both speakers, shows evidence, and keeps each session's context on this machine.",
       page=6)

features = [
    ("Bidirectional role toggle",
     "Switch between “Other speaks Shanghainese” and “I speak Mandarin”; each turn changes channel and output."),
    ("Rich understanding cards",
     "Scene, intent, entities, and dialect-term cards with readings, evidence, and confidence labels."),
    ("Natural replies",
     "Suggested Mandarin reply for me in the moment; Mandarin → Shanghainese in casual or polite style with playable TTS."),
    ("Trust & safety",
     "Low-confidence clarification, strict hospital reference-only gating, and structured medical / checklist cards."),
    ("Continuity & control",
     "Per-session scene description, streaming captions, history, favorites, summaries, and personal terminology."),
]
for i, (head_txt, desc) in enumerate(features):
    yy = 1.76 + i * 0.94
    add_circle(s, 0.82, yy + 0.03, 0.11, [TEAL, MAROON, GOLD_D, DEEP, TEAL][i])
    add_text(s, head_txt, 1.04, yy - 0.04, 4.55, 0.28, size=13.3, color=INK, bold=True)
    add_text(s, desc, 1.04, yy + 0.25, 4.62, 0.56, size=10.3, color=MUTED, line_spacing=1.04)

# framed screenshot
add_rect(s, 5.83, 1.55, 6.98, 4.88, WHITE, line=LINE, radius=0.03)
s.shapes.add_picture(SHOT, Inches(5.95), Inches(1.67), width=Inches(6.74), height=Inches(4.64))
add_text(s, "Live mode: DeepSeek + local ASR/TTS services. Cafeteria dialogue with suggested reply and Mandarin→Shanghainese voice.",
         5.96, 6.52, 6.7, 0.28, size=9.2, color=MUTED, italic=True)

# =============================================================== slide 7
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = CREAM
header(s, "06 · PERFORMANCE EVALUATION",
       "Reproduced, fast, and tested end to end",
       "Full public benchmark plus latency, resource footprint, and an automated regression suite.",
       page=7)

# custom table
tx, ty = 0.78, 1.82
col_w = [2.28, 1.42, 1.10, 1.08, 1.35]
headers = ["Evaluation slice", "Utts / hours", "Published", "Ours", "Char accuracy"]
rows = [
    ("Full public benchmark", "4,851 / 9.75 h", "15.14%", "14.17%", "85.83%"),
    ("Code-mixed (heuristic)", "2,647 / 6.03 h", "—", "13.36%", "86.64%"),
    ("Wu-dominant (heuristic)", "1,552 / 2.79 h", "—", "14.99%", "85.01%"),
    ("Dialect lexicon chars", "19,701 chars", "—", "—", "88.99%"),
    ("Variant-normalized", "4,851 / 9.75 h", "—", "12.89%", "87.11%"),
]
# header
cx = tx
for j, h_txt in enumerate(headers):
    add_rect(s, cx, ty, col_w[j] - 0.02, 0.50, MAROON, radius=0.05)
    add_text(s, h_txt, cx + 0.11, ty + 0.12, col_w[j] - 0.2, 0.28, size=9.8, color=CREAM,
             bold=True, align=PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER)
    cx += col_w[j]
for i, row in enumerate(rows):
    yy = ty + 0.56 + i * 0.56
    cx = tx
    for j, cell in enumerate(row):
        fill = WHITE if i % 2 == 0 else CREAM_D
        add_rect(s, cx, yy, col_w[j] - 0.02, 0.52, fill, radius=0.04)
        color = TEAL if j == 3 and cell != "—" else INK
        add_text(s, cell, cx + 0.11, yy + 0.13, col_w[j] - 0.20, 0.28, size=9.9,
                 color=color, bold=(j == 3) or (j == 0),
                 align=PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER)
        cx += col_w[j]
add_text(s, "Subset grouping uses our heuristic word lists, not official labels; variant-normalized CER merges spelling variants. Full retraining is infeasible because the 8,000 h corpus is not publicly released; the released Conformer-U2pp-Wu int8 export was evaluated end to end.",
         tx, 5.22, 7.28, 0.72, size=8.5, color=MUTED, italic=True, line_spacing=1.05)
add_text(s, "Improvement vs paper: 0.97 pp lower CER", tx, 6.02, 4.6, 0.26, size=10,
         color=TEAL, bold=True)

# tiles
tiles = [
    ("14.17%", "Overall CER · 4,851 utterances", "paper 15.14% · normalized 12.89%", MAROON),
    ("13.36%", "Code-mixed CER · 6.03 h", "2,647 utterances · 86.64% char acc.", TEAL),
    ("88.99%", "Dialect-word char accuracy", "19,701 lexicon-tagged characters", GOLD_D),
    ("0.12 s", "Average ASR per sentence", "CPU int8 · RTF 0.016 (~60× real time)", DEEP),
]
tw, th, tgap = 2.02, 1.42, 0.16
for i, (big, label, sub, col) in enumerate(tiles):
    row, col_i = divmod(i, 2)
    xx = 8.42 + col_i * (tw + tgap)
    yy = 1.82 + row * (th + tgap)
    add_rect(s, xx, yy, tw, th, WHITE, line=LINE, radius=0.08)
    add_text(s, big, xx + 0.17, yy + 0.17, tw - 0.28, 0.48, size=25, color=col, bold=True, font=SERIF)
    add_text(s, label, xx + 0.17, yy + 0.67, tw - 0.28, 0.28, size=9.4, color=INK, bold=True)
    add_text(s, sub, xx + 0.17, yy + 0.98, tw - 0.28, 0.34, size=8.2, color=MUTED, line_spacing=1.0)
add_rect(s, 8.42, 5.02, 4.20, 0.82, TEAL_T, line=LINE, radius=0.08)
add_text(s, "Also verified: 60 / 60 automated tests  ·  176 / 176 lexicon readings  ·  ASR model 133 MB  ·  peak ASR RAM ~325 MB",
         8.60, 5.18, 3.86, 0.52, size=9.0, color=TEAL, bold=True, line_spacing=1.08)
add_text(s, "TTS runs locally on an RTX 4060 8 GB GPU (fp16); first load 10–15 s, then synthesized speech is cached and playable.",
         8.42, 6.05, 4.20, 0.42, size=8.7, color=MUTED, italic=True, line_spacing=1.05)

# =============================================================== slide 8
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = WHITE
header(s, "07 · DISCUSSION",
       "Advantages and disadvantages",
       "A pragmatic, evidence-first design—with clear boundaries and obvious next steps.",
       page=8)

pros = [
    ("Runs on everyday hardware",
     "CPU ASR (133 MB, ~60× real time) plus 8 GB GPU TTS; no large-scale training required."),
    ("Generalizes beyond rules",
     "Phonetic correction works from readings and polyphones, not an ever-growing misspelling list."),
    ("Calibrated trust",
     "Evidence gate, confidence labels, clarification loop, and strict-scene gating prevent confident wrong answers."),
    ("A complete two-way loop",
     "Speech in, explanation, scene awareness, role-fixed reply, voice out, history, and summary."),
]
cons = [
    ("Cloud LLM dependency",
     "Best understanding uses the DeepSeek API; the offline fallback is rule-based and less flexible."),
    ("Finite lexical coverage",
     "176 curated terms and 1,762 character readings miss many rare cultural words and speaker variations."),
    ("Not truly full-duplex",
     "Turn-based streaming without speaker diarization; TTS adds perceptible latency on an 8 GB GPU."),
    ("Evaluation scope",
     "Mainly CER and functional tests; no large-scale user study and no official dialect/code-mix labels."),
]
for idx, (title, fill, hcol, items) in enumerate([
    ("ADVANTAGES", TEAL_T, TEAL, pros),
    ("LIMITATIONS", MAROON_T, MAROON, cons),
]):
    xx = 0.78 + idx * 5.93
    add_rect(s, xx, 1.78, 5.84, 3.72, fill, line=None, radius=0.07)
    add_text(s, title, xx + 0.30, 1.98, 3.5, 0.32, size=12, color=hcol, bold=True)
    for j, (head_txt, desc) in enumerate(items):
        yy = 2.46 + j * 0.72
        add_circle(s, xx + 0.31, yy + 0.08, 0.09, hcol)
        add_text(s, head_txt, xx + 0.54, yy, 4.98, 0.26, size=12.2, color=INK, bold=True)
        add_text(s, desc, xx + 0.54, yy + 0.25, 5.0, 0.42, size=9.8, color=MUTED, line_spacing=1.03)

add_rect(s, 0.78, 5.76, 11.77, 0.80, DEEP, radius=0.08)
add_text(s, "NEXT STEPS", 1.05, 5.99, 1.5, 0.26, size=9.4, color=GOLD, bold=True)
add_text(s, "Expand pronunciation coverage from open Wu resources  ·  end-to-end user study  ·  local LLM fallback  ·  speaker diarization and full-duplex streaming",
         2.35, 5.97, 9.95, 0.30, size=10.7, color=CREAM)

# =============================================================== slide 9
s = prs.slides.add_slide(BLANK)
s.background.fill.solid()
s.background.fill.fore_color.rgb = DEEP
add_text(s, "08 · TAKEAWAYS", 0.85, 0.72, 5.5, 0.3, size=10.5, color=GOLD, bold=True)
add_text(s, "Communication,\nnot just transcription.", 0.82, 1.12, 9.3, 1.72, size=42, color=CREAM,
         bold=True, font=SERIF, line_spacing=1.0)
items = [
    ("Reproduced the benchmark",
     "14.17% CER on all 4,851 utterances, improving on the paper's 15.14% with a compact int8 model."),
    ("Built a real assistant",
     "Scenario-aware, role-fixed, bidirectional dialogue with evidence-gated LLM understanding and Shanghainese TTS."),
    ("Created reusable assets",
     "A pronunciation lexicon with provenance, a 60-test regression suite, and an open repository that runs locally."),
]
for i, (head_txt, desc) in enumerate(items):
    yy = 3.25 + i * 0.94
    add_circle(s, 0.86, yy + 0.04, 0.40, MAROON_L)
    add_text(s, f"0{i+1}", 0.86, yy + 0.05, 0.40, 0.38, size=9.5, color=CREAM, bold=True,
             align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE, font=SERIF)
    add_text(s, head_txt, 1.44, yy - 0.02, 3.2, 0.3, size=14.5, color=CREAM, bold=True, font=SERIF)
    add_text(s, desc, 1.44, yy + 0.30, 6.5, 0.38, size=10.7, color=CREAM_D, line_spacing=1.04)

# right closing panel
add_rect(s, 8.72, 2.45, 3.82, 3.35, rgb("3B2320"), line=GOLD, radius=0.07)
wave_motif(s, 9.08, 2.72, dark=True, scale=1.55)
add_text(s, "Demo & code", 9.06, 3.86, 3.0, 0.30, size=10, color=GOLD, bold=True)
add_text(s, "github.com/x-yy-x/WuTalk", 9.06, 4.28, 3.2, 0.34, size=15, color=CREAM, bold=True, font=SERIF)
add_text(s, "Local live stack: 8000 app · 8001 ASR · 8002 TTS · 8003 understanding",
         9.06, 4.78, 3.05, 0.55, size=9.7, color=CREAM_D, line_spacing=1.05)
add_text(s, "Thank you — questions?", 9.06, 5.44, 3.1, 0.28, size=11, color=GOLD, italic=True)
add_footer(s, 9, dark=True)
add_text(s, "Yuxiang Xu (2452499) · Team WuTalk", 8.55, 7.08, 3.3, 0.22, size=9, color=GOLD,
         align=PP_ALIGN.RIGHT)

prs.save(OUT)
print("saved", OUT, os.path.getsize(OUT), "bytes", len(prs.slides), "slides")
