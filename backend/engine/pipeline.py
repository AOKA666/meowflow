from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from backend.config import PROJECTS_DIR, load_settings
from backend.engine.audio_engine import build_shot_audio, generate_project_audio
from backend.engine.jianying_exporter import export_jianying_draft, export_prompt_pack
from backend.engine.storyboard import generate_storyboard_builtin, generate_storyboard_with_llm
from backend.engine.video_composer import compose_final_video
from backend.engine.visual_engine import (
    generate_shot_image_only,
    generate_shot_video_from_image,
    generate_shot_visual,
)
from backend.models import BatchCreateRequest, IdeaItem, VideoProject

# Track active asyncio tasks so UI can observe live pipeline runs
_RUNNING_TASKS: Dict[str, asyncio.Task] = {}


def project_dir_for(project_id: str) -> Path:
    return PROJECTS_DIR / project_id


def save_project(project: VideoProject) -> VideoProject:
    project.updated_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pdir = project_dir_for(project.project_id)
    pdir.mkdir(parents=True, exist_ok=True)
    (pdir / "project.json").write_text(
        json.dumps(project.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return project


def load_project(project_id: str) -> Optional[VideoProject]:
    pfile = project_dir_for(project_id) / "project.json"
    if not pfile.exists():
        return None
    try:
        return VideoProject(**json.loads(pfile.read_text(encoding="utf-8")))
    except Exception:
        return None


def list_projects() -> List[VideoProject]:
    items: List[VideoProject] = []
    for pdir in PROJECTS_DIR.iterdir():
        if pdir.is_dir():
            proj = load_project(pdir.name)
            if proj:
                items.append(proj)
    items.sort(key=lambda p: p.created_at, reverse=True)
    return items


def delete_project(project_id: str) -> bool:
    pdir = project_dir_for(project_id)
    if pdir.exists():
        shutil.rmtree(pdir, ignore_errors=True)
        return True
    return False


def _log(project: VideoProject, msg: str, step: Optional[str] = None, progress: Optional[int] = None) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    project.logs.append(f"[{ts}] {msg}")
    if step is not None:
        project.current_step = step
    if progress is not None:
        project.progress = progress
    save_project(project)


async def run_project_pipeline(project_id: str, force_visuals: bool = False) -> VideoProject:
    """
    Full automated 5-stage production pipeline for one video project:
    1. Ensure storyboard script exists (15%)
    2. Generate 4-layer audio: Edge-TTS voiceover + Comedy SFX + BGM mix (45%)
    3. Generate visual keyframes/videos via configured AI provider or fast animatic (75%)
    4. Compose 9:16 1080x1920 MP4 with Douyin pop-up subtitles via FFmpeg (92%)
    5. Export JianYing (剪映) draft package + Markdown Prompt Pack (100%)
    """
    project = load_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    pdir = project_dir_for(project_id)
    settings = load_settings()
    project.error_message = None

    try:
        # Stage 1: Storyboard check
        if not project.shots:
            project.status = "scripting"
            _log(project, "正在生成 5 幕爆款分镜剧本...", "生成分镜脚本", 12)
            gen = await generate_storyboard_with_llm(project_id, project.dish)
            project.shots = gen.shots
            project.title = gen.title
            project.hook_style = gen.hook_style
            project.ending_style = gen.ending_style
            project.cover_title = gen.cover_title
            project.douyin_caption = gen.douyin_caption
            project.used_gags = gen.used_gags
            project.target_duration_sec = gen.target_duration_sec

        # Stage 2: Voiceover + 4-Layer SFX/BGM Mixing
        project.status = "voicing"
        _log(project, f"正在为 {len(project.shots)} 个镜头自动配音并混音 4 层音轨...", "自动配音与4层混音", 28)
        await generate_project_audio(project, pdir)
        _log(project, "所有镜头配音、喜剧音效与分段 BGM 混音完成", "音轨混音完成", 48)

        # Stage 3: Visual Assets (Animatic / DashScope Wanx / Kling / SiliconFlow / Custom)
        project.status = "visualizing"
        _log(project, f"正在执行视觉生成（引擎：{settings.visual_provider}）...", "批量生成分镜视觉素材", 56)
        sem = asyncio.Semaphore(3)

        async def _vis_worker(s):
            async with sem:
                await generate_shot_visual(s, project, pdir, force_regenerate=force_visuals)

        await asyncio.gather(*[_vis_worker(s) for s in project.shots])
        _log(project, f"全部 {len(project.shots)} 个镜头视觉素材准备就绪", "视觉素材就绪", 76)

        # Stage 4: FFmpeg 9:16 Video Composition + Douyin Subtitles
        project.status = "composing"
        _log(project, "正在用 FFmpeg 合成 1080×1920 竖屏成片并烧录抖音花字字幕...", "合成 9:16 竖屏成片", 84)
        final_mp4 = await compose_final_video(project, pdir)
        _log(project, f"成片合成成功：{final_mp4.name}", "导出剪映草稿与提示词包", 94)

        # Stage 5: Prompt Pack & JianYing Draft Export
        export_prompt_pack(project, pdir)
        if settings.auto_export_jianying:
            draft_dir = export_jianying_draft(project, pdir)
            _log(project, f"剪映草稿包已导出：{draft_dir.name}/", "全部生产完成", 100)
        else:
            project.progress = 100
            project.current_step = "全部生产完成"

        project.status = "completed"
        save_project(project)
        return project

    except Exception as exc:
        project.status = "failed"
        project.error_message = str(exc)
        _log(project, f"流水线执行失败：{exc}", "执行失败")
        return project


async def create_batch_projects(req: BatchCreateRequest) -> List[VideoProject]:
    """Create a batch of projects from confirmed ideas (preferred) or raw dish titles."""
    created: List[VideoProject] = []

    work_items: List[tuple[str, Optional[IdeaItem]]] = []
    if req.ideas:
        for idea in req.ideas:
            if idea.selected and idea.dish.strip():
                work_items.append((idea.dish.strip(), idea))
    else:
        for raw_dish in req.dishes:
            if raw_dish.strip():
                work_items.append((raw_dish.strip(), None))

    for dish, idea in work_items:
        pid = f"mew_{datetime.now().strftime('%m%d_%H%M%S')}_{uuid.uuid4().hex[:5]}"
        if req.use_llm:
            proj = await generate_storyboard_with_llm(
                project_id=pid,
                dish=dish,
                shot_count=req.shot_count,
                include_cat_litter_scoop=req.include_cat_litter_scoop,
                include_maotai_prop=req.include_maotai_prop,
                ending_preference=req.ending_preference,
                style_id=req.style_id,
                idea=idea,
            )
        else:
            proj = generate_storyboard_builtin(
                project_id=pid,
                dish=dish,
                shot_count=req.shot_count,
                include_cat_litter_scoop=req.include_cat_litter_scoop,
                include_maotai_prop=req.include_maotai_prop,
                ending_preference=req.ending_preference,
                style_id=req.style_id,
                idea=idea,
            )
        if req.auto_run:
            proj.status = "queued"
            proj.current_step = "已加入批量自动化队列"
        save_project(proj)
        export_prompt_pack(proj, project_dir_for(pid))
        created.append(proj)

    if req.auto_run and created:
        # Image-First Safety Gate: if using any real image/video API, run Stage 1 (Audio + First-Frame Images ONLY)
        # so the user inspects all images before spending on video generation!
        settings = load_settings()
        if settings.image_provider != "preview_animatic" or settings.video_provider in ("dashscope_wanx", "kling_api"):
            asyncio.create_task(_run_batch_images_queue([p.project_id for p in created]))
        else:
            asyncio.create_task(_run_batch_queue([p.project_id for p in created]))

    return created


async def _run_batch_images_queue(project_ids: List[str]) -> None:
    settings = load_settings()
    sem = asyncio.Semaphore(max(1, settings.max_concurrent_jobs))

    async def _one(pid: str):
        async with sem:
            await run_stage_images(pid, force=False)

    await asyncio.gather(*[_one(pid) for pid in project_ids])


async def _run_batch_queue(project_ids: List[str]) -> None:
    settings = load_settings()
    sem = asyncio.Semaphore(max(1, settings.max_concurrent_jobs))

    async def _one(pid: str):
        async with sem:
            await run_project_pipeline(pid)

    await asyncio.gather(*[_one(pid) for pid in project_ids])


def trigger_project_pipeline_bg(project_id: str, force_visuals: bool = False) -> None:
    existing = _RUNNING_TASKS.get(project_id)
    if existing and not existing.done():
        return
    proj = load_project(project_id)
    if proj:
        proj.status = "queued"
        proj.current_step = "已启动自动化流水线"
        save_project(proj)
    task = asyncio.create_task(run_project_pipeline(project_id, force_visuals=force_visuals))
    _RUNNING_TASKS[project_id] = task


async def regenerate_single_shot(project_id: str, shot_id: int, regen_audio: bool = True, regen_visual: bool = True) -> VideoProject:
    project = load_project(project_id)
    if not project:
        raise ValueError("项目不存在")
    pdir = project_dir_for(project_id)
    shot = next((s for s in project.shots if s.shot_id == shot_id), None)
    if not shot:
        raise ValueError(f"镜头 #{shot_id} 不存在")

    if regen_audio:
        await build_shot_audio(shot, pdir)
    if regen_visual:
        await generate_shot_visual(shot, project, pdir, force_regenerate=True)

    _log(project, f"镜头 #{shot_id:02d} 已独立重生成（音频={regen_audio}, 视觉={regen_visual}）")
    return project


async def run_stage_images(project_id: str, force: bool = False) -> VideoProject:
    """
    Stage 1 Batch (Image-First Gate):
    Generates voiceover/SFX audio + ONLY first-frame images for every shot, saving
    live progress after EACH shot so the UI shows exact progress with zero video spend.
    """
    project = load_project(project_id)
    if not project:
        raise ValueError("项目不存在")
    pdir = project_dir_for(project_id)
    settings = load_settings()
    project.error_message = None
    project.status = "visualizing"
    total = max(1, len(project.shots))

    img_model_label = (
        f"中转站 {settings.relay_model}"
        if settings.image_provider == "openai_relay"
        else f"通义万相 {settings.dashscope_t2i_model}"
        if settings.image_provider == "dashscope_wanx"
        else settings.image_provider
    )
    _log(
        project,
        f"【阶段1·审图模式】开始使用 {img_model_label} 批量生成 {total} 张首帧图（参考角色库={settings.use_character_refs}，不调用视频API）...",
        f"正在用 {img_model_label} 生成首帧图 0 / {total}",
        8,
    )

    # Ensure audio tracks exist too so user can preview voice while reviewing images
    missing_audio = any(not s.mixed_audio_path or not Path(s.mixed_audio_path).exists() for s in project.shots)
    if missing_audio:
        _log(project, "同步生成配音与四层音效...", "正在生成配音与音效", 15)
        await generate_project_audio(project, pdir)

    completed = 0
    sem = asyncio.Semaphore(2)

    async def _w(s):
        nonlocal completed
        async with sem:
            s.status = "generating"
            save_project(project)
            await generate_shot_image_only(s, project, pdir, force_regenerate=force)
            completed += 1
            pct = 15 + int(completed / total * 80)
            err_hint = f"（注意：{s.error_message}）" if s.error_message else ""
            _log(
                project,
                f"首帧图 #{s.shot_id:02d} 完成（{completed}/{total}）{err_hint}",
                f"正在用 {img_model_label} 生成首帧图 {completed} / {total}",
                pct,
            )

    await asyncio.gather(*[_w(s) for s in project.shots])
    project.status = "draft"
    _log(
        project,
        f"✓ 全部 {total} 张首帧图已生成！请先检查每张图片，确认没问题后再点「确认转视频并合成」。",
        f"首帧图已完成 ({total}/{total}) · 等待审图确认",
        100,
    )
    return project


async def run_stage_videos(project_id: str, force: bool = False, auto_compose: bool = True) -> VideoProject:
    """
    Stage 2 Batch (After User Confirms Images):
    Converts confirmed first-frame images into 5s AI video clips (I2V), saving live
    progress after each shot, and automatically composes the final 9:16 MP4.
    """
    project = load_project(project_id)
    if not project:
        raise ValueError("项目不存在")
    pdir = project_dir_for(project_id)
    settings = load_settings()
    project.error_message = None
    project.status = "visualizing"
    total = max(1, len(project.shots))

    _log(
        project,
        f"【阶段2·图生视频】正在基于已确认首帧图批量转视频（引擎：{settings.video_provider}）...",
        f"正在图生视频 0 / {total}",
        10,
    )

    completed = 0
    sem = asyncio.Semaphore(2)

    async def _w(s):
        nonlocal completed
        async with sem:
            s.status = "generating"
            save_project(project)
            await generate_shot_video_from_image(s, project, pdir, force_regenerate=force)
            completed += 1
            pct = 10 + int(completed / total * 70)
            _log(
                project,
                f"镜头 #{s.shot_id:02d} 视频处理完成（{completed}/{total}）",
                f"正在图生视频 {completed} / {total}",
                pct,
            )

    await asyncio.gather(*[_w(s) for s in project.shots])

    if auto_compose:
        project.status = "composing"
        _log(project, "全部视频片段就绪，正在用 FFmpeg 合成 9:16 成片与剪映草稿...", "正在合成 9:16 成片", 88)
        try:
            await compose_final_video(project, pdir)
            export_prompt_pack(project, pdir)
            if settings.auto_export_jianying:
                export_jianying_draft(project, pdir)
            project.status = "completed"
            _log(project, "✓ 全部视频生成并合成 9:16 成片完成！", "全部生产完成", 100)
        except Exception as exc:
            project.status = "failed"
            project.error_message = str(exc)
            _log(project, f"合成失败：{exc}", "合成失败")
    else:
        project.status = "draft"
        _log(project, "视频素材已就绪，可点击「合成 9:16 成片」", "视频素材已就绪", 90)
    return project


def trigger_stage_images_bg(project_id: str, force: bool = False) -> None:
    existing = _RUNNING_TASKS.get(project_id)
    if existing and not existing.done():
        return
    proj = load_project(project_id)
    if proj:
        proj.status = "visualizing"
        proj.progress = 5
        proj.current_step = "正在启动首帧图批量生成..."
        save_project(proj)
    _RUNNING_TASKS[project_id] = asyncio.create_task(run_stage_images(project_id, force=force))


def trigger_stage_videos_bg(project_id: str, force: bool = False, auto_compose: bool = True) -> None:
    existing = _RUNNING_TASKS.get(project_id)
    if existing and not existing.done():
        return
    proj = load_project(project_id)
    if proj:
        proj.status = "visualizing"
        proj.progress = 5
        proj.current_step = "正在启动批量图生视频..."
        save_project(proj)
    _RUNNING_TASKS[project_id] = asyncio.create_task(
        run_stage_videos(project_id, force=force, auto_compose=auto_compose)
    )


async def recompose_project_video(project_id: str) -> VideoProject:
    project = load_project(project_id)
    if not project:
        raise ValueError("项目不存在")
    pdir = project_dir_for(project_id)
    project.status = "composing"
    _log(project, "正在根据最新分镜修改重新合成成片...", "重新合成 9:16 成片", 82)
    try:
        await compose_final_video(project, pdir)
        export_prompt_pack(project, pdir)
        if load_settings().auto_export_jianying:
            export_jianying_draft(project, pdir)
        project.status = "completed"
        _log(project, "成片与剪映草稿已重新合成更新！", "全部生产完成", 100)
    except Exception as exc:
        project.status = "failed"
        project.error_message = str(exc)
        _log(project, f"重新合成失败：{exc}", "合成失败")
    return project
