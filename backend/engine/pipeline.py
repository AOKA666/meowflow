from __future__ import annotations

import asyncio
import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from backend.config import PROJECTS_DIR, load_settings
from backend.engine.audio_engine import build_shot_audio, generate_project_audio, generate_project_foley_and_remix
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


def recover_interrupted_projects() -> int:
    """Reset any zombie projects left in active states after a server reload/restart."""
    active_states = {"queued", "scripting", "voicing", "visualizing", "composing"}
    recovered = 0
    for proj in list_projects():
        if proj.status in active_states:
            proj.status = "draft"
            proj.current_step = "上次任务因服务重启中断，点「生成首帧与配音」可从断点继续"
            for s in proj.shots:
                if s.status == "generating":
                    s.status = "ready" if (s.video_path or s.image_path) else "pending"
            ts = datetime.now().strftime("%H:%M:%S")
            proj.logs.append(f"[{ts}] 检测到服务重启前有未完成后台任务，已自动解除卡死状态（已有音频/图片会保留，点继续即可断点续跑）")
            save_project(proj)
            recovered += 1
    return recovered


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
    Production pipeline for one video project, respecting project.production_mode:
    - semi_auto: Storyboard -> 4-layer audio -> First-frame images ONLY -> stop for manual video upload.
    - full_auto: Storyboard -> 4-layer audio -> First-frame images -> API I2V -> FFmpeg 9:16 compose + JianYing draft.
    """
    project = load_project(project_id)
    if not project:
        raise ValueError(f"项目不存在: {project_id}")

    pdir = project_dir_for(project_id)
    project.error_message = None

    try:
        # Stage 1: Ensure storyboard script exists
        if not project.shots:
            project.status = "scripting"
            _log(project, "正在生成 5 幕爆款分镜剧本...", "生成分镜脚本", 10)
            gen = await generate_storyboard_with_llm(project_id, project.dish)
            project.shots = gen.shots
            project.title = gen.title
            project.hook_style = gen.hook_style
            project.ending_style = gen.ending_style
            project.cover_title = gen.cover_title
            project.douyin_caption = gen.douyin_caption
            project.used_gags = gen.used_gags
            project.target_duration_sec = gen.target_duration_sec
            save_project(project)

        # Semi-auto mode: generate audio + first-frame images only, then pause for manual video uploads
        if project.production_mode == "semi_auto":
            return await run_stage_images(project_id, force=force_visuals, chain_videos=False)

        # Full-auto mode: Stage 1 (Audio + First-frame images) -> Stage 2 (API I2V + FFmpeg compose + JianYing draft)
        project = await run_stage_images(project_id, force=force_visuals, chain_videos=True)
        if project.status == "failed":
            return project
        return await run_stage_videos(project_id, force=force_visuals, auto_compose=True, start_pct=50)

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
                pacing_mode=req.pacing_mode,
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
                pacing_mode=req.pacing_mode,
            )
        proj.production_mode = req.production_mode
        proj.pacing_mode = req.pacing_mode
        if req.auto_run:
            proj.status = "queued"
            proj.current_step = (
                "已加入全自动生成队列"
                if req.production_mode == "full_auto"
                else "已加入半自动队列（生成配音与首帧图）"
            )
        save_project(proj)
        export_prompt_pack(proj, project_dir_for(pid))
        created.append(proj)

    if req.auto_run and created:
        if req.production_mode == "semi_auto":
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


async def run_stage_images(project_id: str, force: bool = False, chain_videos: bool = False) -> VideoProject:
    """
    Stage 1 Batch (Image-First Gate / Semi-Auto Mode):
    Generates voiceover/SFX audio + ONLY first-frame images for every shot, saving
    live progress after EACH shot so the UI shows exact progress with zero video spend.
    Wrapped in outer try/except so a project can NEVER remain stuck in 'visualizing'.
    """
    project = load_project(project_id)
    if not project:
        raise ValueError("项目不存在")
    pdir = project_dir_for(project_id)
    settings = load_settings()
    project.error_message = None
    project.status = "visualizing"
    total = max(1, len(project.shots))

    try:
        img_model_label = (
            f"中转站 {settings.relay_model}"
            if settings.image_provider == "openai_relay"
            else f"通义万相 {settings.dashscope_t2i_model}"
            if settings.image_provider == "dashscope_wanx"
            else settings.image_provider
        )
        mode_tag = "全自动·阶段1首帧图" if chain_videos else ("半自动·首帧图与配音" if project.production_mode == "semi_auto" else "阶段1·审图模式")
        _log(
            project,
            f"【{mode_tag}】开始使用 {img_model_label} 批量生成 {total} 张首帧图（参考角色库={settings.use_character_refs}，不调用视频API）...",
            f"正在用 {img_model_label} 生成首帧图 0 / {total}",
            6 if chain_videos else 8,
        )

        # Ensure audio tracks exist too so user can preview voice while reviewing images
        missing_audio = any(not s.mixed_audio_path or not Path(s.mixed_audio_path).exists() for s in project.shots)
        if missing_audio:
            _log(project, "同步生成配音与自然音效...", "正在生成配音与音效", 12 if chain_videos else 15)
            await generate_project_audio(project, pdir)
        _log(
            project,
            f"配音与音效已就绪，开始调用 {img_model_label} 生成 {total} 张首帧图...",
            f"正在用 {img_model_label} 生成首帧图 0 / {total}",
            15 if chain_videos else 18,
        )

        completed = 0
        sem = asyncio.Semaphore(2)

        async def _w(s):
            nonlocal completed
            async with sem:
                s.status = "generating"
                save_project(project)
                await generate_shot_image_only(s, project, pdir, force_regenerate=force)
                completed += 1
                pct = (12 + int(completed / total * 33)) if chain_videos else (15 + int(completed / total * 80))
                err_hint = f"（注意：{s.error_message}）" if s.error_message else ""
                _log(
                    project,
                    f"首帧图 #{s.shot_id:02d} 完成（{completed}/{total}）{err_hint}",
                    f"正在用 {img_model_label} 生成首帧图 {completed} / {total}",
                    pct,
                )

        await asyncio.gather(*[_w(s) for s in project.shots])
        failed_shots = [s for s in project.shots if s.status == "failed" or bool(s.error_message)]
        ok_cnt = total - len(failed_shots)

        if chain_videos:
            _log(
                project,
                f"阶段1首帧图结束（{ok_cnt}/{total} 成功），全自动模式继续进入阶段2（图生视频并合成）...",
                f"首帧图已完成 ({ok_cnt}/{total}) · 即将转视频",
                48,
            )
            return project

        if failed_shots:
            project.status = "partial_failed"
            project.error_message = f"{ok_cnt}/{total} 成功，{len(failed_shots)} 镜首帧生图失败可单独重试"
            _log(
                project,
                f"⚠️ 首帧图部分完成：{ok_cnt}/{total} 成功，{len(failed_shots)} 镜失败，可点「仅重试失败镜头」或单镜重画。",
                f"首帧图部分完成（{ok_cnt}/{total} 成功，{len(failed_shots)} 镜失败可重试）",
                100,
            )
            return project

        project.status = "draft"
        if project.production_mode == "semi_auto":
            _log(
                project,
                f"✓ 全部 {total} 张首帧图与配音已就绪（半自动模式）！请手动上传各镜分镜视频（支持「批量导入视频」或单镜上传），完成后点「合成 9:16 成片」。",
                f"首帧图已完成 ({total}/{total}) · 等待手动上传分镜视频",
                100,
            )
        else:
            _log(
                project,
                f"✓ 全部 {total} 张首帧图已生成！请先检查每张图片，确认没问题后再点「确认转视频并合成」。",
                f"首帧图已完成 ({total}/{total}) · 等待审图确认",
                100,
            )
        return project
    except Exception as exc:
        project.status = "failed"
        project.error_message = f"批量生首帧图异常中止：{exc}"
        for s in project.shots:
            if s.status == "generating":
                s.status = "failed"
        _log(project, f"批量生首帧图失败：{exc}", "首帧生成失败")
        return project


async def run_stage_videos(
    project_id: str,
    force: bool = False,
    auto_compose: bool = True,
    start_pct: int = 10,
) -> VideoProject:
    """
    Stage 2 Batch (After User Confirms Images or Full-Auto Stage 2):
    Converts confirmed first-frame images (or character refs for HappyWan/R2V) into AI video clips,
    saving live progress after each shot, and automatically composes the final 9:16 MP4.
    Wrapped in outer try/except so a project can NEVER remain stuck in 'visualizing'.
    """
    project = load_project(project_id)
    if not project:
        raise ValueError("项目不存在")
    pdir = project_dir_for(project_id)
    settings = load_settings()
    project.error_message = None
    project.status = "visualizing"
    total = max(1, len(project.shots))

    try:
        _log(
            project,
            f"【阶段2·图生视频】正在基于已确认首帧图批量转视频（引擎：{settings.video_provider}）...",
            f"正在图生视频 0 / {total}",
            start_pct,
        )

        completed = 0
        sem = asyncio.Semaphore(2)
        span = max(20, 82 - start_pct)

        async def _w(s):
            nonlocal completed
            async with sem:
                s.status = "generating"
                save_project(project)
                await generate_shot_video_from_image(s, project, pdir, force_regenerate=force)
                completed += 1
                pct = start_pct + int(completed / total * span)
                err_hint = f"（失败：{s.error_message}）" if s.error_message else ""
                _log(
                    project,
                    f"镜头 #{s.shot_id:02d} 视频处理完成（{completed}/{total}）{err_hint}",
                    f"正在图生视频 {completed} / {total}",
                    pct,
                )

        await asyncio.gather(*[_w(s) for s in project.shots])
        failed_shots = [s for s in project.shots if s.status == "failed" or bool(s.error_message)]
        ok_cnt = total - len(failed_shots)

        # If Video-to-Audio Foley engine (MMAudio / Local Webhook) is active, generate synced Foley now!
        if settings.sfx_provider in ("fal_mmaudio", "local_webhook"):
            has_v2a = bool(settings.sfx_api_key.strip()) or (
                settings.sfx_provider == "local_webhook" and bool(settings.sfx_api_base_url.strip())
            )
            if has_v2a:
                _log(project, "正在按真实视频画面生成同步自然 Foley 音效并重新混音...", "AI 画面对轨配音效", 84)
                f_ok, warns = await generate_project_foley_and_remix(project, pdir, force_foley=False)
                warn_txt = f"（部分回退：{len(warns)}镜）" if warns else ""
                _log(project, f"画面对轨自然音效完成：{f_ok}/{total} 镜{warn_txt}", "音效混音就绪", 87)

        if auto_compose:
            project.status = "composing"
            _log(project, "正在用 FFmpeg 合成 9:16 成片与剪映草稿...", "正在合成 9:16 成片", 88)
            try:
                await compose_final_video(project, pdir)
                export_prompt_pack(project, pdir)
                if settings.auto_export_jianying:
                    export_jianying_draft(project, pdir)
                if failed_shots:
                    project.status = "partial_failed"
                    project.error_message = f"{ok_cnt}/{total} 成功，{len(failed_shots)} 镜转视频失败可单独重试"
                    _log(
                        project,
                        f"⚠️ 成片已合成，但有 {len(failed_shots)} 镜转视频失败（{ok_cnt}/{total} 成功），可点「仅重试失败镜头」或单镜「重转视频」。",
                        f"部分完成（{ok_cnt}/{total} 成功，{len(failed_shots)} 镜失败可重试）",
                        100,
                    )
                else:
                    project.status = "completed"
                    _log(project, "✓ 全部视频生成并合成 9:16 成片完成！", "全部生产完成", 100)
            except Exception as exc:
                project.status = "failed"
                project.error_message = str(exc)
                _log(project, f"合成失败：{exc}", "合成失败")
        else:
            if failed_shots:
                project.status = "partial_failed"
                project.error_message = f"{ok_cnt}/{total} 成功，{len(failed_shots)} 镜失败可单独重试"
                _log(project, f"⚠️ 视频生成部分完成：{ok_cnt}/{total} 成功，{len(failed_shots)} 镜失败可重试", f"部分完成（{ok_cnt}/{total} 成功，{len(failed_shots)} 镜失败）", 90)
            else:
                project.status = "draft"
                _log(project, "视频素材已就绪，可点击「合成 9:16 成片」", "视频素材已就绪", 90)
        return project
    except Exception as exc:
        project.status = "failed"
        project.error_message = f"批量图生视频异常中止：{exc}"
        for s in project.shots:
            if s.status == "generating":
                s.status = "failed"
        _log(project, f"批量图生视频失败：{exc}", "视频生成失败")
        return project


async def retry_failed_shots(project_id: str) -> VideoProject:
    """Retry ONLY shots that failed image or video generation, without re-running already succeeded shots."""
    project = load_project(project_id)
    if not project:
        raise ValueError("项目不存在")
    pdir = project_dir_for(project_id)
    failed = [s for s in project.shots if s.status == "failed" or bool(s.error_message)]
    if not failed:
        _log(project, "当前没有失败镜头，无需重试", project.current_step)
        return project

    project.status = "visualizing"
    project.error_message = None
    total = len(failed)
    _log(project, f"开始仅重试 {total} 个失败镜头（不重复消耗已成功镜头）...", f"正在重试失败镜头 0 / {total}", 15)

    try:
        done = 0
        sem = asyncio.Semaphore(2)

        async def _retry_one(s):
            nonlocal done
            async with sem:
                err_txt = s.error_message or ""
                is_vid_fail = ("视频" in err_txt) or (
                    s.image_path
                    and Path(s.image_path).exists()
                    and ("_keyframe" in Path(s.image_path).name or "_custom" in Path(s.image_path).name)
                    and not s.video_path
                    and project.production_mode == "full_auto"
                )
                s.status = "generating"
                save_project(project)
                if is_vid_fail:
                    await generate_shot_video_from_image(s, project, pdir, force_regenerate=True)
                else:
                    await generate_shot_image_only(s, project, pdir, force_regenerate=True)
                done += 1
                _log(
                    project,
                    f"失败镜头 #{s.shot_id:02d} 重试完成（{done}/{total}）",
                    f"正在重试失败镜头 {done} / {total}",
                    15 + int(done / total * 80),
                )

        await asyncio.gather(*[_retry_one(s) for s in failed])
        still_failed = [s for s in project.shots if s.status == "failed" or bool(s.error_message)]
        if still_failed:
            ok_cnt = len(project.shots) - len(still_failed)
            project.status = "partial_failed"
            project.error_message = f"{ok_cnt}/{len(project.shots)} 成功，仍有 {len(still_failed)} 镜失败"
            _log(project, f"⚠️ 重试结束：仍有 {len(still_failed)} 镜失败，可修改提示词后单镜重试。", f"部分完成（{ok_cnt}/{len(project.shots)} 成功，{len(still_failed)} 镜失败）", 100)
        else:
            project.status = "draft"
            _log(project, "✓ 全部失败镜头已重试成功！", f"全部 {len(project.shots)} 镜已就绪", 100)
        return project
    except Exception as exc:
        project.status = "failed"
        project.error_message = f"重试失败镜头异常：{exc}"
        _log(project, f"重试异常：{exc}", "重试失败")
        return project


def trigger_retry_failed_bg(project_id: str) -> None:
    existing = _RUNNING_TASKS.get(project_id)
    if existing and not existing.done():
        return
    proj = load_project(project_id)
    if proj:
        proj.status = "visualizing"
        proj.progress = 5
        proj.current_step = "正在启动失败镜头重试..."
        save_project(proj)
    _RUNNING_TASKS[project_id] = asyncio.create_task(retry_failed_shots(project_id))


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
    _log(project, "正在按最新音效配置刷新音轨并合成 9:16 成片...", "刷新音轨与合成成片", 76)
    try:
        # Refresh mixed audio tracks so current sfx_provider / real SFX / volume changes apply immediately
        await generate_project_audio(project, pdir, auto_ai_sfx=False)
        _log(project, "音轨刷新完成，正在合成 9:16 竖屏成片与剪映草稿...", "合成 9:16 成片", 86)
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
