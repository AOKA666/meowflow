from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from openai import AsyncOpenAI
from pydantic import BaseModel

from backend.config import (
    ASSETS_DIR,
    BGM_DIR,
    CHARACTERS_DIR,
    FRONTEND_DIR,
    PROJECTS_DIR,
    SFX_DIR,
    STYLES_DIR,
    load_settings,
    save_settings,
    settings_with_status,
)
from backend.engine.audio_engine import synthesize_voice
from backend.engine.character_store import (
    delete_character,
    list_characters,
    set_character_reference_image,
    upsert_character,
)
from backend.engine.idea_generator import brainstorm_ideas
from backend.engine.jianying_exporter import (
    build_image_prompts_text,
    build_video_prompts_text,
    export_prompt_pack,
)
from backend.engine.pipeline import (
    create_batch_projects,
    delete_project,
    list_projects,
    load_project,
    project_dir_for,
    recompose_project_video,
    regenerate_single_shot,
    run_stage_images,
    run_stage_videos,
    save_project,
    trigger_project_pipeline_bg,
    trigger_stage_images_bg,
    trigger_stage_videos_bg,
)
from backend.engine.sfx_library import (
    BGM_CATALOG,
    SFX_CATALOG,
    ensure_builtin_audio_assets,
    list_audio_library,
)
from backend.engine.style_learner import (
    delete_style,
    ensure_builtin_style,
    learn_style_from_videos,
    list_styles,
)
from backend.engine.viral_dna import PRESET_DISHES, load_ip_bible
from backend.engine.visual_engine import generate_character_portrait, list_relay_models
from backend.models import AppSettings, BatchCreateRequest, BrainstormRequest

