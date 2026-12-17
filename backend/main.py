from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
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
from backend.engine.audio_engine import (
    build_shot_audio,
    generate_project_audio,
    generate_project_foley_and_remix,
    generate_sfx_asset,
    synthesize_voice,
)
from backend.engine.character_store import (
    delete_character,
    list_characters,
    set_character_reference_image,
    upsert_character,
)
from backend.engine.free_sfx_store import (
    fetch_free_sfx_bytes,
    find_best_free_sfx_for_tag,
    get_free_sfx_meta,
    import_free_sfx_to_library,
    install_curated_starter_pack,
    search_free_sfx,
)
from backend.engine.idea_generator import brainstorm_ideas
from backend.engine.jianying_exporter import (
    build_happywan_prompt_from_idea,
    build_happywan_prompt_text,
    build_image_prompts_text,
    build_video_prompts_text,
    detect_jianying_drafts_dir,
    export_prompt_pack,
    list_jianying_drafts,
    push_project_to_jianying,
)
from backend.mcp.jianying_mcp import build_mcp_client_config
from backend.engine.pipeline import (
    create_batch_projects,
    delete_project,
    list_projects,
    load_project,
    project_dir_for,
    recompose_project_video,
    recover_interrupted_projects,
    regenerate_single_shot,
    run_stage_images,
    run_stage_videos,
    save_project,
    trigger_project_pipeline_bg,
    trigger_retry_failed_bg,
    trigger_stage_images_bg,
    trigger_stage_videos_bg,
)
from backend.engine.sfx_library import (
    BGM_CATALOG,
    SFX_CATALOG,
    analyze_project_sfx_match,
    delete_real_audio,
    ensure_builtin_audio_assets,
    get_all_sfx_catalog,
    list_audio_library,
    mark_audio_real,
    match_preset_sfx_tag,
    match_sfx_tag_smart,
    register_custom_sfx,
)
from backend.engine.style_learner import (
    delete_style,
    ensure_builtin_style,
    learn_style_from_videos,
    list_styles,
)
from backend.engine.viral_dna import PRESET_DISHES, load_ip_bible
from backend.engine.visual_engine import generate_character_portrait, list_relay_models
from backend.models import AppSettings, BatchCreateRequest, BrainstormRequest, IdeaItem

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
    recover_interrupted_projects()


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


class IdeaHappyWanReq(BaseModel):
    idea: IdeaItem
    mode: str = "45s"


@app.post("/api/ideas/happywan-prompt")
async def api_idea_happywan_prompt(req: IdeaHappyWanReq) -> Dict[str, Any]:
    mode = "15s" if req.mode == "15s" else "45s"
    prompt = build_happywan_prompt_from_idea(req.idea, mode=mode)
    return {"ok": True, "mode": mode, "prompt": prompt}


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
    "sfx_api_key",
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
        if tag not in get_all_sfx_catalog():
            raise HTTPException(400, f"未知音效标签: {tag}")
        target_dir = SFX_DIR
    elif kind == "bgm":
        if tag not in BGM_CATALOG:
            raise HTTPException(400, f"未知 BGM 标签: {tag}")
        target_dir = BGM_DIR
    else:
        raise HTTPException(400, "kind 必须为 sfx 或 bgm")

    ext = Path(file.filename or ".mp3").suffix.lower()
    if ext not in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
        ext = ".mp3"
    dest = target_dir / f"{tag}{ext}"
    # Remove any older extension so newly uploaded real audio takes precedence cleanly
    for old_ext in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
        old = target_dir / f"{tag}{old_ext}"
        if old != dest and old.exists():
            old.unlink(missing_ok=True)
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    mark_audio_real(kind, tag, source="custom")
    return {"ok": True, "tag": tag, "filename": dest.name, "url": f"/assets/{kind}/{dest.name}"}


