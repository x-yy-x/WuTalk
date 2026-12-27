# WuTalk 沪语词典（`data/lexicon/shanghai.csv`）

共 **176** 条规范沪语词条（全部带读音；131 条在论文 4,851 条 Bench 转写中出现过）。

## 构建方式

- **基础词条**：统计论文 WenetSpeech-Wu-Bench 4,851 条逐字沪语转写的词频，筛选高频方言词；中文释义/例句为课程项目整理（未逐条经母语者校订）；读音来自 Verbavia 词频表（`reading_source=verbavia`, 99 条）或人工/字读音推导。
- **上海地域文化/小吃补充**：老克勒、克勒、扎台型、坍台、拎勿清、嘎讪胡、轧闹猛、腔调、弄堂、石库门、亭子间、腌笃鲜、油爆虾、酒酿圆子、咸浆、粢饭糕、油条、四大金刚、阿婆、爷叔等（含部分合并/补充词条）。
- **读音覆盖与来源审计**：全表每条都有 `reading` + `reading_source` + `reading_confidence`。来源分布：`verbavia` 99 条、`derived_char` 61 条、`curated_legacy` 4 条、`web_curated` 3 条、`wuu_tutorial_curated` 2 条、`wuu_dict_curated` 2 条、`char_curated` 2 条、`variant_alias` 1 条、`wuu_dict_normalized` 1 条、`curated` 1 条；置信度：`high` 100 条、`medium` 75 条、`low` 1 条。
- **字级读音**：`char_readings.csv` 共 1762 条、覆盖 1734 字（多音字保留多读音+计数）；本轮为 迭/昼/粢/扎/型/拎/嘎/讪/爆/酿/亚 等缺失字补充了读音。读音检索支持多读音组合取最大相似度，**仍不维护任何变体映射表**。
- **文化词读音示例**：嘎讪胡 `ka sae wu`（wuu_dict_normalized）、扎台型 `tsaq de yin`、坍台 `thae de`、拎勿清 `lin veh tshin`、轧闹猛 `gaq nau man`、油爆虾 `yeu bo ho`、酒酿圆子 `tsieu gnian yoe tsy`、粢饭糕 `tshy vae kau`、腌笃鲜 `ie toh sie`、四大金刚 `sy da cin kaon`、爷叔 `ya soh`（verbavia/high）。
- **语料统计**：`corpus_ngram.json` 来自 4,851 条 Bench 转写的字/词 bigram，用于读音候选的“字面合理性”打分。
- **同层相关表**：`char_readings.csv`（字级读音）、`corrections.csv`（少量手工纠错规则，如 缸头/母头/生煎母头→…）、`verbavia/` 原始数据。

## 场景：日常（126 条）