app = FastAPI(title="MewFlows · AI萌宠短剧创作工坊", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def _no_cache_static(request, call_next):
    response = await call_next(request)
    p = request.url.path
    if p == "/" or p.startswith("/static/") or p.startswith("/api/") or p.startswith("/projects-data/") or p.startswith("/assets/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    return response


@app.on_event("startup")
async def _startup() -> None:
    ensure_builtin_audio_assets()
    ensure_builtin_style()
    load_settings()
    load_ip_bible()


# ---------------- Presets & Silent Style Library ----------------

@app.get("/api/presets")
async def get_presets() -> Dict[str, Any]:
    return {"dishes": [d["dish"] for d in PRESET_DISHES]}


@app.post("/api/ideas/brainstorm")
async def api_brainstorm_ideas(req: BrainstormRequest) -> Dict[str, Any]:
    existing_dishes = [p.dish for p in list_projects()]
    excludes = list(set(existing_dishes + req.exclude_dishes))
    ideas = await brainstorm_ideas(
        count=req.count,
        topic_hint=req.topic_hint,
        style_id=req.style_id,
        exclude_dishes=excludes,
    )
    return {"ok": True, "ideas": [i.model_dump() for i in ideas]}


@app.get("/api/styles")
async def api_list_styles() -> List[Dict[str, Any]]:
    # Intentionally omit verbose internal_rules from UI list to keep interface clean & focused on content
    out = []
    for s in list_styles():
        out.append({
            "style_id": s.style_id,
            "name": s.name,
            "sample_count": s.sample_count,
            "sample_files": s.sample_files,
            "avg_duration_sec": s.avg_duration_sec,
            "avg_shot_sec": s.avg_shot_sec,
            "aspect_ratio": s.aspect_ratio,
            "is_builtin": s.is_builtin,
            "created_at": s.created_at,
        })
    return out


@app.post("/api/styles/import")
async def api_import_style(
    style_name: str = Form(...),
    user_note: str = Form(""),
    files: List[UploadFile] = File(...),
) -> Dict[str, Any]:
    """Import one or more reference videos to quietly learn a new reusable style profile."""
    if not files:
        raise HTTPException(400, "请至少上传 1 条参考视频")

    tmp_dir = STYLES_DIR / f"upload_{uuid.uuid4().hex[:8]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    saved_paths: List[Path] = []

    try:
        for f in files:
            ext = Path(f.filename or ".mp4").suffix.lower()
            if ext not in (".mp4", ".mov", ".mkv", ".webm"):
                continue
            dest = tmp_dir / Path(f.filename or f"sample_{len(saved_paths)}.mp4").name
            with dest.open("wb") as out:
                shutil.copyfileobj(f.file, out)
            saved_paths.append(dest)

        if not saved_paths:
            raise HTTPException(400, "仅支持 mp4 / mov / mkv / webm 视频文件")

        profile = await learn_style_from_videos(style_name=style_name, video_paths=saved_paths, user_note=user_note)
        return {
            "ok": True,
            "style": {
                "style_id": profile.style_id,
                "name": profile.name,
                "sample_count": profile.sample_count,
                "avg_duration_sec": profile.avg_duration_sec,
                "avg_shot_sec": profile.avg_shot_sec,
                "aspect_ratio": profile.aspect_ratio,
                "is_builtin": False,
                "created_at": profile.created_at,
            },
        }
    finally:
        # Remove raw uploaded videos after silent metric extraction to keep disk clean
        shutil.rmtree(tmp_dir, ignore_errors=True)


@app.delete("/api/styles/{style_id}")
async def api_delete_style(style_id: str) -> Dict[str, Any]:
    if not delete_style(style_id):
        raise HTTPException(400, "内置默认风格不可删除，或风格不存在")
    return {"ok": True}


# ---------------- Persistent API Settings ----------------

SECRET_FIELDS = (
    "llm_api_key",
    "relay_api_key",
    "seedance_api_key",
    "dashscope_api_key",
    "kling_access_key",
    "kling_secret_key",
    "siliconflow_api_key",
    "tts_api_key",
)


class SettingsUpdatePayload(BaseModel):
    settings: Dict[str, Any]
    clear_keys: List[str] = []


@app.get("/api/settings")
async def get_settings() -> Dict[str, Any]:
    return settings_with_status(load_settings())


@app.put("/api/settings")
async def put_settings(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Smart persistent settings update:
    - Accepts either flat settings dict or {settings, clear_keys}.
    - Any secret field left blank preserves the already-saved key on disk unless listed in clear_keys.
    """
    current = load_settings().model_dump()
    if "settings" in payload and isinstance(payload["settings"], dict):
        incoming = payload["settings"]
        clear_keys = set(payload.get("clear_keys", []))
    else:
        incoming = payload
        clear_keys = set(payload.pop("clear_keys", [])) if isinstance(payload.get("clear_keys"), list) else set()

    incoming.pop("saved_status", None)
    incoming.pop("last_saved_at", None)

    for k, v in incoming.items():
        if k not in current:
            continue
        if k in SECRET_FIELDS:
            if k in clear_keys:
                current[k] = ""
            elif isinstance(v, str) and v.strip():
                current[k] = v.strip()
            # else: blank input keeps existing saved key intact!
        else:
            current[k] = v

    for ck in clear_keys:
        if ck in SECRET_FIELDS and ck in current:
            current[ck] = ""

    # Auto-activate corresponding provider when user saves a real API key
    if current.get("relay_api_key") and current.get("image_provider") in ("preview_animatic", "dashscope_wanx") and incoming.get("relay_api_key"):
        current["image_provider"] = "openai_relay"
    if current.get("seedance_api_key") and incoming.get("seedance_api_key"):
        current["video_provider"] = "volc_seedance"
    elif current.get("dashscope_api_key") and current.get("video_provider") == "manual_only":
        current["video_provider"] = "dashscope_wanx"
    if current.get("dashscope_api_key") and current.get("image_provider") == "preview_animatic":
        current["image_provider"] = "dashscope_wanx"
    if current.get("llm_api_key") and current.get("llm_provider") == "builtin_template":
        current["llm_provider"] = "openai_compatible"

    saved = save_settings(AppSettings(**current))
    return settings_with_status(saved)


@app.get("/api/settings/relay-models")
async def api_list_relay_models() -> Dict[str, Any]:
    try:
        models = await list_relay_models()
        return {"ok": True, "models": models}
    except Exception as exc:
        raise HTTPException(400, str(exc))


# ---------------- Character Reference Library ----------------

@app.get("/api/characters")
async def api_list_characters() -> List[Dict[str, Any]]:
    out = []
    for c in list_characters():
        d = c.model_dump()
        if c.reference_image and Path(c.reference_image).exists():
            d["reference_url"] = f"/assets/characters/{Path(c.reference_image).name}"
        else:
            d["reference_url"] = ""
        out.append(d)
    return out


@app.post("/api/characters")
async def api_upsert_character(payload: Dict[str, Any]) -> Dict[str, Any]:
    c = upsert_character(payload)
    d = c.model_dump()
    d["reference_url"] = f"/assets/characters/{Path(c.reference_image).name}" if c.reference_image else ""
    return {"ok": True, "character": d}


@app.delete("/api/characters/{char_id}")
async def api_delete_character(char_id: str) -> Dict[str, Any]:
    if not delete_character(char_id):
        raise HTTPException(404, "角色不存在")
    return {"ok": True}


@app.post("/api/characters/{char_id}/upload-ref")
async def api_upload_character_ref(char_id: str, file: UploadFile = File(...)) -> Dict[str, Any]:
    ext = Path(file.filename or ".png").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, "仅支持 png / jpg / webp 图片")
    dest = CHARACTERS_DIR / f"{char_id}{ext}"
    # Remove any older extension for this character
    for old_ext in (".png", ".jpg", ".jpeg", ".webp"):
        old = CHARACTERS_DIR / f"{char_id}{old_ext}"
        if old != dest and old.exists():
            old.unlink(missing_ok=True)
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    updated = set_character_reference_image(char_id, dest)
    if not updated:
        raise HTTPException(404, "角色不存在")
    d = updated.model_dump()
    d["reference_url"] = f"/assets/characters/{dest.name}"
    return {"ok": True, "character": d}


@app.post("/api/characters/{char_id}/generate-portrait")
async def api_generate_character_portrait(char_id: str) -> Dict[str, Any]:
    try:
        updated = await generate_character_portrait(char_id)
        d = updated.model_dump()
        d["reference_url"] = f"/assets/characters/{Path(updated.reference_image).name}" if updated.reference_image else ""
        return {"ok": True, "character": d}
    except Exception as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/settings/test-llm")
async def test_llm_connection() -> Dict[str, Any]:
    s = load_settings()
    if not s.llm_api_key.strip():
        raise HTTPException(400, "请先填写并保存 LLM API Key")
    try:
        client = AsyncOpenAI(
            api_key=s.llm_api_key.strip(),
            base_url=s.llm_base_url.strip(),
            timeout=15.0,
        )
        resp = await client.chat.completions.create(
            model=s.llm_model.strip(),
            messages=[{"role": "user", "content": "回复 OK"}],
            max_tokens=8,
        )
        reply = (resp.choices[0].message.content or "").strip()
        return {"ok": True, "reply": reply, "model": s.llm_model}
    except Exception as exc:
        raise HTTPException(400, f"连通失败：{exc}")


# ---------------- Audio & SFX Library ----------------

@app.get("/api/audio/library")
async def get_audio_library() -> Dict[str, Any]:
    return list_audio_library()


@app.post("/api/audio/upload/{kind}/{tag}")
async def upload_custom_audio(kind: str, tag: str, file: UploadFile = File(...)) -> Dict[str, Any]:
    if kind == "sfx":
        if tag not in SFX_CATALOG:
            raise HTTPException(400, f"未知音效标签: {tag}")
        target_dir = SFX_DIR
    elif kind == "bgm":
        if tag not in BGM_CATALOG:
            raise HTTPException(400, f"未知 BGM 标签: {tag}")
        target_dir = BGM_DIR
    else:
        raise HTTPException(400, "kind 必须为 sfx 或 bgm")

    ext = Path(file.filename or ".mp3").suffix.lower()
    if ext not in (".mp3", ".wav", ".m4a", ".ogg"):
        ext = ".mp3"
    dest = target_dir / f"{tag}{ext}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    return {"ok": True, "tag": tag, "filename": dest.name, "url": f"/assets/{kind}/{dest.name}"}


class TTSPreviewReq(BaseModel):
    text: str
    speaker: str = "orange_cat"


@app.post("/api/audio/tts-preview")
async def preview_tts(req: TTSPreviewReq) -> Dict[str, Any]:
    out = ASSETS_DIR / "tts_preview.mp3"
    res = await synthesize_voice(req.text, req.speaker, out)
    if not res:
        raise HTTPException(500, "TTS 合成失败，请检查网络连接")
    return {"ok": True, "url": "/assets/tts_preview.mp3"}


# ---------------- Projects & Batch Factory ----------------

@app.get("/api/projects")
async def api_list_projects():
    return [p.model_dump() for p in list_projects()]


@app.get("/api/projects/{project_id}")
async def api_get_project(project_id: str):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    return proj.model_dump()


@app.delete("/api/projects/{project_id}")
async def api_delete_project(project_id: str):
    if not delete_project(project_id):
        raise HTTPException(404, "项目不存在")
    return {"ok": True}


@app.post("/api/projects/batch")
async def api_batch_create(req: BatchCreateRequest):
    created = await create_batch_projects(req)
    return {"ok": True, "count": len(created), "projects": [p.model_dump() for p in created]}


@app.post("/api/projects/{project_id}/run")
async def api_run_project(project_id: str, force_visuals: bool = False):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    trigger_project_pipeline_bg(project_id, force_visuals=force_visuals)
    return {"ok": True, "project_id": project_id}


@app.post("/api/projects/{project_id}/compose")
async def api_recompose_project(project_id: str):
    proj = await recompose_project_video(project_id)
    return proj.model_dump()


class ShotUpdateReq(BaseModel):
    title: Optional[str] = None
    duration_sec: Optional[float] = None
    visual_action: Optional[str] = None
    camera_movement: Optional[str] = None
    image_prompt_zh: Optional[str] = None
    image_prompt_en: Optional[str] = None
    video_prompt_zh: Optional[str] = None
    video_prompt_en: Optional[str] = None
    dialogue: Optional[str] = None
    speaker: Optional[str] = None
    subtitle_text: Optional[str] = None
    subtitle_style: Optional[str] = None
    sfx_tags: Optional[list[str]] = None
    bgm_mood: Optional[str] = None
    use_ai_video: Optional[bool] = None


@app.put("/api/projects/{project_id}/shots/{shot_id}")
async def api_update_shot(project_id: str, shot_id: int, req: ShotUpdateReq):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    shot = next((s for s in proj.shots if s.shot_id == shot_id), None)
    if not shot:
        raise HTTPException(404, "镜头不存在")
    updates = req.model_dump(exclude_none=True)
    for k, v in updates.items():
        setattr(shot, k, v)
    proj.target_duration_sec = round(sum(s.duration_sec for s in proj.shots), 1)
    save_project(proj)
    export_prompt_pack(proj, project_dir_for(project_id))
    return proj.model_dump()


@app.post("/api/projects/{project_id}/shots/{shot_id}/regenerate")
async def api_regen_shot(project_id: str, shot_id: int, audio: bool = True, visual: bool = True):
    try:
        proj = await regenerate_single_shot(project_id, shot_id, regen_audio=audio, regen_visual=visual)
        return proj.model_dump()
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/api/projects/{project_id}/shots/{shot_id}/upload")
async def api_upload_shot_media(project_id: str, shot_id: int, file: UploadFile = File(...)):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    shot = next((s for s in proj.shots if s.shot_id == shot_id), None)
    if not shot:
        raise HTTPException(404, "镜头不存在")

    pdir = project_dir_for(project_id)
    media_dir = pdir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "").suffix.lower()

    if ext in (".mp4", ".mov", ".webm", ".mkv"):
        dst = media_dir / f"shot_{shot_id:02d}_custom{ext}"
        with dst.open("wb") as f:
            shutil.copyfileobj(file.file, f)
        shot.video_path = str(dst)
        shot.status = "ready"
    elif ext in (".jpg", ".jpeg", ".png", ".webp"):
        dst = media_dir / f"shot_{shot_id:02d}_custom{ext}"
        with dst.open("wb") as f:
            shutil.copyfileobj(file.file, f)
        shot.image_path = str(dst)
        shot.video_path = None
        shot.status = "ready"
    else:
        raise HTTPException(400, "仅支持 mp4/mov/webm 视频或 jpg/png/webp 图片")

    save_project(proj)
    return {"ok": True, "shot_id": shot_id, "project": proj.model_dump()}


@app.get("/api/projects/{project_id}/prompt-pack")
async def api_get_prompt_pack(project_id: str):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    pdir = project_dir_for(project_id)
    md_path = export_prompt_pack(proj, pdir)
    return PlainTextResponse(md_path.read_text(encoding="utf-8"))


@app.get("/api/projects/{project_id}/prompts/images")
async def api_get_image_prompts(project_id: str):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    return PlainTextResponse(build_image_prompts_text(proj))


@app.get("/api/projects/{project_id}/prompts/videos")
async def api_get_video_prompts(project_id: str):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    return PlainTextResponse(build_video_prompts_text(proj))


@app.post("/api/projects/{project_id}/generate-images")
async def api_generate_images_only(project_id: str, force: bool = False):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    trigger_stage_images_bg(project_id, force=force)
    return {"ok": True, "project_id": project_id}


@app.post("/api/projects/{project_id}/generate-videos")
async def api_generate_videos_from_images(project_id: str, force: bool = False, auto_compose: bool = True):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    trigger_stage_videos_bg(project_id, force=force, auto_compose=auto_compose)
    return {"ok": True, "project_id": project_id}


@app.post("/api/projects/{project_id}/shots/{shot_id}/regenerate-image")
async def api_regen_shot_image_only(project_id: str, shot_id: int):
    """Regenerate ONLY the first-frame image of one shot (for image review without video spend)."""
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    shot = next((s for s in proj.shots if s.shot_id == shot_id), None)
    if not shot:
        raise HTTPException(404, "镜头不存在")
    from backend.engine.visual_engine import generate_shot_image_only
    await generate_shot_image_only(shot, proj, project_dir_for(project_id), force_regenerate=True)
    save_project(proj)
    return proj.model_dump()


def _natural_sort_key(name: str):
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", name or "")]


@app.post("/api/projects/{project_id}/batch-upload-media")
async def api_batch_upload_media(
    project_id: str,
    files: List[UploadFile] = File(...),
    start_shot: int = Form(1),
):
    """
    Batch-import multiple images or videos at once.
    Naturally sorts filenames (e.g. 1.png..10.png or shot_01.mp4..shot_10.mp4)
    and assigns them sequentially to shots starting at start_shot.
    """
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    if not files:
        raise HTTPException(400, "请至少选择 1 个图片或视频文件")

    pdir = project_dir_for(project_id)
    media_dir = pdir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    sorted_files = sorted(files, key=lambda f: _natural_sort_key(f.filename or ""))
    idx = max(0, int(start_shot) - 1)
    updated_shots: List[int] = []

    for f in sorted_files:
        if idx >= len(proj.shots):
            break
        ext = Path(f.filename or "").suffix.lower()
        shot = proj.shots[idx]
        if ext in (".mp4", ".mov", ".webm", ".mkv"):
            dst = media_dir / f"shot_{shot.shot_id:02d}_custom{ext}"
            with dst.open("wb") as out:
                shutil.copyfileobj(f.file, out)
            shot.video_path = str(dst)
            shot.status = "ready"
            updated_shots.append(shot.shot_id)
            idx += 1
        elif ext in (".jpg", ".jpeg", ".png", ".webp"):
            dst = media_dir / f"shot_{shot.shot_id:02d}_custom{ext}"
            with dst.open("wb") as out:
                shutil.copyfileobj(f.file, out)
            shot.image_path = str(dst)
            shot.status = "ready"
            updated_shots.append(shot.shot_id)
            idx += 1

    if not updated_shots:
        raise HTTPException(400, "未识别到有效的图片（jpg/png/webp）或视频（mp4/mov/webm）文件")

    save_project(proj)
    return {"ok": True, "count": len(updated_shots), "updated_shots": updated_shots, "project": proj.model_dump()}


# ---------------- Static Mounts & Frontend ----------------

app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")
app.mount("/projects-data", StaticFiles(directory=str(PROJECTS_DIR)), name="projects_data")

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
async def index():
    index_html = FRONTEND_DIR / "index.html"
    if not index_html.exists():
        return PlainTextResponse("MewFlows Frontend is loading...")
    return FileResponse(str(index_html))
