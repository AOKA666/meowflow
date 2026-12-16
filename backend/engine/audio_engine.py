from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import edge_tts
import httpx
from openai import AsyncOpenAI

from backend.config import SFX_DIR, load_settings
from backend.engine.sfx_library import (
    ensure_builtin_audio_assets,
    get_sfx_meta,
    get_sfx_prompt_en,
    is_ambient_sfx,
    mark_audio_real,
    resolve_bgm_path,
    resolve_sfx_path,
)
from backend.models import Shot, VideoProject


def _run_ffmpeg(cmd: List[str]) -> None:
    proc = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg audio failed: {proc.stderr[-500:]}")


def probe_media_duration(path: Path) -> float:
    """Return media duration in seconds using ffprobe, or 0.0 on failure."""
    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return max(0.0, float(proc.stdout.strip()))
    except Exception:
        pass
    return 0.0


def video_has_audio_stream(video_path: Path) -> bool:
    """Return True if a video file contains a real audio stream."""
    if not video_path or not video_path.exists():
        return False
    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "a:0",
                "-show_entries", "stream=codec_type",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        return proc.returncode == 0 and "audio" in (proc.stdout or "").lower()
    except Exception:
        return False


def _transcode_to_mp3(src_path: Path, dst_mp3: Path) -> Path:
    dst_mp3.parent.mkdir(parents=True, exist_ok=True)
    _run_ffmpeg([
        "ffmpeg", "-y",
        "-i", str(src_path),
        "-vn",
        "-ar", "48000", "-ac", "2",
        "-c:a", "libmp3lame", "-b:a", "192k",
        str(dst_mp3),
    ])
    return dst_mp3


def _prepare_lightweight_video_data_uri(video_path: Path, max_sec: float = 12.0) -> str:
    """
    Re-encode a compact silent 360p/8fps preview MP4 (~200-600KB) so Video-to-Audio APIs
    (like fal.ai MMAudio V2) upload rapidly without hitting payload limits.
    """
    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
        tmp_mp4 = Path(tf.name)
    try:
        _run_ffmpeg([
            "ffmpeg", "-y",
            "-i", str(video_path),
            "-t", f"{max_sec:.2f}",
            "-an",
            "-vf", "scale='min(360,iw)':-2,fps=8,format=yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
            "-movflags", "+faststart",
            str(tmp_mp4),
        ])
        b64 = base64.b64encode(tmp_mp4.read_bytes()).decode("ascii")
        return f"data:video/mp4;base64,{b64}"
    finally:
        tmp_mp4.unlink(missing_ok=True)


# ---------------- Real AI Sound Effects & Video-to-Audio Foley Engines ----------------

async def _generate_elevenlabs_sfx(
    prompt_en: str,
    duration_sec: float,
    api_key: str,
    base_url: str,
    out_mp3: Path,
) -> Path:
    """Call ElevenLabs Text-to-Sound-Effects API (POST /v1/sound-generation) -> natural studio MP3."""
    root = (base_url or "https://api.elevenlabs.io").rstrip("/")
    if not root.endswith("/v1"):
        endpoint = f"{root}/v1/sound-generation"
    else:
        endpoint = f"{root}/sound-generation"
    dur = max(0.5, min(22.0, float(duration_sec)))
    headers = {
        "xi-api-key": api_key.strip(),
        "Content-Type": "application/json",
        "Accept": "audio/mpeg",
    }
    payload: Dict[str, Any] = {
        "text": prompt_en[:450],
        "duration_seconds": round(dur, 2),
        "prompt_influence": 0.45,
        "model_id": "eleven_text_to_sound_v2",
    }
    async with httpx.AsyncClient(timeout=90.0) as client:
        r = await client.post(endpoint, headers=headers, json=payload)
        if r.status_code in (400, 422):
            # Fallback for proxies/older schemas that omit model_id
            payload.pop("model_id", None)
            r = await client.post(endpoint, headers=headers, json=payload)
        if r.status_code >= 400:
            raise RuntimeError(f"ElevenLabs SFX HTTP {r.status_code}: {r.text[:260]}")
        if len(r.content) < 500:
            raise RuntimeError(f"ElevenLabs SFX 返回内容异常: {r.text[:200]}")
        out_mp3.parent.mkdir(parents=True, exist_ok=True)
        out_mp3.write_bytes(r.content)
        return out_mp3