@app.post("/api/audio/upload-batch")
async def upload_batch_sfx(
    files: List[UploadFile] = File(...),
    role: str = Form("auto"),
    auto_match: bool = Form(True),
) -> Dict[str, Any]:
    """
    Batch upload multiple real SFX audio files at once.
    - If filename matches a built-in preset (by tag or Chinese keywords), replaces that preset directly.
    - Otherwise automatically registers it as a new custom SFX so DeepSeek storyboard & mixer call it automatically!
    """
    if not files:
        raise HTTPException(400, "请至少选择 1 个音效文件（mp3/wav/m4a/ogg/flac）")

    ambient_kws = ("炒菜", "热油", "柴火", "冒泡", "煮汤", "流水", "冲洗", "菜市场", "环境", "雨", "风", "背景", "呼噜", "嗡嗡", "切菜")
    imported: List[Dict[str, Any]] = []

    for f in files:
        fname = f.filename or ""
        ext = Path(fname).suffix.lower()
        if ext not in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
            continue
        stem = Path(fname).stem.strip() or f"sfx_{uuid.uuid4().hex[:5]}"
        matched_tag = match_preset_sfx_tag(stem) if auto_match else None

        if matched_tag:
            tag = matched_tag
            display_name = SFX_CATALOG[tag]["name"]
            is_preset = True
        else:
            inferred_role = role if role in ("spot", "ambient") else (
                "ambient" if any(kw in stem for kw in ambient_kws) else "spot"
            )
            tag = register_custom_sfx(name=stem, role=inferred_role, desc=stem)
            display_name = stem
            is_preset = False

        dest = SFX_DIR / f"{tag}{ext}"
        for old_ext in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
            old = SFX_DIR / f"{tag}{old_ext}"
            if old != dest and old.exists():
                old.unlink(missing_ok=True)
        with dest.open("wb") as out:
            shutil.copyfileobj(f.file, out)
        mark_audio_real("sfx", tag, source="custom")
        imported.append({
            "filename": fname,
            "tag": tag,
            "name": display_name,
            "matched_preset": is_preset,
        })

    if not imported:
        raise HTTPException(400, "未识别到有效的音频文件（支持 mp3 / wav / m4a / ogg / flac）")

    return {"ok": True, "count": len(imported), "imported": imported}


@app.delete("/api/audio/{kind}/{tag}")
async def api_delete_real_audio(kind: str, tag: str) -> Dict[str, Any]:
    if kind not in ("sfx", "bgm"):
        raise HTTPException(400, "kind 必须为 sfx 或 bgm")
    delete_real_audio(kind, tag)
    ensure_builtin_audio_assets()
    return {"ok": True, "tag": tag}


@app.post("/api/audio/generate-sfx/{tag}")
async def api_generate_single_sfx(tag: str, force: bool = True) -> Dict[str, Any]:
    if tag not in SFX_CATALOG:
        raise HTTPException(400, f"未知音效标签: {tag}")
    try:
        out_p = await generate_sfx_asset(tag, force=force)
        return {"ok": True, "tag": tag, "filename": out_p.name, "url": f"/assets/sfx/{out_p.name}"}
    except Exception as exc:
        raise HTTPException(400, str(exc))


class BatchGenSfxReq(BaseModel):
    tags: List[str] = []
    limit: int = 12