| 词条 | 普通话释义 | 吴语读音 | 例句 | 易混淆 | Bench 频次 | 读音来源/置信度 |
|---|---|---|---|---|---|---|
| 侬 | 你 | non | 侬好！ | 㑚 | 1915 | verbavia / high |
| 㑚 | 你们 | na | 㑚一道来伐？ | 侬 | 0 | verbavia / high |
| 阿拉 | 我们 | a la | 阿拉明朝再来。 | 伊拉 | 587 | verbavia / high |
| 伊 | 他或她 | yi | 伊今朝有空伐？ | 伊拉 | 2030 | verbavia / high |
| 伊拉 | 他们或她们 | yi la | 伊拉侪到了。 | 伊 | 312 | verbavia / high |
| 侬拉 | 你们 | non la | 侬拉先走。 | 侬 | 0 | derived_char / medium |
| 伲 | 我们 | nyi | 伲一道去。 | 㑚 | 57 | derived_char / medium |
| 自家 | 自己 | zy ka | 搿桩事体我自家来。 | 人家 | 238 | verbavia / high |
| 人家 | 别人 | nyin ka | 勿要打搅人家。 | 自家 | 144 | verbavia / high |
| 啥人 | 谁 | sa nyin | 啥人来过？ | 啥 | 143 | verbavia / high |
| 啥 | 什么 | sa | 侬要买啥？ | 啥人 | 878 | verbavia / high |
| 啥个 | 什么 | sa gheh | 侬讲啥个？ | 搿个 | 150 | derived_char / medium |
| 啥物事 | 什么东西 | sa meh zy | 搿是啥物事？ | 啥人 | 92 | verbavia / high |
| 做啥 | 做什么或为什么 | tsu sa | 侬辣海做啥？ | 为啥 | 46 | verbavia / high |
| 为啥 | 为什么 | we sa | 为啥勿去？ | 做啥 | 81 | verbavia / high |
| 哪能 | 怎么 | na nen | 搿个字哪能写？ | 哪能介 | 319 | verbavia / high |
| 哪能介 | 怎么样 | na nen ka | 味道哪能介？ | 哪能 | 13 | derived_char / medium |
| 哪能办 | 怎么办 | na nen bae | 车子开脱了哪能办？ | 哪能 | 23 | derived_char / medium |
| 啥地方 | 哪里 | sa di faon | 侬住辣啥地方？ | 啥辰光 | 25 | verbavia / high |
| 啥辰光 | 什么时候 | sa zen kuaon | 侬啥辰光来？ | 啥地方 | 8 | verbavia / high |
| 搿 | 这 | geh | 搿本书是侬个伐？ | 迭 | 920 | verbavia / high |
| 搿个 | 这个 | geh gheh | 搿个几钿？ | 埃个 | 158 | verbavia / high |
| 搿只 | 这只或这个 | geh tsah | 搿只碗老好看。 | 搿种 | 46 | derived_char / medium |
| 搿种 | 这种 | geh tson | 搿种菜我欢喜。 | 搿只 | 107 | derived_char / medium |
| 搿能 | 这样 | geh nen | 搿能做对伐？ | 哪能 | 88 | verbavia / high |
| 迭个 | 这个 | dih gheh | 迭个是啥？ | 埃个 | 2 | derived_char / medium |
| 迭能 | 这样 | dih nen | 迭能就好。 | 搿能 | 1 | derived_char / medium |
| 埃个 | 那个 | e gheh | 埃个是我朋友。 | 搿个 | 37 | verbavia / high |
| 搿搭 | 这里 | geh taeh | 搿搭有人坐伐？ | 埃搭 | 55 | verbavia / high |
| 迭搭 | 这里 | dih taeh | 迭搭可以坐。 | 埃搭 | 0 | derived_char / medium |
| 埃搭 | 那里 | e taeh | 伊辣海埃搭等侬。 | 搿搭 | 8 | derived_char / medium |
| 搿面 | 这边 | geh mie | 往搿面走。 | 埃面 | 0 | derived_char / medium |
| 埃面 | 那边 | e mie | 车站辣海埃面。 | 搿面 | 19 | verbavia / high |
| 里向 | 里面 | li shian | 包里向有钥匙。 | 外头 | 656 | verbavia / high |
| 高头 | 上面 | kau deu | 书辣海桌子高头。 | 下头 | 170 | verbavia / high |
| 浪向 | 上面 | laon shian | 台子浪向有张纸。 | 下头 | 134 | derived_char / medium |
| 下头 | 下面 | gho deu | 椅子下头有只包。 | 高头 | 67 | verbavia / high |
| 前头 | 前面 | zie deu | 前头有家店。 | 后头 | 36 | verbavia / high |
| 后头 | 后面 | gheu deu | 侬排辣我后头。 | 前头 | 69 | verbavia / high |
| 外头 | 外面 | nga deu | 外头落雨了。 | 里向 | 51 | verbavia / high |
| 辣海 | 在 | laeh he | 侬辣海啥地方？ | 辣 | 120 | derived_char / medium |
| 辣盖 | 在 | laeh ke | 伊辣盖等车。 | 辣海 | 96 | derived_char / medium |
| 辣辣 | 在 | laeh laeh | 伊辣辣看书。 | 辣 | 319 | derived_char / medium |
| 蹲辣 | 待在 | ten laeh | 伊蹲辣屋里。 | 辣海 | 69 | derived_char / medium |
| 辰光 | 时候 | zen kuaon | 我去个辰光伊勿辣海。 | 钟头 | 508 | verbavia / high |
| 今朝 | 今天 | cin tsau | 今朝天气老好。 | 明朝 | 143 | verbavia / high |
| 明朝 | 明天 | men tsau | 明朝再会。 | 今朝 | 29 | verbavia / high |
| 昨日 | 昨天 | zoh nyih | 昨日落雨了。 | 明朝 | 11 | verbavia / high |
| 夜到 | 晚上 | ya tau | 夜到一道吃饭。 | 早浪 | 27 | verbavia / high |
| 早浪 | 早上 | tsau laon | 早浪六点起来。 | 夜到 | 21 | verbavia / high |
| 上昼 | 上午 | zaon tseu | 上昼我有课。 | 下昼 | 0 | derived_char / medium |
| 下昼 | 下午 | gho tseu | 下昼两点碰头。 | 上昼 | 0 | derived_char / medium |
| 老早 | 以前或很早 | lau tsau | 阿拉老早就认得。 | 后首来 | 63 | verbavia / high |
| 后首来 | 后来 | gheu seu le | 后首来伊搬走了。 | 老早 | 7 | verbavia / high |
| 上趟 | 上次 | zaon thaon | 上趟侬也来过。 | 下趟 | 3 | verbavia / high |
| 下趟 | 下次 | gho thaon | 下趟再来。 | 上趟 | 27 | verbavia / high |
| 搿趟 | 这次 | geh thaon | 搿趟我请客。 | 上趟 | 10 | derived_char / medium |
| 迭趟 | 这次 | dih thaon | 迭趟一道去。 | 下趟 | 0 | derived_char / medium |
| 每趟 | 每次 | 'me thaon | 伊每趟侪来。 | 上趟 | 10 | derived_char / medium |
| 一歇 | 一会儿 | ih shih | 等一歇。 | 一眼 | 23 | derived_char / medium |
| 一歇歇 | 一小会儿 | ih shih shih | 让伊歇一歇歇。 | 一眼眼 | 12 | derived_char / medium |
| 钟头 | 小时 | tson deu | 还有半个钟头。 | 辰光 | 17 | verbavia / high |
| 勿 | 不 | veh | 我勿去。 | 呒 | 828 | verbavia / high |
| 呒 | 没 | m | 呒啥关系。 | 勿 | 547 | verbavia / high |
| 呒没 | 没有 | m meh | 搿搭呒没位子。 | 勿是 | 524 | verbavia / high |
| 呒得 | 没有 | m teh | 我呒得空。 | 呒没 | 0 | derived_char / medium |
| 呒啥 | 没什么 | m sa | 呒啥事体。 | 啥 | 2 | derived_char / medium |
| 勿是 | 不是 | veh zy | 搿个勿是我个。 | 呒没 | 86 | derived_char / medium |
| 勿会 | 不会 | veh we | 我勿会讲。 | 勿是 | 20 | derived_char / medium |
| 勿要 | 不要 | veh iau | 勿要客气。 | 勿用 | 8 | derived_char / medium |
| 覅 | 不要 | viau | 覅放辣椒。 | 勿 | 147 | verbavia / high |
| 勿用 | 不用 | veh yon | 勿用等我。 | 勿要 | 5 | derived_char / medium |
| 勿好 | 不好或不可以 | veh hau | 搿搭勿好停车。 | 勿会 | 47 | verbavia / high |
| 好伐 | 好吗 | hau va | 一道去好伐？ | 好唻 | 49 | derived_char / medium |
| 对伐 | 对吗 | te va | 搿能做对伐？ | 是伐 | 289 | derived_char / medium |
| 是伐 | 是吗 | zy va | 侬也去，是伐？ | 对伐 | 21 | derived_char / medium |
| 有伐 | 有吗 | yeu va | 搿种颜色有伐？ | 有勿有 | 5 | derived_char / medium |
| 有勿有 | 有没有 | yeu veh yeu | 侬有勿有空？ | 呒没 | 6 | derived_char / medium |
| 好唻 | 好了 | hau le | 好唻，可以走了。 | 好伐 | 19 | derived_char / medium |
| 伐 | 吗 | va | 侬吃过饭了伐？ | 勿 | 636 | verbavia / high |
| 唻 | 了 | le | 车子来唻。 | 伐 | 230 | verbavia / high |
| 侪 | 都 | ze | 大家侪来了。 | 只 | 408 | verbavia / high |
| 拨 | 给 | peh | 拨我一张纸。 | 拨打 | 306 | verbavia / high |
| 畀 | 给 | peh | 畀我看看。 | 拨 | 0 | verbavia / high |
| 葛末 | 那么 | keh meh | 葛末阿拉走吧。 | 格末 | 394 | derived_char / medium |
| 格末 | 那么 | kah meh | 格末下趟再讲。 | 葛末 | 0 | verbavia / high |
| 乃末 | 那么或这下 | ne meh | 乃末哪能办？ | 葛末 | 62 | verbavia / high |
| 一道 | 一起 | ih dau | 阿拉一道走。 | 一道菜 | 75 | verbavia / high |
| 交关 | 很多或非常 | ciau kuae | 搿搭人交关多。 | 邪气 | 83 | verbavia / high |
| 邪气 | 非常 | zia chi | 今朝邪气热。 | 交关 | 26 | verbavia / high |
| 忒 | 太 | theh | 搿碗汤忒咸了。 | 蛮 | 71 | verbavia / high |
| 蛮 | 挺 | mae | 搿个蛮好。 | 忒 | 157 | verbavia / high |
| 有眼 | 有点 | yeu ngae | 今朝有眼冷。 | 一眼 | 38 | derived_char / medium |
| 一眼 | 一点 | ih ngae | 少放一眼盐。 | 看一眼 | 69 | verbavia / high |
| 一眼眼 | 一点点 | ih ngae ngae | 只要一眼眼。 | 一歇歇 | 13 | verbavia / high |
| 老好 | 很好 | lau hau | 味道老好。 | 老早 | 38 | verbavia / high |
| 老多 | 很多 | lau tu | 今日来了老多人。 | 老好 | 39 | derived_char / medium |
| 一塌刮子 | 全部加起来 | ih thaeh kuaeh tsy | 一塌刮子几钿？ | 一眼 | 0 | derived_char / medium |
| 慢慢叫 | 慢慢地 | mae mae ciau | 慢慢叫走。 | 一歇 | 17 | derived_char / medium |
| 真个 | 真的 | tsen gheh | 搿是真个伐？ | 搿个 | 56 | verbavia / high |
| 事体 | 事情 | zy thi | 有啥事体？ | 物事 | 285 | verbavia / high |
| 物事 | 东西 | meh zy | 物事带齐了伐？ | 事体 | 249 | verbavia / high |
| 闲话 | 话或语言 | ghae gho | 侬会讲上海闲话伐？ | 闲聊 | 295 | verbavia / high |
| 讲闲话 | 说话 | kaon ghae gho | 伊辣海讲闲话。 | 讲闲话的普通话义 | 33 | verbavia / high |
| 晓得 | 知道 | shiau teh | 我晓得了。 | 认得 | 277 | verbavia / high |
| 勿晓得 | 不知道 | veh shiau teh | 我勿晓得伊住哪。 | 晓得 | 37 | derived_char / medium |
| 晓得伐 | 知道吗 | shiau teh va | 侬晓得伐？ | 勿晓得 | 40 | derived_char / medium |
| 认得 | 认识 | nyin teh | 我认得伊。 | 晓得 | 18 | verbavia / high |
| 会得 | 会 | we teh | 伊会得讲上海闲话。 | 勿会 | 255 | verbavia / high |
| 来三 | 行或能干 | le sae | 侬真来三！ | 勿来三 | 35 | verbavia / high |
| 勿来三 | 不行 | veh le sae | 搿能做勿来三。 | 来三 | 9 | verbavia / high |
| 不来三 | 不行 | pih le sae | 搿个办法不来三。 | 来三 | 14 | derived_char / medium |
| 适意 | 舒服 | seh i | 今朝蛮适意。 | 勿适意 | 15 | verbavia / high |
| 勿适意 | 不舒服 | veh seh i | 我有眼勿适意。 | 适意 | 3 | verbavia / high |
| 欢喜 | 喜欢 | huoe shi | 侬欢喜吃啥？ | 开心 | 88 | verbavia / high |
| 白相 | 玩 | bah sian | 礼拜天去白相。 | 白色 | 0 | verbavia / high |
| 再会 | 再见 | tse we | 明朝再会！ | 会得 | 7 | verbavia / high |
| 多谢侬 | 谢谢你 | tu zia non | 多谢侬帮忙！ | 侬好 | 0 | derived_char / medium |
| 侬好 | 你好 | non hau | 侬好，请问车站哪能走？ | 侬 | 46 | verbavia / high |
| 克勒 | 时髦、讲究、有派头 | kheh leh | 伊一身西装，真有克勒腔调。 | 老克勒 | 0 | curated_legacy / medium |
| 老克勒 | 时髦、讲究、有派头（老上海做派/老上海人） | lau kheh leh | 侬看伊一身西装，真是老克勒。 | 小开 | 0 | curated_legacy / medium |
| 扎台型 | 出风头、长脸面 | tsaq de yin | 伊今朝穿得老考究，蛮扎台型个。 | 坍台 | 0 | wuu_tutorial_curated / medium |
| 坍台 | 丢脸、失面子 | thae de | 公共场合勿要坍台。 | 扎台型 | 0 | wuu_tutorial_curated / high |
| 拎勿清 | 搞不清楚状况、不通情理 | lin veh tshin | 侬哪能拎勿清啦！ | 拎得清 | 0 | wuu_dict_curated / medium |
| 轧闹猛 | 凑热闹 | gaq nau man | 城隍庙人山人海，侪去轧闹猛。 |  | 0 | wuu_dict_curated / medium |
| 腔调 | 样子、派头、风度 | chian diau | 伊讲闲话老有腔调。 | 派头 | 0 | verbavia / high |