async def _poll_fal_queue(client: httpx.AsyncClient, submit_url: str, headers: Dict[str, str], payload: Dict[str, Any]) -> Dict[str, Any]:
    r = await client.post(submit_url, headers=headers, json=payload)
    if r.status_code >= 400:
        raise RuntimeError(f"fal.ai 提交失败 HTTP {r.status_code}: {r.text[:260]}")
    sub = r.json()
    # Direct synchronous result (if proxy returned immediately)
    if any(k in sub for k in ("audio", "video", "audio_url", "video_url")):
        return sub

    status_url = sub.get("status_url")
    response_url = sub.get("response_url")
    req_id = sub.get("request_id")
    if not status_url and req_id:
        status_url = f"{submit_url}/requests/{req_id}/status"
    if not response_url and req_id:
        response_url = f"{submit_url}/requests/{req_id}"
    if not status_url or not response_url:
        raise RuntimeError(f"fal.ai 未返回队列状态链接: {str(sub)[:240]}")

    for _ in range(90):
        await asyncio.sleep(2.0)
        st_r = await client.get(status_url, headers=headers)
        if st_r.status_code >= 400:
            continue
        st_data = st_r.json()
        st = str(st_data.get("status") or "").upper()
        if st == "COMPLETED":
            res_r = await client.get(response_url, headers=headers)
            if res_r.status_code >= 400:
                raise RuntimeError(f"fal.ai 拉取结果失败 HTTP {res_r.status_code}: {res_r.text[:240]}")
            return res_r.json()
        if st in ("FAILED", "CANCELLED", "CANCELED"):
            raise RuntimeError(f"fal.ai 生成失败: {str(st_data)[:240]}")
    raise RuntimeError("fal.ai MMAudio 队列等待超时")


def _extract_fal_media_url(data: Dict[str, Any]) -> Optional[str]:
    for key in ("audio", "video", "audio_file", "video_file"):
        val = data.get(key)
        if isinstance(val, dict) and val.get("url"):
            return str(val["url"])
        if isinstance(val, str) and val.startswith("http"):
            return val
    for key in ("audio_url", "video_url", "url"):
        val = data.get(key)
        if isinstance(val, str) and val.startswith("http"):
            return val
    return None