@app.post("/api/audio/generate-sfx-batch")
async def api_generate_batch_sfx(req: BatchGenSfxReq) -> Dict[str, Any]:
    from backend.engine.sfx_library import resolve_sfx_path

    if req.tags:
        targets = [t for t in req.tags if t in SFX_CATALOG]
    else:
        # Prioritize highest-frequency cooking & comedy SFX tags first
        priority = [
            "sizzle_cook", "wok_clank", "knife_chop", "fire_crackle", "soup_bubble", "steam_hiss",
            "pour_liquid", "water_splash", "slap_hit", "heavy_bonk", "cat_scream", "cat_hiss_angry",
            "cat_meow_sad", "dog_bark_chase", "goose_honk", "rooster_crow", "whoosh", "plate_crash",
            "firecracker_boom", "awkward_silence", "wooden_lid_thud", "clink_bowls",
        ]
        ordered = priority + [t for t in SFX_CATALOG if t not in priority]
        targets = [t for t in ordered if resolve_sfx_path(t, allow_builtin_synth=False) is None][: max(1, min(60, req.limit))]

    if not targets:
        return {"ok": True, "generated": [], "failed": [], "message": "常用真实音效均已就绪，无需重复生成"}

    generated: List[str] = []
    failed: List[str] = []
    for t in targets:
        try:
            await generate_sfx_asset(t, force=False)
            generated.append(t)
        except Exception as exc:
            failed.append(f"{t}: {exc}")
            if "请先在" in str(exc):
                raise HTTPException(400, str(exc))
    return {"ok": True, "generated": generated, "failed": failed}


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


# ---------------- Open-Source CC0 Free-SFX Library (7,863 Sounds) ----------------

@app.get("/api/free-sfx/meta")
async def api_free_sfx_meta() -> Dict[str, Any]:
    return get_free_sfx_meta()


@app.get("/api/free-sfx/search")
async def api_free_sfx_search(
    q: str = "",
    source: str = "",
    category: str = "",
    max_dur: float = 0.0,
    limit: int = 36,
    offset: int = 0,
) -> Dict[str, Any]:
    return search_free_sfx(
        query=q,
        source=source,
        category=category,
        max_dur=max_dur,
        limit=limit,
        offset=offset,
    )


@app.get("/api/free-sfx/stream")
async def api_free_sfx_stream(path: str):
    try:
        raw = await fetch_free_sfx_bytes(path)
    except Exception as exc:
        raise HTTPException(400, str(exc))
    ext = Path(path).suffix.lower()
    mime = {
        ".mp3": "audio/mpeg",
        ".wav": "audio/wav",
        ".ogg": "audio/ogg",
        ".flac": "audio/flac",
        ".m4a": "audio/mp4",
    }.get(ext, "application/octet-stream")
    return Response(content=raw, media_type=mime)


class FreeSfxImportReq(BaseModel):
    rel_path: str
    kind: str = "sfx"
    target_tag: str = ""
    custom_name: str = ""
    role: str = "spot"
    project_id: Optional[str] = None


@app.post("/api/free-sfx/import")
async def api_free_sfx_import(req: FreeSfxImportReq) -> Dict[str, Any]:
    try:
        res = await import_free_sfx_to_library(
            rel_path=req.rel_path,
            kind=req.kind,
            target_tag=req.target_tag,
            custom_name=req.custom_name,
            role=req.role,
        )
    except Exception as exc:
        raise HTTPException(400, str(exc))

    remixed_shots: List[int] = []
    project_data = None
    if req.project_id:
        proj = load_project(req.project_id)
        if proj:
            pdir = project_dir_for(req.project_id)
            tag = res["tag"]
            raw_t = (req.target_tag or "").strip()
            for s in proj.shots:
                used = False
                new_tags = []
                for t in s.sfx_tags or []:
                    if t == raw_t or t == tag or match_sfx_tag_smart(t) in (raw_t, tag):
                        new_tags.append(tag)
                        used = True
                    else:
                        new_tags.append(t)
                for c in s.cues or []:
                    if c.sfx_tag and (c.sfx_tag == raw_t or c.sfx_tag == tag or match_sfx_tag_smart(c.sfx_tag) in (raw_t, tag)):
                        c.sfx_tag = tag
                        used = True
                if used:
                    s.sfx_tags = list(dict.fromkeys(new_tags))
                    await build_shot_audio(s, pdir, auto_ai_sfx=False)
                    remixed_shots.append(s.shot_id)
            save_project(proj)
            project_data = _project_payload(proj)

    return {"ok": True, "imported": res, "remixed_shots": remixed_shots, "project": project_data}


class StarterPackReq(BaseModel):
    include_bgm: bool = True
    only_missing: bool = True