## 场景：食堂（26 条）

| 词条 | 普通话释义 | 吴语读音 | 例句 | 易混淆 | Bench 频次 | 读音来源/置信度 |
|---|---|---|---|---|---|---|
| 几钿 | 多少钱 | ci die | 搿个几钿一份？ | 钞票 | 4 | derived_char / medium |
| 几化钿 | 多少钱 | ci ho die | 一碗面几化钿？ | 几钿 | 0 | derived_char / medium |
| 钞票 | 钱 | tshau phiau | 我带好钞票了。 | 几钿 | 105 | verbavia / high |
| 铜钿 | 钱 | don die | 我身浪呒没铜钿。 | 几钿 | 21 | verbavia / high |
| 切饭 | 吃饭 | tshih vae | 一道去切饭伐？ | 切菜 | 0 | derived_char / medium |
| 吃点心 | 吃小吃或点心 | chih tie sin | 下昼去吃点心。 | 吃饭 | 0 | derived_char / medium |
| 下饭 | 佐餐的菜 | gho vae | 今朝有啥下饭？ | 下饭的形容词义 | 0 | derived_char / medium |
| 小菜 | 菜肴 | siau tshe | 还有啥小菜？ | 青菜 | 4 | verbavia / high |
| 青菜 | 绿叶菜 | tshin tshe | 来一份青菜。 | 小菜 | 0 | verbavia / high |
| 咸菜 | 腌制的蔬菜 | ghae tshe | 咸菜少放一眼。 | 咸 | 5 | derived_char / medium |
| 馄饨 | 馄饨 | wen den | 来一碗大馄饨。 | 水饺 | 2 | verbavia / high |
| 生煎 | 生煎馒头 | san tsie | 我要四只生煎。 | 小笼 | 5 | verbavia / high |
| 小笼 | 小笼包 | siau lon | 一笼小笼几钿？ | 生煎 | 0 | derived_char / medium |
| 馒头 | 馒头 | meu deu | 早浪向买两只馒头。 | 生煎 | 0 | curated_legacy / medium |
| 粢饭 | 糯米饭团 | tshy vae | 早浪买只粢饭团。 | 米饭 | 0 | derived_char / medium |
| 辣酱 | 辣椒酱 | laeh tsian | 覅放辣酱。 | 辣海 | 0 | derived_char / medium |
| 豇豆 | 长豆角 | kaon deu | 今朝有豇豆炒肉伐？ | 四季豆 | 0 | curated_legacy / medium |
| gang豆 | 可能指豇豆 | kaon deu | 听到“gang豆”时请确认是不是豇豆。 | 豇豆 | 0 | variant_alias / low |
| 汏 | 洗 | da | 帮我汏一汏菜。 | 烧 | 27 | verbavia / high |
| 烧饭 | 做饭 | sau vae | 今朝啥人烧饭？ | 切饭 | 3 | derived_char / medium |
| 味道哪能 | 味道怎么样 | vi dau na nen | 搿个菜味道哪能？ | 几钿 | 0 | derived_char / medium |
| 好吃伐 | 好吃吗 | hau chih va | 搿碗面好吃伐？ | 好伐 | 1 | derived_char / medium |
| 咸浆 | 上海咸豆浆（加虾皮、紫菜、油条） | ghae tsian | 生煎配一碗咸浆是上海早饭。 |  | 0 | derived_char / medium |
| 粢饭糕 | 上海早点：油炸糯米糕 | tshy vae kau | 两根油条一块粢饭糕。 |  | 0 | web_curated / medium |
| 油条 | 上海早点：油炸长条面食 | yeu diau | 大饼油条是上海四大金刚。 | 大饼 | 0 | verbavia / high |
| 四大金刚 | 上海传统早点：大饼、油条、粢饭、豆浆 | sy da cin kaon | 上海人早饭四大金刚。 |  | 0 | curated / medium |

