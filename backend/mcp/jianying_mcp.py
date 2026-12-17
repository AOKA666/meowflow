from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from mcp.server.mcpserver import MCPServer

from backend.engine.jianying_exporter import (
    _add_text_segment_safe,
    build_happywan_prompt_text,
    detect_jianying_drafts_dir,
    list_jianying_drafts,
    push_project_to_jianying,
    sanitize_draft_name,
)
from backend.engine.pipeline import list_projects, load_project, project_dir_for, save_project

mcp = MCPServer(
    name="mewflows-jianying",
    title="MewFlows 剪映 MCP",
    instructions=(
        "剪映专业版（JianYing Pro）自动化草稿与 MewFlows 短剧联动 MCP 服务。"
        "支持将 MewFlows 作品一键推送到本机剪映草稿箱，或将任意本地视频/图片/配音/音效/抖音花字组装成可编辑的剪映多轨草稿。"
    ),
)


def build_mcp_client_config() -> Dict[str, Any]:
    """Return ready-to-paste MCP client configuration JSON for Antigravity / Cursor / Claude Desktop."""
    project_root = Path(__file__).resolve().parents[2]
    launcher = str((project_root / "run_jianying_mcp.py").resolve())
    python_exe = str(Path(sys.executable).resolve())
    return {
        "mcpServers": {
            "mewflows-jianying": {
                "command": python_exe,
                "args": [launcher],
                "cwd": str(project_root.resolve()),
            }
        }
    }


