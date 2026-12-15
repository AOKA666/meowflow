from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import List, Optional

import edge_tts
from openai import AsyncOpenAI

from backend.config import load_settings
from backend.engine.sfx_library import (
    ensure_builtin_audio_assets,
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
            pass  # Fall back cleanly to free Edge-TTS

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
        # Offline fallback: keep silent voice track so pipeline never halts
        return None
    return None


async def build_shot_audio(shot: Shot, project_dir: Path) -> Path:
    """
    Build the 4-layer mixed audio track for a single shot:
    1. Base silence canvas matching shot.duration_sec
    2. Character voiceover (TTS) at 0.35s offset (with slight boost)
    3. Triggered Comedy/Cooking SFX staggered across the shot timeline
    4. Mood BGM bed with gentle fade-in/out and automatic volume ducking
    """
    ensure_builtin_audio_assets()
    settings = load_settings()
    audio_dir = project_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    voice_file: Optional[Path] = None
    if shot.dialogue.strip():
        voice_target = audio_dir / f"shot_{shot.shot_id:02d}_voice.mp3"
        voice_file = await synthesize_voice(shot.dialogue, shot.speaker, voice_target)
        shot.voice_path = str(voice_file) if voice_file else None
    else:
        shot.voice_path = None

    mixed_out = audio_dir / f"shot_{shot.shot_id:02d}_mix.wav"
    dur = max(2.0, float(shot.duration_sec))

    # Assemble FFmpeg filter graph
    inputs: List[str] = [
        "-f", "lavfi", "-t", f"{dur:.2f}", "-i", "anullsrc=r=48000:cl=stereo"
    ]
    filter_parts: List[str] = ["[0:a]volume=1.0[base]"]
    mix_labels: List[str] = ["[base]"]
    in_idx = 1

    # Layer: BGM bed
    if shot.bgm_mood and shot.bgm_mood != "none":
        bgm_path = resolve_bgm_path(shot.bgm_mood)
        if bgm_path:
            bgm_vol = settings.bgm_volume * (0.65 if voice_file else 1.0)
            inputs.extend(["-stream_loop", "-1", "-t", f"{dur:.2f}", "-i", str(bgm_path)])
            fade_out_start = max(0.2, dur - 0.35)
            filter_parts.append(
                f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                f"volume={bgm_vol:.3f},afade=t=in:st=0:d=0.25,afade=t=out:st={fade_out_start:.2f}:d=0.35[bgm]"
            )
            mix_labels.append("[bgm]")
            in_idx += 1

    # Layer: SFX triggers staggered cleanly across the shot
    valid_sfx = [p for tag in shot.sfx_tags[:3] if (p := resolve_sfx_path(tag)) is not None]
    for s_i, sfx_path in enumerate(valid_sfx):
        # Distribute triggers naturally: e.g. 0.2s, 1.8s, 3.2s
        delay_ms = int(min(dur * 0.72, 0.20 + s_i * (dur * 0.32)) * 1000)
        inputs.extend(["-i", str(sfx_path)])
        lbl = f"sfx{s_i}"
        filter_parts.append(
            f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={settings.sfx_volume:.3f},adelay={delay_ms}|{delay_ms}[{lbl}]"
        )
        mix_labels.append(f"[{lbl}]")
        in_idx += 1

    # Layer: Voiceover
    if voice_file and voice_file.exists():
        inputs.extend(["-i", str(voice_file)])
        filter_parts.append(
            f"[{in_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={settings.voice_volume:.3f},adelay=350|350[vo]"
        )
        mix_labels.append("[vo]")
        in_idx += 1

    if len(mix_labels) == 1:
        filter_complex = ";".join(filter_parts) + ";[base]atrim=duration={:.2f}[outa]".format(dur)
    else:
        joined = "".join(mix_labels)
        filter_complex = (
            ";".join(filter_parts)
            + f";{joined}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=0:normalize=0,"
            f"alimiter=limit=0.95,atrim=duration={dur:.2f}[outa]"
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


async def generate_project_audio(project: VideoProject, project_dir: Path) -> None:
    """Generate voiceover + 4-layer mixed audio for all shots concurrently."""
    sem = asyncio.Semaphore(4)

    async def _worker(shot: Shot) -> None:
        async with sem:
            await build_shot_audio(shot, project_dir)

    await asyncio.gather(*[_worker(s) for s in project.shots])
