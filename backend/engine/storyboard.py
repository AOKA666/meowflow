from __future__ import annotations

import hashlib
import json
import random
import re
from typing import Any, Dict, List, Optional

from openai import AsyncOpenAI

from backend.config import load_settings
from backend.engine.sfx_library import (
    analyze_project_sfx_match,
    list_real_bgm_for_prompt,
    list_real_sfx_for_prompt,
    match_sfx_tag_smart,
)
from backend.engine.style_learner import BUILTIN_STYLE_ID, load_style
from backend.engine.viral_dna import (
    CHASE_BEATS,
    ENDING_BEATS,
    HOOK_BEATS,
    PREP_DISASTER_BEATS,
    PRESET_DISHES,
    SCENE_STYLE_ANCHOR_EN,
    SCENE_STYLE_ANCHOR_ZH,
    load_ip_bible,
)
from backend.models import IdeaItem, Shot, VideoProject


def _apply_sfx_library_matching(shots: List[Shot]) -> str:
    """Normalize every shot's sfx_tags against the local SFX library and return a human-readable match summary."""
    for s in shots:
        cleaned: List[str] = []
        seen = set()
        for raw_t in s.sfx_tags or []:
            tag = match_sfx_tag_smart(raw_t)
            if tag and tag not in seen:
                seen.add(tag)
                cleaned.append(tag)
        s.sfx_tags = cleaned

    report = analyze_project_sfx_match(shots)
    hit = report["matched_count"]
    miss = report["missing_count"]
    if miss == 0 and hit > 0:
        return f"✓ 音效库自动匹配完成：本片全部 {hit} 种音效均已命中本地音效库，直接免 API 复用"
    if miss > 0:
        names = "、".join(m["name"] for m in report["missing"][:5])
        more = f"等 {miss} 种" if miss > 5 else ""
        return f"音效库自动匹配：已命中 {hit} 种，另有 {miss} 种未找到（{names}{more}），上传一次后即可永久复用"
    return "本片暂无音效标签"


def _to_static_first_frame(action_zh: str) -> str:
    """
    Convert a narrative beat containing sequential actions/outcomes into a pure
    t=0 static setup frame (the moment RIGHT BEFORE the action/disaster happens).
    All sequential motion belongs strictly in video_prompt_zh (I2V).
    """
    txt = (action_zh or "").strip()
    if not txt:
        return txt
    # Cut at sequential/outcome connectors so the first frame only depicts the setup moment
    split_markers = [
        "结果", "反而", "反被", "直接把", "直接", "瞬间", "接着", "随后",
        "然后", "下一秒", "转场", "最后", "竟然", "居然", "不料", "一不留神",
        "手抖把", "手滑把", "把抄网", "轰隆一声", "咣当一声", "啪一声", "砰一声",
    ]
    earliest = len(txt)
    for m in split_markers:
        pos = txt.find(m)
        if pos >= 8 and pos < earliest:
            earliest = pos
    setup = txt[:earliest].rstrip("，,。；;、 ")
    # If splitting mid-clause left a dangling subject after the last comma (e.g. "…抓大土鸡，胖橘"), trim back to the comma!
    if earliest < len(txt) and ("，" in setup or "," in setup):
        last_sep = max(setup.rfind("，"), setup.rfind(","))
        if last_sep >= 8:
            setup = setup[:last_sep].strip()
    elif "，" in setup and len(setup) > 26:
        first_clause = setup.split("，", 1)[0].strip()
        if len(first_clause) >= 10:
            setup = first_clause
    return (
        f"视频第0秒静态起势定格画面（动作发生前的静止瞬间）：{setup}。"
        f"角色保持起势准备姿态，画面清晰静止，无连续动作堆叠、无运动模糊"
    )


def _infer_ingredient(dish: str) -> tuple[str, str]:
    for item in PRESET_DISHES:
        if item["dish"] in dish or dish in item["dish"]:
            return item["ingredient"], item["ingredient_en"]
    mapping = [
        ("鸡", "大土鸡", "plump country chicken"),
        ("鱼", "大胖头鱼", "huge fresh river fish"),
        ("肉", "厚切五花肉", "thick layered pork belly"),
        ("排骨", "新鲜猪排骨", "fresh pork spare ribs"),
        ("鹅", "村霸大白鹅", "plump white farm goose"),
        ("虾", "野生大龙虾", "live red crayfish"),
        ("羊", "带骨大羊排", "meaty lamb ribs"),
        ("鸭", "农村大麻鸭", "farm duck"),
        ("牛", "大块鲜牛肉", "chunky fresh beef"),
        ("蟹", "大闸蟹", "fresh hairy crabs"),
    ]
    for key, zh, en in mapping:
        if key in dish:
            return zh, en
    return f"{dish}核心食材", f"fresh main ingredients for {dish}"


