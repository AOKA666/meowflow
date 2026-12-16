from __future__ import annotations

import json
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List

from backend.config import load_settings
from backend.models import VideoProject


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
        "标准角色定妆参考图，纯白色无缝棚拍背景（#FFFFFF纯白底，无任何墙面、地面或背景杂物），画面中两只真猫并排自然正面端坐、平视镜头、无多余动作、爪子空空如也严禁拿任何道具或饰品：左侧是一只圆润蓬松的银渐层英短猫（雪白底毛带银灰条纹、蓝绿大眼），右侧是一只圆滚滚的胖橘虎斑大橘猫（金橘色条纹、大圆脸）。均匀柔和棚拍白光，超写实真猫摄影毛发细节，无卡通感、无文字水印，9:16竖屏。",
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


def export_jianying_draft(project: VideoProject, project_dir: Path) -> Path:
    """
    Export a JianYing (剪映专业版) compatible draft directory structure
    containing draft_content.json, draft_meta_info.json, copied media assets,
    and a full Prompt Pack so creators can fine-tune in JianYing with one drag.
    """
    settings = load_settings()
    draft_dir = project_dir / "jianying_draft"
    res_dir = draft_dir / "resources"
    res_dir.mkdir(parents=True, exist_ok=True)

    video_materials: List[Dict[str, Any]] = []
    audio_materials: List[Dict[str, Any]] = []
    text_materials: List[Dict[str, Any]] = []

    video_segments: List[Dict[str, Any]] = []
    audio_segments: List[Dict[str, Any]] = []
    foley_segments: List[Dict[str, Any]] = []
    text_segments: List[Dict[str, Any]] = []

    cursor_us = 0  # JianYing uses microseconds

    for shot in project.shots:
        dur_us = int(round(max(2.0, float(shot.duration_sec)) * 1_000_000))

        # Copy clip or image into draft resources
        clip_src = project_dir / "clips" / f"clip_{shot.shot_id:02d}.mp4"
        media_src = clip_src if clip_src.exists() else (Path(shot.video_path) if shot.video_path and Path(shot.video_path).exists() else (Path(shot.image_path) if shot.image_path and Path(shot.image_path).exists() else None))
        if media_src and media_src.exists():
            dst = res_dir / f"shot_{shot.shot_id:02d}{media_src.suffix}"
            shutil.copy2(media_src, dst)
            mat_id = _uid()
            video_materials.append({
                "id": mat_id,
                "type": "video" if dst.suffix.lower() == ".mp4" else "photo",
                "path": str(dst.resolve()),
                "material_name": dst.name,
                "duration": dur_us,
                "width": settings.video_width,
                "height": settings.video_height,
            })
            video_segments.append({
                "id": _uid(),
                "material_id": mat_id,
                "source_timerange": {"start": 0, "duration": dur_us},
                "target_timerange": {"start": cursor_us, "duration": dur_us},
                "speed": 1.0,
                "volume": 1.0,
            })

        # Voiceover audio track (separate track for easy volume tweak in JianYing)
        if shot.voice_path and Path(shot.voice_path).exists():
            v_dst = res_dir / f"voice_{shot.shot_id:02d}{Path(shot.voice_path).suffix}"
            shutil.copy2(shot.voice_path, v_dst)
            a_id = _uid()
            audio_materials.append({
                "id": a_id,
                "type": "extract_music",
                "path": str(v_dst.resolve()),
                "name": v_dst.name,
                "duration": dur_us,
            })
            audio_segments.append({
                "id": _uid(),
                "material_id": a_id,
                "source_timerange": {"start": 0, "duration": dur_us},
                "target_timerange": {"start": cursor_us + 350_000, "duration": max(500_000, dur_us - 350_000)},
                "volume": 1.2,
            })

        # Separate Foley audio track (if AI frame-synced Foley exists)
        if shot.foley_audio_path and Path(shot.foley_audio_path).exists():
            f_dst = res_dir / f"foley_{shot.shot_id:02d}{Path(shot.foley_audio_path).suffix}"
            shutil.copy2(shot.foley_audio_path, f_dst)
            f_id = _uid()
            audio_materials.append({
                "id": f_id,
                "type": "extract_music",
                "path": str(f_dst.resolve()),
                "name": f_dst.name,
                "duration": dur_us,
            })
            foley_segments.append({
                "id": _uid(),
                "material_id": f_id,
                "source_timerange": {"start": 0, "duration": dur_us},
                "target_timerange": {"start": cursor_us, "duration": dur_us},
                "volume": 0.9,
            })

        # Pop-up Douyin text track (multi-cue aware for 10-45s segments)
        cue_subs = [c for c in (shot.cues or []) if (c.subtitle_text or "").strip() and c.subtitle_style != "none"]
        if cue_subs:
            for c in sorted(cue_subs, key=lambda x: float(x.at_sec)):
                t_id = _uid()
                at_us = int(round(max(0.1, float(c.at_sec)) * 1_000_000))
                text_materials.append({
                    "id": t_id,
                    "type": "text",
                    "content": json.dumps({
                        "text": c.subtitle_text.strip(),
                        "styles": [{
                            "fill": {"content": {"solid": {"color": [1.0, 0.9, 0.0] if c.subtitle_style == "pop_yellow" else [1.0, 0.2, 0.2]}}},
                            "size": 13.0,
                            "bold": True,
                        }],
                    }, ensure_ascii=False),
                })
                text_segments.append({
                    "id": _uid(),
                    "material_id": t_id,
                    "target_timerange": {"start": cursor_us + at_us, "duration": min(2_200_000, max(500_000, dur_us - at_us))},
                })
        elif (shot.subtitle_text or "").strip() and shot.subtitle_style != "none":
            t_id = _uid()
            text_materials.append({
                "id": t_id,
                "type": "text",
                "content": json.dumps({
                    "text": shot.subtitle_text.strip(),
                    "styles": [{
                        "fill": {"content": {"solid": {"color": [1.0, 0.9, 0.0] if shot.subtitle_style == "pop_yellow" else [1.0, 0.2, 0.2]}}},
                        "size": 13.0,
                        "bold": True,
                    }],
                }, ensure_ascii=False),
            })
            text_segments.append({
                "id": _uid(),
                "material_id": t_id,
                "target_timerange": {"start": cursor_us + 350_000, "duration": min(2_600_000, dur_us - 350_000)},
            })

        cursor_us += dur_us

    draft_id = _uid()
    draft_content = {
        "id": draft_id,
        "version": 360000,
        "duration": cursor_us,
        "fps": float(settings.video_fps),
        "canvas_config": {
            "width": settings.video_width,
            "height": settings.video_height,
            "ratio": "9:16",
        },
        "materials": {
            "videos": video_materials,
            "audios": audio_materials,
            "texts": text_materials,
        },
        "tracks": [
            {"id": _uid(), "type": "video", "segments": video_segments},
            {"id": _uid(), "type": "audio", "segments": audio_segments},
            *([{"id": _uid(), "type": "audio", "segments": foley_segments}] if foley_segments else []),
            {"id": _uid(), "type": "text", "segments": text_segments},
        ],
    }

    now_us = int(time.time() * 1_000_000)
    draft_meta = {
        "draft_id": draft_id,
        "draft_name": f"MewFlows_{project.title}",
        "draft_fold_path": str(draft_dir.resolve()),
        "tm_draft_create": now_us,
        "tm_draft_modified": now_us,
        "tm_duration": cursor_us,
    }

    (draft_dir / "draft_content.json").write_text(
        json.dumps(draft_content, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (draft_dir / "draft_meta_info.json").write_text(
        json.dumps(draft_meta, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    export_prompt_pack(project, draft_dir)
    (draft_dir / "README_导入说明.txt").write_text(
        f"【MewFlows 剪映草稿导入说明】\n"
        f"项目：{project.title}\n"
        f"1. 将本文件夹整个复制到剪映专业版的『JianyingPro Drafts』草稿根目录。\n"
        f"2. 重启剪映专业版即可在首页看到草稿『MewFlows_{project.title}』。\n"
        f"3. 同目录下的 PROMPT_PACK.md 包含每个镜头的完整中英文生图/生视频 Prompt，可直接配合可灵/即梦/千问使用。\n",
        encoding="utf-8",
    )

    project.jianying_draft_path = str(draft_dir)
    return draft_dir
