from __future__ import annotations

import json
import os
import re
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.config import load_settings
from backend.models import IdeaItem, Shot, VideoProject


def _uid() -> str:
    return str(uuid.uuid4()).upper()


def build_image_prompts_text(project: VideoProject) -> str:
    """
    Pure Stage-1 Image Generation Prompt Sheet:
    Includes a Character Reference Anchor prompt at the top (to lock faces in Jimeng/Kling/Qwen)
    followed by clean #01..#N first-frame image prompts with zero video prompt clutter.
    """
    lines = [
        f"=== 【第1步：批量生首帧图 Prompt】{project.title}（共 {len(project.shots)} 镜 · 9:16 竖屏） ===",
        "",
        "【00 主角定妆参考图（纯白底无道具标准参考，建议先生成1张在即梦/可灵做「主体参考」）】",
        "标准角色定妆参考图，纯白色无缝棚拍背景（#FFFFFF纯白底，无任何墙面、地面或背景杂物），画面中两只幼态奶萌真猫并排自然正面端坐、平视镜头、不穿衣服、爪子空空如也严禁拿任何道具或饰品：左侧是一只圆脸蓬松的雪白银渐层小奶猫（雪白绒毛配淡淡银灰背纹、水汪汪超大翡翠绿蓝眼、小粉鼻），右侧是一只圆滚滚的幼态杏橘色虎斑小胖橘猫（温暖浅橘虎斑、超大圆琥珀眼、包子圆腮、短腿小胖爪）。均匀柔和棚拍白光，超写实真猫摄影毛发细节，无文字水印，9:16竖屏。",
        "",
        "--------------------------------------------------",
        "",
    ]
    for s in project.shots:
        tag = "" if s.use_ai_video else " [低成本静图运镜可不转视频]"
        lines.append(f"【#{s.shot_id:02d} {s.title}{tag}】")
        lines.append(s.image_prompt_zh.strip())
        lines.append("")
    return "\n".join(lines)


def build_video_prompts_text(project: VideoProject) -> str:
    """
    Pure Stage-2 Video Generation Prompt Sheet:
    Adapts cleanly for benchmark 10-15s multi-shot segments, HappyWan 35-45s continuous scripts, or 5s clips.
    """
    pm = getattr(project, "pacing_mode", "benchmark_10_15s")
    mode_hint = (
        "说明：在阿里百炼 / HappyWan 上传角色库纯白底定妆图作为参考图，粘贴下方 35-45 秒完整时间戳剧本即可直出（9:16 · 原生音画同步）。"
        if pm == "happywan_45s"
        else "说明：在即梦 / Seedance 2.5 / 通义万相 wan2.6 上传对应首帧图，选择 10-15 秒多镜头模式，粘贴下方时间戳剧本即可。"
        if pm == "benchmark_10_15s"
        else "说明：在即梦 / 千问万相 / 可灵上传对应编号的首帧图，粘贴下方纯动作指令即可（5秒 · 9:16）。"
    )
    lines = [
        f"=== 【第2步：批量视频生成 Prompt】{project.title}（共 {len(project.shots)} 段 · 预计 {project.target_duration_sec}s） ===",
        mode_hint,
        "",
        "--------------------------------------------------",
        "",
    ]
    for s in project.shots:
        mode = f"需转 {int(round(s.duration_sec))}s 视频" if s.use_ai_video else "可选跳过（仅用首帧图+运镜省钱）"
        lines.append(f"【#{s.shot_id:02d} {s.title} · {s.duration_sec}s · {mode}】")
        lines.append(s.video_prompt_zh.strip())
        lines.append("")
    return "\n".join(lines)


_HAPPYWAN_HEADER = (
    "9:16竖屏，中国北方农村红砖老院子，自然日光，真实手机手持实拍纪实风格，超写实动物毛发与农村烟火质感，"
    "严格保持参考图角色外貌完全一致：图1是幼态奶萌的圆滚滚杏橘色虎斑小胖橘猫（大圆琥珀眼、包子脸、短腿胖爪，胖橘），"
    "图2是幼态奶萌的圆脸蓬松雪白银渐层小奶猫（水汪汪大绿蓝眼、雪白绒毛配淡银灰纹，银渐层），"
    "两只猫均不穿衣服，严禁把参考图的纯白背景带入画面。纯动物喜剧世界，严禁出现人类角色。"
    "多镜头紧凑快剪喜剧短剧，原生同步环境音、动作音效与极短中文台词："
)