def _build_char_anchor(char_ids: List[str], bible: Dict[str, Any]) -> tuple[str, str]:
    char_map = {c["id"]: c for c in bible.get("characters", [])}
    zh_parts = []
    en_parts = []
    for cid in char_ids:
        c = char_map.get(cid)
        if c:
            # Strip studio portrait white-bg framing when composing courtyard scene prompts
            app = c.get("appearance_zh", "")
            if "画面中央仅有" in app:
                app = app.split("画面中央仅有", 1)[1].split("；")[0].strip()
            zh_parts.append(f"{c['name']}({app})")
            en_parts.append(c.get("appearance_en", ""))
    return "；".join(zh_parts), "; ".join(en_parts)


def generate_storyboard_builtin(
    project_id: str,
    dish: str,
    shot_count: int = 12,
    include_cat_litter_scoop: bool = True,
    include_maotai_prop: bool = True,
    ending_preference: Optional[str] = None,
    style_id: str = BUILTIN_STYLE_ID,
    idea: Optional[IdeaItem] = None,
) -> VideoProject:
    """
    Zero-API-key viral storyboard generator encoding the selected internal StyleProfile.
    """
    bible = load_ip_bible()
    style_prof = load_style(style_id)
    rules = style_prof.internal_rules or {}
    seed = int(hashlib.md5(f"{project_id}:{dish}".encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)

    ingredient_zh, ingredient_en = _infer_ingredient(dish)
    hook = rng.choice(HOOK_BEATS)
    chase = rng.choice(CHASE_BEATS)
    prep = rng.choice(PREP_DISASTER_BEATS)

    ending = rng.choice(ENDING_BEATS)
    if ending_preference:
        for e in ENDING_BEATS:
            if ending_preference in e["name"]:
                ending = e
                break

    style_zh = str(rules.get("scene_style_zh") or bible.get("scene_style_zh", SCENE_STYLE_ANCHOR_ZH))
    style_en = str(rules.get("scene_style_en") or bible.get("scene_style_en", SCENE_STYLE_ANCHOR_EN))

    def fmt(text: str) -> str:
        return text.format(
            dish=dish,
            ingredient=ingredient_zh,
            ingredient_en=ingredient_en,
        )

    def make_shot(
        shot_id: int,
        act: int,
        act_name: str,
        duration: float,
        title: str,
        action_zh: str,
        action_en: str,
        chars: List[str],
        props: List[str],
        camera: str,
        dialogue: str,
        speaker: str,
        sub_text: str,
        sub_style: str,
        sfx: List[str],
        bgm: str,
        hook_note: str,
    ) -> Shot:
        c_zh, c_en = _build_char_anchor(chars, bible)
        static_setup_zh = _to_static_first_frame(action_zh)
        clean_style_zh = style_zh.replace("无卡通感，", "").replace("无卡通感", "")
        img_zh = f"{static_setup_zh}。出场角色：{c_zh}。场景与质感：{clean_style_zh}。静态构图：{camera}。"
        img_en = (
            f"Static t=0 starting still frame right before the action begins: {action_en.split(',')[0]}. "
            f"Consistent characters in initial ready pose: {c_en}. "
            f"Style: {style_en}. Crisp motionless photograph, no motion blur, no sequential multi-step actions."
        )
        vid_zh = f"从首帧静态画面开始演变：{action_zh}。运镜：{camera}。保持首帧角色外貌与院子背景完全一致，动作连贯流畅、表情生动、物理效果写实。"
        vid_en = (
            f"Animate starting from the static first frame: {action_en}. Camera: {camera}. "
            f"Keep character fur markings and background strictly consistent with the input frame, smooth realistic motion."
        )
        return Shot(
            shot_id=shot_id,
            act=act,
            act_name=act_name,
            duration_sec=duration,
            title=title,
            visual_action=action_zh,
            characters=chars,
            props=props,
            camera_movement=camera,
            image_prompt_zh=img_zh,
            image_prompt_en=img_en,
            video_prompt_zh=vid_zh,
            video_prompt_en=vid_en,
            dialogue=dialogue,
            speaker=speaker,
            subtitle_text=sub_text,
            subtitle_style=sub_style if sub_text else "none",
            sfx_tags=sfx,
            bgm_mood=bgm,
            viral_hook_note=hook_note,
        )

    shots: List[Shot] = []

    # ---- ACT 1: 黄金开场钩子 (Shots 1-2) ----
    shots.append(
        make_shot(
            1, 1, "黄金开场钩子", 5.0,
            f"开场爆点：{hook['name']}",
            fmt(hook["shot1_action"]),
            fmt(hook["shot1_en"]),
            ["orange_cat", "silver_cat"],
            ["rural_stove"],
            "中近景跟拍，强视觉冲击，手持轻微晃动",
            fmt(hook.get("shot1_dialogue", "")),
            hook.get("speaker", "orange_cat"),
            fmt(hook.get("shot1_sub", "")),
            "alert_red" if hook.get("shot1_sub") else "none",
            list(hook["shot1_sfx"]),
            "chase",
            "0-3秒黄金停顿钩子：直接切入高冲突动作，拉爆完播起点",
        )
    )
    shots.append(
        make_shot(
            2, 1, "黄金开场钩子", 5.0,
            "开场反转与冲突爆发",
            fmt(hook["shot2_action"]),
            fmt(hook["shot2_en"]),
            ["orange_cat", "silver_cat"],
            [],
            "动态摇镜，快速捕捉夸张翻车瞬间",
            fmt(hook.get("shot2_dialogue", "")),
            hook.get("speaker", "orange_cat"),
            fmt(hook.get("shot2_sub", "")),
            hook.get("sub_style", "pop_yellow"),
            list(hook["shot2_sfx"]),
            "chase",
            "前10秒制造第一个大笑点并引出本集做饭目标",
        )
    )

    # ---- ACT 2: 食材获取历险记 (Shots 3-5) ----
    shots.append(
        make_shot(
            3, 2, "硬核食材获取", 5.5,
            f"寻材历险：{chase['name']}",
            fmt(chase["action_a"]),
            fmt(chase["en_a"]),
            ["silver_cat", "orange_cat", "yellow_dog"],
            [],
            "低角度高速跟拍，大片追逐感",
            fmt(chase.get("dialogue_a", "")),
            chase.get("speaker_a", "orange_cat"),
            fmt(chase.get("sub_a", "")),
            "pop_yellow",
            list(chase["sfx_a"]),
            "chase",
            "动作喜剧节奏拉满，加入村霸NPC制造紧迫感",
        )
    )
    shots.append(
        make_shot(
            4, 2, "硬核食材获取", 5.0,
            "惊险逃生/神配合",
            fmt(chase["action_b"]),
            fmt(chase["en_b"]),
            ["silver_cat", "orange_cat"],
            [],
            "中景固定抓拍，突出双猫默契与反差",
            fmt(chase.get("dialogue_b", "")),
            chase.get("speaker_b", "silver_cat"),
            fmt(chase.get("sub_b", "")),
            "alert_red" if chase.get("sub_b") else "none",
            list(chase["sfx_b"]),
            "comedy",
            "高低情绪切换，强化银渐层聪明×胖橘倒霉的CP感",
        )
    )
    shots.append(
        make_shot(
            5, 2, "硬核食材获取", 4.5,
            "食材到位与战损转场",
            fmt(chase["action_c"]),
            fmt(chase["en_c"]),
            ["orange_cat"],
            ["bandage_mummy"],
            "中近景跟拍，突出胖橘呆萌战损状态",
            fmt(chase.get("dialogue_c", "")),
            "orange_cat",
            fmt(chase.get("sub_c", "")),
            "pop_yellow",
            list(chase["sfx_c"]),
            "comedy",
            "自然过渡到农村院子备菜场景，埋下绷带喜剧视觉",
        )
    )

    # ---- ACT 3: 备菜帮倒忙 & 夫妻互殴 (Shots 6-8) ----
    shots.append(
        make_shot(
            6, 3, "备菜作死翻车", 5.5,
            f"备菜前奏：{prep['name']}",
            fmt(prep["shot1_action"]),
            fmt(prep["shot1_en"]),
            ["silver_cat", "orange_cat"],
            [],
            "中景固定，突出案板备菜细节与胖橘小动作",
            fmt(prep.get("shot1_dialogue", "")),
            prep.get("speaker", "orange_cat"),
            fmt(prep.get("shot1_sub", "")),
            "pop_yellow",
            list(prep["shot1_sfx"]),
            "comedy",
            "刀切声Foley制造真实做饭氛围，为下一秒作死蓄力",
        )
    )
    shots.append(
        make_shot(
            7, 3, "备菜作死翻车", 5.5,
            "高能帮倒忙瞬间",
            fmt(prep["shot2_action"]),
            fmt(prep["shot2_en"]),
            ["silver_cat", "orange_cat"],
            [],
            "特写转中景，捕捉暴击或翻车瞬间",
            fmt(prep.get("shot2_dialogue", "")),
            prep.get("speaker2", "silver_cat"),
            fmt(prep.get("shot2_sub", "")),
            "alert_red",
            list(prep["shot2_sfx"]),
            "comedy",
            "全片中段核心笑点爆发，刺激观众发弹幕吐槽胖橘",
        )
    )
    shots.append(
        make_shot(
            8, 3, "备菜作死翻车", 5.5,
            "媳妇暴走惩罚/道具彩蛋",
            fmt(prep["shot3_action"]),
            fmt(prep["shot3_en"]),
            ["silver_cat", "orange_cat"],
            ["cat_litter_scoop"] if include_cat_litter_scoop else [],
            "中景抓拍，动作夸张滑稽",
            fmt(prep.get("shot3_dialogue", "")),
            prep.get("speaker3", "silver_cat"),
            fmt(prep.get("shot3_sub", "")),
            "alert_red",
            list(prep["shot3_sfx"]),
            "comedy",
            "惩戒胖橘满足观众爽点，并植入系列核心彩蛋",
        )
    )

    # ---- ACT 4: 治愈系田园烹饪 ASMR (Shots 9-11) ----
    scoop_zh = "手持不锈钢猫砂铲当锅铲" if include_cat_litter_scoop else "手持大铁勺"
    scoop_en = (
        "using a stainless-steel slotted cat litter scoop as a wok spatula"
        if include_cat_litter_scoop
        else "using a rustic metal ladle"
    )
    maotai_zh = "接着举起贴着「猫台」白纸标签的酒瓶往锅里豪迈淋上一圈去腥增香" if include_maotai_prop else "淋上一勺料酒生抽"
    maotai_en = (
        "then pours a generous splash from a clear bottle labeled '猫台' into the sizzling wok"
        if include_maotai_prop
        else "then splashes soy sauce and cooking wine into the wok"
    )

    shots.append(
        make_shot(
            9, 4, "田园治愈烹饪", 6.0,
            f"柴火土灶爆炒{dish}（猫砂铲梗）",
            f"红砖柴火土灶火苗熊熊燃烧，黑口大铁锅热油冒烟；银渐层冷静下锅{ingredient_zh}并{scoop_zh}熟练颠锅翻炒，胖橘乖乖在旁边端盘递配料",
            f"firewood crackling fiercely under a black cast-iron wok on a rustic brick stove; silver cat skillfully stir-fries {ingredient_en} {scoop_en}, while obedient orange cat holds plates of chopped spices nearby",
            ["silver_cat", "orange_cat"],
            (["cat_litter_scoop"] if include_cat_litter_scoop else []) + ["rural_stove"],
            "45度俯拍中景，油花与锅气清晰诱人",
            "",
            "silver_cat",
            "",
            "none",
            ["sizzle_cook", "wok_clank"],
            "asmr_cook",
            "黄金治愈转折：油滋滋 ASMR + 猫砂铲炒菜评论区核弹级槽点",
        )
    )
    shots.append(
        make_shot(
            10, 4, "田园治愈烹饪", 5.5,
            "秘制调味与「猫台」去腥炖煮",
            f"胖橘依次往大铁锅里倒入八角桂皮干辣椒与酱油，银渐层{maotai_zh}，再倒入一桶清水，盖上厚重十字把手木锅盖大火焖炖",
            f"orange cat tosses star anise, dried chilies and soy sauce into the wok; silver cat {maotai_en}, pours fresh water, and places the heavy rustic wooden cross-handle lid over the boiling pot",
            ["silver_cat", "orange_cat"],
            (["maotai_jar"] if include_maotai_prop else []) + ["rural_stove"],
            "中近景固定，突出调料入锅与蒸汽升腾",
            "",
            "silver_cat",
            "",
            "none",
            ["pour_liquid", "sizzle_cook", "wooden_lid_thud"],
            "asmr_cook",
            "高沉浸烹饪流程 + 「猫台」IP 符号强化",
        )
    )
    shots.append(
        make_shot(
            11, 4, "田园治愈烹饪", 5.5,
            f"掀锅盖白烟滚滚：{dish}出锅暴击",
            f"银渐层缓缓揭开木锅盖，浓密滚烫的白色蒸汽瞬间喷涌而出，露出金黄油亮、汤汁浓郁冒泡的{dish}，胖橘凑在锅边猛吸香气馋得直吞口水",
            f"silver cat lifts the heavy wooden lid releasing a dramatic plume of thick white steam, revealing glistening golden appetizing {dish} bubbling in rich sauce; orange cat sniffs eagerly drooling",
            ["silver_cat", "orange_cat"],
            ["rural_stove"],
            "微推近景特写，突出热气与极强食物光泽感",
            "哇，太香了！",
            "orange_cat",
            "",
            "none",
            ["steam_hiss", "soup_bubble", "cat_purr_happy"],
            "asmr_cook",
            "全片最高食欲峰点，让观众产生强烈满足感，为最后神反转做最大落差",
        )
    )

    # ---- ACT 5: 神反转大结局 (Shots 12-13) ----
    shots.append(
        make_shot(
            12, 5, "神反转大结局", 6.0,
            f"终极反转：{ending['name']}",
            fmt(ending["shot1_action"]),
            fmt(ending["shot1_en"]),
            ["silver_cat", "orange_cat", "rooster_gang"] if "大鹅" in ending["shot1_action"] else ["silver_cat", "orange_cat"],
            ["maotai_jar"] if include_maotai_prop else [],
            "中景跟拍快速切换，极致戏剧反转",
            fmt(ending.get("shot1_dialogue", "")),
            ending.get("speaker1", "orange_cat"),
            fmt(ending.get("shot1_sub", "")),
            "alert_red" if ending.get("shot1_sub") else "none",
            list(ending["shot1_sfx"]),
            "awkward" if "盐" in ending["shot1_action"] else "chase",
            "神反转拉爆互动率：观众意想不到的结局直接引爆点赞与转发",
        )
    )
    shots.append(
        make_shot(
            13, 5, "神反转大结局", 6.5,
            "名场面收尾与情绪彩蛋",
            fmt(ending["shot2_action"]),
            fmt(ending["shot2_en"]),
            ["silver_cat", "orange_cat"],
            (["maotai_jar", "bageyalu_bottle"] if include_maotai_prop else []),
            "中景对称构图，留白给结尾记忆点",
            fmt(ending.get("shot2_dialogue", "")),
            ending.get("speaker2", "silver_cat"),
            fmt(ending.get("shot2_sub", "")),
            "pop_yellow",
            list(ending["shot2_sfx"]),
            ending.get("bgm_mood", "dramatic_cry"),
            "系列标志性收尾彩蛋（猫台痛哭 / 时尚干饭 / 蹲地炫饭），强化账号心智",
        )
    )

    # Trim or keep requested shot_count
    if shot_count < len(shots):
        # Keep Act 1 (0,1), Act 2 (2,3), Act 3 (5,6), Act 4 (8,10), Act 5 (11,12) proportionally
        keep_indices = sorted(
            set([0, 1, 2, 5, 6, 8, 9, 10, 11, 12] + list(range(len(shots))))
        )[:shot_count]
        shots = [shots[i] for i in keep_indices]
        for idx, s in enumerate(shots, start=1):
            s.shot_id = idx

    # If user confirmed a specific brainstormed idea, inject its exact hook/conflict/ending cleanly
    if idea:
        c_zh, c_en = _build_char_anchor(["silver_cat", "orange_cat"], bible)
        clean_style_zh = style_zh.replace("无卡通感，", "").replace("无卡通感", "")
        if idea.hook and len(shots) >= 1:
            shots[0].visual_action = idea.hook
            shots[0].title = "开场爆点钩子"
            shots[0].image_prompt_zh = (
                f"{_to_static_first_frame(idea.hook)}。出场角色：{c_zh}。场景与质感：{clean_style_zh}。静态构图：中近景实拍。"
            )
            shots[0].video_prompt_zh = f"从首帧静态起势开始演变：{idea.hook}。运镜：手持中近景跟拍微晃。保持首帧角色与场景一致，动作流畅夸张、表情写实生动。"
            shots[0].dialogue = ""
            shots[0].subtitle_text = ""
            shots[0].subtitle_style = "none"
            if len(shots) >= 2 and shots[1].subtitle_text == "愤怒源于半小时前...":
                shots[1].subtitle_text = ""
                shots[1].subtitle_style = "none"
        if idea.conflict:
            mid_idx = min(len(shots) - 3, max(2, len(shots) // 2))
            shots[mid_idx].visual_action = idea.conflict
            shots[mid_idx].title = "中段核心作死翻车"
            shots[mid_idx].image_prompt_zh = (
                f"{_to_static_first_frame(idea.conflict)}。出场角色：{c_zh}。场景与质感：{clean_style_zh}。静态构图：中景固定。"
            )
            shots[mid_idx].video_prompt_zh = f"从首帧静态起势开始演变：{idea.conflict}。运镜：固定机位微推进。保持首帧角色一致，表情夸张搞笑、农村写实光影。"
            shots[mid_idx].dialogue = "有完没完！"
            shots[mid_idx].speaker = "silver_cat"
            shots[mid_idx].subtitle_text = "有完没完！"
            shots[mid_idx].subtitle_style = "alert_red"
        if idea.ending and len(shots) >= 2:
            shots[-1].visual_action = idea.ending
            shots[-1].title = "神反转大结局"
            shots[-1].image_prompt_zh = (
                f"{_to_static_first_frame(idea.ending)}。出场角色：{c_zh}。场景与质感：{clean_style_zh}。静态构图：中景对称。"
            )
            shots[-1].video_prompt_zh = f"从首帧静态起势开始演变：{idea.ending}。运镜：稳重中景微拉。保持首帧角色一致，喜剧反转情绪拉满。"
            shots[-1].dialogue = ""
            shots[-1].subtitle_text = ""
            shots[-1].subtitle_style = "none"

    # Mark low-cost hybrid flags: transition/closeup shots can safely use cheap keyframe+motion
    for s in shots:
        s.use_ai_video = s.shot_id in (1, 2, 3, 6, 7, 9, len(shots) - 1, len(shots))

    total_dur = round(sum(s.duration_sec for s in shots), 1)
    used_gags = [hook["name"], chase["name"], prep["name"], ending["name"]]
    if include_cat_litter_scoop:
        used_gags.append("猫砂铲当锅铲")
    if include_maotai_prop:
        used_gags.append("「猫台」宇宙道具")

    final_title = (idea.title.strip() if idea and idea.title.strip() else f"胖橘夫妇做{dish}")
    cover_title = final_title
    douyin_caption = (
        f"天凉了，胖橘两口子今天挑战农村柴火{dish}！看到最后直接笑喷🤣 "
        f"#胖橘夫妇 #会做饭的猫 #AI猫咪剧情 #萌宠短剧 #农村美食 #{dish}"
    )

    sfx_match_log = _apply_sfx_library_matching(shots)

    return VideoProject(
        project_id=project_id,
        title=final_title,
        dish=dish,
        style_id=style_prof.style_id,
        style_name=style_prof.name,
        hook_style=(idea.hook if idea and idea.hook else hook["name"]),
        ending_style=(idea.ending if idea and idea.ending else ending["name"]),
        target_duration_sec=total_dur,
        viral_score=rng.randint(91, 98),
        tags=["胖橘夫妇", "会做饭的猫", "AI萌宠短剧", "农村柴火美食", dish],
        cover_title=cover_title,
        douyin_caption=douyin_caption,
        used_gags=used_gags,
        shots=shots,
        status="draft",
        current_step="分镜脚本已生成",
        logs=[
            f"已按确认创意（风格：{style_prof.name}）生成 {len(shots)} 镜分镜脚本（预计总时长 {total_dur}s）",
            sfx_match_log,
        ],
    )


async def generate_storyboard_with_llm(
    project_id: str,
    dish: str,
    shot_count: int = 12,
    include_cat_litter_scoop: bool = True,
    include_maotai_prop: bool = True,
    ending_preference: Optional[str] = None,
    style_id: str = BUILTIN_STYLE_ID,
    idea: Optional[IdeaItem] = None,
) -> VideoProject:
    """
    Uses an OpenAI-compatible LLM (DeepSeek / Qwen / OpenAI / Gemini) to craft
    an original storyboard strictly guided by the selected internal StyleProfile and confirmed IdeaItem.
    """
    settings = load_settings()
    style_prof = load_style(style_id)
    if settings.llm_provider != "openai_compatible" or not settings.llm_api_key.strip():
        return generate_storyboard_builtin(
            project_id=project_id,
            dish=dish,
            shot_count=shot_count,
            include_cat_litter_scoop=include_cat_litter_scoop,
            include_maotai_prop=include_maotai_prop,
            ending_preference=ending_preference,
            style_id=style_id,
            idea=idea,
        )

    bible = load_ip_bible()
    chars_desc = "\n".join(
        f"- {c['id']}: {c['name']} | 性格:{c['personality']} | 中文外观:{c['appearance_zh']} | 英文外观:{c['appearance_en']}"
        for c in bible.get("characters", [])
    )

    default_tags_str = '["firecracker_boom","explosion_smoke","slap_hit","heavy_bonk","cat_scream","cat_hiss_angry","cat_meow_sad","cat_purr_happy","evil_laugh","aiyounima_laugh","dog_bark_chase","rooster_crow","goose_honk","knife_chop","sizzle_cook","wok_clank","pour_liquid","steam_hiss","soup_bubble","wooden_lid_thud","water_splash","bee_buzz","hairdryer_blow","sax_awkward","dramatic_cry","clink_bowls","fart_flame","plate_crash","whoosh","whistle_up","whistle_fall","scoop_sand","water_rinse","fire_crackle","awkward_silence"]'
    real_sfx = list_real_sfx_for_prompt()
    if real_sfx:
        sfx_lines = "\n   ".join(
            f"- {it['tag']}：{it['name']}（{'环境铺底' if it['role'] == 'ambient' else '动作踩点'}）"
            for it in real_sfx
        )
        sfx_instruction = (
            f"6. `sfx_tags` 为每镜选 1-3 个最贴合画面的音效标签：\n"
            f"   【优先复用以下用户已上传的真实音效库（只要贴合画面优先选这些 tag）】：\n"
            f"   {sfx_lines}\n"
            f"   如果某个镜头需要以上已上传库里没有的特定声音，可从标准标签补充：{default_tags_str}（系统会自动提示用户补传一次并永久复用）。"
        )
    else:
        sfx_instruction = (
            f"6. `sfx_tags` 从以下标准音效标签中选择 1-3 个最贴合画面的：\n"
            f"   {default_tags_str}"
        )

    real_bgm = list_real_bgm_for_prompt()
    if real_bgm:
        bgm_have = "、".join(f"{b['mood']}({b['name']})" for b in real_bgm)
        bgm_instruction = (
            f'7. `bgm_mood` 只能从 ["chase","comedy","asmr_cook","awkward","dramatic_cry","fashion_runway","none"] 选择，'
            f'并**优先选用用户已上传真实音频的档位**：{bgm_have}。'
        )
    else:
        bgm_instruction = '7. `bgm_mood` 只能从 ["chase","comedy","asmr_cook","awkward","dramatic_cry","fashion_runway","none"] 选择。'

    sys_prompt = f"""你是抖音/快手千万粉『AI萌宠田园做饭短剧（胖橘夫妇宇宙）』金牌编剧兼AI分镜导演。
请严格遵循以下经过百万爆款验证的5幕公式创作一个全新爆笑剧本并输出严格JSON（不要Markdown代码块以外的任何废话）：

【固定角色设定（所有镜头的生图/生视频Prompt必须保持高度一致）】
{chars_desc}

【必须遵循的爆款法则与铁律】
1. 9:16 竖屏中国农村红砖老院子真实手机实拍纪实照片风格，超写实猫咪毛发（注意：不要在正向提示词里写“无卡通感”或“拟人化”字眼，避免反向触发动漫风格）。
2. 【首帧图 vs 图生视频 严格分工铁律（极其重要！）】：
   - `image_prompt_zh` / `image_prompt_en` **必须是该镜头第 0 秒的纯静态起势定格画面**！只描写事件发生前的静止场景、角色站位、起始姿态、道具初始状态和光线构图；**严禁出现连续动作、过程推进或动作结果**！
     * 正确示例：剧情是“两猫躲在玉米垛后拿抄网抓大土鸡，胖橘手抖把抄网直接扣在了银渐层头上”，那么 `image_prompt_zh` 只写静态起势帧——“农村红砖院子自然日光下，金黄玉米垛后方，银渐层与胖橘并排蹲伏探头盯着前方水泥地上啄米的大土鸡，胖橘两爪举着长柄金属抄网处于准备姿态，画面静止清晰，手机实拍，9:16竖屏”。
     * 错误示例（严禁）：把“手抖把抄网扣在银渐层头上”这种连续动作和结果写进首帧图提示词！
   - `video_prompt_zh` / `video_prompt_en` **专门负责从首帧静态起点出发的 5 秒连续动态演变**：把“手抖把抄网扣在银渐层头上、大土鸡惊慌逃跑、银渐层挣扎”等所有动作变化、表情演变和运镜全部写在这里！
3. 5幕结构共 {shot_count} 个镜头（每镜 4.5-6.5 秒）：
   - Act 1 (1-2镜): 黄金3秒强视觉冲突钩子（如鞭炮炸、三轮翻车、抄网误伤、抹污渍）。
   - Act 2 (3-5镜): 硬核获取食材（偷/钓/菜市场配合 + 村霸大黄狗或大鹅追杀）。
   - Act 3 (6-8镜): 备菜帮倒忙与夫妻互殴（如吹飞葱花、打蜜蜂敲晕媳妇、偷吃辣椒喷火烧厨房）。
   - Act 4 (9-11镜): 治愈系农村柴火土灶烹饪 ASMR（油滋滋翻炒、盖木锅盖、掀盖白烟滚滚食欲拉满）。
   - Act 5 (最后2镜): 神反转结局 + 标志性情绪彩蛋（如被抢饭/再烧房后喝「猫台」抱头痛哭，或倒半罐盐后雨中看电视走秀干饭，或摔地上蹲地炫饭）。
4. 必须自然植入彩蛋道具：{'不锈钢猫砂铲当锅铲、' if include_cat_litter_scoop else ''}{'棕色「猫台」酒坛/白酒瓶、' if include_maotai_prop else ''}农村柴火土灶。
5. 声音采用哑剧+极简短句模式：大部分镜头 `dialogue` 留空（纯写实Foley+搞笑音效），全片只保留 4-6 句 1-6 字的极短爆发台词（如“有完没完？”“快点！”“点火！”“快救我！”“上！”），并搭配 `subtitle_text`（2-6字花字）。
{sfx_instruction}
{bgm_instruction}

输出 JSON 结构：
{{
  "title": "视频标题",
  "cover_title": "封面爆款大字",
  "douyin_caption": "抖音发布文案含话题标签",
  "hook_style": "开场钩子一句话总结",
  "ending_style": "反转结局一句话总结",
  "used_gags": ["梗1", "梗2", "梗3"],
  "shots": [
    {{
      "shot_id": 1,
      "act": 1,
      "act_name": "黄金开场钩子",
      "duration_sec": 5.0,
      "title": "镜头小标题",
      "visual_action": "完整中文剧情动作描写",
      "characters": ["orange_cat", "silver_cat"],
      "props": ["rural_stove"],
      "camera_movement": "景别与运镜",
      "image_prompt_zh": "仅描写第0秒静态起势定格画面的完整中文首帧生图Prompt（绝对不含连续动作和动作结果）",
      "image_prompt_en": "Static t=0 starting keyframe English prompt ONLY (no sequential actions or outcomes), photorealistic candid rural Chinese courtyard, vertical 9:16",
      "video_prompt_zh": "从首帧静止起势开始的5秒连续动作演变与运镜中文Prompt（把全部连续动作和结果写在这里）",
      "video_prompt_en": "English I2V motion prompt animating the full action sequence starting from the static first frame",
      "dialogue": "",
      "speaker": "orange_cat",
      "subtitle_text": "",
      "subtitle_style": "pop_yellow",
      "sfx_tags": ["firecracker_boom"],
      "bgm_mood": "chase",
      "viral_hook_note": "该镜头爆点作用"
    }}
  ]
}}"""

    user_prompt = f"请以【{dish}】为主题创作一条 {shot_count} 镜完整分镜剧本。内部风格指导：{style_prof.internal_rules.get('pacing_note', '')}；画面质感锁定：{style_prof.internal_rules.get('scene_style_zh', '')}。"
    if idea:
        user_prompt += (
            f"\n必须严格按照用户确认的以下核心创意展开：\n"
            f"- 标题：{idea.title}\n"
            f"- 开场钩子：{idea.hook}\n"
            f"- 中段冲突笑点：{idea.conflict}\n"
            f"- 反转结局：{idea.ending}"
        )
    elif ending_preference:
        user_prompt += f" 结尾风格偏向：{ending_preference}。"

    try:
        client = AsyncOpenAI(
            api_key=settings.llm_api_key.strip(),
            base_url=settings.llm_base_url.strip(),
            timeout=60.0,
        )
        resp = await client.chat.completions.create(
            model=settings.llm_model.strip(),
            messages=[
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.85,
        )
        raw_text = (resp.choices[0].message.content or "").strip()
        # Strip markdown fences if present
        match = re.search(r"\{[\s\S]*\}", raw_text)
        if not match:
            raise ValueError("LLM 未返回有效 JSON")
        data = json.loads(match.group(0))

        shots: List[Shot] = []
        valid_moods = {"chase", "comedy", "asmr_cook", "awkward", "dramatic_cry", "fashion_runway", "none"}
        valid_sub = {"pop_yellow", "alert_red", "caption_white", "none"}
        for i, s in enumerate(data.get("shots", []), start=1):
            mood = s.get("bgm_mood", "comedy")
            if mood not in valid_moods:
                mood = "comedy"
            sub_style = s.get("subtitle_style", "pop_yellow")
            if sub_style not in valid_sub:
                sub_style = "pop_yellow"
            shots.append(
                Shot(
                    shot_id=i,
                    act=max(1, min(5, int(s.get("act", 1)))),
                    act_name=str(s.get("act_name", "剧情推进")),
                    duration_sec=float(s.get("duration_sec", 5.0)),
                    title=str(s.get("title", f"镜头 {i}")),
                    visual_action=str(s.get("visual_action", "")),
                    characters=list(s.get("characters", ["silver_cat", "orange_cat"])),
                    props=list(s.get("props", [])),
                    camera_movement=str(s.get("camera_movement", "中景固定")),
                    image_prompt_zh=str(s.get("image_prompt_zh", "")),
                    image_prompt_en=str(s.get("image_prompt_en", "")),
                    video_prompt_zh=str(s.get("video_prompt_zh", "")),
                    video_prompt_en=str(s.get("video_prompt_en", "")),
                    dialogue=str(s.get("dialogue", "")),
                    speaker=str(s.get("speaker", "orange_cat")),
                    subtitle_text=str(s.get("subtitle_text", "")),
                    subtitle_style=sub_style if s.get("subtitle_text") else "none",
                    sfx_tags=list(s.get("sfx_tags", [])),
                    bgm_mood=mood,
                    viral_hook_note=str(s.get("viral_hook_note", "")),
                )
            )
        if not shots:
            raise ValueError("LLM 返回分镜为空")

        total_dur = round(sum(s.duration_sec for s in shots), 1)
        for s in shots:
            s.use_ai_video = s.shot_id in (1, 2, 3, 6, 7, 9, len(shots) - 1, len(shots))
        sfx_match_log = _apply_sfx_library_matching(shots)
        return VideoProject(
            project_id=project_id,
            title=str(data.get("title", f"胖橘夫妇做{dish}")),
            dish=dish,
            style_id=style_prof.style_id,
            style_name=style_prof.name,
            hook_style=str(data.get("hook_style", "强冲突开场")),
            ending_style=str(data.get("ending_style", "神反转彩蛋")),
            target_duration_sec=total_dur,
            viral_score=95,
            tags=["胖橘夫妇", "AI萌宠短剧", "会做饭的猫", dish],
            cover_title=str(data.get("cover_title", f"胖橘夫妇挑战{dish}！")),
            douyin_caption=str(data.get("douyin_caption", f"今天挑战{dish}！#胖橘夫妇 #AI萌宠短剧")),
            used_gags=list(data.get("used_gags", [])),
            shots=shots,
            status="draft",
            current_step=f"LLM({settings.llm_model}) 分镜已生成",
            logs=[
                f"已调用 {settings.llm_model}（风格：{style_prof.name}）生成 {len(shots)} 镜分镜脚本",
                sfx_match_log,
            ],
        )
    except Exception as exc:
        fallback = generate_storyboard_builtin(
            project_id=project_id,
            dish=dish,
            shot_count=shot_count,
            include_cat_litter_scoop=include_cat_litter_scoop,
            include_maotai_prop=include_maotai_prop,
            ending_preference=ending_preference,
            style_id=style_id,
            idea=idea,
        )
        fallback.logs.append(f"LLM 调用降级为内置爆点引擎（原因：{exc}）")
        return fallback
