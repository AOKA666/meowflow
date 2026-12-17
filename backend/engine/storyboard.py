from __future__ import annotations

import hashlib
import json
import random
import re
from typing import Any, Dict, List, Optional

from openai import AsyncOpenAI

from backend.config import load_settings
from backend.engine.idea_generator import BENCHMARK_STORY_RULES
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
from backend.models import IdeaItem, Shot, ShotCue, VideoProject


def _apply_sfx_library_matching(shots: List[Shot]) -> str:
    """Normalize every shot's sfx_tags (and cue sfx_tags) against the local SFX library and return a match summary."""
    for s in shots:
        cleaned: List[str] = []
        seen = set()
        for raw_t in s.sfx_tags or []:
            tag = match_sfx_tag_smart(raw_t)
            if tag and tag not in seen:
                seen.add(tag)
                cleaned.append(tag)
        for cue in s.cues or []:
            if cue.sfx_tag:
                ct = match_sfx_tag_smart(cue.sfx_tag)
                cue.sfx_tag = ct
                if ct and ct not in seen:
                    seen.add(ct)
                    cleaned.append(ct)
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


def _build_benchmark_segments_from_short(
    short_shots: List[Shot],
    dish: str,
    bible: Dict[str, Any],
    style_zh: str,
    style_en: str,
) -> List[Shot]:
    """
    Merge granular beats into 7 cohesive 10-15s multi-shot comedy segments (total ~84s)
    matching benchmark 1M-view Douyin videos:
    - Static t=0 first-frame image prompt
    - Intra-segment multi-camera timestamped video prompt ([0-4s]...[4-8s]...[8-12s]...)
    - Timed cues (at_sec) for exact subtitles, dialogue & SFX hits
    """
    groups = [
        (1, "黄金开场钩子", 12.0, [0, 1]),
        (2, "硬核食材获取", 12.0, [2, 3]),
        (2, "逃生转场与彩蛋", 10.0, [4]),
        (3, "备菜作死翻车", 13.0, [5, 6]),
        (3, "夫妻互殴名场面", 11.0, [7]),
        (4, "治愈系柴火烹饪ASMR", 14.0, [8, 9, 10]),
        (5, "神反转大结局与彩蛋", 12.0, [11, 12]),
    ]
    clean_style_zh = style_zh.replace("无卡通感，", "").replace("无卡通感", "")
    merged: List[Shot] = []

    for seg_idx, (act, act_name, seg_dur, idxs) in enumerate(groups, start=1):
        parts = [short_shots[i] for i in idxs if i < len(short_shots)]
        if not parts:
            continue
        lead = parts[0]
        chars = list(dict.fromkeys(c for p in parts for c in p.characters))
        props = list(dict.fromkeys(pr for p in parts for pr in p.props))
        sfx_all = list(dict.fromkeys(t for p in parts for t in p.sfx_tags))[:4]
        c_zh, c_en = _build_char_anchor(chars, bible)

        if len(parts) == 1:
            t1, t2 = int(seg_dur * 0.35), int(seg_dur * 0.72)
            vid_zh = (
                f"[0-{t1}s] 中景起势，{lead.visual_action}；"
                f"[{t1}-{t2}s] 切近景特写，放大角色夸张微表情与核心动作爆发；"
                f"[{t2}-{int(seg_dur)}s] 拉回中景定格反转反应与道具细节，手持写实微晃，保持角色花纹与农村院子背景高度一致。"
            )
            vid_en = (
                f"[0-{t1}s] Medium shot setup: {lead.video_prompt_en}; "
                f"[{t1}-{t2}s] Cut to close-up highlighting exaggerated cat facial expression and comedic physics; "
                f"[{t2}-{int(seg_dur)}s] Pull back to medium shot capturing the punchline reaction, handheld documentary camera, strict character consistency."
            )
        else:
            step = seg_dur / len(parts)
            zh_segs, en_segs = [], []
            cams_zh = ["中景起势", "切近景特写", "拉中景跟拍"]
            cams_en = ["Medium establishing shot", "Cut to close-up", "Follow medium shot"]
            for pi, p in enumerate(parts):
                s_t = int(round(pi * step))
                e_t = int(round((pi + 1) * step))
                zh_segs.append(f"[{s_t}-{e_t}s] {cams_zh[pi % len(cams_zh)]}，{p.visual_action}")
                en_segs.append(f"[{s_t}-{e_t}s] {cams_en[pi % len(cams_en)]}, {p.video_prompt_en}")
            vid_zh = "；".join(zh_segs) + "。全程手持写实微晃，自然流畅切镜，角色毛色花纹与农村红砖院子光影严格一致。"
            vid_en = "; ".join(en_segs) + ". Smooth multi-shot transitions, candid handheld realism, strict character and rural courtyard consistency."

        cues: List[ShotCue] = []
        cue_step = seg_dur / max(2, len(parts) + 1)
        for pi, p in enumerate(parts):
            at_s = round(min(seg_dur - 1.5, 0.5 + pi * cue_step), 1)
            cue_sfx = p.sfx_tags[0] if p.sfx_tags else (sfx_all[pi] if pi < len(sfx_all) else "")
            if p.dialogue or p.subtitle_text or cue_sfx:
                cues.append(
                    ShotCue(
                        at_sec=at_s,
                        dialogue=p.dialogue,
                        speaker=p.speaker,
                        subtitle_text=p.subtitle_text,
                        subtitle_style=p.subtitle_style if p.subtitle_text else "none",
                        sfx_tag=cue_sfx,
                    )
                )
        if len(cues) < 2 and len(sfx_all) >= 2:
            cues.append(
                ShotCue(
                    at_sec=round(seg_dur * 0.55, 1),
                    dialogue="",
                    speaker=lead.speaker,
                    subtitle_text="",
                    subtitle_style="none",
                    sfx_tag=sfx_all[1],
                )
            )
        cues.sort(key=lambda c: c.at_sec)

        img_zh = f"{_to_static_first_frame(lead.visual_action)}。出场角色：{c_zh}。场景与质感：{clean_style_zh}。静态构图：{lead.camera_movement}。"
        img_en = (
            f"Static t=0 starting still frame right before the multi-shot scene begins: {lead.image_prompt_en}. "
            f"Consistent characters: {c_en}. Style: {style_en}. Crisp motionless photograph, vertical 9:16."
        )
        merged.append(
            Shot(
                shot_id=seg_idx,
                act=act,
                act_name=act_name,
                duration_sec=seg_dur,
                title=lead.title,
                visual_action=" → ".join(p.visual_action for p in parts),
                characters=chars,
                props=props,
                camera_movement="段内多机位连贯切镜（中景→近景→中景），自然手持微晃",
                image_prompt_zh=img_zh,
                image_prompt_en=img_en,
                video_prompt_zh=vid_zh,
                video_prompt_en=vid_en,
                dialogue=lead.dialogue,
                speaker=lead.speaker,
                subtitle_text=lead.subtitle_text,
                subtitle_style=lead.subtitle_style if lead.subtitle_text else "none",
                sfx_tags=sfx_all,
                cues=cues,
                bgm_mood=lead.bgm_mood,
                viral_hook_note=lead.viral_hook_note,
                use_ai_video=True,
            )
        )
    return merged


