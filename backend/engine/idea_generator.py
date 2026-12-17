from __future__ import annotations

import json
import random
import re
from typing import Dict, List

from openai import AsyncOpenAI

from backend.config import load_settings
from backend.engine.style_learner import BUILTIN_STYLE_ID, load_style
from backend.models import IdeaItem

# ---------------------------------------------------------------------------
# Distilled from the 5 benchmark million-view videos:
# - ZERO human protagonists (pure animal world: silver cat, orange cat, guard dog, geese, rooster, pig, ram, blue cat, wasps)
# - Pure visual physical comedy + mischievous/gross-cute rural gags + escalating battle-damage (bandages/cast/mummy)
# - Setup -> Payoff running gags (litter scoop, Maotai, Bageyalu, rural wood-fired ASMR)
# ---------------------------------------------------------------------------

BENCHMARK_STORY_RULES = """【严格遵守以下对标爆款编剧铁律（违反任何一条即为废稿）】
1. 绝对禁止出现人类主角或村民抢戏（严禁“大妈拎扫帚追”“大妈石化”“老板追三条街”等俗套人类剧情）！全片必须是纯动物世界互坑：常驻双主角「银渐层（冷静掌厨、洁癖暴躁武力媳妇）」×「胖橘（嘴馋蠢萌、爱帮倒忙、常年挨打缠绷带、闯祸后抱脸狂舔撒娇老公）」，反派/客串仅限动物（村霸大黄狗、复仇大公鸡与两只大白鹅、暴躁大公羊、大肥猪、马蜂、淡定蹭饭的蓝猫邻居）。
2. 禁止“动物下蛋/强行说教/靠台词讲笑话”的 AI 味套路！全片 95% 为纯视觉物理默片喜剧，必须包含至少 2 个具体的【缺德/反卫生/物理倒霉名场面】（参考原片级数：撒尿和泥被闻出味儿滚泥堆干架、洗脚水刷烤肉、鼓风机把银渐层吹成黑炭猫、尾巴钓龙虾跳迪斯科、洗衣液倒龙虾盆满院彩虹泡泡、倒栽葱掉进酸菜缸、猫砂盆铲屎冲水挂墙后顺手拿猫砂铲炒菜、马蜂窝掉怀里蛰成包子脸、竹筒密封太紧炸成礼炮糊胖橘一脸后银渐层淡定从它脸上舀饭吃）。
3. 必须有【前后埋雷呼应 + 胖橘战损递进】：胖橘偷菜被狗追/被羊顶 → 头缠绷带打石膏 → 全身绷带拄双拐木乃伊 → 帮倒忙挨甩拖鞋/被吊晾衣杆/头顶书罚站。
4. 必须保留【农村红砖老院柴火土灶 ASMR 食欲高潮】：大铁锅热油、不锈钢猫砂铲翻炒、倒「猫台」白酒去腥、盖木锅盖、掀盖浓密白烟滚滚流油。
5. 结尾必须是四大爆款落点之一：① 被偷的动物带大鹅/大黄狗上门逼墙角痛扁抢饭 → 两猫缠满绷带举碗共饮「猫台」抱头痛哭；② 乐极生悲二次毁灭（烧房/炸锅）→ 废墟前喝「猫台」痛哭；③ 闯祸挨耳光后画风突变装逼干饭（雨中大电视放维密走秀碰杯喝「猫台」+「八格亚露」/ 摔地上蹲水泥地香香捡着吃）；④ 邻居蓝猫淡定蹭饭，胖橘吃辣扎进水缸冒泡或被弹弓狙倒躺背景里。"""

