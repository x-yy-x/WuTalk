"""Member B's editable dictionary, scene cards and grounded interpretation."""
import csv
import json
import re
from pathlib import Path

from .dialect import CMN2WU, WU2MAND

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
with (DATA / "lexicon/shanghai.csv").open(encoding="utf-8-sig") as f:
    LEXICON = {row["term"]: row for row in csv.DictReader(f)}
CARDS = json.loads((DATA / "scenarios/cards.json").read_text(encoding="utf8"))
MENU = CARDS["cafeteria_ordering"]
CANDIDATE = re.compile(r"gang\s*豆", re.I)
# Protect compounds whose meaning cannot be inferred character by character.
PROTECT = ["看一眼", "瞄一眼", "一道菜", "一道题", "拨打", "拨号", "明朝历史", "讨伐", "步伐", "砍伐", "伊朗"]
WU = {k: v for k, v in WU2MAND.items() if k not in {"辣", "末", "搭", "仔"}}
WU.update({k: r["meaning"].split("或")[0] for k, r in LEXICON.items()
           if k not in {"gang豆", "囡囡", "爷叔", "阿婆", "豇豆", "小菜", "下饭", "马路", "青菜", "咸菜", "生煎", "粢饭", "辣酱", "人家"}})
WU.update({"伊": "他", "伊拉": "他们", "伐": "吗", "小囡": "孩子", "坏脱了": "坏了",
           "搭侬": "和你", "搭伊": "和他", "搭阿拉": "和我们",
           "交关": "很多", "回屋里": "回家", "交关多": "很多", "一道去": "一起去"})
CMN = {k: v for k, v in CMN2WU.items() if k not in {"在", "没", "太", "他", "她", "很", "给"}}
CMN.update({"你们": "㑚", "谢谢你": "谢谢侬", "谢谢侬": "谢谢侬", "多少时间": "多少辰光", "一起": "一道",
            "再见": "再会", "爸爸": "阿爸", "妈妈": "姆妈", "孩子": "小囡",
            "家里": "屋里向", "睡觉": "困觉", "在哪里": "辣海啥地方", "哪里": "啥地方", "是谁": "是啥人",
            "都": "侪", "请问": "请问", "给我": "拨我", "太贵": "忒贵", "太辣": "忒辣",
            "可以吗": "好伐", "要不要": "要勿要", "不用": "勿用", "谢谢您": "谢谢侬",
            "呒没": "呒没", "他在哪里": "伊辣海啥地方", "吧": "吧"})


def pattern(words):
    return re.compile("|".join(map(re.escape, sorted(words, key=len, reverse=True))))


TERMS = pattern([*PROTECT, *LEXICON])
FOODS = pattern(MENU["foods"])
MATERIALS = pattern(MENU["materials"])
TRANSLATORS = [(pattern([*PROTECT, *d]), d) for d in (WU, CMN)]
NUMBER = r"[零一二两三四五六七八九十百半\d]+(?:[.点]\d+)?"
QUANTITY = re.compile(NUMBER + r"(?:份|碗|杯|盒|笼|斤|两|个|只|块饼|袋|套餐)")
PRICE = re.compile(NUMBER + r"(?:块钱|块|元|角|毛)(?:[一二三四五六七八九\d](?:角|毛)?)?")


def normalize(text):
    return CANDIDATE.sub("gang豆", text)


def scene_for(text, history):
    for line in [text, *reversed(history)]:
        line = normalize(line)
        # A family meal and a request at a service counter can also mention food.
        for key in ("community_service", "family", "cafeteria_ordering"):
            if any(w in line for w in CARDS[key]["keywords"]):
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
        item = {k: v for k, v in row.items() if k != "bench_count"}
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


def entities(text, history, scene):
    data = {"food": [], "materials": [], "quantity": None, "price": None}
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
    if scene == "cafeteria_ordering":
        if re.search("过敏|忌口|覅|不要放|别放|不吃|勿吃|少放|免辣", text):
            return "说明忌口", "请再确认一下配料和做法，避免放入不能吃的食材。"
        if re.search("(忒|太|有眼|有点)(咸|辣|甜|淡|油|烫)", text):
            return "反馈口味", "不好意思，我帮您问问能不能调整一下口味。"
        if re.search("几化?钿|多少钱|什么价|啥价|怎么卖|价格|贵伐", text):
            return "询问价格", "请稍等，我帮您核对一下价格。"
        if re.search("吃啥|有啥|有什么", text):
            return "询问菜品", "我帮您看看今天的菜单。"
        if re.search("有没有|有勿有|有.*[吗伐？?]|供应.*[吗伐？?]|卖完.*[吗伐？?]", text):
            return "询问菜品", "我帮您确认一下还有没有。"
        if re.search("打包|带走", text):
            return "打包", "请问需要餐具吗？"
        if PRICE.search(text):
            return "告知价格", "好的，谢谢，请问在哪里付款？"
        if re.search("来|要|点|拨我|给我|加", text) or QUANTITY.search(text):
            return "点餐", "请问是堂食还是打包？"
        return "介绍菜品", "请问这个菜多少钱一份？"
    if scene == "family" and re.search("困觉|睡觉", text) and not re.search("伐|吗|[？?]", text):
        return "告知休息情况", "知道了，我会轻一点。"
    if re.search("啥辰光|几点|什么时候|几时", text):
        return "询问时间", "我确认一下时间再告诉你。"
    if re.search("哪里|哪儿|啥地方|哪能走|怎么走", text):
        return "询问地点", "我帮你确认一下具体位置。"
    if scene == "community_service":
        if "材料" in text or "证件" in text:
            return "咨询材料", "我帮您核对一下办事指南上的材料清单。"
        if "报修" in text:
            return "报修", "麻烦说一下具体地址和故障情况。"
        return "咨询办事", "请问您需要办理什么业务？"
    if re.search("谢谢|多谢", text):
        return "致谢", "不客气！"
    if re.search("你好|侬好", text):
        return "问候", "你好！"
    if re.search("伐|吗|[？?]", text):
        return "询问", "我先确认一下再告诉你。"
    return "陈述", "好的，我知道了。"
