from __future__ import annotations

import json
import random
import re
from typing import Any, Dict, List

from openai import AsyncOpenAI

from backend.config import load_settings
from backend.engine.style_learner import BUILTIN_STYLE_ID, load_style
from backend.engine.viral_dna import load_ip_bible
from backend.models import IdeaItem

# Curated high-craft idea pool: every idea enforces a strict causal chain
# (Setup / Foreshadowing -> Conflict -> Logical Comedic Payoff) with zero forced magical twists.
BUILTIN_IDEA_POOL: List[Dict[str, str]] = [
    {
        "dish": "酸菜铁锅炖大鹅",
        "title": "胖橘吹牛去抓村霸大鹅，结果炖了两小时掀锅只剩大白萝卜",
        "punchline": "嘴硬打脸 + 观众上帝视角错位：胖橘偷买冻鹅充数放门边吹牛，大黄狗顺门缝把真鹅红袋子叼走，两猫把隔壁同款袋子的大萝卜当鹅炖了两小时，弹幕全程急死笑死",
        "hook": "胖橘拍胸脯去村口抓村霸大白鹅，3秒被大鹅拧着屁股追出二里地，转场缠满绷带偷偷去集市扫码买了只冻鹅装进红塑料袋充数",
        "conflict": "回家后胖橘把红袋子随手放门边就跟银渐层吹牛炫耀，大黄狗悄悄顺门缝叼走装鹅的红袋子；胖橘回头顺手拎起旁边装大白萝卜的同款红袋子倒进大铁锅，还拿猫砂铲翻炒得一脸得意",
        "ending": "柴火猛炖出锅掀开木锅盖白烟滚滚，两猫拿筷子翻半天只捞出一根炖烂的大白萝卜；抬头见院墙外大黄狗正美滋滋啃冻鹅摇尾巴，两猫抱起「猫台」就着萝卜汤仰天大哭",
    },
    {
        "dish": "炭火滋滋烤羊排",
        "title": "胖橘嫌炭火小搬出大鼓风机，结果把洁癖媳妇吹成非洲黑猫",
        "punchline": "直男越帮越忙 + 辛苦给狗做嫁衣：帮倒忙把雪白银渐层吹成黑炭挨暴打，好不容易哄好烤出流油羊排，转身拿酒一秒被大黄狗端走只剩骨头",
        "hook": "银渐层刚给烤羊排刷好金黄蜂蜜，胖橘在旁边嫌炭火慢非要显摆，拎来超大号鼓风机对着炭盆开最大档猛吹",
        "conflict": "一秒间漫天炭灰卷着火星扑面而来，雪白的银渐层瞬间被吹成只剩两只绿眼睛的黑炭猫，抄起烤夹追着胖橘满院暴打，胖橘跪在盆前狂帮媳妇洗脸求饶",
        "ending": "好不容易把羊排烤得滋滋冒油摆上木桌，两猫得意转身进屋拿「猫台」庆祝，回来一看只剩一盘光骨头，大黄狗正翻出院墙冲他俩打了个响亮饱嗝",
    },
    {
        "dish": "柴火秘制红烧肉",
        "title": "讲究了一整集炖出油亮红烧肉，上桌踩中自己扔的菜叶全扣地上",
        "punchline": "洁癖大厨破功 + 真香定律：前期银渐层围裙擦桌仪式感拉满，偏偏胖橘不收拾地上的油菜叶酿成大祸；挨打前靠狂舔媳妇脸保命，下一秒两猫蹲水泥地上吃得比谁都香",
        "hook": "露天菜市场银渐层掏零钱跟肉贩优雅买葱讲价，怀里胖橘趁摊主找零顺口叼走案板最大块带皮五花肉拔腿狂奔",
        "conflict": "在家切肉时胖橘非要抢菜刀秀刀工，一刀劈歪把配菜碗震翻撒了一地油渍菜叶也没收拾，只顾着偷吃焦糖肉块被银渐层连环巴掌拍老实",
        "ending": "用猫砂铲收汁出锅色泽红亮诱人，胖橘骄傲端盘上桌一脚踩中自己刚才掉地上的油菜叶，啪唧整盘扣在水泥地；胖橘疯狂舔脸撒娇保命，下一秒两猫淡定端米饭蹲地上捡着吃真香",
    },
    {
        "dish": "麻辣爆炒小龙虾",
        "title": "胖橘偷偷往媳妇碗里倒半罐魔鬼辣，结果转盘记反精准坑死自己",
        "punchline": "恶作剧回旋镖：胖橘故意在锅里一半区域狂倒魔鬼辣想看媳妇出糗，盛盘端上桌一调头记混左右，自己一口闷下辣椒山抱着水缸狂灌水",
        "hook": "大盆刷小龙虾时胖橘吹牛铁爪不怕夹，伸爪抓最大一只结果被两只红钳死死夹住鼻尖，甩着尾巴满院疯跑撞翻洗虾盆",
        "conflict": "银渐层用猫砂铲爆炒小龙虾红油滚滚，胖橘趁媳妇转身拿蒜蓉，坏笑着往锅里靠媳妇那一侧偷偷倒进半罐特辣辣椒粉，满脑子想看媳妇辣哭",
        "ending": "龙虾盛进大铁盘上桌正好转了半圈，胖橘得意挑起面前最红最油的一只一口炫进嘴，三秒后脸红喷汗狂吐舌头一头扎进院子大水缸狂喝水，银渐层淡定剥虾喝「猫台」看戏",
    },
    {
        "dish": "秘制糖醋大排骨",
        "title": "老婆说少放一勺糖，胖橘手滑倒进整袋把夫妻俩粘成连体猫",
        "punchline": "厨房手抖惨案 + 物理社死：老婆比划「就放一勺糖」，胖橘倒进两斤白糖硬生生炒出强力拔丝胶水，想打架都被糖丝粘在一块动弹不得",
        "hook": "铁锅热油准备炒糖色，银渐层严肃比划「就放一小勺白糖」，胖橘单爪拎着整袋白糖高空耍帅倾倒，袋底一裂整整两斤糖全砸进热油锅",
        "conflict": "滚烫糖浆瞬间拉出三米长黏稠拔丝网，银渐层急着拿猫砂铲救场连铲带爪粘在锅里，胖橘去拉媳妇反把两只猫的爪子和胡须死死缠成连体猫",
        "ending": "夫妻俩挣扎半天实在撕不开糖丝，干脆一脸生无可恋并排挤在一条矮板凳上，凑到锅边轮流直接用嘴啃拔丝排骨，嚼了两口居然还点头觉得挺脆",
    },
    {
        "dish": "农村大锅地锅鸡",
        "title": "胖橘贴饼子啪一声糊媳妇脸上，出门忘插栓被大公鸡团灭一锅端",
        "punchline": "前文留隐患 + 帮倒忙连环翻车：开头拔了村霸大公鸡尾毛逃回家忘插门栓，中段贴玉米饼又糊媳妇一脸挨暴打，结尾仇家顺着没锁的门直捣灶台全端走",
        "hook": "两猫潜入鸡窝抓土鸡，胖橘紧张抓偏把村霸大公鸡的尾毛拔了一大把，被暴怒大公鸡追到家门口才甩掉，仓促关院门却忘了插门栓",
        "conflict": "柴火大铁锅炖鸡准备贴玉米饼子，银渐层示范拍平贴锅边，胖橘学着猛力一甩，湿滑面团飞出锅沿啪一声严严实实糊在银渐层整张高冷脸上",
        "ending": "好不容易把饼子烤到金黄焦脆刚掀锅盖，没插栓的院门被砰一声撞开，秃尾大公鸡带着两只大鹅冲进来把两猫逼上墙头，把锅边一圈金黄玉米饼啄得干干净净，双猫喝「猫台」痛哭",
    },
    {
        "dish": "炭烤蒜蓉大生蚝",
        "title": "胖橘嫌开蚝刀慢抡红砖硬砸，生蚝没事家里的老木桌直接劈两半",
        "punchline": "大力出奇迹翻车 + 嘴硬硬凹仪式感：嫌工具麻烦用砖头蛮干把家里唯一饭桌砸塌了，偏偏两猫挨完打还要硬撑米其林格调，拿砖垫着破桌板看走秀干饭",
        "hook": "银渐层递给胖橘一把精致开蚝刀，胖橘嫌太慢不屑扔一边，随手抄起墙角一块厚红砖高高举起准备一砖开壳",
        "conflict": "胖橘使出吃奶力气一砖砸下，大生蚝壳硬得毫发无损，咔嚓一声家里老木餐桌直接从正中间一劈两半塌成废木板，银渐层眯起死亡凝视抄起猫砂铲暴走",
        "ending": "挨完一顿毒打后，胖橘委屈拿两块红砖垫起断成两截的木桌板，摆上滋滋冒油的蒜蓉生蚝和「猫台」酒坛，还搬出老电视放T台走秀，两猫戴墨镜在危房破桌前优雅碰杯",
    },
    {
        "dish": "柴火炖大胖头鱼",
        "title": "胖橘河边炫耀大鱼把手机甩河里，回家撒盐手一抖倒出座雪山",
        "punchline": "典型「活没干多少、祸闯一连串」的猪队友老公：钓完鱼自拍甩丢手机、切菜吹风毁葱花、最后想表现撒盐又拧松了盖子全倒进汤里，完美戳中夫妻做饭血压槽点",
        "hook": "河边合力拖上一条比猫还长的大胖头鱼，胖橘兴奋地单爪拎鱼单爪举手机录自拍炫耀，鱼尾猛一抽直接把手机打飞扑通掉进河心",
        "conflict": "回家备菜时银渐层刚切好整齐葱花姜丝，胖橘拿吹风机蹲在案板旁狂吹湿毛，一阵大风把整板葱花吹成漫天绿雪全糊在银渐层脸上",
        "ending": "好不容易炖出奶白浓鱼汤，胖橘想将功补过主动撒盐，一抖把没拧紧的盐罐盖全倒进锅堆成雪山；两猫面面相觑试喝一口咸到五官扭曲，只能拿「猫台」配凉白开狂冲",
    },
    {
        "dish": "农家腊肉竹筒焖饭",
        "title": "银渐层叮嘱竹筒要钻透气孔，胖橘偷懒封死结果炸了自己满脸饭",
        "punchline": "不听老婆劝当场现世报：前期偷懒跳过最关键的钻气孔步骤还把木塞锤死，结果高压竹筒在炭火里变礼炮，把腊肉饭糊满自己圆脸，媳妇直接拿勺从他脸上舀着吃",
        "hook": "两猫进山砍竹筒，银渐层提醒避开树冠马蜂窝，胖橘拍胸脯说准头一流，一锯下去竹竿精准砸中马蜂窝，两猫被蛰成圆滚滚包子脸狂奔回家",
        "conflict": "装腊肉糯米时银渐层再三叮嘱必须在竹节上钻个出气小孔，胖橘趁媳妇进屋拿「猫台」料酒嫌麻烦直接跳过，还拿木塞子使劲锤得严严实实扔进猛火炭堆",
        "ending": "腊肉香飘满院子，胖橘蹲在灶口馋得伸鼻孔贴近猛闻，砰一声高压竹筒炸开把油亮腊肉饭糊满胖橘整张脸；银渐层连眉头都没皱，淡定拿出铁勺直接从胖橘脸上舀饭吃",
    },
    {
        "dish": "砂锅玉米老母鸡汤",
        "title": "胖橘偷藏大鸡腿埋进猫砂盆，转头就被银渐层一铲子挖出来社死",
        "punchline": "老公藏私房肉当场社死 + 猫砂铲神呼应：以为猫砂盆是自己地盘最安全，还装无辜反问媳妇鸡怎么少条腿，结果老婆一铲子精准挖出油纸包鸡腿，评论区直呼太真实",
        "hook": "金黄油亮的砂锅玉米老母鸡刚炖好，胖橘借口掀锅盖试咸淡，眼睛瞬间锁死最肥的大鸡腿，趁银渐层进屋拿碗飞快夹出一根包进油纸袋",
        "conflict": "胖橘慌不择路把油纸包大鸡腿埋进院角猫砂盆拍平沙子，坐回木桌前还一脸无辜指着砂锅问银渐层「这只鸡怎么天生只有一条腿？」",
        "ending": "银渐层冷笑一声啥也没说，转身拿起不锈钢猫砂铲走到猫砂盆两铲挖出油纸包大鸡腿当场亮证；下一秒胖橘头缠绷带被绑在板凳上，眼睁睁看银渐层独自炫完两根大鸡腿",
    },
    {
        "dish": "爆炒农家黄焖鸡",
        "title": "老婆让胖橘看五分钟火，胖橘刷手机把一锅黄焖鸡炖成黑煤球",
        "punchline": "全网夫妻共鸣痛点「就让你看五分钟火」：信誓旦旦立军令状，转头跷二郎腿刷美女猫走秀视频入迷，把硬菜烧成炭还要嘴硬强吃装「外焦里嫩」",
        "hook": "银渐层把色香味俱全的黄焖鸡下砂锅收汁，临去收衣服前严肃指着灶台叮嘱胖橘「盯住火，汤收干立刻撤柴」，胖橘立正敬礼满口保证",
        "conflict": "媳妇刚转身进屋，胖橘立刻跷二郎腿掏出手机刷猫界T台走秀看得口水直流，完全无视锅里滋啦焦糊声，直到滚滚黑烟冲上屋檐呛进鼻孔才吓得手忙脚乱",
        "ending": "银渐层冲回来掀开锅盖，一锅鲜嫩黄焖鸡变成漆黑发亮的碳烤煤球；胖橘慌忙夹起一块黑炭塞嘴里强颜欢笑装「外焦里嫩」，嚼得满嘴黑灰被银渐层拿猫砂铲追着满院跑",
    },
    {
        "dish": "柴火铁锅酸菜鱼",
        "title": "银渐层全程洁癖讲究得像大厨，收尾捞鱼却顺手抄起了猫砂铲",
        "punchline": "极致洁癖人设 × 猫砂铲终极反差（全网评论区必炸）：前半段银渐层疯狂嫌弃胖橘脏、强迫洗三遍爪，结果收尾捞鱼顺手拿了胖橘刚铲完猫砂挂墙上的铲子，两猫还互相夸格外入味",
        "hook": "银渐层戴上雪白小围裙准备做酸菜鱼，胖橘抓鱼蹭了一爪泥刚想递刀，就被严重洁癖的银渐层嫌弃推开强迫去水龙头搓了三遍爪子",
        "conflict": "备菜中途胖橘憋不住去院角猫砂盆方便完，认认真真用不锈钢猫砂铲铲完猫砂、在水龙头下象征性冲了两秒顺手挂回灶台边挂钩，一溜烟跑去摆碗筷",
        "ending": "柴火旺烧、雪白鱼片泼热油滋啦冒香，讲究了一整集的银渐层极其优雅地从灶台挂钩取下那把猫砂铲盛鱼装盘；两猫美滋滋喝了一口汤点头互夸「今天怎么格外有农家风味」",
    },
]