@app.post("/api/free-sfx/install-starter-pack")
async def api_install_free_sfx_starter_pack(req: StarterPackReq) -> Dict[str, Any]:
    return await install_curated_starter_pack(include_bgm=req.include_bgm, only_missing=req.only_missing)


@app.post("/api/projects/{project_id}/autofill-free-sfx")
async def api_autofill_project_free_sfx(project_id: str) -> Dict[str, Any]:
    """Auto-fill missing SFX in a project from the 7,863 CC0 open-source library and remix affected shots."""
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    report = analyze_project_sfx_match(proj.shots)
    missing = report.get("missing") or []
    if not missing:
        return {"ok": True, "filled": [], "skipped": [], "remixed_shots": [], "project": _project_payload(proj)}

    filled: List[str] = []
    skipped: List[str] = []
    filled_tags = set()

    for m in missing:
        tag = m["tag"]
        best_path = find_best_free_sfx_for_tag(tag, m.get("name", ""))
        if not best_path:
            skipped.append(m.get("name", tag))
            continue
        try:
            await import_free_sfx_to_library(
                rel_path=best_path,
                kind="sfx",
                target_tag=tag,
                custom_name=m.get("name", tag),
                role=m.get("role", "spot"),
            )
            filled.append(m.get("name", tag))
            filled_tags.add(tag)
        except Exception:
            skipped.append(m.get("name", tag))

    remixed_shots: List[int] = []
    if filled_tags:
        pdir = project_dir_for(project_id)
        for s in proj.shots:
            tags_in_shot = set(match_sfx_tag_smart(t) for t in (s.sfx_tags or []))
            tags_in_shot.update(match_sfx_tag_smart(c.sfx_tag) for c in (s.cues or []) if c.sfx_tag)
            if tags_in_shot & filled_tags:
                await build_shot_audio(s, pdir, auto_ai_sfx=False)
                remixed_shots.append(s.shot_id)
        save_project(proj)

    return {
        "ok": True,
        "filled": filled,
        "skipped": skipped,
        "remixed_shots": remixed_shots,
        "project": _project_payload(proj),
    }


# ---------------- Projects & Batch Factory ----------------

def _project_payload(proj) -> Dict[str, Any]:
    data = proj.model_dump()
    data["sfx_match"] = analyze_project_sfx_match(proj.shots)
    return data


@app.get("/api/projects")
async def api_list_projects():
    return [_project_payload(p) for p in list_projects()]


@app.get("/api/projects/{project_id}")
async def api_get_project(project_id: str):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    return _project_payload(proj)


@app.delete("/api/projects/{project_id}")
async def api_delete_project(project_id: str):
    if not delete_project(project_id):
        raise HTTPException(404, "项目不存在")
    return {"ok": True}


@app.post("/api/projects/batch")
async def api_batch_create(req: BatchCreateRequest):
    created = await create_batch_projects(req)
    payloads = [_project_payload(p) for p in created]
    total_missing = sum(int((p.get("sfx_match") or {}).get("missing_count", 0)) for p in payloads)
    return {"ok": True, "count": len(created), "total_missing_sfx": total_missing, "projects": payloads}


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
    return _project_payload(proj)


@app.post("/api/projects/{project_id}/refresh-audio")
async def api_refresh_project_audio(project_id: str, foley: bool = True, force_foley: bool = False):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    pdir = project_dir_for(project_id)
    if foley:
        foley_cnt, warns = await generate_project_foley_and_remix(proj, pdir, force_foley=force_foley)
    else:
        await generate_project_audio(proj, pdir, auto_ai_sfx=True)
        foley_cnt, warns = 0, []
    save_project(proj)
    return {"ok": True, "foley_count": foley_cnt, "warnings": warns, "project": _project_payload(proj)}


