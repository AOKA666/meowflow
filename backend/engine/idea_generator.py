from __future__ import annotations

import json
import random
import re
from typing import Any, Dict, List

from openai import AsyncOpenAI

from backend.config import load_settings
from backend.engine.style_learner import BUILTIN_STYLE_ID, load_style
from backend.models import IdeaItem

# Rich curated idea pool for zero-cost fallback or instant brainstorming
BUILTIN_IDEA_POOL: List[Dict[str, str]] = [
    {
        "dish": "炭火滋滋烤羊排",
        "title": "两猫披草垛偷羊反被顶穿砖墙，最后在房顶喝猫台炫烤羊排",
        "hook": "两猫套着稻草堆鬼祟潜行偷羊，被暴躁大绵羊一头顶飞直接撞穿红砖墙",
        "conflict": "胖橘拿大鼓风机猛吹炭火，把银渐层直接吹成浑身乌黑的非洲黑猫",
        "ending": "大黄狗带全村土狗围住院门，两猫连夜打包烤羊排爬上房顶碰杯喝猫台",
    },
    {
        "dish": "麻辣爆炒小龙虾",
        "title": "胖橘拿脚趾钓龙虾被夹跳迪斯科，最后竟辣到喷射起飞",
        "hook": "胖橘自信把脚趾伸进河里当诱饵钓龙虾，瞬间被十只大红钳子夹满全身跳魔性迪斯科",
        "conflict": "刷龙虾时胖橘把整瓶洗衣液当料酒倒进大盆，吹出满院子彩虹泡泡被银渐层暴打",
        "ending": "刚出锅就被蹭饭蓝猫端走半盘，胖橘抢着吞下最辣一只直接屁股冒烟喷射升空",
    },
    {
        "dish": "酸菜铁锅炖大鹅",
        "title": "胖橘拿八格亚露套麻袋偷村霸大鹅，开锅后两猫集体傻眼",
        "hook": "胖橘举着「八格亚露」试图套麻袋绑架村霸大白鹅，反被大白鹅扇翅膀追着满村飞",
        "conflict": "腌酸菜时胖橘脚滑一头栽进酸菜大缸，捞出来浑身挂满酸菜丝委屈舔爪",
        "ending": "猫砂铲翻炒炖好掀开木锅盖，大白鹅竟然淡定从锅边探头看热闹——原来锅里炖的是大萝卜",
    },
    {
        "dish": "农家腊肉竹筒焖饭",
        "title": "砍竹子砸中马蜂窝变包子脸，竹筒烤成礼炮糊了胖橘一脸",
        "hook": "两猫进山砍竹子，胖橘锯倒竹子精准砸中树上大马蜂窝，两猫被蛰成圆滚滚包子脸狂奔",
        "conflict": "洗米时胖橘用力过猛一抖簸箕，把整盆白米扬成了农村院子里的漫天大雪",
        "ending": "竹筒在柴火里烤太久砰一声像礼炮炸开，油亮腊肉饭糊满胖橘全脸，银渐层淡定拿勺从它脸上舀着吃",
    },
    {
        "dish": "秘制糖醋大排骨",
        "title": "菜市场双猫配合零元购，炒糖色竟拉出三米蜘蛛网缠住两猫",
        "hook": "露天菜市场银渐层优雅付钱买一根葱，背后提着胖橘一口叼走一整扇五花大排骨狂奔",
        "conflict": "炒糖色时胖橘把整袋白糖全倒铁锅，结果拉出三米长拔丝蜘蛛网把两只猫死死粘在一起",
        "ending": "戴上墨镜搬出老式收音机，在泥巴院子里配「猫台」吃出米其林西餐的荒诞仪式感",
    },
    {
        "dish": "农村大锅地锅鸡",
        "title": "贴玉米饼子贴到媳妇脸上，最后被大公鸡复仇团一锅端走",
        "hook": "胖橘骑着儿童三轮车在土路上演漂移偷鸡，结果一头扎进稻草堆只剩屁股在外面晃",
        "conflict": "锅边贴饼子时胖橘手滑把一块滚烫面团啪一声糊在银渐层脸上，直接触发院子追杀令",
        "ending": "大公鸡带着两只村霸大鹅踹门寻仇把两猫逼到墙角，抢走整锅地锅鸡，双猫缠绷带喝猫台痛哭",
    },
    {
        "dish": "炭烤蒜蓉大生蚝",
        "title": "胖橘用砖头砸生蚝砸碎自家木桌，烤完竟在雨中看走秀干饭",
        "hook": "海边赶海胖橘踩进淤泥拔不出腿，银渐层拿麻绳绑电动三轮硬拽直接把它拔成火箭飞上天",
        "conflict": "撬生蚝撬不开，胖橘抡起红砖全力一砸，生蚝毫发无损，家里老木桌直接一劈两半",
        "ending": "刚烤好蒜蓉滋滋冒油，胖橘又把半罐辣椒面全扣上去；转场雨中大电视放维密走秀，两猫淡定碰杯炫饭",
    },
    {
        "dish": "东北大鹅铁锅乱炖",
        "title": "冬天柴火灶炖粉条，胖橘偷吃冻梨崩掉门牙还把锅砸翻",
        "hook": "雪地里胖橘用铁锹滑雪偷白菜，刹车失灵连猫带车直接铲进大黄狗的狗窝里",
        "conflict": "胖橘把整块没解冻的硬冻肉直接往热油锅里一扔，油花炸成烟花，银渐层气得拿猫砂铲追着敲",
        "ending": "一锅热气腾腾乱炖出锅，胖橘端菜踩到菜叶滑倒整锅摔地，疯狂舔媳妇脸撒娇后两猫蹲地上真香炫饭",
    },
    {
        "dish": "古法荷叶叫花鸭",
        "title": "胖橘偷荷叶掉进池塘变落汤猫，土堆和泥又搞出离谱操作",
        "hook": "荷花塘边胖橘伸爪够最大片荷叶，重心不稳扑通掉进绿藻池塘，爬上来活像一只绿色水怪",
        "conflict": "裹黄泥时胖橘站在土堆顶上鬼祟操作被银渐层闻出不对劲，两猫瞬间在泥堆上滚成泥球互殴",
        "ending": "砖头敲开焦香泥壳掀开荷叶流油爆香，结果大白鸭带着鸭群排着队冲进院子抢走烤鸭锁上门",
    },
    {
        "dish": "爆炒农家黄焖鸡",
        "title": "胖橘拿吹风机当鼓风机生火，结果把半个院子吹成沙尘暴",
        "hook": "两猫躲在玉米垛后拿抄网抓大土鸡，胖橘手抖把抄网直接扣在了银渐层头上",
        "conflict": "生柴火时胖橘拿吹风机开最大档猛吹灶膛，滚滚黑灰倒灌喷了银渐层满脸黑煤灰",
        "ending": "银渐层把胖橘五花大绑吊在木桩上，自己和蹭饭蓝猫坐在灶台前香香干完三碗黄焖鸡泡饭",
    },
    {
        "dish": "秘制麻辣烤全鱼",
        "title": "河边钓大鱼举手机自拍把手机甩河里，心肺复苏吐出手机",
        "hook": "河边钓鱼大鱼咬钩直接把两猫拽进水里，湿漉漉爬上岸举手机自拍时胖橘手滑把手机甩进河",
        "conflict": "刮鱼鳞时胖橘在旁拿扫把跳舞唱神曲捣乱，被银渐层一拖鞋精准爆头老实坐好",
        "ending": "铁架炭火烤鱼滋滋冒油，胖橘偷撒半瓶「八格亚露」诡异调料，两猫吃完竟同时跳起魔性舞蹈",
    },
    {
        "dish": "柴火大锅红烧猪蹄",
        "title": "猪圈敲大猪反被追三条街，出锅后胖橘一口吞下整只烫嘴猪蹄",
        "hook": "猪圈里银渐层递木棍让胖橘先上，胖橘一棍敲醒大肥猪被满圈狂追，银渐层早早爬栅栏看戏",
        "conflict": "炖猪蹄放冰糖时胖橘趁机抓了一把塞嘴里，结果被粘得张不开嘴只能呜呜比划挨耳光",
        "ending": "红亮软糯猪蹄配「猫台」上桌，两猫吃饱躺竹椅打呼噜，胖橘打哈欠喷蒜味被银渐层一脚踹下椅子",
    },
]