async def _generate_fal_mmaudio_t2a(
    prompt_en: str,
    duration_sec: float,
    api_key: str,
    base_url: str,
    out_mp3: Path,
) -> Path:
    """Call fal.ai MMAudio V2 Text-to-Audio (~$0.001/sec) -> natural Foley MP3."""
    root = (base_url or "https://queue.fal.run").rstrip("/")
    submit_url = f"{root}/fal-ai/mmaudio-v2/text-to-audio"
    headers = {
        "Authorization": f"Key {api_key.strip()}",
        "Content-Type": "application/json",
    }
    payload = {
        "prompt": prompt_en[:450],
        "negative_prompt": "music, background music, singing, speech, voiceover, electronic beep, harsh distortion",
        "duration": max(1, min(30, int(round(duration_sec)))),
        "cfg_strength": 4.5,
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        res = await _poll_fal_queue(client, submit_url, headers, payload)
        media_url = _extract_fal_media_url(res)
        if not media_url:
            raise RuntimeError(f"fal.ai MMAudio T2A 未返回音频链接: {str(res)[:240]}")
        raw = (await client.get(media_url)).content
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tmp_in = Path(tf.name)
            tmp_in.write_bytes(raw)
        try:
            await asyncio.to_thread(_transcode_to_mp3, tmp_in, out_mp3)
        finally:
            tmp_in.unlink(missing_ok=True)
        return out_mp3


async def _generate_fal_mmaudio_v2a(
    video_path: Path,
    prompt_en: str,
    duration_sec: float,
    api_key: str,
    base_url: str,
    out_mp3: Path,
) -> Path:
    """
    Call fal.ai MMAudio V2 Video-to-Audio (~$0.001/sec) to generate frame-synchronized,
    natural movie-grade Foley audio directly from the actual video clip!
    """
    root = (base_url or "https://queue.fal.run").rstrip("/")
    submit_url = f"{root}/fal-ai/mmaudio-v2"
    headers = {
        "Authorization": f"Key {api_key.strip()}",
        "Content-Type": "application/json",
    }
    video_data_uri = await asyncio.to_thread(_prepare_lightweight_video_data_uri, video_path, max(2.0, min(15.0, duration_sec)))
    payload = {
        "video_url": video_data_uri,
        "prompt": prompt_en[:450],
        "negative_prompt": "music, background music, singing, human speech, voiceover, electronic beep, distortion",
        "duration": max(1, min(30, int(round(duration_sec)))),
        "cfg_strength": 4.5,
    }
    async with httpx.AsyncClient(timeout=180.0) as client:
        res = await _poll_fal_queue(client, submit_url, headers, payload)
        media_url = _extract_fal_media_url(res)
        if not media_url:
            raise RuntimeError(f"fal.ai MMAudio V2A 未返回媒体链接: {str(res)[:240]}")
        raw = (await client.get(media_url)).content
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
            tmp_in = Path(tf.name)
            tmp_in.write_bytes(raw)
        try:
            await asyncio.to_thread(_transcode_to_mp3, tmp_in, out_mp3)
        finally:
            tmp_in.unlink(missing_ok=True)
        return out_mp3


async def _generate_local_webhook_sfx(
    payload: Dict[str, Any],
    base_url: str,
    api_key: str,
    out_mp3: Path,
) -> Path:
    """
    Call a user's local Foley/MMAudio server (e.g. local RTX 4060 Ti running MMAudio at http://127.0.0.1:8190/generate).
    Accepts direct audio bytes, or JSON with audio_path / audio_url / audio_b64.
    """
    url = (base_url or "").strip()
    if not url:
        raise ValueError("请先在「接口配置 → 音效服务地址」填写本地 MMAudio / 音效 Webhook URL")
    headers = {"Content-Type": "application/json"}
    if api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    async with httpx.AsyncClient(timeout=180.0) as client:
        r = await client.post(url, headers=headers, json=payload)
        if r.status_code >= 400:
            raise RuntimeError(f"本地音效服务 HTTP {r.status_code}: {r.text[:260]}")
        ct = (r.headers.get("content-type") or "").lower()
        if "audio/" in ct or "octet-stream" in ct:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_in = Path(tf.name)
                tmp_in.write_bytes(r.content)
            try:
                await asyncio.to_thread(_transcode_to_mp3, tmp_in, out_mp3)
            finally:
                tmp_in.unlink(missing_ok=True)
            return out_mp3

        data = r.json()
        if data.get("audio_path") and Path(data["audio_path"]).exists():
            await asyncio.to_thread(_transcode_to_mp3, Path(data["audio_path"]), out_mp3)
            return out_mp3
        if data.get("audio_b64"):
            raw = base64.b64decode(data["audio_b64"])
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_in = Path(tf.name)
                tmp_in.write_bytes(raw)
            try:
                await asyncio.to_thread(_transcode_to_mp3, tmp_in, out_mp3)
            finally:
                tmp_in.unlink(missing_ok=True)
            return out_mp3
        if data.get("audio_url"):
            raw = (await client.get(data["audio_url"])).content
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_in = Path(tf.name)
                tmp_in.write_bytes(raw)
            try:
                await asyncio.to_thread(_transcode_to_mp3, tmp_in, out_mp3)
            finally:
                tmp_in.unlink(missing_ok=True)
            return out_mp3
        raise RuntimeError(f"本地音效服务返回格式不支持: {str(data)[:220]}")


async def generate_sfx_asset(tag: str, force: bool = False) -> Path:
    """
    Generate ONE genuine studio-quality real SFX asset for `tag` via the configured AI SFX engine
    and permanently cache it to `assets/sfx/{tag}.mp3` so every future video reuses it for free!
    """
    if not force:
        existing = resolve_sfx_path(tag, allow_builtin_synth=False)
        if existing:
            return existing

    settings = load_settings()
    provider = settings.sfx_provider
    meta = get_sfx_meta(tag)
    prompt_en = get_sfx_prompt_en(tag)
    dur = float(meta.get("dur", 1.8))
    out_mp3 = SFX_DIR / f"{tag}.mp3"

    if provider == "elevenlabs":
        if not settings.sfx_api_key.strip():
            raise ValueError("请先在「接口配置 → 音效 API Key」填写 ElevenLabs API Key")
        await _generate_elevenlabs_sfx(prompt_en, dur, settings.sfx_api_key, settings.sfx_api_base_url, out_mp3)
        mark_audio_real("sfx", tag, source="elevenlabs")
        return out_mp3

    if provider == "fal_mmaudio":
        if not settings.sfx_api_key.strip():
            raise ValueError("请先在「接口配置 → 音效 API Key」填写 fal.ai API Key")
        await _generate_fal_mmaudio_t2a(prompt_en, dur, settings.sfx_api_key, settings.sfx_api_base_url, out_mp3)
        mark_audio_real("sfx", tag, source="fal_mmaudio")
        return out_mp3

    if provider == "local_webhook":
        await _generate_local_webhook_sfx(
            {
                "mode": "t2a",
                "tag": tag,
                "prompt_en": prompt_en,
                "prompt_zh": meta.get("name", tag),
                "duration_sec": dur,
            },
            settings.sfx_api_base_url,
            settings.sfx_api_key,
            out_mp3,
        )
        mark_audio_real("sfx", tag, source="local_webhook")
        return out_mp3

    raise ValueError("请先在「接口配置 → 4. 音效生成引擎」选择 ElevenLabs / fal.ai MMAudio / 本地音效服务，或手动上传真实音效")


def _build_shot_foley_prompt_en(shot: Shot) -> str:
    """Build a crisp, natural English Foley prompt describing physical actions and sounds in this shot."""
    sfx_hints = [get_sfx_prompt_en(t).split(",")[0] for t in (shot.sfx_tags or [])[:3]]
    action_en = (shot.video_prompt_en or shot.image_prompt_en or "").strip()
    parts = [
        "Natural realistic rural Chinese courtyard ambient foley matching the video action.",
    ]
    if action_en:
        parts.append(action_en[:240])
    if sfx_hints:
        parts.append("Key sounds: " + "; ".join(sfx_hints) + ".")
    parts.append("Dry organic field recording, realistic acoustics, no music, no voiceover.")
    return " ".join(parts)[:460]


async def generate_shot_foley(shot: Shot, project_dir: Path, force: bool = False) -> Optional[Path]:
    """
    Generate frame-synchronized natural Foley audio for a shot (ideally AFTER the shot has a video clip!).
    - fal_mmaudio + video_path -> Video-to-Audio (MMAudio V2 sees every frame & aligns sounds precisely!)
    - local_webhook -> Calls local RTX 4060 Ti MMAudio server with video_path + prompt
    - elevenlabs -> Generates natural scene soundscape (or caches individual tag MP3s)
    """
    settings = load_settings()
    provider = settings.sfx_provider
    audio_dir = project_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    out_mp3 = audio_dir / f"shot_{shot.shot_id:02d}_foley.mp3"

    if not force and shot.foley_audio_path and Path(shot.foley_audio_path).exists():
        return Path(shot.foley_audio_path)

    dur = max(2.0, min(15.0, float(shot.duration_sec)))
    prompt_en = _build_shot_foley_prompt_en(shot)
    vid_path = Path(shot.video_path) if shot.video_path and Path(shot.video_path).exists() else None

    if provider == "fal_mmaudio" and settings.sfx_api_key.strip():
        if vid_path:
            await _generate_fal_mmaudio_v2a(vid_path, prompt_en, dur, settings.sfx_api_key, settings.sfx_api_base_url, out_mp3)
        else:
            await _generate_fal_mmaudio_t2a(prompt_en, dur, settings.sfx_api_key, settings.sfx_api_base_url, out_mp3)
        shot.foley_audio_path = str(out_mp3)
        return out_mp3

    if provider == "local_webhook" and settings.sfx_api_base_url.strip():
        await _generate_local_webhook_sfx(
            {
                "mode": "v2a" if vid_path else "t2a",
                "shot_id": shot.shot_id,
                "video_path": str(vid_path.resolve()) if vid_path else None,
                "prompt_en": prompt_en,
                "prompt_zh": shot.video_prompt_zh or shot.visual_action,
                "sfx_tags": shot.sfx_tags,
                "duration_sec": dur,
            },
            settings.sfx_api_base_url,
            settings.sfx_api_key,
            out_mp3,
        )
        shot.foley_audio_path = str(out_mp3)
        return out_mp3

    if provider == "elevenlabs" and settings.sfx_api_key.strip():
        # Cache reusable real tag SFX so subsequent projects pay $0
        for tag in (shot.sfx_tags or [])[:3]:
            try:
                await generate_sfx_asset(tag, force=False)
            except Exception:
                continue
        return None

    return None


# ---------------- Voiceover TTS ----------------

async def synthesize_voice(
    text: str,
    speaker: str,
    output_path: Path,
    rate: str = "+10%",
    pitch: str = "+4Hz",
) -> Optional[Path]:
    """Synthesize punchy short character dialogue via Edge-TTS (free) or OpenAI TTS."""
    clean = (text or "").strip()
    if not clean:
        return None

    output_path.parent.mkdir(parents=True, exist_ok=True)
    settings = load_settings()

    if settings.tts_provider == "openai_tts" and settings.tts_api_key.strip():
        try:
            client = AsyncOpenAI(
                api_key=settings.tts_api_key.strip(),
                base_url=settings.tts_base_url.strip(),
                timeout=30.0,
            )
            voice_name = "nova" if speaker == "silver_cat" else "onyx"
            resp = await client.audio.speech.create(
                model="tts-1",
                voice=voice_name,
                input=clean,
            )
            output_path.write_bytes(resp.content)
            return output_path
        except Exception:
            pass

    voice = settings.tts_voices.get(speaker) or settings.tts_voices.get("orange_cat", "zh-CN-YunxiNeural")
    if speaker == "silver_cat":
        rate, pitch = "+12%", "+6Hz"
    elif speaker == "orange_cat":
        rate, pitch = "+10%", "+4Hz"
    elif speaker == "rooster":
        rate, pitch = "+15%", "+8Hz"

    try:
        comm = edge_tts.Communicate(clean, voice=voice, rate=rate, pitch=pitch)
        await comm.save(str(output_path))
        if output_path.exists() and output_path.stat().st_size > 200:
            return output_path
    except Exception:
        return None
    return None


# ---------------- Natural Broadcast-Grade Shot Mixing ----------------

async def build_shot_audio(shot: Shot, project_dir: Path, auto_ai_sfx: bool = True) -> Path:
    """
    Build a natural, broadcast-clean mixed audio track for one shot:
    1. Base 48kHz stereo silence canvas matching shot.duration_sec
    2. Real BGM bed (only genuine uploaded BGM by default; builtin synth disabled unless enabled)
    3. Natural Foley track (MMAudio frame-synced Foley if generated) OR genuine real SFX tags
       with role-aware volume balancing (ambient beds softer & smoother, spot hits crisp) + smooth fades
    4. Character voiceover (Edge-TTS / OpenAI TTS) with gentle warmth EQ + compression + automatic BGM/ambient ducking
    5. Smooth boundary fades (zero clicks/pops on shot cuts) + soft limiter
    """
    ensure_builtin_audio_assets()
    settings = load_settings()
    audio_dir = project_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    mixed_out = audio_dir / f"shot_{shot.shot_id:02d}_mix.wav"
    dur = max(2.0, float(shot.duration_sec))

    # Synthesize timed cue voiceovers (for 10-45s multi-shot segments) OR fallback to shot.dialogue
    timed_voices: List[Tuple[float, Path]] = []
    cue_dialogues = [(max(0.05, min(dur - 0.5, float(c.at_sec))), c) for c in (shot.cues or []) if (c.dialogue or "").strip()]
    if cue_dialogues:
        for ci, (at_s, cue) in enumerate(cue_dialogues):
            vt = audio_dir / f"shot_{shot.shot_id:02d}_cue{ci:02d}_voice.mp3"
            vf = await synthesize_voice(cue.dialogue, cue.speaker or shot.speaker, vt)
            if vf and vf.exists():
                timed_voices.append((at_s, vf))
        shot.voice_path = str(timed_voices[0][1]) if timed_voices else None
    elif shot.dialogue.strip():
        voice_target = audio_dir / f"shot_{shot.shot_id:02d}_voice.mp3"
        vf = await synthesize_voice(shot.dialogue, shot.speaker, voice_target)
        if vf and vf.exists():
            timed_voices.append((0.32, vf))
            shot.voice_path = str(vf)
        else:
            shot.voice_path = None
    else:
        shot.voice_path = None

    # Auto-populate real AI SFX cache if an AI SFX provider is configured
    if auto_ai_sfx and settings.sfx_provider in ("elevenlabs", "fal_mmaudio", "local_webhook"):
        has_key_or_local = bool(settings.sfx_api_key.strip()) or (
            settings.sfx_provider == "local_webhook" and bool(settings.sfx_api_base_url.strip())
        )
        if has_key_or_local:
            if shot.video_path and Path(shot.video_path).exists() and settings.sfx_provider in ("fal_mmaudio", "local_webhook"):
                if not shot.foley_audio_path or not Path(shot.foley_audio_path).exists():
                    try:
                        await generate_shot_foley(shot, project_dir, force=False)
                    except Exception:
                        pass
            else:
                all_tags = list(dict.fromkeys(
                    list(shot.sfx_tags or []) + [c.sfx_tag for c in (shot.cues or []) if c.sfx_tag]
                ))[:5]
                for tag in all_tags:
                    if resolve_sfx_path(tag, allow_builtin_synth=False) is None:
                        try:
                            await generate_sfx_asset(tag, force=False)
                        except Exception:
                            continue

    has_voice = len(timed_voices) > 0

    inputs: List[str] = [
        "-f", "lavfi", "-t", f"{dur:.2f}", "-i", "anullsrc=r=48000:cl=stereo"
    ]
    filter_parts: List[str] = ["[0:a]volume=1.0[base]"]
    mix_labels: List[str] = ["[base]"]
    in_idx = 1

    # Layer 1: BGM bed (only real BGM unless use_builtin_synth_bgm=True)
    if shot.bgm_mood and shot.bgm_mood != "none":
        bgm_path = resolve_bgm_path(shot.bgm_mood, allow_builtin_synth=settings.use_builtin_synth_bgm)
        if bgm_path:
            bgm_vol = settings.bgm_volume * (0.52 if has_voice else 1.0)
            inputs.extend(["-stream_loop", "-1", "-t", f"{dur:.2f}", "-i", str(bgm_path)])
            fade_out_start = max(0.25, dur - 0.45)
            filter_parts.append(
                f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                f"highpass=f=40,volume={bgm_vol:.3f},"
                f"afade=t=in:st=0:d=0.30,afade=t=out:st={fade_out_start:.2f}:d=0.45[bgm]"
            )
            mix_labels.append("[bgm]")
            in_idx += 1

    # Layer 2: Frame-synced AI Video Foley (highest realism — overrides tag SFX when present!)
    foley_path = Path(shot.foley_audio_path) if shot.foley_audio_path and Path(shot.foley_audio_path).exists() else None
    if foley_path and settings.sfx_provider != "none":
        foley_vol = settings.sfx_volume * (0.70 if has_voice else 0.95)
        inputs.extend(["-i", str(foley_path)])
        fade_out_st = max(0.15, dur - 0.18)
        filter_parts.append(
            f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"highpass=f=45,volume={foley_vol:.3f},"
            f"afade=t=in:st=0:d=0.08,afade=t=out:st={fade_out_st:.2f}:d=0.18[foley]"
        )
        mix_labels.append("[foley]")
        in_idx += 1
    elif settings.sfx_provider != "none":
        # Layer 2b: Timed Cue SFX (precise at_sec) + fallback shot-level SFX tags
        allow_synth = settings.sfx_provider == "builtin_synth"
        scheduled_sfx: List[Tuple[float, str, Path]] = []
        used_cue_tags = set()

        for cue in (shot.cues or []):
            ct = (cue.sfx_tag or "").strip()
            if not ct:
                continue
            p = resolve_sfx_path(ct, allow_builtin_synth=allow_synth)
            if p is not None:
                delay_s = max(0.05, min(dur - 0.35, float(cue.at_sec)))
                scheduled_sfx.append((delay_s, ct, p))
                used_cue_tags.add(ct)

        # Add remaining shot-level SFX tags not already placed by cues (e.g. ambient cooking bed)
        spot_idx = 0
        for tag in (shot.sfx_tags or [])[:4]:
            if tag in used_cue_tags:
                continue
            p = resolve_sfx_path(tag, allow_builtin_synth=allow_synth)
            if p is None:
                continue
            if is_ambient_sfx(tag):
                delay_s = 0.06
            else:
                delay_s = min(max(0.15, dur - 0.6), 0.25 + spot_idx * (dur * 0.28))
                spot_idx += 1
            scheduled_sfx.append((delay_s, tag, p))

        for s_i, (delay_sec, tag, sfx_path) in enumerate(scheduled_sfx[:8]):
            ambient = is_ambient_sfx(tag)
            clip_dur = probe_media_duration(sfx_path) or float(get_sfx_meta(tag).get("dur", 1.5))
            lbl = f"sfx{s_i}"
            delay_ms = int(delay_sec * 1000)

            if ambient:
                vol = settings.sfx_volume * (0.36 if has_voice else 0.56)
                eff_dur = min(clip_dur, max(0.8, dur - delay_sec - 0.06))
                fo_st = max(0.15, eff_dur - 0.35)
                chain = (
                    f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                    f"highpass=f=50,"
                    + ("lowpass=f=4800," if allow_synth else "")
                    + f"atrim=duration={eff_dur:.2f},afade=t=in:st=0:d=0.25,afade=t=out:st={fo_st:.2f}:d=0.35,"
                    f"volume={vol:.3f},adelay={delay_ms}|{delay_ms}[{lbl}]"
                )
            else:
                vol = settings.sfx_volume * (0.68 if has_voice else 0.85)
                eff_dur = min(clip_dur, max(0.35, dur - delay_sec))
                fo_dur = min(0.16, eff_dur * 0.3)
                fo_st = max(0.05, eff_dur - fo_dur)
                chain = (
                    f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                    f"highpass=f=45,"
                    + ("lowpass=f=4500," if allow_synth else "")
                    + f"atrim=duration={eff_dur:.2f},afade=t=in:st=0:d=0.02,afade=t=out:st={fo_st:.2f}:d={fo_dur:.2f},"
                    f"volume={vol:.3f},adelay={delay_ms}|{delay_ms}[{lbl}]"
                )
            inputs.extend(["-i", str(sfx_path)])
            filter_parts.append(chain)
            mix_labels.append(f"[{lbl}]")
            in_idx += 1

    # Layer 3: Timed Character Voiceovers with natural vocal EQ & gentle compression
    for vi, (at_s, vfile) in enumerate(timed_voices[:6]):
        delay_ms = int(max(0.05, at_s) * 1000)
        vlbl = f"vo{vi}"
        inputs.extend(["-i", str(vfile)])
        filter_parts.append(
            f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"highpass=f=85,equalizer=f=3000:t=q:w=1.4:g=1.6,"
            f"acompressor=threshold=-18dB:ratio=2.5:attack=10:release=120,"
            f"volume={settings.voice_volume:.3f},adelay={delay_ms}|{delay_ms}[{vlbl}]"
        )
        mix_labels.append(f"[{vlbl}]")
        in_idx += 1

    tail_fade_st = max(0.1, dur - 0.06)
    if len(mix_labels) == 1:
        filter_complex = ";".join(filter_parts) + f";[base]atrim=duration={dur:.2f}[outa]"
    else:
        joined = "".join(mix_labels)
        filter_complex = (
            ";".join(filter_parts)
            + f";{joined}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.92:attack=5:release=50,"
            f"atrim=duration={dur:.2f},"
            f"afade=t=in:st=0:d=0.03,afade=t=out:st={tail_fade_st:.2f}:d=0.06[outa]"
        )

    cmd = [
        "ffmpeg", "-y",
        *inputs,
        "-filter_complex", filter_complex,
        "-map", "[outa]",
        "-ar", "48000", "-ac", "2",
        str(mixed_out),
    ]
    await asyncio.to_thread(_run_ffmpeg, cmd)
    shot.mixed_audio_path = str(mixed_out)
    return mixed_out


async def generate_project_audio(project: VideoProject, project_dir: Path, auto_ai_sfx: bool = True) -> None:
    """Generate voiceover + natural mixed audio for all shots concurrently."""
    sem = asyncio.Semaphore(3)

    async def _worker(shot: Shot) -> None:
        async with sem:
            await build_shot_audio(shot, project_dir, auto_ai_sfx=auto_ai_sfx)

    await asyncio.gather(*[_worker(s) for s in project.shots])


async def generate_project_foley_and_remix(project: VideoProject, project_dir: Path, force_foley: bool = False) -> Tuple[int, List[str]]:
    """
    Generate frame-synced AI Foley (or real tag SFX) for every shot in a project,
    then rebuild every shot's mixed audio track cleanly.
    Returns (foley_generated_count, warnings).
    """
    settings = load_settings()
    warnings: List[str] = []
    foley_ok = 0

    sem = asyncio.Semaphore(2)

    async def _worker(shot: Shot) -> None:
        nonlocal foley_ok
        async with sem:
            if settings.sfx_provider in ("fal_mmaudio", "local_webhook", "elevenlabs"):
                try:
                    fp = await generate_shot_foley(shot, project_dir, force=force_foley)
                    if fp:
                        foley_ok += 1
                except Exception as exc:
                    warnings.append(f"#{shot.shot_id:02d}: {exc}")
            await build_shot_audio(shot, project_dir, auto_ai_sfx=False)

    await asyncio.gather(*[_worker(s) for s in project.shots])
    return foley_ok, warnings