@app.post("/api/projects/{project_id}/upload-missing-sfx")
async def api_upload_missing_sfx(
    project_id: str,
    tag: str = Form(...),
    name: str = Form(""),
    role: str = Form("spot"),
    file: UploadFile = File(...),
):
    """
    Upload a missing SFX ONCE directly from the storyboard editor:
    1. Permanently saves & registers it in assets/sfx/ so all future projects reuse it automatically.
    2. Updates any shot using that tag and immediately re-mixes those shots' audio tracks!
    """
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")

    raw_tag = (tag or "").strip()
    if not raw_tag:
        raise HTTPException(400, "缺少音效标签 tag")

    ext = Path(file.filename or ".mp3").suffix.lower()
    if ext not in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
        ext = ".mp3"

    # Determine canonical storage tag (keep preset tag as-is; for non-ASCII custom tags create safe filename tag)
    if raw_tag in SFX_CATALOG or raw_tag in get_all_sfx_catalog():
        store_tag = raw_tag
        if store_tag not in SFX_CATALOG:
            register_custom_sfx(name=name or raw_tag, role=role, tag=store_tag)
    else:
        store_tag = register_custom_sfx(name=name or raw_tag, role=role)

    dest = SFX_DIR / f"{store_tag}{ext}"
    for old_ext in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
        old = SFX_DIR / f"{store_tag}{old_ext}"
        if old != dest and old.exists():
            old.unlink(missing_ok=True)
    with dest.open("wb") as out:
        shutil.copyfileobj(file.file, out)
    mark_audio_real("sfx", store_tag, source="custom")

    # Update shot tags if canonicalized, and immediately re-mix every shot using this SFX
    pdir = project_dir_for(project_id)
    remixed: List[int] = []
    for s in proj.shots:
        updated_tags = []
        used = False
        for t in s.sfx_tags or []:
            norm = match_sfx_tag_smart(t)
            if t == raw_tag or norm == raw_tag or norm == store_tag:
                updated_tags.append(store_tag)
                used = True
            else:
                updated_tags.append(t)
        if used:
            # Preserve order while deduplicating
            s.sfx_tags = list(dict.fromkeys(updated_tags))
            await build_shot_audio(s, pdir, auto_ai_sfx=False)
            remixed.append(s.shot_id)

    save_project(proj)
    return {
        "ok": True,
        "tag": store_tag,
        "filename": dest.name,
        "remixed_shots": remixed,
        "project": _project_payload(proj),
    }


class RemapSfxReq(BaseModel):
    from_tag: str
    to_tag: str


@app.post("/api/projects/{project_id}/remap-sfx")
async def api_remap_project_sfx(project_id: str, req: RemapSfxReq):
    """Replace an unuploaded SFX tag with an existing real SFX from the library across this project and remix."""
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    from_t = (req.from_tag or "").strip()
    to_t = (req.to_tag or "").strip()
    if not from_t or not to_t:
        raise HTTPException(400, "缺少原标签或目标标签")

    pdir = project_dir_for(project_id)
    remixed: List[int] = []
    for s in proj.shots:
        new_tags = []
        changed = False
        for t in s.sfx_tags or []:
            if t == from_t or match_sfx_tag_smart(t) == from_t:
                new_tags.append(to_t)
                changed = True
            else:
                new_tags.append(t)
        if changed:
            s.sfx_tags = list(dict.fromkeys(new_tags))
            await build_shot_audio(s, pdir, auto_ai_sfx=False)
            remixed.append(s.shot_id)

    save_project(proj)
    return {"ok": True, "remixed_shots": remixed, "project": _project_payload(proj)}


class ProjectModeReq(BaseModel):
    production_mode: str