_SFX_TO_NATURAL_ZH: Dict[str, str] = {
    "firecracker_boom": "震天闷响爆炸声",
    "explosion_smoke": "噗通冒黑烟闷响声",
    "slap_hit": "清脆响亮的巴掌拍打声",
    "heavy_bonk": "闷响敲头咚一声",
    "cat_scream": "胖橘惊恐尖锐的惨叫猫嚎",
    "cat_hiss_angry": "银渐层愤怒低沉的哈气怒吼",
    "cat_meow_sad": "委屈巴巴的小声猫叫",
    "cat_purr_happy": "得意满足的猫呼噜声",
    "evil_laugh": "坏笑偷乐声",
    "aiyounima_laugh": "爆笑起哄声",
    "dog_bark_chase": "大黄狗狂吠追逐声",
    "rooster_crow": "大公鸡高亢打鸣咯咯叫",
    "goose_honk": "大鹅伸长脖子嘎嘎大叫",
    "knife_chop": "菜刀咚咚咚急促切菜声",
    "sizzle_cook": "热油下锅滋啦滋啦猛烈爆炒声",
    "wok_clank": "猫砂铲刮擦大铁锅清脆哐当声",
    "pour_liquid": "咕嘟咕嘟倒酒倒汤水声",
    "steam_hiss": "掀锅盖炽热白烟嗤啦升腾声",
    "soup_bubble": "大铁锅浓汤咕嘟咕嘟沸腾声",
    "wooden_lid_thud": "沉重大木锅盖砰地盖上声",
    "water_splash": "哗啦啦泼水溅水声",
    "bee_buzz": "马蜂嗡嗡嗡狂飞包围声",
    "hairdryer_blow": "鼓风机轰隆呼啸大风声",
    "sax_awkward": "尴尬冷场寂静风吹过声",
    "dramatic_cry": "委屈抽泣呜呜声",
    "clink_bowls": "碗筷碰撞与大口炫饭咀嚼声",
    "fart_flame": "噗呲漏气喷烟声",
    "plate_crash": "碗盘啪啦摔碎声",
    "whoosh": "疾风呼啸掠过声",
    "whistle_up": "滑稽起飞咻一声",
    "whistle_fall": "滑稽跌落噗通一声",
    "scoop_sand": "沙沙铲土翻砂声",
    "water_rinse": "哗啦流水冲洗声",
    "fire_crackle": "农村柴火土灶噼里啪啦木柴燃烧声",
    "awkward_silence": "院子里安静得只剩微风吹过",
}

_SPEAKER_LABEL_ZH: Dict[str, str] = {
    "orange_cat": "胖橘",
    "silver_cat": "银渐层",
    "narrator": "画外音",
}


def _fmt_mmss(sec: float) -> str:
    s = max(0, int(round(sec)))
    return f"{s // 60:02d}:{s % 60:02d}"