@mcp.tool()
def get_jianying_status(drafts_dir: str = "") -> str:
    """查看本机剪映专业版草稿目录、现有草稿数量及 MewFlows 作品统计。"""
    root = detect_jianying_drafts_dir(override=drafts_dir or None)
    drafts = list_jianying_drafts(root) if root else []
    projects = list_projects()
    return json.dumps(
        {
            "ok": True,
            "jianying_drafts_dir": str(root.resolve()) if root else None,
            "draft_count": len(drafts),
            "recent_drafts": drafts[:8],
            "mewflows_project_count": len(projects),
            "mcp_server": "mewflows-jianying",
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def get_jianying_drafts(drafts_dir: str = "", limit: int = 20) -> str:
    """列出本机剪映专业版草稿箱中的现有草稿列表（按修改时间倒序）。"""
    root = detect_jianying_drafts_dir(override=drafts_dir or None)
    if not root:
        return json.dumps({"ok": False, "error": "未检测到剪映草稿目录，请传入 drafts_dir 参数"}, ensure_ascii=False)
    drafts = list_jianying_drafts(root)[: max(1, min(100, int(limit)))]
    return json.dumps(
        {"ok": True, "drafts_dir": str(root.resolve()), "count": len(drafts), "drafts": drafts},
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def list_mewflows_projects() -> str:
    """列出 MewFlows 中已创建的所有短剧项目及其镜头、首帧图、视频、音频就绪状态。"""
    items = []
    for p in list_projects():
        img_cnt = sum(1 for s in p.shots if s.image_path and Path(s.image_path).exists())
        vid_cnt = sum(1 for s in p.shots if s.video_path and Path(s.video_path).exists())
        aud_cnt = sum(1 for s in p.shots if s.mixed_audio_path and Path(s.mixed_audio_path).exists())
        items.append(
            {
                "project_id": p.project_id,
                "title": p.title,
                "dish": p.dish,
                "status": p.status,
                "production_mode": p.production_mode,
                "pacing_mode": p.pacing_mode,
                "shots": len(p.shots),
                "images_ready": img_cnt,
                "videos_ready": vid_cnt,
                "audios_ready": aud_cnt,
                "duration_sec": p.target_duration_sec,
                "jianying_draft_path": p.jianying_draft_path,
            }
        )
    return json.dumps({"ok": True, "count": len(items), "projects": items}, ensure_ascii=False, indent=2)


@mcp.tool()
def export_project_to_jianying(
    project_id: str,
    draft_name: str = "",
    drafts_dir: str = "",
    clean_mode: bool = True,
    include_sfx_markers: bool = True,
) -> str:
    """
    一键将 MewFlows 作品用 pyJianYingDraft 生成多轨草稿并直接推送到本机剪映专业版草稿箱。
    默认 clean_mode=True（黄金分工纯净工作稿）：100%保留视频原生声音，不混入粗糙本地音效，
    附带抖音描边花字轨与顶部淡青色「补音效打点提示轨」（在剪映补完热梗音效和BGM后删掉标记轨即可）。
    """
    proj = load_project(project_id)
    if not proj:
        return json.dumps({"ok": False, "error": f"项目不存在: {project_id}"}, ensure_ascii=False)
    pdir = project_dir_for(project_id)
    res = push_project_to_jianying(
        project=proj,
        project_dir=pdir,
        draft_name=draft_name.strip() or None,
        override_drafts_dir=drafts_dir.strip() or None,
        clean_mode=bool(clean_mode),
        include_sfx_markers=bool(include_sfx_markers),
    )
    save_project(proj)
    return json.dumps(res, ensure_ascii=False, indent=2)


@mcp.tool()
def get_project_happywan_prompt(project_id: str, mode: str = "45s") -> str:
    """获取指定 MewFlows 作品的一键 HappyWan 完整提示词（mode 支持 '45s' 或 '15s'）。"""
    proj = load_project(project_id)
    if not proj:
        return json.dumps({"ok": False, "error": f"项目不存在: {project_id}"}, ensure_ascii=False)
    norm_mode = "15s" if mode == "15s" else "45s"
    return build_happywan_prompt_text(proj, mode=norm_mode)


@mcp.tool()
def create_jianying_draft(
    draft_name: str,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    drafts_dir: str = "",
) -> str:
    """在本机剪映草稿箱中创建一个全新的空白多轨草稿（默认 9:16 竖屏 1080x1920 30fps）。"""
    import pyJianYingDraft as draft

    root = detect_jianying_drafts_dir(override=drafts_dir.strip() or None)
    if not root:
        return json.dumps({"ok": False, "error": "未找到剪映草稿目录，请提供 drafts_dir"}, ensure_ascii=False)

    safe_name = sanitize_draft_name(draft_name, fallback="MewFlows_NewDraft")
    df = draft.DraftFolder(str(root))
    script = df.create_draft(
        safe_name,
        width=int(width),
        height=int(height),
        fps=int(fps),
        maintrack_adsorb=False,
        allow_replace=True,
    )
    script.append_track(draft.TrackSpec(draft.TrackType.video, name="main_video"))
    script.append_track(draft.TrackSpec(draft.TrackType.audio, name="main_audio"))
    script.append_track(draft.TrackSpec(draft.TrackType.text, name="main_subtitles"))
    script.save()
    draft_path = (root / safe_name).resolve()
    return json.dumps(
        {
            "ok": True,
            "draft_name": safe_name,
            "draft_path": str(draft_path),
            "width": width,
            "height": height,
            "fps": fps,
            "message": f"空白剪映草稿「{safe_name}」已创建，打开剪映专业版即可看到。",
        },
        ensure_ascii=False,
        indent=2,
    )


@mcp.tool()
def assemble_jianying_draft(
    draft_name: str,
    video_clips: List[Dict[str, Any]],
    audio_clips: Optional[List[Dict[str, Any]]] = None,
    subtitles: Optional[List[Dict[str, Any]]] = None,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    drafts_dir: str = "",
) -> str:
    """
    一站式组装任意本地素材为剪映专业版多轨草稿并直推草稿箱。
    参数格式：
    - video_clips: [{"path": "D:/a.mp4", "duration_sec": 5.0, "volume": 1.0}, ...]（支持 mp4/mov/png/jpg，自动顺序拼接）
    - audio_clips: [{"path": "D:/bgm.mp3", "start_sec": 0.0, "duration_sec": 15.0, "volume": 0.6}, ...]（可选）
    - subtitles: [{"text": "哈哈笑死", "start_sec": 1.0, "duration_sec": 2.0, "style": "pop_yellow"}, ...]（可选，style 支持 pop_yellow / alert_red）
    """
    import pyJianYingDraft as draft

    root = detect_jianying_drafts_dir(override=drafts_dir.strip() or None)
    if not root:
        return json.dumps({"ok": False, "error": "未找到剪映草稿目录，请提供 drafts_dir"}, ensure_ascii=False)

    safe_name = sanitize_draft_name(draft_name, fallback="MewFlows_Assembled")
    df = draft.DraftFolder(str(root))
    script = df.create_draft(
        safe_name,
        width=int(width),
        height=int(height),
        fps=int(fps),
        maintrack_adsorb=False,
        allow_replace=True,
    )
    draft_dir = root / safe_name
    res_dir = draft_dir / "MewFlows_Resources"
    res_dir.mkdir(parents=True, exist_ok=True)

    t_video = script.append_track(draft.TrackSpec(draft.TrackType.video, name="MewFlows_Video"))
    t_audio = script.append_track(draft.TrackSpec(draft.TrackType.audio, name="MewFlows_Audio"))
    t_text = script.append_track(draft.TrackSpec(draft.TrackType.text, name="MewFlows_Subtitles"))

    cursor_us = 0
    added_videos = 0
    warnings: List[str] = []

    for idx, item in enumerate(video_clips or [], start=1):
        src = Path(str(item.get("path", "")))
        if not src.exists():
            warnings.append(f"视频/图片不存在已跳过: {src}")
            continue
        dst = res_dir / f"v_{idx:02d}{src.suffix.lower()}"
        shutil.copy2(src, dst)
        vmat = draft.VideoMaterial(str(dst.resolve()))
        is_photo = dst.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp")
        req_dur_sec = item.get("duration_sec")
        if req_dur_sec is not None:
            dur_us = int(round(max(0.5, float(req_dur_sec)) * 1_000_000))
        else:
            dur_us = 5_000_000 if is_photo else int(vmat.duration)
        if not is_photo:
            dur_us = min(dur_us, int(vmat.duration))
        vol = float(item.get("volume", 1.0))
        start_us = int(round(float(item["start_sec"]) * 1_000_000)) if "start_sec" in item and item["start_sec"] is not None else cursor_us
        vseg = draft.VideoSegment(
            vmat,
            draft.Timerange(start_us, dur_us),
            source_timerange=None if is_photo else draft.Timerange(0, dur_us),
            volume=vol,
        )
        script.add_segment(vseg, track=t_video)
        cursor_us = max(cursor_us, start_us + dur_us)
        added_videos += 1

    added_audios = 0
    last_a_end = 0
    for idx, item in enumerate(audio_clips or [], start=1):
        src = Path(str(item.get("path", "")))
        if not src.exists():
            warnings.append(f"音频不存在已跳过: {src}")
            continue
        dst = res_dir / f"a_{idx:02d}{src.suffix.lower()}"
        shutil.copy2(src, dst)
        amat = draft.AudioMaterial(str(dst.resolve()))
        start_us = int(round(max(0.0, float(item.get("start_sec", 0.0))) * 1_000_000))
        if start_us < last_a_end:
            # Create a fresh audio track if overlapping existing audio clip
            target_track = script.append_track(draft.TrackSpec(draft.TrackType.audio, name=f"MewFlows_Audio_{idx}"))
        else:
            target_track = t_audio
        req_dur = item.get("duration_sec")
        dur_us = min(int(amat.duration), int(round(float(req_dur) * 1_000_000))) if req_dur is not None else int(amat.duration)
        vol = float(item.get("volume", 1.0))
        aseg = draft.AudioSegment(
            amat,
            draft.Timerange(start_us, dur_us),
            source_timerange=draft.Timerange(0, dur_us),
            volume=vol,
        )
        script.add_segment(aseg, track=target_track)
        if target_track == t_audio:
            last_a_end = start_us + dur_us
        added_audios += 1

    added_subs = 0
    last_txt_end = -100_000
    for item in subtitles or []:
        txt = str(item.get("text", "")).strip()
        if not txt:
            continue
        start_us = int(round(max(0.0, float(item.get("start_sec", 0.0))) * 1_000_000))
        dur_us = int(round(max(0.4, float(item.get("duration_sec", 2.0))) * 1_000_000))
        style = str(item.get("style", "pop_yellow"))
        new_end = _add_text_segment_safe(script, t_text, txt, start_us, dur_us, style, last_txt_end)
        if new_end != last_txt_end:
            last_txt_end = new_end
            added_subs += 1

    script.save()
    return json.dumps(
        {
            "ok": True,
            "draft_name": safe_name,
            "draft_path": str(draft_dir.resolve()),
            "added_videos": added_videos,
            "added_audios": added_audios,
            "added_subtitles": added_subs,
            "total_duration_sec": round(cursor_us / 1_000_000, 2),
            "warnings": warnings,
            "message": f"剪映草稿「{safe_name}」组装完成并已写入本机草稿箱，打开剪映专业版即可编辑。",
        },
        ensure_ascii=False,
        indent=2,
    )