BUILTIN_IDEA_POOL: List[Dict[str, str]] = [
    {
        "dish": "寒冬炭火烤羊排",
        "title": "两猫披草垛偷羊被顶穿红砖墙，鼓风机把媳妇吹成非洲黑炭猫",
        "hook": "两猫披草垛潜入羊圈，银渐层递木棍让胖橘先上，胖橘一棍敲在公羊屁股上反被暴躁大公羊低头冲锋一头顶飞撞穿红砖矮墙",
        "conflict": "胖橘泡温水洗脚，银渐层顺手用刷子蘸了胖橘的洗脚水刷羊排闻出味儿瞬间滚成一团干架；随后生炭火胖橘开最大档鼓风机轰一声把银渐层雪白脸吹成黑炭猫",
        "ending": "猫砂铲翻烤羊排滋滋流油刚端上桌，大公羊带着村霸大黄狗和两只大白鹅踹门把两猫逼墙角痛扁抢走烤羊排；黄昏院子里缠满绷带的两猫共饮「猫台」抱头痛哭",
    },
    {
        "dish": "麻辣爆炒小龙虾",
        "title": "胖橘拿尾巴钓龙虾跳迪斯科，洗衣液泡虾吹出满院彩虹泡泡",
        "hook": "池塘边银渐层用网兜稳稳捞虾，胖橘显摆把尾巴伸进水里当诱饵，瞬间被七八只大红钳子夹满尾巴和鼻子，双脚直立在岸边疯狂甩尾跳魔性迪斯科一头栽进池塘",
        "conflict": "胖橘嫌刷龙虾慢抱起整桶洗衣液倒进盆里狂搓，整个院子飘满彩虹肥皂泡被银渐层暴打绑上晾衣杆；随后胖橘猫砂盆铲屎冲水挂墙，银渐层顺手取下猫砂铲下锅爆炒",
        "ending": "蹭饭蓝猫溜进院子，胖橘抢吞最辣一只瞬间双耳喷白烟狂奔一头扎进院子大水缸只露两条腿狂蹬冒泡；前面银渐层和蓝猫极其淡定剥虾碰杯喝「八格亚露」",
    },
    {
        "dish": "酸菜铁锅炖大鹅",
        "title": "胖橘倒栽葱掉进酸菜大缸，倒半罐白醋后雨中看走秀干饭",
        "hook": "倒叙开场：胖橘全身挂满黄澄澄酸菜丝、脑袋卡在陶土坛里像无头骑士满院乱撞，直接把银渐层撞进水盆两猫湿透互殴（半小时前两猫拿「八格亚露」偷村霸大鹅反被扇飞）",
        "conflict": "打石膏的胖橘踩板凳捞酸菜脚滑头朝下倒栽葱掉进酸菜大缸，银渐层拽尾巴往外拔；切配料时胖橘偷舔酸菜汁酸到打惊天喷嚏把八角葱花全吹进炭灰，挨耳光罚站头顶大白菜",
        "ending": "猫砂铲翻炒炖好贴玉米饼子出锅，胖橘手抖把整罐白醋当酱油全倒进锅里，萨克斯死亡凝视挨耳光；画风突变彩灯电音，背后大电视放维密走秀，两猫戴墨镜配「猫台」优雅干饭",
    },
    {
        "dish": "农村炭烤脆皮五花肉",
        "title": "捅马蜂窝蛰成大包子脸，脆皮肉劈叉飞扣大黄狗嘴边",
        "hook": "树林边两猫找野蜂蜜刷脆皮肉，银渐层拿竹竿捅马蜂窝，胖橘在下面端红塑料盆准备接，结果马蜂窝啪一声精准掉进胖橘怀里，转场两颊肿成圆滚滚大包子脸",
        "conflict": "扎脆皮孔时胖橘抢钢叉用力过猛把肉挑飞正好糊在进门蹭饭的蓝猫脸上挨拖鞋；扇火时胖橘扭屁股跳舞一扇把整碗蜂蜜扫翻在自己肚皮上，被银渐层拿红盆扣住当鼓敲",
        "ending": "猫砂铲拍打脆皮咔嚓流油端上桌，胖橘踩到一粒圆蒜瓣原地劈叉，整盘脆皮肉精准飞扣在刚醒的大黄狗面前被一口叼走；两猫蹲水泥地就白米饭捡两块肉渣吃，举碗喝「猫台」大哭",
    },
    {
        "dish": "古法竹筒腊肉焖饭",
        "title": "锯竹子砸中自己变木乃伊，竹筒炸成礼炮糊胖橘一脸被舀着吃",
        "hook": "竹林里银渐层指着最粗绿竹子让胖橘锯，胖橘吭哧锯断后竹子咣当精准砸中自己脑门按进竹叶堆；偷屋檐老腊肉被大黄狗追，银渐层蹬胖橘脑门翻墙逃走，胖橘回来已成全身木乃伊拄双拐",
        "conflict": "木乃伊胖橘拿竹簸箕学大厨颠勺淘米，用力过猛把整盆白米扬上天在院子里下起漫天大雪落满银渐层头顶，被五花大绑吊上晾衣杆；装竹筒又偷塞生腊肉卡住腮帮子被硬挤出来",
        "ending": "柴火炭烤翠绿竹筒滋滋冒油，胖橘凑近猛吸香气，密封太紧的竹筒砰一声像礼炮炸开把油亮腊肉饭糊满胖橘全脸；空气凝固两秒，银渐层淡定拿大勺直接从呆住的胖橘脑门和脸上一勺勺舀饭配「猫台」干饭",
    },
    {
        "dish": "农村大铁锅地锅鸡",
        "title": "贴玉米饼子贴到媳妇脸上，公鸡带大鹅踹门连锅端走",
        "hook": "两猫躲玉米垛后埋伏大土鸡，胖橘举长柄抄网冲上去手抖直接把银渐层罩在地上，暴怒的银渐层抡圆抄网把胖橘甩上高空，胖橘尖叫从天而降正好砸晕大土鸡",
        "conflict": "胖橘骑儿童小三轮拉鸡被大黄狗追到漂移翻车；贴玉米饼子时胖橘炫技甩面团，啪一声滚烫玉米面饼精准糊在银渐层脸上，瞬间引爆院子追杀令被甩拖鞋爆头",
        "ending": "猫砂铲爆炒浇「猫台」炖出满锅浓香地锅鸡，刚开盖院门被踹开，大公鸡领着两只村霸大鹅把两猫逼墙角痛扁抢走整锅地锅鸡锁门；两猫缠满绷带坐空桌前共饮「猫台」抱头痛哭",
    },
    {
        "dish": "柴火大锅红烧猪蹄",
        "title": "猪圈敲大猪被拱飞上天，冰糖粘住胖橘嘴只能呜呜比划挨揍",
        "hook": "猪圈里银渐层递木棍让胖橘上（你来/又是我），胖橘一棍敲醒大肥猪被满圈追着拱飞，银渐层早早爬上木栅栏冷眼看戏",
        "conflict": "准备冰糖炒糖色时，胖橘趁媳妇转身抓一大把融化糖稀塞嘴里，结果被粘得上下牙彻底张不开嘴只能呜呜手舞足蹈，又顺手碰翻酱油瓶挨连环耳光；胖橘铲完猫砂挂墙，银渐层顺手取猫砂铲炒猪蹄",
        "ending": "红亮软糯猪蹄配「猫台」上桌，胖橘端盘踩到水渍整盘摔水泥地上，立刻扑上去抱住银渐层狂舔脸颊撒娇求饶；下一秒两猫淡定蹲水泥地拌白米饭捡猪蹄香香炫饭，饭后躺竹椅打哈欠喷蒜味又被银渐层一脚踹飞",
    },
    {
        "dish": "炭火滋滋烤全鱼",
        "title": "钓鱼被大鱼拖下水甩飞手机，吹风机吹飞葱花被吊电线杆",
        "hook": "河边钓鱼大鱼咬钩直接把两猫拽进水里，湿漉漉爬上岸举手机自拍炫耀时胖橘手滑把手机甩进河里，被银渐层踹翻做心肺复苏竟然吐出手机还放了个屁",
        "conflict": "木棍敲鱼头胖橘一棍敲到银渐层爪子上泥地互殴；银渐层切好蒜末葱花，披毛巾的胖橘拿吹风机给自己吹造型一歪风把葱花全吹糊银渐层脸上，被五花大绑吊在院子电线杆上",
        "ending": "炭火架烤鱼滋滋冒油、猫砂铲刷酱淋「猫台」香气四溢，胖橘偷倒半瓶「八格亚露」诡异调料，蓝猫邻居闻香溜来一起吃，结果蓝猫和银渐层淡定干饭，胖橘辣到绕院狂奔撞翻竹凳",
    },
]


