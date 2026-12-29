"""Member B's editable dictionary, scene cards and grounded interpretation."""
import csv
import json
import re
from pathlib import Path

from .dialect import CMN2WU, WU2MAND

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
LEXICON_PATH = DATA / "lexicon" / "shanghai.csv"


def _read_lexicon(path=None):
    path = Path(path or LEXICON_PATH)
    with path.open(encoding="utf-8-sig", newline="") as f:
        return {row["term"]: row for row in csv.DictReader(f) if row.get("term")}


LEXICON = _read_lexicon()
CARDS = json.loads((DATA / "scenarios/cards.json").read_text(encoding="utf8"))
MENU = CARDS["cafeteria_ordering"]
CANDIDATE = re.compile(r"gang\s*豆", re.I)
# Protect compounds whose meaning cannot be inferred character by character.
PROTECT = ["看一眼", "瞄一眼", "一道菜", "一道题", "拨打", "拨号", "明朝历史", "讨伐", "步伐", "砍伐", "伊朗"]
WU = {}
CMN = {}


def pattern(words):
    return re.compile("|".join(map(re.escape, sorted(words, key=len, reverse=True))))


TERMS = None
TRANSLATORS = []


def _rebuild_lexicon_derivatives():
    """Rebuild regex/maps derived from LEXICON (mutated in place on reload)."""
    global WU, CMN, TERMS, TRANSLATORS
    wu = {k: v for k, v in WU2MAND.items() if k not in {"辣", "末", "搭", "仔"}}
    def _rule_meaning(row):
        # Descriptive glosses for local culture nouns are explanations, not
        # single-word equivalents; inlining them makes the draft translation
        # unreadable. Keep the original noun in the draft and let annotations
        # carry the explanation.
        meaning = row["meaning"].split("或")[0]
        descriptive = (
            row.get("reading_source") in {"curated_culture", "web_curated"}
            or len(meaning) >= 6 or "：" in meaning or "、" in meaning
        )
        return row["term"] if descriptive else meaning

    wu.update({k: _rule_meaning(r) for k, r in LEXICON.items()
               if k not in {"gang豆", "囡囡", "爷叔", "阿婆", "豇豆", "小菜", "下饭", "马路", "青菜", "咸菜", "生煎", "粢饭", "辣酱", "人家"}})
    wu.update({"伊": "他", "伊拉": "他们", "伐": "吗", "小囡": "孩子", "坏脱了": "坏了",
               "搭侬": "和你", "搭伊": "和他", "搭阿拉": "和我们",
               "交关": "很多", "回屋里": "回家", "交关多": "很多", "一道去": "一起去"})
    cmn = {k: v for k, v in CMN2WU.items() if k not in {"在", "没", "太", "他", "她", "很", "给"}}
    cmn.update({"你们": "㑚", "谢谢你": "谢谢侬", "谢谢侬": "谢谢侬", "多少时间": "多少辰光", "一起": "一道",
                "再见": "再会", "爸爸": "阿爸", "妈妈": "姆妈", "孩子": "小囡",
                "家里": "屋里向", "睡觉": "困觉", "在哪里": "辣海啥地方", "哪里": "啥地方", "是谁": "是啥人",
                "都": "侪", "请问": "请问", "给我": "拨我", "太贵": "忒贵", "太辣": "忒辣",
                "可以吗": "好伐", "要不要": "要勿要", "不用": "勿用", "谢谢您": "谢谢侬",
                "呒没": "呒没", "他在哪里": "伊辣海啥地方", "吧": "吧"})
    WU = wu
    CMN = cmn
    TERMS = pattern([*PROTECT, *LEXICON])
    TRANSLATORS = [(pattern([*PROTECT, *d]), d) for d in (WU, CMN)]


def reload_lexicon(path=None):
    """Reload LEXICON in place and rebuild derived regex maps after file edits."""
    rows = _read_lexicon(path)
    LEXICON.clear()
    LEXICON.update(rows)
    _rebuild_lexicon_derivatives()
    return len(LEXICON)


_rebuild_lexicon_derivatives()
FOODS = pattern(MENU["foods"])
MATERIALS = pattern(MENU["materials"])
NUMBER = r"[零一二两三四五六七八九十百半\d]+(?:[.点]\d+)?"
QUANTITY = re.compile(NUMBER + r"(?:份|碗|杯|盒|笼|斤|两|个|只|块饼|袋|套餐)")
PRICE = re.compile(NUMBER + r"(?:块钱|块|元|角|毛)(?:[一二三四五六七八九\d](?:角|毛)?)?")


def normalize(text):
    return CANDIDATE.sub("gang豆", text)