@app.put("/api/projects/{project_id}/mode")
async def api_set_project_mode(project_id: str, req: ProjectModeReq):
    if req.production_mode not in ("full_auto", "semi_auto"):
        raise HTTPException(400, "production_mode 必须为 full_auto 或 semi_auto")
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    proj.production_mode = req.production_mode  # type: ignore[assignment]
    save_project(proj)
    return _project_payload(proj)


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
    cues: Optional[list[Dict[str, Any]]] = None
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
    if "sfx_tags" in updates and isinstance(updates["sfx_tags"], list):
        updates["sfx_tags"] = list(dict.fromkeys(
            match_sfx_tag_smart(t) for t in updates["sfx_tags"] if match_sfx_tag_smart(t)
        ))
    if "cues" in updates and isinstance(updates["cues"], list):
        from backend.models import ShotCue
        updates["cues"] = [ShotCue(**c) for c in updates["cues"] if isinstance(c, dict)]
    for k, v in updates.items():
        setattr(shot, k, v)
    proj.target_duration_sec = round(sum(s.duration_sec for s in proj.shots), 1)
    save_project(proj)
    export_prompt_pack(proj, project_dir_for(project_id))
    return _project_payload(proj)


@app.post("/api/projects/{project_id}/shots/{shot_id}/regenerate")
async def api_regen_shot(project_id: str, shot_id: int, audio: bool = True, visual: bool = True):
    try:
        proj = await regenerate_single_shot(project_id, shot_id, regen_audio=audio, regen_visual=visual)
        return _project_payload(proj)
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
    return {"ok": True, "shot_id": shot_id, "project": _project_payload(proj)}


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


@app.get("/api/projects/{project_id}/prompts/happywan")
async def api_get_happywan_prompt(project_id: str, mode: str = "45s"):
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    norm_mode = "15s" if mode == "15s" else "45s"
    return PlainTextResponse(build_happywan_prompt_text(proj, mode=norm_mode))


@app.get("/api/jianying/status")
async def api_jianying_status() -> Dict[str, Any]:
    root = detect_jianying_drafts_dir()
    drafts = list_jianying_drafts(root) if root else []
    return {
        "ok": True,
        "mcp_installed": True,
        "drafts_dir": str(root.resolve()) if root else "",
        "draft_count": len(drafts),
        "recent_drafts": drafts[:10],
        "mcp_config": build_mcp_client_config(),
    }


class PushJianyingReq(BaseModel):
    draft_name: Optional[str] = None
    drafts_dir: Optional[str] = None
    clean_mode: bool = True
    include_sfx_markers: bool = True


@app.post("/api/projects/{project_id}/push-jianying")
async def api_push_project_to_jianying(project_id: str, req: Optional[PushJianyingReq] = None) -> Dict[str, Any]:
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    pdir = project_dir_for(project_id)
    res = push_project_to_jianying(
        project=proj,
        project_dir=pdir,
        draft_name=(req.draft_name if req else None),
        override_drafts_dir=(req.drafts_dir if req else None),
        clean_mode=(req.clean_mode if req else True),
        include_sfx_markers=(req.include_sfx_markers if req else True),
    )
    save_project(proj)
    res["project"] = _project_payload(proj)
    return res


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
    return _project_payload(proj)


@app.post("/api/projects/{project_id}/shots/{shot_id}/regenerate-video")
async def api_regen_shot_video_only(project_id: str, shot_id: int):
    """Force-regenerate ONLY the AI video clip of one specific shot without touching any other shots."""
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    shot = next((s for s in proj.shots if s.shot_id == shot_id), None)
    if not shot:
        raise HTTPException(404, "镜头不存在")
    from backend.engine.visual_engine import generate_shot_video_from_image
    await generate_shot_video_from_image(shot, proj, project_dir_for(project_id), force_regenerate=True)
    save_project(proj)
    return _project_payload(proj)


@app.post("/api/projects/{project_id}/retry-failed")
async def api_retry_failed_shots(project_id: str):
    """Retry ONLY shots that failed image or video generation."""
    proj = load_project(project_id)
    if not proj:
        raise HTTPException(404, "项目不存在")
    trigger_retry_failed_bg(project_id)
    return {"ok": True, "project_id": project_id}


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
    return {"ok": True, "count": len(updated_shots), "updated_shots": updated_shots, "project": _project_payload(proj)}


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