## 场景：家庭（16 条）

| 词条 | 普通话释义 | 吴语读音 | 例句 | 易混淆 | Bench 频次 | 读音来源/置信度 |
|---|---|---|---|---|---|---|
| 屋里向 | 家里 | oh li shian | 屋里向有人伐？ | 里向 | 150 | verbavia / high |
| 屋里 | 家里 | oh li | 我回屋里去。 | 屋里向 | 168 | verbavia / high |
| 小囡 | 小孩 | siau noe | 小囡放学了。 | 囡囡 | 17 | verbavia / high |
| 囡囡 | 对孩子的爱称 | noe noe | 囡囡，过来吃饭。 | 小囡 | 3 | derived_char / medium |
| 阿爸 | 爸爸 | a pa | 阿爸下班了伐？ | 爷叔 | 10 | verbavia / high |
| 姆妈 | 妈妈 | 'm 'ma | 姆妈辣海烧饭。 | 阿姨 | 34 | verbavia / high |
| 外婆 | 姥姥 | nga bu | 明朝去看外婆。 | 奶奶 | 6 | verbavia / high |
| 困觉 | 睡觉 | khuen kau | 早点困觉。 | 困 | 22 | verbavia / high |
| 落雨 | 下雨 | loh yu | 外头落雨了。 | 落雪 | 5 | verbavia / high |
| 落雪 | 下雪 | loh sih | 今朝落雪了。 | 落雨 | 0 | verbavia / high |
| 嘎讪胡 | 闲聊、聊天 | ka sae wu | 吃好夜饭，大家坐下来嘎讪胡。 |  | 0 | wuu_dict_normalized / medium |
| 石库门 | 上海传统里弄民居 | zah khu men | 亭子间就辣石库门房子里。 | 弄堂 | 0 | verbavia / high |
| 亭子间 | 石库门里较小的房间 | din tsy kae | 伊老早住辣亭子间里。 | 石库门 | 0 | char_curated / medium |
| 腌笃鲜 | 上海家常汤菜：咸肉鲜肉炖春笋 | ie toh sie | 春天里向外婆烧腌笃鲜。 |  | 0 | char_curated / medium |
| 油爆虾 | 上海本帮菜：油爆河虾 | yeu bo ho | 夜饭有油爆虾加酒酿圆子。 |  | 0 | web_curated / medium |
| 酒酿圆子 | 酒酿煮的小圆子甜点 | tsieu gnian yoe tsy | 饭后一碗酒酿圆子老适意。 |  | 0 | web_curated / medium |