def scene_for(text, history):
    order = ("hospital", "community_service", "family", "cafeteria_ordering")
    for line in [text, *reversed(history)]:
        line = normalize(line)
        for key in order:
            if key in CARDS and any(w in line for w in CARDS[key].get("keywords", [])):
                return key
        if FOODS.search(line):
            return "cafeteria_ordering"
    return "general"


def explain(text, uncertain, reverse=False):
    lookup = text
    if reverse:
        lookup = translate_rules(text, True, "casual")
    hits = list(dict.fromkeys(m.group() for m in TERMS.finditer(normalize(lookup))
                              if m.group() in LEXICON))
    result = []
    for word in hits:
        row = LEXICON[word]
        item = dict(row)
        item.update(evidence=["lexicon:" + word], confidence="high")
        if word == "gang豆":
            item.update(term=CANDIDATE.search(lookup).group(), confidence="low",
                        meaning="可能指豇豆，请确认", evidence=["lexicon:gang豆", "lexicon:豇豆"])
        if word in ("伊", "交关", "一眼", "做啥", "老早", "下饭", "勿好"):
            item["confidence"] = "medium"
        if word == "交关" and re.search("交关[多好冷热快大忙]", text):
            item["meaning"] = "非常"
        if not reverse and any(word in normalize(s) or normalize(s) in word for s in uncertain):
            item["confidence"] = "low"
        result.append(item)
    for term in uncertain:
        if term in text and not any(term in item["term"] for item in result):
            result.append(dict(term=term, meaning="识别不确定，请确认原话", confidence="low",
                               evidence=["asr:low_conf_spans"]))
    return result


def translate_rules(text, reverse, style):
    regex, mapping = TRANSLATORS[reverse]
    if not reverse:
        text = re.sub(r"搭(?=" + FOODS.pattern + r")", "和", text)
    value = regex.sub(lambda m: mapping.get(m.group(), m.group()), text)
    if reverse and style == "polite" and not re.search("请|麻烦|劳驾|谢谢|多谢|您好", value):
        if re.search("伐|几钿|啥|哪能|[?？]", value):
            value = "请问，" + value
        elif re.search("我要|来一|拨我|帮我|覅", value):
            value = "麻烦侬，" + value
    return re.sub(r"^请问，(阿姨|爷叔|师傅)[，,]", r"\1，请问，", value)


HOSPITAL_SYMPTOMS = [
    "胸闷", "胸口闷", "胸痛", "心口痛", "头痛", "头疼", "肚皮痛", "肚子痛", "胃痛",
    "咳嗽", "发烧", "发热", "气喘", "喘不过气", "气透不过来", "气透勿过来",
    "恶心", "呕吐", "头晕", "乏力", "不舒服", "疼", "痛",
]
HOSPITAL_DRUGS = [
    "阿司匹林", "布洛芬", "头孢", "胰岛素", "降压药", "降糖药", "感冒药", "退烧药",
    "止咳药", "止痛药", "消炎药", "胃药", "药膏", "眼药水",
]


def _hospital_entities(text):
    data = {"food": [], "materials": [], "quantity": None, "price": None,
            "symptom": [], "medicine_name": [], "duration": None,
            "dosage": None, "allergy": None, "appointment_time": None}
    symptoms = []
    for w in HOSPITAL_SYMPTOMS:
        if w in text and not any(w in x for x in symptoms):
            symptoms.append(w)
    for m in re.findall(r"[\u4e00-\u9fff]{1,3}(?:痛|疼|闷|咳|喘)", text):
        if m not in symptoms and not any(m in x or x in m for x in symptoms):
            symptoms.append(m)
    data["symptom"] = symptoms

    drugs = [d for d in HOSPITAL_DRUGS if d in text]
    med_stop = ("那个", "那种", "这个", "这种", "老早", "之前", "以前", "吃过", "医生", "开",
                "记得", "白色", "小丸", "名字", "叫", "是", "个", "买", "配")
    for m in re.findall(r"[\u4e00-\u9fff]{1,6}(?:片|胶囊|颗粒|丸|口服液|药水|滴丸)", text):
        if m in ("药片", "药丸", "小丸子", "那个药片", "那种药片"):
            continue
        if m.endswith(("照片", "相片", "名片", "卡片", "图片", "纸片", "碎片", "胶片", "鱼丸", "肉丸")):
            continue
        if any(w in m for w in med_stop) or m.endswith(("药片", "药丸", "小丸子")):
            continue
        if not any(m in d or d in m for d in drugs):
            drugs.append(m)
    data["medicine_name"] = list(dict.fromkeys(drugs))

    dur = re.search(r"(?:有|已经|大概|大约)?(?:[一两三几半\d]+(?:个)?(?:天|日|周|星期|月|年)|老早|一直|最近|好长辰光|好长时间)", text)
    if dur:
        data["duration"] = dur.group(0)

    dosings = re.findall(r"(?:一天|每日|每天)[一二两三四五六七八九十\d]+次|[一二两三四五六七八九十半\d]+[片粒颗勺]", text)
    if dosings:
        data["dosage"] = "、".join(dict.fromkeys(dosings))

    if re.search(r"不过敏|勿过敏|呒没过敏|没过敏|没有过敏", text):
        data["allergy"] = "无过敏"
    elif "过敏" in text:
        data["allergy"] = "有过敏"

    ap = re.search(r"(?:明天|后天|今朝|今天|下礼拜|下周|周[一二三四五六日天]|早上|下午|上午|夜里|晚上)(?:[一两三\d]+点)?(?:半|钟)?", text)
    if ap:
        data["appointment_time"] = ap.group(0)
    return data