async def brainstorm_ideas(
    count: int = 5,
    topic_hint: str = "",
    style_id: str = BUILTIN_STYLE_ID,
    exclude_dishes: List[str] | None = None,
) -> List[IdeaItem]:
    """
    Generate N creative viral video concepts for user review BEFORE spending any
    video/audio generation budget. Uses configured LLM if available, otherwise
    uses curated high-comedy pool tailored to the hint.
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
                f"你是抖音千万粉萌宠短剧金牌策划。当前选用创作风格：【{style_prof.name}】。\n"
                f"内部画面与节奏参考：{scene}；{pacing}\n"
                f"请严格输出 JSON 数组，共 {count} 条互相不重复、极具爆款潜力的短视频创意（不要多余废话）：\n"
                f"[{{\"dish\":\"核心菜品/主题(4-8字)\",\"title\":\"吸睛短视频标题(15-24字)\","
                f"\"hook\":\"0-3秒强视觉冲突开场钩子(一句话)\","
                f"\"conflict\":\"中段帮倒忙/作死翻车核心笑点(一句话)\","
                f"\"ending\":\"结尾神反转与情绪彩蛋(一句话)\"}}]"
            )
            user_prompt = f"请帮我想 {count} 条全新高笑点创意。"
            if topic_hint.strip():
                user_prompt += f" 主题方向偏向：{topic_hint.strip()}。"
            if excluded:
                user_prompt += f" 请避开这些已经做过的菜品：{', '.join(list(excluded)[:10])}。"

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
                            dish=str(it.get("dish", f"特色美食{idx}")).strip(),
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

    # Built-in instant creative brainstormer (prioritize hint matches + unseen dishes)
    hint = topic_hint.strip()
    candidates = list(BUILTIN_IDEA_POOL)
    random.shuffle(candidates)

    if hint:
        # Boost matching ideas first, and if user gave a specific custom theme/ingredient, synthesize custom ideas too
        matched = [c for c in candidates if any(ch in (c["dish"] + c["title"] + c["hook"]) for ch in hint if len(ch.strip()) > 0)]
        unmatched = [c for c in candidates if c not in matched]
        candidates = matched + unmatched

    fresh = [c for c in candidates if c["dish"] not in excluded]
    pool = fresh + [c for c in candidates if c not in fresh]

    result: List[IdeaItem] = []
    # If user typed a specific topic like "海鲜" or "火锅" not covered directly, craft 1-2 bespoke concepts first
    if hint and len(hint) <= 12 and not any(hint in c["dish"] for c in pool[:2]):
        result.append(
            IdeaItem(
                idea_id="idea_custom_1",
                dish=f"农家柴火{hint}",
                title=f"为了吃顿{hint}，胖橘夫妇农村院子里彻底闹翻了！",
                hook=f"两猫为了搞到顶级{hint}食材，开蓝色电动三轮抢道翻进泥水沟滚成泥猴还在互殴",
                conflict=f"备菜时胖橘帮倒忙打翻调料罐，还顺手把刚洗好的猫砂铲递给媳妇当锅铲",
                ending=f"千辛万苦出锅香气四溢，村霸大鹅带队闯门抢饭，双猫缠满绷带举碗喝「猫台」痛哭",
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