async def brainstorm_ideas(
    count: int = 5,
    topic_hint: str = "",
    style_id: str = BUILTIN_STYLE_ID,
    exclude_dishes: List[str] | None = None,
) -> List[IdeaItem]:
    """
    Generate N benchmark-grade pure-animal physical-comedy short-drama concepts
    for user confirmation BEFORE spending any image/video budget.
    """
    count = max(1, min(10, int(count)))
    settings = load_settings()
    style_prof = load_style(style_id)
    excluded = set(exclude_dishes or [])

    if settings.llm_provider == "openai_compatible" and settings.llm_api_key.strip():
        try:
            client = AsyncOpenAI(
                api_key=settings.llm_api_key.strip(),
                base_url=settings.llm_base_url.strip(),
                timeout=45.0,
            )
            pacing = style_prof.internal_rules.get("pacing_note", "")
            scene = style_prof.internal_rules.get("scene_style_zh", "")
            sys_prompt = (
                f"你是抖音千万粉『胖橘夫妇农村做饭短剧』金牌默片喜剧编剧。当前风格：【{style_prof.name}】。\n"
                f"{BENCHMARK_STORY_RULES}\n"
                f"画面与节奏参考：{scene}；{pacing}\n"
                f"请严格输出 JSON 数组，共 {count} 条互相不重复、每一条都让人笑喷的纯动物默片创意（不要输出任何解释文字）：\n"
                f"[{{\"dish\":\"核心农家硬菜(4-8字)\",\"title\":\"吸睛短视频标题(16-26字，突出两个最爆视觉笑点)\","
                f"\"hook\":\"0-10秒纯动物强物理冲突开场钩子（严禁人类主角，具体写出道具与倒霉动作）\","
                f"\"conflict\":\"25-50秒两个连续缺德/反卫生/帮倒忙名场面+银渐层暴走惩罚+猫砂铲彩蛋\","
                f"\"ending\":\"72-95秒神反转收尾+猫台/八格亚露/蓝猫蹭饭/抱头痛哭彩蛋\"}}]"
            )
            user_prompt = f"请严格按照对标原片风格，帮我想 {count} 条全新高能爆笑创意（零人类主角）。"
            if topic_hint.strip():
                user_prompt += f" 主题方向偏向：{topic_hint.strip()}。"
            if excluded:
                user_prompt += f" 请避开已做过的菜品：{', '.join(list(excluded)[:10])}。"

            resp = await client.chat.completions.create(
                model=settings.llm_model.strip(),
                messages=[
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.92,
            )
            raw = (resp.choices[0].message.content or "").strip()
            match = re.search(r"\[[\s\S]*\]", raw)
            if match:
                arr = json.loads(match.group(0))
                ideas: List[IdeaItem] = []
                for idx, it in enumerate(arr[:count], start=1):
                    ideas.append(
                        IdeaItem(
                            idea_id=f"idea_{idx}",
                            dish=str(it.get("dish", f"农家硬菜{idx}")).strip(),
                            title=str(it.get("title", "")).strip(),
                            hook=str(it.get("hook", "")).strip(),
                            conflict=str(it.get("conflict", "")).strip(),
                            ending=str(it.get("ending", "")).strip(),
                            selected=True,
                        )
                    )
                if ideas:
                    return ideas
        except Exception:
            pass

    # Built-in curated benchmark-grade pool
    hint = topic_hint.strip()
    candidates = list(BUILTIN_IDEA_POOL)
    random.shuffle(candidates)

    if hint:
        matched = [c for c in candidates if any(ch in (c["dish"] + c["title"] + c["hook"]) for ch in hint if len(ch.strip()) > 0)]
        unmatched = [c for c in candidates if c not in matched]
        candidates = matched + unmatched

    fresh = [c for c in candidates if c["dish"] not in excluded]
    pool = fresh + [c for c in candidates if c not in fresh]

    result: List[IdeaItem] = []
    if hint and len(hint) <= 12 and not any(hint in c["dish"] for c in pool[:2]):
        result.append(
            IdeaItem(
                idea_id="idea_custom_1",
                dish=f"农家柴火{hint}",
                title=f"两猫为吃{hint}翻进泥沟互殴，鼓风机吹成黑炭猫还被大鹅抢饭",
                hook=f"两猫开蓝色电动三轮去搞{hint}食材，胖橘伸爪拍银渐层头顶马蜂引发车斗互殴，三轮车一头翻进泥水沟滚成泥猴还在打",
                conflict=f"备菜时胖橘开大鼓风机吹火把银渐层吹成黑炭猫被吊晾衣杆；随后胖橘猫砂盆铲屎冲水挂墙，银渐层顺手取下猫砂铲下锅翻炒",
                ending=f"千辛万苦做出热气腾腾的{hint}刚端上桌，村霸大鹅带大黄狗踹门把两猫逼墙角痛扁抢饭；黄昏两只缠满绷带的猫共饮「猫台」抱头痛哭",
                selected=True,
            )
        )

    for idx, c in enumerate(pool, start=len(result) + 1):
        if len(result) >= count:
            break
        result.append(
            IdeaItem(
                idea_id=f"idea_{idx}",
                dish=c["dish"],
                title=c["title"],
                hook=c["hook"],
                conflict=c["conflict"],
                ending=c["ending"],
                selected=True,
            )
        )
    return result