def _strip_inner_timestamps(text: str) -> str:
    cleaned = re.sub(r"\[(?:\d{1,2}:)?\d{1,2}(?:s|秒)?\s*[-~–—]\s*(?:\d{1,2}:)?\d{1,2}(?:s|秒)?\]\s*", "", text or "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _build_shot_sound_desc(shot: Shot) -> str:
    parts: List[str] = []
    seen_sfx: List[str] = []
    for t in (shot.sfx_tags or []):
        if t and t not in seen_sfx:
            seen_sfx.append(t)
    for c in (shot.cues or []):
        if c.sfx_tag and c.sfx_tag not in seen_sfx:
            seen_sfx.append(c.sfx_tag)

    sfx_zh = [_SFX_TO_NATURAL_ZH[t] for t in seen_sfx if t in _SFX_TO_NATURAL_ZH]
    if sfx_zh:
        parts.append("、".join(sfx_zh[:3]))

    # Collect natural short Chinese dialogues from shot + cues (deduplicated)
    lines: List[str] = []
    seen_lines = set()
    if (shot.dialogue or "").strip():
        d = shot.dialogue.strip()
        sp = _SPEAKER_LABEL_ZH.get(shot.speaker, "胖橘")
        seen_lines.add(d)
        lines.append(f"{sp}短促喊「{d}」")
    for c in (shot.cues or []):
        d = (c.dialogue or "").strip()
        if d and d not in seen_lines:
            seen_lines.add(d)
            sp = _SPEAKER_LABEL_ZH.get(c.speaker, "胖橘")
            lines.append(f"{sp}说「{d}」")
    if lines:
        parts.append("，".join(lines[:2]))

    if not parts:
        if shot.act == 4:
            parts.append("柴火噼啪燃烧、铁锅油花滋滋爆炒与掀锅盖白烟嗤啦声")
        elif shot.act == 5:
            parts.append("院落真实环境音、碗筷碰撞声与猫咪搞怪叫声")
        else:
            parts.append("真实农村院落环境音、爪子奔跑摩擦地面声与自然动作音效")
    return "；".join(parts)


def _scale_durations_to_total(raw_durs: List[float], target_total: int) -> List[int]:
    if not raw_durs:
        return []
    n = len(raw_durs)
    min_each = 4 if target_total >= n * 4 else max(2, target_total // n)
    total_raw = sum(max(1.0, d) for d in raw_durs)
    scaled = [max(min_each, int(round(max(1.0, d) / total_raw * target_total))) for d in raw_durs]
    diff = target_total - sum(scaled)
    # Adjust largest/smallest segments to hit exact target_total
    guard = 0
    while diff != 0 and guard < 100:
        guard += 1
        if diff > 0:
            idx = max(range(n), key=lambda i: raw_durs[i] - scaled[i])
            scaled[idx] += 1
            diff -= 1
        else:
            cands = [i for i in range(n) if scaled[i] > min_each]
            if not cands:
                break
            idx = max(cands, key=lambda i: scaled[i])
            scaled[idx] -= 1
            diff += 1
    return scaled


def build_happywan_prompt_text(project: VideoProject, mode: str = "45s") -> str:
    """
    Build a ready-to-paste complete HappyWan prompt directly from a VideoProject.
    - mode='45s': Full 00:00-00:45 multi-shot continuous prompt (or dual 40s parts if pacing_mode=='happywan_45s').
    - mode='15s': 3-beat 00:00-00:15 low-cost trial prompt (hook -> climax/cook -> twist ending).
    """
    shots = list(project.shots or [])
    if not shots:
        return _HAPPYWAN_HEADER + f"\n[00:00-00:15] 胖橘和银渐层在农村红砖院子柴火灶做{project.dish}。"

    if mode == "15s":
        s_hook = shots[0]
        s_mid = next((s for s in shots if s.act == 4), None) or next((s for s in shots if s.act == 3), None) or shots[len(shots) // 2]
        s_end = shots[-1]
        picked = [s_hook, s_mid, s_end]
        # Avoid duplicates if very few shots
        if len(shots) == 2:
            picked = [shots[0], shots[1]]
            durs = [8, 7]
        elif len(shots) == 1:
            picked = [shots[0]]
            durs = [15]
        else:
            durs = [5, 5, 5]

        lines = [_HAPPYWAN_HEADER, ""]
        cur = 0
        for s, dur in zip(picked, durs):
            action = _strip_inner_timestamps(s.video_prompt_zh or s.visual_action or s.image_prompt_zh)
            cam = (s.camera_movement or "").strip()
            cam_prefix = f"{cam}，" if cam and cam[:4] not in action else ""
            sound = _build_shot_sound_desc(s)
            lines.append(f"[{_fmt_mmss(cur)}-{_fmt_mmss(cur + dur)}] {cam_prefix}{action} 声音：{sound}。")
            cur += dur
        return "\n".join(lines)

    # Full 45s mode
    if getattr(project, "pacing_mode", "") == "happywan_45s" and len(shots) <= 2:
        if len(shots) == 1:
            body = (shots[0].video_prompt_zh or shots[0].visual_action).strip()
            return f"{_HAPPYWAN_HEADER}\n\n{body}"
        parts = [
            f"=== 第1段（约{int(round(shots[0].duration_sec))}秒 · 直接复制进 HappyWan 生成上半集，上传图1=胖橘、图2=银渐层） ===",
            _HAPPYWAN_HEADER,
            (shots[0].video_prompt_zh or shots[0].visual_action).strip(),
            "",
            f"=== 第2段（约{int(round(shots[1].duration_sec))}秒 · 接上段尾帧或上传图1+图2生成下半集） ===",
            _HAPPYWAN_HEADER,
            (shots[1].video_prompt_zh or shots[1].visual_action).strip(),
        ]
        return "\n".join(parts)

    # Compress/select up to 8 key shots so every cut has >= 5s breathing room inside 45s
    selected = shots
    if len(shots) > 8:
        keep_ids = {shots[0].shot_id, shots[-1].shot_id}
        for act_num in (1, 2, 3, 4, 5):
            act_shots = [s for s in shots if s.act == act_num]
            if act_shots:
                keep_ids.add(act_shots[0].shot_id)
                if act_num in (3, 4) and len(act_shots) > 1:
                    keep_ids.add(act_shots[-1].shot_id)
        for s in shots:
            if len(keep_ids) >= 8:
                break
            keep_ids.add(s.shot_id)
        selected = [s for s in shots if s.shot_id in keep_ids][:8]

    durs = _scale_durations_to_total([float(s.duration_sec or 6.0) for s in selected], 45)
    lines = [_HAPPYWAN_HEADER, ""]
    cur = 0
    for s, dur in zip(selected, durs):
        action = _strip_inner_timestamps(s.video_prompt_zh or s.visual_action or s.image_prompt_zh)
        cam = (s.camera_movement or "").strip()
        cam_prefix = f"{cam}，" if cam and cam[:4] not in action else ""
        sound = _build_shot_sound_desc(s)
        lines.append(f"[{_fmt_mmss(cur)}-{_fmt_mmss(cur + dur)}] {cam_prefix}{action} 声音：{sound}。")
        cur += dur
    return "\n".join(lines)


def build_happywan_prompt_from_idea(idea: IdeaItem, mode: str = "45s") -> str:
    """
    Generate a ready-to-paste HappyWan 45s (or 15s trial) prompt directly from a brainstormed IdeaItem,
    before creating a full project.
    """
    dish = (idea.dish or "农村土灶硬菜").strip()
    punchline = (idea.punchline or "").strip().rstrip("。！？")
    hook = (idea.hook or f"胖橘和银渐层在农村红砖老院子为做{dish}起冲突").strip().rstrip("。！？")
    conflict = (idea.conflict or f"做{dish}时胖橘疯狂帮倒忙翻车，被银渐层暴揍贴满绷带").strip().rstrip("。！？")
    ending = (idea.ending or f"{dish}出锅后前文伏笔爆雷，银渐层淡定倒上棕色「猫台」小酒坛独享大餐").strip().rstrip("。！？")

    if mode == "15s":
        return "\n".join([
            _HAPPYWAN_HEADER,
            "",
            f"[00:00-00:05] 中近景手持快切开场，农村红砖老院子里，{hook}。声音：真实院落环境音、动作撞击声，银渐层愤怒哈气，胖橘惊慌惨叫。",
            f"[00:05-00:10] 快切农村柴火土灶特写，{conflict}；紧接着切油光锃亮的大铁锅，银渐层用不锈钢猫砂铲猛火翻炒{dish}，猛掀大木锅盖白烟滚滚香气扑面。声音：清脆巴掌拍打声、柴火噼啪燃烧、铁锅滋啦爆炒与白烟嗤啦声。",
            f"[00:10-00:15] 中景反转大结局，{ending}，镜头最后推向胖橘一脸生无可恋的表情特写。声音：碗筷碰撞大口炫饭声、委屈小猫叫与搞笑收尾。",
        ])

    punch_note = f"（核心笑点暗线：{punchline}）" if punchline else ""
    return "\n".join([
        _HAPPYWAN_HEADER,
        "",
        f"[00:00-00:09] 中近景手持纪实起势，中国北方农村红砖老院子，{hook}{punch_note}，画面细节清晰埋下伏笔。声音：真实农村院落自然环境音、动作摩擦声，胖橘得意哼哼、银渐层犀利瞪眼哈气。",
        f"[00:09-00:18] 切近景跟拍推进，围绕准备「{dish}」的过程，胖橘自作聪明耍小聪明帮倒忙，结果瞬间失控把院子折腾得鸡飞狗跳、自己满身狼狈挂彩。声音：急促奔跑滑倒噗通声、锅盆翻倒哐当声，胖橘惊恐短促惨叫「救命！」。",
        f"[00:18-00:27] 切红砖土灶厨房中景，{conflict}，银渐层气得一巴掌把胖橘拍翻，胖橘脑袋缠上白纱布绷带缩在灶台边委屈巴巴烧火添柴。声音：清脆响亮巴掌拍打声、柴火塞进灶膛噼啪声，银渐层怒怼「干啥啥不行！」。",
        f"[00:27-00:36] 切治愈系农村柴火土灶特写（慢节奏拉满食欲反差），银渐层站灶台前用一把锃亮的不锈钢猫砂铲娴熟翻炒大铁锅里油光发亮的「{dish}」，撒入葱姜蒜与红辣椒，砰地盖上沉重大木锅盖焖煮，随后猛地掀盖，浓烈白烟滚滚升腾，旁边灶台摆着棕色「猫台」小酒坛。声音：木柴噼里啪啦燃烧声、热油滋啦爆炒声、猫砂铲刮铁锅清脆声、锅盖闷响与白烟嗤啦声。",
        f"[00:36-00:45] 拉回院子饭桌中景并推向面部大特写，{ending}，胖橘顶着白绷带呆滞石化，形成强烈喜剧闭环。声音：咕嘟咕嘟倒酒声、大口炫饭咀嚼声，胖橘委屈低鸣收尾。",
    ])


def export_prompt_pack(project: VideoProject, out_dir: Path) -> Path:
    """
    Export a super clean, copy-ready Markdown + CSV Prompt Pack for creators who
    also want to paste shots directly into Kling / Jimeng / Qwen / Veo web portals.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    md_lines = [
        f"# {project.title} — 爆款分镜与提示词包",
        "",
        f"- **菜品主题**：{project.dish}",
        f"- **黄金开场钩子**：{project.hook_style}",
        f"- **神反转结局**：{project.ending_style}",
        f"- **封面标题建议**：`{project.cover_title}`",
        f"- **抖音发布文案**：{project.douyin_caption}",
        f"- **植入爆梗**：{' · '.join(project.used_gags)}",
        "",
        "---",
        "",
    ]
    for s in project.shots:
        md_lines.extend([
            f"## 镜头 #{s.shot_id:02d} [{s.act_name}] {s.title}（{s.duration_sec}s）",
            f"- **画面动作**：{s.visual_action}",
            f"- **景别运镜**：{s.camera_movement}",
            f"- **配音台词**：{s.dialogue or '（哑剧无台词）'}  |  **花字**：{s.subtitle_text or '无'}",
            f"- **四层音效**：BGM `{s.bgm_mood}` · SFX `{', '.join(s.sfx_tags)}`",
            f"- **爆点作用**：{s.viral_hook_note}",
            "",
            "**首帧生图 Prompt（中文，适用即梦/千问万相/可灵）**：",
            "```text",
            s.image_prompt_zh,
            "```",
            "**首帧生图 Prompt（English，适用 Midjourney/Flux/Veo）**：",
            "```text",
            s.image_prompt_en,
            "```",
            "**图生视频运动 Prompt（I2V）**：",
            "```text",
            s.video_prompt_zh,
            "```",
            "",
        ])

    md_path = out_dir / "PROMPT_PACK.md"
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    return md_path


def sanitize_draft_name(raw: str, fallback: str = "MewFlows_Draft") -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", (raw or "").strip()).strip(" ._")
    if not cleaned:
        cleaned = fallback
    return cleaned[:48]


def detect_jianying_drafts_dir(override: Optional[str] = None) -> Optional[Path]:
    """
    Auto-detect the local JianYing Pro (剪映专业版) Drafts root directory.
    Checks explicit override -> saved settings -> common Windows & macOS install locations.
    """
    candidates: List[Path] = []
    if override and override.strip():
        candidates.append(Path(override.strip()))
    try:
        settings = load_settings()
        if (settings.jianying_drafts_dir or "").strip():
            candidates.append(Path(settings.jianying_drafts_dir.strip()))
    except Exception:
        pass

    env_local = os.environ.get("LOCALAPPDATA", "")
    env_home = Path.home()
    candidates.extend([
        Path(r"D:\JianyingPro Drafts"),
        Path(r"C:\JianyingPro Drafts"),
        Path(r"E:\JianyingPro Drafts"),
        Path(env_local) / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft" if env_local else Path("."),
        env_home / "JianyingPro Drafts",
        env_home / "Documents" / "JianyingPro Drafts",
        env_home / "Movies" / "JianyingPro" / "User Data" / "Projects" / "com.lveditor.draft",
    ])
    for p in candidates:
        try:
            if p and str(p) != "." and p.exists() and p.is_dir():
                return p
        except Exception:
            continue
    return None


def list_jianying_drafts(drafts_root: Optional[Path] = None) -> List[Dict[str, Any]]:
    root = drafts_root or detect_jianying_drafts_dir()
    if not root or not root.exists():
        return []
    out: List[Dict[str, Any]] = []
    for child in root.iterdir():
        if not child.is_dir():
            continue
        if (child / "draft_content.json").exists() or (child / "draft_meta_info.json").exists():
            try:
                st = child.stat()
                mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            except Exception:
                mtime = ""
            out.append({
                "name": child.name,
                "path": str(child.resolve()),
                "updated_at": mtime,
            })
    out.sort(key=lambda x: x["updated_at"], reverse=True)
    return out


def _add_text_segment_safe(
    script: Any,
    text_track: Any,
    text: str,
    start_us: int,
    dur_us: int,
    style_name: str,
    last_end_us: int,
) -> int:
    import pyJianYingDraft as draft

    clean_text = (text or "").strip()
    if not clean_text:
        return last_end_us
    # Prevent overlapping text segments on the same JianYing track
    actual_start = max(start_us, last_end_us + 50_000)
    actual_dur = max(400_000, dur_us - max(0, actual_start - start_us))
    if actual_dur < 350_000:
        return last_end_us

    color_rgb = (1.0, 0.90, 0.08) if style_name == "pop_yellow" else (1.0, 0.24, 0.24)
    seg = draft.TextSegment(
        clean_text,
        draft.Timerange(actual_start, actual_dur),
        style=draft.TextStyle(
            size=10.5,
            bold=True,
            color=color_rgb,
            align=1,
            auto_wrapping=True,
            max_line_width=0.82,
        ),
        border=draft.TextBorder(color=(0.0, 0.0, 0.0), width=42.0),
        clip_settings=draft.ClipSettings(transform_y=-0.62),
    )
    script.add_segment(seg, track=text_track)
    return actual_start + actual_dur


def _add_marker_segment_safe(
    script: Any,
    marker_track: Any,
    text: str,
    start_us: int,
    dur_us: int,
    last_end_us: int,
) -> int:
    """Place a subtle top-edge SFX cue marker on a dedicated track so creators can drop native JianYing SFX in seconds and delete the track."""
    import pyJianYingDraft as draft

    clean_text = (text or "").strip()
    if not clean_text:
        return last_end_us
    actual_start = max(start_us, last_end_us + 50_000)
    actual_dur = max(500_000, dur_us - max(0, actual_start - start_us))
    seg = draft.TextSegment(
        clean_text,
        draft.Timerange(actual_start, actual_dur),
        style=draft.TextStyle(
            size=6.5,
            bold=False,
            color=(0.45, 0.92, 1.0),
            align=1,
            auto_wrapping=True,
            max_line_width=0.90,
        ),
        border=draft.TextBorder(color=(0.0, 0.0, 0.0), width=24.0),
        clip_settings=draft.ClipSettings(transform_y=0.76),
    )
    script.add_segment(seg, track=marker_track)
    return actual_start + actual_dur


def _format_sfx_marker_label(tags: List[str]) -> str:
    labels: List[str] = []
    for t in tags:
        zh = _SFX_TO_NATURAL_ZH.get(t, t)
        # Keep marker concise
        short = zh[:10]
        if short and short not in labels:
            labels.append(short)
    if not labels:
        return ""
    return f"[剪映补音效: {' / '.join(labels[:2])}]"


def export_jianying_draft(
    project: VideoProject,
    project_dir: Path,
    target_drafts_root: Optional[Path] = None,
    draft_name: Optional[str] = None,
    clean_mode: bool = True,
    include_sfx_markers: bool = True,
) -> Path:
    """
    Export a genuine, JianYing Pro (剪映专业版) ready multi-track draft powered by pyJianYingDraft.
    Golden-Split Clean Mode (default, clean_mode=True):
      - Track 1 (MewFlows_Video): Full video clips / keyframes with 100% preserved native video audio
      - Track 2 (MewFlows_Voice): Optional short voiceover track ONLY (no rough local SFX mix!)
      - Track 3 (MewFlows_Subtitles): Styled Douyin pop-up subtitles (yellow/red bold + black stroke)
      - Track 4 (MewFlows_SFX_Markers): Subtle top-edge SFX cue markers showing exact timestamps to drop native JianYing SFX (delete track before final export)
    Copies all media assets into <draft>/MewFlows_Resources/ so the draft is 100% self-contained.
    """
    import pyJianYingDraft as draft

    settings = load_settings()
    root_dir = target_drafts_root if target_drafts_root is not None else project_dir
    root_dir.mkdir(parents=True, exist_ok=True)
    folder_name = sanitize_draft_name(
        draft_name or (f"MewFlows_{project.title}" if target_drafts_root is not None else "jianying_draft"),
        fallback=f"MewFlows_{project.project_id}",
    )

    df = draft.DraftFolder(str(root_dir))
    script = df.create_draft(
        folder_name,
        width=int(settings.video_width or 1080),
        height=int(settings.video_height or 1920),
        fps=int(settings.video_fps or 30),
        maintrack_adsorb=False,
        allow_replace=True,
    )
    draft_dir = root_dir / folder_name
    res_dir = draft_dir / "MewFlows_Resources"
    res_dir.mkdir(parents=True, exist_ok=True)

    t_video = script.append_track(draft.TrackSpec(draft.TrackType.video, name="MewFlows_Video"))
    t_audio = script.append_track(
        draft.TrackSpec(draft.TrackType.audio, name="MewFlows_Voice" if clean_mode else "MewFlows_Audio")
    )
    t_foley = None if clean_mode else script.append_track(draft.TrackSpec(draft.TrackType.audio, name="MewFlows_Foley"))
    t_text = script.append_track(draft.TrackSpec(draft.TrackType.text, name="MewFlows_Subtitles"))
    t_markers = (
        script.append_track(draft.TrackSpec(draft.TrackType.text, name="MewFlows_SFX_Markers(导出前可删)"))
        if include_sfx_markers
        else None
    )

    cursor_us = 0
    last_text_end_us = -100_000
    last_marker_end_us = -100_000
    last_audio_end_us = 0
    last_foley_end_us = 0

    for shot in project.shots:
        dur_us = int(round(max(2.0, float(shot.duration_sec)) * 1_000_000))

        # 1. Video / Image visual track (prefer raw video -> composed clip -> keyframe image)
        clip_src = project_dir / "clips" / f"clip_{shot.shot_id:02d}.mp4"
        media_src: Optional[Path] = None
        if shot.video_path and Path(shot.video_path).exists():
            media_src = Path(shot.video_path)
        elif clip_src.exists():
            media_src = clip_src
        elif shot.image_path and Path(shot.image_path).exists():
            media_src = Path(shot.image_path)

        if media_src and media_src.exists():
            dst = res_dir / f"shot_{shot.shot_id:02d}{media_src.suffix.lower()}"
            shutil.copy2(media_src, dst)
            try:
                vmat = draft.VideoMaterial(str(dst.resolve()))
                is_photo = dst.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp")
                vid_vol = 1.0 if clean_mode else (float(settings.video_audio_volume) if settings.preserve_video_audio else 0.0)
                if is_photo or vmat.duration >= dur_us:
                    vseg = draft.VideoSegment(
                        vmat,
                        draft.Timerange(cursor_us, dur_us),
                        volume=vid_vol,
                    )
                else:
                    use_dur = max(300_000, int(vmat.duration))
                    vseg = draft.VideoSegment(
                        vmat,
                        draft.Timerange(cursor_us, use_dur),
                        source_timerange=draft.Timerange(0, use_dur),
                        volume=vid_vol,
                    )
                script.add_segment(vseg, track=t_video)
            except Exception:
                pass

        # 2. Audio track:
        # In clean_mode (Golden Split): ONLY attach pure short voiceover (shot.voice_path) so we never pollute native video audio with rough local SFX!
        # In legacy full-mix mode: prefer mixed_audio_path then voice_path.
        aud_src: Optional[Path] = None
        if clean_mode:
            if shot.voice_path and Path(shot.voice_path).exists():
                aud_src = Path(shot.voice_path)
        else:
            if shot.mixed_audio_path and Path(shot.mixed_audio_path).exists():
                aud_src = Path(shot.mixed_audio_path)
            elif shot.voice_path and Path(shot.voice_path).exists():
                aud_src = Path(shot.voice_path)

        if aud_src and aud_src.exists():
            a_dst = res_dir / f"audio_{shot.shot_id:02d}{aud_src.suffix.lower()}"
            shutil.copy2(aud_src, a_dst)
            try:
                amat = draft.AudioMaterial(str(a_dst.resolve()))
                a_start = max(cursor_us + (250_000 if clean_mode else 0), last_audio_end_us)
                a_dur = min(dur_us, int(amat.duration))
                if a_dur >= 200_000:
                    aseg = draft.AudioSegment(
                        amat,
                        draft.Timerange(a_start, a_dur),
                        source_timerange=draft.Timerange(0, a_dur),
                        volume=1.1 if clean_mode else 1.0,
                    )
                    script.add_segment(aseg, track=t_audio)
                    last_audio_end_us = a_start + a_dur
            except Exception:
                pass

        # 3. Separate Foley audio track (legacy mode only)
        if t_foley is not None and shot.foley_audio_path and Path(shot.foley_audio_path).exists():
            f_src = Path(shot.foley_audio_path)
            f_dst = res_dir / f"foley_{shot.shot_id:02d}{f_src.suffix.lower()}"
            shutil.copy2(f_src, f_dst)
            try:
                fmat = draft.AudioMaterial(str(f_dst.resolve()))
                f_start = max(cursor_us, last_foley_end_us)
                f_dur = min(dur_us, int(fmat.duration))
                if f_dur >= 200_000:
                    fseg = draft.AudioSegment(
                        fmat,
                        draft.Timerange(f_start, f_dur),
                        source_timerange=draft.Timerange(0, f_dur),
                        volume=0.9,
                    )
                    script.add_segment(fseg, track=t_foley)
                    last_foley_end_us = f_start + f_dur
            except Exception:
                pass

        # 4. Douyin Pop-Up Subtitle track (multi-cue aware, non-overlapping)
        cue_subs = [c for c in (shot.cues or []) if (c.subtitle_text or "").strip() and c.subtitle_style != "none"]
        if cue_subs:
            for c in sorted(cue_subs, key=lambda x: float(x.at_sec)):
                at_us = int(round(max(0.1, float(c.at_sec)) * 1_000_000))
                rem_us = max(500_000, dur_us - at_us)
                last_text_end_us = _add_text_segment_safe(
                    script,
                    t_text,
                    c.subtitle_text,
                    cursor_us + at_us,
                    min(2_200_000, rem_us),
                    c.subtitle_style,
                    last_text_end_us,
                )
        elif (shot.subtitle_text or "").strip() and shot.subtitle_style != "none":
            last_text_end_us = _add_text_segment_safe(
                script,
                t_text,
                shot.subtitle_text,
                cursor_us + 350_000,
                min(2_600_000, max(500_000, dur_us - 350_000)),
                shot.subtitle_style,
                last_text_end_us,
            )

        # 5. Subtle SFX Cue Marker track (for 1-minute native JianYing SFX placement)
        if t_markers is not None:
            cue_sfxs = [c for c in (shot.cues or []) if (c.sfx_tag or "").strip()]
            if cue_sfxs:
                for c in sorted(cue_sfxs, key=lambda x: float(x.at_sec)):
                    lbl = _format_sfx_marker_label([c.sfx_tag])
                    if lbl:
                        at_us = int(round(max(0.0, float(c.at_sec)) * 1_000_000))
                        last_marker_end_us = _add_marker_segment_safe(
                            script,
                            t_markers,
                            lbl,
                            cursor_us + at_us,
                            min(1_500_000, max(600_000, dur_us - at_us)),
                            last_marker_end_us,
                        )
            elif shot.sfx_tags:
                lbl = _format_sfx_marker_label(list(shot.sfx_tags))
                if lbl:
                    last_marker_end_us = _add_marker_segment_safe(
                        script,
                        t_markers,
                        lbl,
                        cursor_us + 200_000,
                        min(1_800_000, max(600_000, dur_us - 200_000)),
                        last_marker_end_us,
                    )

        cursor_us += dur_us

    script.save()
    export_prompt_pack(project, draft_dir)
    (draft_dir / "HAPPYWAN_PROMPT_45S.txt").write_text(
        build_happywan_prompt_text(project, mode="45s"),
        encoding="utf-8",
    )
    (draft_dir / "README_导入说明.txt").write_text(
        f"【MewFlows × 剪映专业版 · 黄金分工纯净工作稿】\n"
        f"项目：{project.title}\n"
        f"草稿名：{folder_name}\n"
        f"草稿路径：{draft_dir.resolve()}\n"
        f"1. 打开（或重启）剪映专业版即可在首页看到本草稿。\n"
        f"2. 视频轨已保留 100% 原生声音；顶部淡青色标记轨标出了建议补抖音热梗音效的时间点，配完剪映自带音效和 BGM 后把标记轨删掉即可导出！\n",
        encoding="utf-8",
    )

    project.jianying_draft_path = str(draft_dir.resolve())
    return draft_dir


def push_project_to_jianying(
    project: VideoProject,
    project_dir: Path,
    draft_name: Optional[str] = None,
    override_drafts_dir: Optional[str] = None,
    clean_mode: bool = True,
    include_sfx_markers: bool = True,
) -> Dict[str, Any]:
    """
    Build a pyJianYingDraft multi-track draft and push it straight into the local
    JianYing Pro Drafts folder so it appears immediately in JianYing Pro!
    """
    drafts_root = detect_jianying_drafts_dir(override=override_drafts_dir)
    pushed = drafts_root is not None
    out_dir = export_jianying_draft(
        project=project,
        project_dir=project_dir,
        target_drafts_root=drafts_root if pushed else None,
        draft_name=draft_name or f"MewFlows_{project.title}",
        clean_mode=clean_mode,
        include_sfx_markers=include_sfx_markers,
    )
    mode_desc = "纯净工作稿（保留视频原声+花字+剪映补音效打点标记）" if clean_mode else "完整混音稿"
    return {
        "ok": True,
        "pushed_to_jianying": pushed,
        "clean_mode": clean_mode,
        "draft_name": out_dir.name,
        "draft_path": str(out_dir.resolve()),
        "drafts_root": str(drafts_root.resolve()) if drafts_root else str(project_dir.resolve()),
        "shot_count": len(project.shots),
        "duration_sec": project.target_duration_sec,
        "message": (
            f"已推送{mode_desc}到剪映草稿箱「{out_dir.name}」！打开剪映补几条热梗音效+BGM即可出片。"
            if pushed
            else f"未检测到本机剪映草稿目录，已导出到项目目录：{out_dir}"
        ),
    }