def entities(text, history, scene):
    data = {"food": [], "materials": [], "quantity": None, "price": None}
    if scene == "hospital":
        return _hospital_entities(text)
    if scene == "cafeteria_ordering":
        data["food"] = list(dict.fromkeys(FOODS.findall(text)))
        if not data["food"] and not CANDIDATE.search(text) and re.search("搿|这个|那个|再来|几钿|一份|多少钱|那就", text):
            for line in reversed(history):
                if scene_for(line, []) != scene:
                    break
                options = list(dict.fromkeys(FOODS.findall(line)))
                if options:
                    if len(options) == 1:
                        data["food"] = options
                    break
        data["materials"] = list(dict.fromkeys(MATERIALS.findall(text)))
        for name, regex in (("quantity", QUANTITY), ("price", PRICE)):
            values = regex.findall(text)
            if values:
                data[name] = "、".join(values)
    elif scene == "community_service":
        data["materials"] = re.findall("身份证|户口本|申请表|租赁合同|房产证|照片", text)
    return data


def intent_reply(text, scene):
    if scene == "hospital":
        if re.search(r"买|配", text) and "药" in text:
            return "咨询用药", "您说的是之前常吃的那种药吗？药盒上写的名字是什么？有没有药盒或者照片？"
        if re.search(r"药|片|剂量|几趟|几次", text):
            return "询问用药", "这个药一次吃几片、一天吃几次呀？"
        if re.search(r"痛|疼|闷|咳|发烧|发热|喘|不舒服|恶心|呕吐|头晕", text):
            return "描述症状", "这个情况大概持续多久了？"
        return "咨询病情", "您能再说说具体哪里不舒服吗？"
    if scene == "cafeteria_ordering":
        if re.search("过敏|忌口|覅|不要放|别放|不吃|勿吃|少放|免辣", text):
            return "说明忌口", "好的，这道菜不要放辣，谢谢。"
        if re.search("(忒|太|有眼|有点)(咸|辣|甜|淡|油|烫)", text):
            return "反馈口味", "有点咸，能帮我调淡一点吗？"
        if re.search("几化?钿|多少钱|什么价|啥价|怎么卖|价格|贵伐", text):
            return "询问价格", "这个多少钱一份呀？"
        if re.search("吃啥|有啥|有什么", text):
            return "询问菜品", "今天有什么菜呀？"
        if re.search("有没有|有勿有|有.*[吗伐？?]|供应.*[吗伐？?]|卖完.*[吗伐？?]", text):
            return "询问菜品", "今天还有豇豆炒肉吗？"
        if re.search("打包|带走", text):
            return "打包", "麻烦帮我打包，谢谢。"
        if PRICE.search(text):
            return "告知价格", "好的，我扫哪里付款呀？"
        if re.search("来|要|点|拨我|给我|加", text) or QUANTITY.search(text):
            return "点餐", "我要这个，在这里吃。"
        return "介绍菜品", "阿姨，这个菜叫什么呀？"
    if scene == "family" and re.search("困觉|睡觉", text) and not re.search("伐|吗|[？?]", text):
        return "告知休息情况", "好的，我小点声。"
    if re.search("啥辰光|几点|什么时候|几时", text):
        return "询问时间", "大概几点呀？"
    if re.search("哪里|哪儿|啥地方|哪能走|怎么走", text):
        return "询问地点", "具体在哪里呀？"
    if scene == "community_service":
        if "材料" in text or "证件" in text:
            return "咨询材料", "请问需要带哪些材料呀？"
        if "报修" in text:
            return "报修", "麻烦帮我登记一下报修。"
        return "咨询办事", "您好，我想问一下这个业务怎么办。"
    if re.search("谢谢|多谢", text):
        return "致谢", "不客气～"
    if re.search("你好|侬好", text):
        return "问候", "你好！"
    if re.search("伐|吗|[？?]", text):
        return "询问", "能再说一遍吗？"
    return "陈述", "好的，知道啦，谢谢。"