## 场景：社区（8 条）

| 词条 | 普通话释义 | 吴语读音 | 例句 | 易混淆 | Bench 频次 | 读音来源/置信度 |
|---|---|---|---|---|---|---|
| 爷叔 | 叔叔或对年长男性的称呼 | ya soh | 爷叔，麻烦问一声。 | 阿爸 | 8 | verbavia / high |
| 阿婆 | 对年长女性的称呼 | a bu | 阿婆，侬慢慢叫走。 | 外婆 | 7 | verbavia / high |
| 弄堂 | 里弄或小巷 | lon daon | 弄堂口等侬。 | 马路 | 11 | verbavia / high |
| 弄堂口 | 巷口 | lon daon kheu | 弄堂口有家店。 | 弄堂 | 0 | verbavia / high |
| 马路 | 道路 | mo lu | 过马路当心。 | 弄堂 | 8 | verbavia / high |
| 寻 | 找 | zin | 侬寻啥人？ | 问 | 115 | verbavia / high |
| 帮帮忙 | 请帮一下忙 | paon paon maon | 麻烦侬帮帮忙。 | 帮忙 | 6 | derived_char / medium |
| 几号 | 哪一天或哪个号码 | ci ghau | 请问今朝几号？ | 几钿 | 0 | derived_char / medium |