def _build_happywan_45s_segments_from_short(
    short_shots: List[Shot],
    dish: str,
    bible: Dict[str, Any],
    style_zh: str,
    style_en: str,
) -> List[Shot]:
    """
    Build 2 full 38-40s continuous HappyWan omni-reference segments (Part 1 + Part 2)
    with [00:00-00:08] timestamps, native audio cues, and character portrait reference anchors.
    """
    clean_style_zh = style_zh.replace("无卡通感，", "").replace("无卡通感", "")
    half = max(1, len(short_shots) // 2 + 1)
    halves = [
        (1, 1, "上半场：开场爆点 + 寻材历险 + 备菜翻车（HappyWan 长段直出）", 40.0, short_shots[:half], "chase"),
        (2, 4, "下半场：柴火土灶 ASMR + 神反转大结局（HappyWan 长段直出）", 38.0, short_shots[half:], "asmr_cook"),
    ]
    out: List[Shot] = []
    for seg_idx, act, title, seg_dur, parts, bgm in halves:
        if not parts:
            continue
        lead = parts[0]
        chars = list(dict.fromkeys(c for p in parts for c in p.characters))
        props = list(dict.fromkeys(pr for p in parts for pr in p.props))
        sfx_all = list(dict.fromkeys(t for p in parts for t in p.sfx_tags))[:6]
        c_zh, c_en = _build_char_anchor(chars, bible)

        step = seg_dur / len(parts)
        zh_lines, en_lines = [], []
        cues: List[ShotCue] = []
        for pi, p in enumerate(parts):
            s_t = int(round(pi * step))
            e_t = int(round((pi + 1) * step))
            sfx_desc = "、".join(p.sfx_tags[:2]) if p.sfx_tags else "写实环境音"
            dlg_note = f"，短爆发台词「{p.dialogue}」" if p.dialogue else ""
            zh_lines.append(f"[00:{s_t:02d}-00:{e_t:02d}] {p.visual_action}（声音：{sfx_desc}{dlg_note}）")
            en_lines.append(f"[00:{s_t:02d}-00:{e_t:02d}] {p.video_prompt_en}")
            cue_sfx = p.sfx_tags[0] if p.sfx_tags else ""
            if p.dialogue or p.subtitle_text or cue_sfx:
                cues.append(
                    ShotCue(
                        at_sec=round(min(seg_dur - 1.5, s_t + 0.6), 1),
                        dialogue=p.dialogue,
                        speaker=p.speaker,
                        subtitle_text=p.subtitle_text,
                        subtitle_style=p.subtitle_style if p.subtitle_text else "none",
                        sfx_tag=cue_sfx,
                    )
                )

        ref_anchor = "【角色一致性绑定】严格锁定参考图中的主角外貌（银渐层英短大厨媳妇、圆滚滚胖橘作死老公），绝对不要把参考图的纯白背景带入真实农村红砖院子场景。"
        vid_zh = f"{ref_anchor}\n【9:16 竖屏连续多镜头长段（{int(seg_dur)}秒·带原生环境音与动作Foley）】\n" + "\n".join(zh_lines)
        vid_en = (
            f"Vertical 9:16 photorealistic continuous multi-shot comedy video ({int(seg_dur)}s, with synchronized natural foley audio), "
            f"strictly matching reference character appearances ({c_en}) in a rural Chinese red-brick courtyard: "
            + " ".join(en_lines)
        )
        img_zh = f"{_to_static_first_frame(lead.visual_action)}。出场角色：{c_zh}。场景与质感：{clean_style_zh}。"
        out.append(
            Shot(
                shot_id=seg_idx,
                act=act,
                act_name="HappyWan 长段直出",
                duration_sec=seg_dur,
                title=f"{dish} · {title}",
                visual_action=" → ".join(p.title for p in parts),
                characters=chars,
                props=props,
                camera_movement="HappyWan 单次 35-45s 连续多镜头自动运镜与音画同步",
                image_prompt_zh=img_zh,
                image_prompt_en=f"Static t=0 starting keyframe: {lead.image_prompt_en}. Style: {style_en}.",
                video_prompt_zh=vid_zh,
                video_prompt_en=vid_en,
                dialogue=lead.dialogue,
                speaker=lead.speaker,
                subtitle_text=lead.subtitle_text,
                subtitle_style=lead.subtitle_style if lead.subtitle_text else "none",
                sfx_tags=sfx_all,
                cues=cues,
                bgm_mood=bgm,
                viral_hook_note="HappyWan 45s 一镜到底多镜头连贯直出，原生音画同步",
                use_ai_video=True,
            )
        )
    return out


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
    shot_count: int = 10,
    include_cat_litter_scoop: bool = True,
    include_maotai_prop: bool = True,
    ending_preference: Optional[str] = None,
    style_id: str = BUILTIN_STYLE_ID,
    idea: Optional[IdeaItem] = None,
    pacing_mode: str = "benchmark_10_15s",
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

    # Apply requested pacing_mode (benchmark_10_15s / happywan_45s / short_5s)
    if pacing_mode == "benchmark_10_15s":
        shots = _build_benchmark_segments_from_short(shots, dish, bible, style_zh, style_en)
    elif pacing_mode == "happywan_45s":
        shots = _build_happywan_45s_segments_from_short(shots, dish, bible, style_zh, style_en)
    elif shot_count < len(shots):
        # Classic short_5s mode: trim proportionally to requested shot_count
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
            shots[0].title = "开场爆点钩子" if pacing_mode != "happywan_45s" else f"{dish} · 上半场（开场钩子+寻材+翻车）"
            shots[0].image_prompt_zh = (
                f"{_to_static_first_frame(idea.hook)}。出场角色：{c_zh}。场景与质感：{clean_style_zh}。静态构图：中近景实拍。"
            )
            if pacing_mode == "benchmark_10_15s":
                shots[0].video_prompt_zh = (
                    f"[0-4s] 中景起势，{idea.hook}；"
                    f"[4-8s] 切近景特写，捕捉胖橘与银渐层夸张神态与翻车瞬间；"
                    f"[8-12s] 拉回中景展示现场狼藉与喜剧反应，手持微晃写实光影。"
                )
            elif pacing_mode == "short_5s":
                shots[0].video_prompt_zh = f"从首帧静态起势开始演变：{idea.hook}。运镜：手持中近景跟拍微晃。保持首帧角色与场景一致，动作流畅夸张、表情写实生动。"
            shots[0].dialogue = ""
            shots[0].subtitle_text = ""
            shots[0].subtitle_style = "none"
            if len(shots) >= 2 and shots[1].subtitle_text == "愤怒源于半小时前...":
                shots[1].subtitle_text = ""
                shots[1].subtitle_style = "none"
        if idea.conflict and len(shots) >= 3:
            mid_idx = min(len(shots) - 2, max(1, len(shots) // 2))
            shots[mid_idx].visual_action = idea.conflict
            shots[mid_idx].title = "中段核心作死翻车"
            shots[mid_idx].image_prompt_zh = (
                f"{_to_static_first_frame(idea.conflict)}。出场角色：{c_zh}。场景与质感：{clean_style_zh}。静态构图：中景固定。"
            )
            if pacing_mode == "benchmark_10_15s":
                shots[mid_idx].video_prompt_zh = (
                    f"[0-4s] 中景固定，正常备菜准备阶段；"
                    f"[4-9s] 近景突发，{idea.conflict}；"
                    f"[9-13s] 切银渐层黑化死亡凝视与胖橘慌张求饶，写实农村光影。"
                )
            else:
                shots[mid_idx].video_prompt_zh = f"从首帧静态起势开始演变：{idea.conflict}。运镜：固定机位微推进。保持首帧角色一致，表情夸张搞笑、农村写实光影。"
            shots[mid_idx].dialogue = "你干的啥好事！"
            shots[mid_idx].speaker = "silver_cat"
            shots[mid_idx].subtitle_text = "血压拉满"
            shots[mid_idx].subtitle_style = "alert_red"
        if idea.ending and len(shots) >= 2:
            shots[-1].visual_action = idea.ending
            if pacing_mode != "happywan_45s":
                shots[-1].title = "伏笔闭环结局"
            shots[-1].image_prompt_zh = (
                f"{_to_static_first_frame(idea.ending)}。出场角色：{c_zh}。场景与质感：{clean_style_zh}。静态构图：中景对称。"
            )
            if pacing_mode == "benchmark_10_15s":
                shots[-1].video_prompt_zh = (
                    f"[0-4s] 中景端出香气四溢的{dish}；"
                    f"[4-8s] 切近景引爆前文伏笔：{idea.ending}；"
                    f"[8-12s] 拉回中景对称构图定格爆笑彩蛋收尾。"
                )
            elif pacing_mode == "short_5s":
                shots[-1].video_prompt_zh = f"从首帧静态起势开始演变：{idea.ending}。运镜：稳重中景微拉。保持首帧角色一致，伏笔闭环情绪拉满。"
            shots[-1].dialogue = ""
            shots[-1].subtitle_text = ""
            shots[-1].subtitle_style = "none"
            if getattr(idea, "punchline", ""):
                shots[-1].viral_hook_note = f"伏笔闭环槽点：{idea.punchline}"

    # Default ALL shots to use_ai_video=True (only mark subset when user explicitly enabled low_cost_hybrid_mode)
    settings_cur = load_settings()
    for s in shots:
        if settings_cur.low_cost_hybrid_mode and pacing_mode == "short_5s":
            s.use_ai_video = s.shot_id in (1, 2, 3, 6, 7, 9, len(shots) - 1, len(shots))
        else:
            s.use_ai_video = True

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
    pacing_label = {
        "benchmark_10_15s": "对标长段 10-15s",
        "happywan_45s": "HappyWan 45s 直出",
        "short_5s": "经典 5s 切片",
    }.get(pacing_mode, pacing_mode)

    return VideoProject(
        project_id=project_id,
        title=final_title,
        dish=dish,
        style_id=style_prof.style_id,
        style_name=style_prof.name,
        hook_style=(idea.hook if idea and idea.hook else hook["name"]),
        ending_style=(idea.ending if idea and idea.ending else ending["name"]),
        target_duration_sec=total_dur,
        pacing_mode=pacing_mode if pacing_mode in ("benchmark_10_15s", "happywan_45s", "short_5s") else "benchmark_10_15s",  # type: ignore[arg-type]
        viral_score=rng.randint(91, 98),
        tags=["胖橘夫妇", "会做饭的猫", "AI萌宠短剧", "农村柴火美食", dish],
        cover_title=cover_title,
        douyin_caption=douyin_caption,
        used_gags=used_gags,
        shots=shots,
        status="draft",
        current_step="分镜脚本已生成",
        logs=[
            f"已按确认创意（风格：{style_prof.name} · 节奏：{pacing_label}）生成 {len(shots)} 段分镜脚本（预计总时长 {total_dur}s）",
            sfx_match_log,
        ],
    )


async def generate_storyboard_with_llm(
    project_id: str,
    dish: str,
    shot_count: int = 10,
    include_cat_litter_scoop: bool = True,
    include_maotai_prop: bool = True,
    ending_preference: Optional[str] = None,
    style_id: str = BUILTIN_STYLE_ID,
    idea: Optional[IdeaItem] = None,
    pacing_mode: str = "benchmark_10_15s",
) -> VideoProject:
    """
    Uses an OpenAI-compatible LLM (DeepSeek / Qwen / OpenAI / Gemini) to craft
    an original storyboard strictly guided by the selected StyleProfile, pacing_mode, and IdeaItem.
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
            pacing_mode=pacing_mode,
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
            f"6. `sfx_tags` 与 `cues[].sfx_tag` 为每段选最贴合画面的音效标签：\n"
            f"   【优先复用以下用户已上传的真实音效库（只要贴合画面优先选这些 tag）】：\n"
            f"   {sfx_lines}\n"
            f"   如果某个片段需要以上库里没有的新声音，可从标准标签补充：{default_tags_str}（系统会自动提示用户补传一次并永久复用）。"
        )
    else:
        sfx_instruction = (
            f"6. `sfx_tags` 与 `cues[].sfx_tag` 从以下标准音效标签中选择最贴合画面的：\n"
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

    if pacing_mode == "happywan_45s":
        pacing_rules = """3. 【HappyWan 45秒长段直出模式】：
   - 全片拆分为 **2 个完整连续长段**（每段 `duration_sec` 严格控制在 `36.0` 到 `42.0` 秒之间，总时长 75–84 秒）：
     * 第 1 段 (act=1, 约40s)：围绕同一主线展开——黄金3秒开场钩子埋伏笔 → 顺承取食材/准备阶段 → 中段帮倒忙翻车激化矛盾；
     * 第 2 段 (act=4, 约38s)：治愈系农村柴火土灶烹饪 ASMR（猫砂铲翻炒+掀锅盖白烟，拉满食欲落差）→ 精准收回前文伏笔的闭环结局与「猫台」/真香彩蛋。
   - `video_prompt_zh` 必须写成带完整 `[00:00-00:06]`、`[00:06-00:13]` 等精确时间戳的连续多机位剧本，明确标注角色外观锁定和每个动作对应的原生环境声音（如炒菜滋滋声、拍打声、猫叫声）；
   - 每段必须产出 4–6 条 `cues`（按秒数 `at_sec` 精确标注有网感的吐槽花字、极短台词与喜剧音效时间点）。"""
        seg_req_txt = "2 段（每段 36-42 秒）HappyWan 连续长段剧本"
        sample_dur = "40.0"
        sample_vid = "[00:00-00:06] 中景起势...；[00:06-00:14] 近景特写...（含原生声音描写）"
    elif pacing_mode == "short_5s":
        pacing_rules = f"""3. 【经典 5 秒切片模式】5 幕单一时间线结构共 {shot_count} 个镜头（每镜 `duration_sec` 为 4.5-6.0 秒）：
   - Act 1 (1-2镜): 黄金3秒强视觉冲突钩子 + 埋下本集核心伏笔；
   - Act 2 (3-5镜): 严格顺承开场的时间线推进（取食材/准备/把伏笔坐实，严禁乱瞬移场景）；
   - Act 3 (6-8镜): 紧贴核心槽点的厨房帮倒忙/翻车与夫妻冲突；
   - Act 4 (9-11镜): 治愈系农村柴火土灶烹饪 ASMR（猫砂铲翻炒+掀锅盖白烟）；
   - Act 5 (最后2镜): 严密收回前文伏笔的闭环结局 + 标志性情绪彩蛋。
   - 每镜 `cues` 可填 1-2 条时间点微事件。"""
        seg_req_txt = f"{shot_count} 镜（每镜 5 秒）完整分镜剧本"
        sample_dur = "5.0"
        sample_vid = "从首帧静止起势开始的5秒连续动作演变与运镜中文Prompt"
    else:
        target_segs = max(6, min(8, shot_count if 6 <= shot_count <= 8 else 7))
        pacing_rules = f"""3. 【百万爆款对标长段模式（默认推荐）】：
   - 全片拆分为 **{target_segs} 个首尾严密咬合的喜剧长段**（每段 `duration_sec` 严格为 `10.0`、`12.0` 或 `15.0` 秒，全片总时长 75–95 秒），**必须服务于同一条核心创意主线，严禁为了凑段数强行插入无关桥段**：
     * 段 1 (act=1, 12s): 黄金3秒强视觉冲突开场钩子 + 埋下本集核心伏笔或人设缺陷；
     * 段 2-3 (act=2, 各10-12s): 顺承开场时间线推进故事（获取食材/买菜/搬运/留隐患，把伏笔或错位画面让观众清清楚楚看到；**严禁第1段在院子追鹅第2段又莫名去菜市场偷另一只鹅**）；
     * 段 4-5 (act=3, 各11-13s): 围绕核心槽点的厨房帮倒忙翻车 + 夫妻爆笑冲突名场面；
     * 段 6 (act=4, 14-15s): 治愈系农村柴火土灶烹饪 ASMR（猫砂铲油滋滋翻炒 → 盖木锅盖 → 掀盖白烟滚滚食欲暴击，制造最高期望落差）；
     * 段 {target_segs} (act=5, 12s): **因果闭环结局**——精准引爆前面埋好的伏笔或隐患（情理之中、意料之外）+ 「猫台」/真香彩蛋。
   - 每段 `video_prompt_zh`（与 `video_prompt_en`）**必须写成段内多机位时间戳剧本**（包含 2–3 个连贯切镜），例如：
     `[0-4s] 中景起势，胖橘把装冻鹅的红袋子随手放门边开始吹牛；[4-9s] 切近景特写，院门缝伸进大黄狗脑袋悄悄把红袋子叼走；[9-12s] 拉回中景，胖橘毫不知情拎起旁边装萝卜的同款红袋子得意走进灶房，手持写实微晃`。
   - 每段 **必须产出 2–3 条 `cues`**（精确标注 `at_sec` 第几秒弹网感吐槽花字、第几秒播动作/喜剧音效或爆发 1–6 字自然短台词）。"""
        seg_req_txt = f"{target_segs} 段（每段 10-15 秒多镜头长段）对标爆款剧本"
        sample_dur = "12.0"
        sample_vid = "[0-4s] 中景起势...；[4-8s] 切近景特写...；[8-12s] 拉回中景反转收尾，手持写实微晃"

    sys_prompt = f"""你是抖音/快手千万粉『AI萌宠田园做饭短剧（胖橘夫妇宇宙）』金牌喜剧编剧兼AI分镜导演。
请严格遵循以下经过百万爆款验证的喜剧因果法则创作剧本，并输出严格 JSON（不要 Markdown 代码块以外的任何废话）：

【固定角色设定（所有镜头的生图/生视频Prompt必须保持高度一致）】
{chars_desc}

【喜剧编剧逻辑与对标铁律（违反任意一条即视为废稿！）】
A. **纯动物世界与角色严控红线**：主角严格限定为上述【固定角色设定】中的角色（`silver_cat` 银渐层、`orange_cat` 胖橘）。**绝对禁止出现人类角色或人类抢戏**（严禁出现大妈、村民、摊主、大爷等人类与猫对峙！）——所有配角 NPC 必须是真实动物（如大黄狗、村霸大鹅、大公鸡、大公羊、大肥猪、马蜂、爱蹭饭的蓝猫邻居），且每集最多 1–2 个动物配角、必须与主线强相关并提前铺垫，严禁结尾凭空冒出前面没铺垫的新动物。
B. **因果闭环与常识红线**：全片必须是一条连贯、合乎生活逻辑与物理常识的单一故事线。**结局反转必须在前面（段1-段5）有清晰可见的伏笔或隐患**！**严禁为反转而反转的反智玄学烂梗**（绝对禁止：下锅炖熟的大鹅突然复活跳出锅、吃辣屁股喷火飞上天、小泥坑秒变游泳馆、猫抽燃烧的柴火当磨牙棒）。同时，**相邻段落严禁重复同一个动作**，烹饪工序必须符合常识（先处理食材/下锅，再翻炒调味焖炖，严禁空锅撒盐或先炖完再下主菜）。
C. **标题与正文 100% 对齐**：`title` 和 `cover_title` 必须准确概括本集真实发生的核心笑点，绝不允许标题写掀翻铁锅、正文压根没掀锅。
D. **拒绝废话字幕与复读机台词**：
   - `subtitle_text`（弹跳花字）**严禁写成机械报幕/流水账**（禁止出现“盖锅盖”“白烟滚滚”“烧火炖鹅”“装袋成功”“排队走了”这类毫无笑点的字面复述），也**严禁带“观众：”“旁白：”“大黄狗：”这类剧本前缀**！直接写 2-8 字毒舌吐槽或反差梗本身；**严禁在不同镜头重复同一条花字，也严禁照抄提示词举例**；
   - 全片只在 4–6 个核心情绪点放 1–6 字自然短台词（`dialogue`），**严禁在不同镜头重复同一句口头禅**（严禁反复复读“有完没完？”“快救我！”），每句都必须贴合当下具体窘境。
E. **对标爆款物理喜剧法则（参考5条千万播放样片）**：
{BENCHMARK_STORY_RULES}

【画面与制片铁律】
1. 9:16 竖屏中国农村红砖老院子真实手机实拍纪实照片风格，超写实猫咪毛发（注意：不要在正向提示词里写“无卡通感”或“拟人化”字眼，避免反向触发动漫风格）。
2. 【首帧图 vs 图生视频 严格分工铁律（极其重要！）】：
   - `image_prompt_zh` / `image_prompt_en` **必须是该段第 0 秒的纯静态起势定格画面**！只描写事件发生前的静止场景、角色站位、起始姿态、道具初始状态和光线构图；**严禁出现连续动作、过程推进或动作结果**！
   - `video_prompt_zh` / `video_prompt_en` **专门负责从首帧静态起点出发的连续多镜头动态演变**：把全部动作变化、切镜与表情演变写在这里！
{pacing_rules}
4. 自然植入标志性道具（贴合剧情、不生硬硬塞）：{'不锈钢猫砂铲当锅铲、' if include_cat_litter_scoop else ''}{'棕色「猫台」酒坛/白酒瓶、' if include_maotai_prop else ''}农村柴火土灶。
5. 声音采用哑剧+极简短句模式：以写实烹饪/动作 Foley 与喜剧音效推进，只在爆发点穿插贴合语境的 1-6 字短台词与 2-8 字毒舌吐槽花字。
{sfx_instruction}
{bgm_instruction}

输出 JSON 结构：
{{
  "title": "紧扣本集真实核心笑点的视频标题",
  "cover_title": "封面爆款大字（与正文严格一致）",
  "douyin_caption": "抖音发布文案含话题标签（与正文严格一致）",
  "hook_style": "开场钩子与伏笔一句话总结",
  "ending_style": "呼应前文伏笔的闭环结局一句话总结",
  "used_gags": ["核心槽点1", "伏笔闭环2", "彩蛋道具3"],
  "shots": [
    {{
      "shot_id": 1,
      "act": 1,
      "act_name": "黄金开场钩子",
      "duration_sec": {sample_dur},
      "title": "本段小标题",
      "visual_action": "完整中文剧情动作概要（交代与前后段的因果衔接）",
      "characters": ["orange_cat", "silver_cat"],
      "props": ["rural_stove"],
      "camera_movement": "段内多机位切镜与运镜说明",
      "image_prompt_zh": "仅描写第0秒静态起势定格画面的完整中文首帧生图Prompt（绝对不含连续动作和动作结果）",
      "image_prompt_en": "Static t=0 starting keyframe English prompt ONLY (no sequential actions or outcomes), photorealistic candid rural Chinese courtyard, vertical 9:16",
      "video_prompt_zh": "{sample_vid}",
      "video_prompt_en": "[0-4s] Medium shot setup...; [4-8s] Close-up comedic twist...; [8-12s] Medium follow-up reaction...",
      "dialogue": "",
      "speaker": "orange_cat",
      "subtitle_text": "",
      "subtitle_style": "pop_yellow",
      "sfx_tags": ["goose_honk", "cat_scream"],
      "cues": [
        {{"at_sec": 0.6, "dialogue": "", "speaker": "orange_cat", "subtitle_text": "嘴硬不过三秒", "subtitle_style": "pop_yellow", "sfx_tag": "goose_honk"}},
        {{"at_sec": 6.2, "dialogue": "别追了哥！", "speaker": "orange_cat", "subtitle_text": "社死现场", "subtitle_style": "alert_red", "sfx_tag": "cat_scream"}}
      ],
      "bgm_mood": "chase",
      "viral_hook_note": "该段埋伏笔/引爆笑点的作用"
    }}
  ]
}}"""

    user_prompt = f"请以【{dish}】为主题创作一条 {seg_req_txt}。内部风格指导：{style_prof.internal_rules.get('pacing_note', '')}；画面质感锁定：{style_prof.internal_rules.get('scene_style_zh', '')}。"
    if idea:
        punchline_line = f"- 核心槽点与因果逻辑（全片灵魂，务必贯彻）：{idea.punchline}\n" if getattr(idea, "punchline", "") else ""
        user_prompt += (
            f"\n必须严格按照用户确认的以下核心创意展开，全片所有段落必须紧密围绕这一条因果线推进，严禁另起炉灶或私自篡改结局逻辑：\n"
            f"- 标题：{idea.title}\n"
            f"{punchline_line}"
            f"- 开场钩子（埋伏笔）：{idea.hook}\n"
            f"- 中段翻车（激化矛盾）：{idea.conflict}\n"
            f"- 闭环结局（收回伏笔）：{idea.ending}"
        )
    elif ending_preference:
        user_prompt += f" 结尾风格偏向：{ending_preference}。"

    try:
        client = AsyncOpenAI(
            api_key=settings.llm_api_key.strip(),
            base_url=settings.llm_base_url.strip(),
            timeout=90.0,
        )
        resp = await client.chat.completions.create(
            model=settings.llm_model.strip(),
            messages=[
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.72,
        )
        raw_text = (resp.choices[0].message.content or "").strip()
        match = re.search(r"\{[\s\S]*\}", raw_text)
        if not match:
            raise ValueError("LLM 未返回有效 JSON")
        data = json.loads(match.group(0))

        shots: List[Shot] = []
        valid_moods = {"chase", "comedy", "asmr_cook", "awkward", "dramatic_cry", "fashion_runway", "none"}
        valid_sub = {"pop_yellow", "alert_red", "caption_white", "none"}
        default_dur = 40.0 if pacing_mode == "happywan_45s" else (5.0 if pacing_mode == "short_5s" else 12.0)

        for i, s in enumerate(data.get("shots", []), start=1):
            mood = s.get("bgm_mood", "comedy")
            if mood not in valid_moods:
                mood = "comedy"
            sub_style = s.get("subtitle_style", "pop_yellow")
            if sub_style not in valid_sub:
                sub_style = "pop_yellow"
            dur_val = float(s.get("duration_sec", default_dur))
            if pacing_mode == "benchmark_10_15s":
                dur_val = max(8.0, min(15.0, dur_val))
            elif pacing_mode == "happywan_45s":
                dur_val = max(20.0, min(45.0, dur_val))

            parsed_cues: List[ShotCue] = []
            for raw_c in s.get("cues", []) or []:
                if not isinstance(raw_c, dict):
                    continue
                cs = str(raw_c.get("subtitle_style", "pop_yellow"))
                if cs not in valid_sub:
                    cs = "pop_yellow"
                c_sub = str(raw_c.get("subtitle_text", "") or "")
                parsed_cues.append(
                    ShotCue(
                        at_sec=max(0.1, min(dur_val - 0.5, float(raw_c.get("at_sec", 0.5)))),
                        dialogue=str(raw_c.get("dialogue", "") or ""),
                        speaker=str(raw_c.get("speaker", s.get("speaker", "orange_cat")) or "orange_cat"),
                        subtitle_text=c_sub,
                        subtitle_style=cs if c_sub else "none",  # type: ignore[arg-type]
                        sfx_tag=str(raw_c.get("sfx_tag", "") or ""),
                    )
                )
            parsed_cues.sort(key=lambda c: c.at_sec)

            shots.append(
                Shot(
                    shot_id=i,
                    act=max(1, min(5, int(s.get("act", 1)))),
                    act_name=str(s.get("act_name", "剧情推进")),
                    duration_sec=dur_val,
                    title=str(s.get("title", f"镜头 {i}")),
                    visual_action=str(s.get("visual_action", "")),
                    characters=list(s.get("characters", ["silver_cat", "orange_cat"])),
                    props=list(s.get("props", [])),
                    camera_movement=str(s.get("camera_movement", "段内多机位连贯切镜")),
                    image_prompt_zh=str(s.get("image_prompt_zh", "")),
                    image_prompt_en=str(s.get("image_prompt_en", "")),
                    video_prompt_zh=str(s.get("video_prompt_zh", "")),
                    video_prompt_en=str(s.get("video_prompt_en", "")),
                    dialogue=str(s.get("dialogue", "")),
                    speaker=str(s.get("speaker", "orange_cat")),
                    subtitle_text=str(s.get("subtitle_text", "")),
                    subtitle_style=sub_style if s.get("subtitle_text") else "none",
                    sfx_tags=list(s.get("sfx_tags", [])),
                    cues=parsed_cues,
                    bgm_mood=mood,
                    viral_hook_note=str(s.get("viral_hook_note", "")),
                    use_ai_video=True,
                )
            )
        if not shots:
            raise ValueError("LLM 返回分镜为空")

        total_dur = round(sum(s.duration_sec for s in shots), 1)
        for s in shots:
            if settings.low_cost_hybrid_mode and pacing_mode == "short_5s":
                s.use_ai_video = s.shot_id in (1, 2, 3, 6, 7, 9, len(shots) - 1, len(shots))
            else:
                s.use_ai_video = True
        sfx_match_log = _apply_sfx_library_matching(shots)
        pacing_label = {
            "benchmark_10_15s": "对标长段 10-15s",
            "happywan_45s": "HappyWan 45s 直出",
            "short_5s": "经典 5s 切片",
        }.get(pacing_mode, pacing_mode)
        return VideoProject(
            project_id=project_id,
            title=str(data.get("title", f"胖橘夫妇做{dish}")),
            dish=dish,
            style_id=style_prof.style_id,
            style_name=style_prof.name,
            hook_style=str(data.get("hook_style", "强冲突开场")),
            ending_style=str(data.get("ending_style", "神反转彩蛋")),
            target_duration_sec=total_dur,
            pacing_mode=pacing_mode if pacing_mode in ("benchmark_10_15s", "happywan_45s", "short_5s") else "benchmark_10_15s",  # type: ignore[arg-type]
            viral_score=95,
            tags=["胖橘夫妇", "AI萌宠短剧", "会做饭的猫", dish],
            cover_title=str(data.get("cover_title", f"胖橘夫妇挑战{dish}！")),
            douyin_caption=str(data.get("douyin_caption", f"今天挑战{dish}！#胖橘夫妇 #AI萌宠短剧")),
            used_gags=list(data.get("used_gags", [])),
            shots=shots,
            status="draft",
            current_step=f"LLM({settings.llm_model}) 分镜已生成",
            logs=[
                f"已调用 {settings.llm_model}（风格：{style_prof.name} · 节奏：{pacing_label}）生成 {len(shots)} 段分镜脚本（预计总时长 {total_dur}s）",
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
            pacing_mode=pacing_mode,
        )
        fallback.logs.append(f"LLM 调用降级为内置爆点引擎（原因：{exc}）")
        return fallback