async def brainstorm_ideas(
    count: int = 5,
    topic_hint: str = "",
    style_id: str = BUILTIN_STYLE_ID,
    exclude_dishes: List[str] | None = None,
) -> List[IdeaItem]:
    """
    Generate N creative viral video concepts with strict causal comedy logic
    (Setup -> Conflict -> Logical Payoff) BEFORE spending any image/video budget.
    """
    count = max(1, min(10, int(count)))
    settings = load_settings()
    style_prof = load_style(style_id)
    excluded = set(exclude_dishes or [])

    if settings.llm_provider == "openai_compatible" and settings.llm_api_key.strip():
        try:
            bible = load_ip_bible()
            chars_brief = "；".join(
                f"{c['name']}（{c.get('personality', '')}）"
                for c in bible.get("characters", [])
            )
            client = AsyncOpenAI(
                api_key=settings.llm_api_key.strip(),
                base_url=settings.llm_base_url.strip(),
                timeout=50.0,
            )
            pacing = style_prof.internal_rules.get("pacing_note", "")
            scene = style_prof.internal_rules.get("scene_style_zh", "")
            sys_prompt = (
                f"你是抖音千万粉萌宠做饭短剧金牌喜剧编剧。当前风格：【{style_prof.name}】。\n"
                f"固定主角人设：{chars_brief}。\n"
                f"场景与节奏：{scene}；{pacing}\n\n"
                f"【喜剧创作铁律（每条创意必须严格遵守，否则判定不合格）】\n"
                f"1. 因果闭环，拒绝莫名其妙：结尾反转必须【情理之中、意料之外】——前面（开场或中段）必须埋下清晰可见的物理伏笔或性格缺陷，结尾只是把前面埋的雷引爆！\n"
                f"2. 必须先有真实可吐槽的「生活槽点/喜剧结构」，从以下 6 种高共鸣结构中轮换选用：\n"
                f"   - 嘴硬打脸型（吹牛白嫖/省钱→被追打→偷偷扫码买成品充数）\n"
                f"   - 观众上帝视角错位型（观众提前看到食材被狗叼走/糖当盐倒/猫砂铲刚铲完砂挂灶台，两猫浑然不觉一脸陶醉，结尾揭晓爆笑）\n"
                f"   - 夫妻厨房痛点放大镜（让老公看五分钟火结果刷手机烧成炭、让少放一勺盐结果手抖倒半罐、嫌工具慢用砖砸劈餐桌）\n"
                f"   - 恶作剧回旋镖型（想偷偷整蛊对方/藏私房肉，结果记错位置或被抓现行精准坑到自己）\n"
                f"   - 洁癖破功/真香定律型（全程讲究仪式感最后菜扣水泥地上，撒娇保命后蹲地上捡着吃真香）\n"
                f"   - 前文留隐患做嫁衣型（开头惹了村霸大公鸡/大黄狗又忘锁院门，辛苦炖好转身拿酒被仇家吃光只剩骨头）\n"
                f"3. 【严格禁区（绝对禁止出现以下反智烂梗）】：\n"
                f"   - 禁止违背物理常识的魔幻/低幼反转（例如：已经下锅炖熟的大鹅突然复活跳出锅、吃辣屁股喷火飞上天、小泥坑秒变游泳馆、猫抽燃烧的柴火当磨牙棒）；\n"
                f"   - 禁止凭空冒出角色库里没有的第三只猫或无前文铺垫的新生物（配角最多只允许 1 个与菜品/农村场景强相关的 NPC，如大黄狗、村霸大鹅、大公鸡、菜市场摊主）；\n"
                f"   - 禁止标题党文不对题，禁止把两段毫无因果关系的桥段硬拼在一起。\n"
                f"4. 【正反对比示例（仅作逻辑示范，严禁照抄示例桥段，必须结合当前菜品独立原创！）】：\n"
                f"   - ✗ 烂创意（纯为反转而反转）：炖大鹅中途火灭了，最后大鹅在锅里复活带着两只凭空出现的小鹅走了。（莫名其妙，没槽点）\n"
                f"   - ✓ 好创意（因果闭环+强槽点）：银渐层叮嘱胖橘看好最后五分钟火候别玩手机，胖橘满口答应转身刷手机把菜烧成炭；怕挨打偷偷扫码外卖买了份熟菜倒锅里充数，银渐层尝出不对顺手拿起灶边手机，屏幕上赫然停在「外卖已送达」订单页。（有伏笔、有生活槽点、合情合理）\n\n"
                f"请严格输出 JSON 数组，共 {count} 条互相不重复、笑点各异的创意（不要输出 JSON 以外的废话）：\n"
                f"[{{\"dish\":\"核心菜品(4-8字)\","
                f"\"title\":\"紧扣正文真实笑点的短视频标题(15-26字，严禁文不对题)\","
                f"\"punchline\":\"核心槽点与反转因果（一句话点明：用的什么喜剧套路、前文埋了什么因、结尾收了什么果、观众为什么笑/评论）\","
                f"\"hook\":\"开场钩子与前文伏笔（具体画面动作，1-2句话）\","
                f"\"conflict\":\"中段帮倒忙/激化矛盾（紧承开场、推动因果链，1-2句话）\","
                f"\"ending\":\"严密呼应前文伏笔的闭环结局与彩蛋（1-2句话，严禁玄学复活或凭空变物）\"}}]"
            )
            user_prompt = f"请帮我想 {count} 条逻辑自洽、接地气、评论区槽点拉满的新创意。"
            if topic_hint.strip():
                user_prompt += f" 主题/菜品方向偏向：{topic_hint.strip()}。"
            if excluded:
                user_prompt += f" 请避开这些已经做过的菜品：{', '.join(list(excluded)[:10])}。"

            resp = await client.chat.completions.create(
                model=settings.llm_model.strip(),
                messages=[
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.78,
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
                            punchline=str(it.get("punchline", "")).strip(),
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
        matched = [
            c
            for c in candidates
            if any(ch in (c["dish"] + c["title"] + c["hook"] + c.get("punchline", "")) for ch in hint if len(ch.strip()) > 0)
        ]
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
                title=f"银渐层让胖橘盯五分钟{hint}，胖橘刷手机烧成炭还嘴硬装香",
                punchline=f"夫妻厨房经典痛点「让你看个火」：胖橘拍胸脯保证看好{hint}，转头刷美女猫走秀把硬菜烧糊，挨打前强嚼黑炭嘴硬装香",
                hook=f"银渐层把色香味俱全的{hint}下柴火铁锅收汁，临去收衣服前严肃叮嘱胖橘看住最后五分钟火候，胖橘敬礼立军令状",
                conflict=f"媳妇刚进屋，胖橘跷二郎腿掏出手机刷猫界走秀看得入迷，全然不顾锅里浓烟滚滚，还顺手拿刚铲完猫砂的猫砂铲乱翻糊底的{hint}",
                ending=f"银渐层冲回院子掀锅盖只剩黑糊锅巴，胖橘强忍泪水夹一块焦黑塞嘴里夸「外焦里嫩」，嚼得满嘴黑灰被媳妇追打，最后两猫老实蹲院里配「猫台」啃白米饭",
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
                punchline=c.get("punchline", ""),
                hook=c["hook"],
                conflict=c["conflict"],
                ending=c["ending"],
                selected=True,
            )
        )
    return result
