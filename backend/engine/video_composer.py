from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import List, Tuple

from backend.config import load_settings
from backend.engine.audio_engine import video_has_audio_stream
from backend.models import Shot, VideoProject


def _probe_video_resolution(video_path: Path) -> Tuple[int, int]:
    """Return (width, height) of the video stream via ffprobe, or (0, 0) on failure."""
    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height",
                "-of", "csv=s=x:p=0",
                str(video_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0 and "x" in proc.stdout:
            w_s, h_s = proc.stdout.strip().splitlines()[0].split("x", 1)
            return int(w_s), int(h_s)
    except Exception:
        pass
    return 0, 0


def _run_ffmpeg(cmd: List[str], cwd: Path | None = None) -> None:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="ignore",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"FFmpeg video error: {proc.stderr[-600:]}")


def _fmt_ass_time(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def build_douyin_ass_subtitles(project: VideoProject, out_path: Path) -> Path:
    """
    Generate vibrant Douyin-style pop-up subtitles (ASS) matching the reference videos:
    - pop_yellow: Bold gold-yellow with thick black outline + pop bounce animation
    - alert_red: Furious crimson-red with yellow/white border
    - caption_white: Story flashback white caption in upper-left
    """
    settings = load_settings()
    W, H = settings.video_width, settings.video_height

    header = f"""[Script Info]
Title: {project.title}
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: PopYellow,Microsoft YaHei,86,&H0000E5FF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,2,0,1,7,3,5,60,60,360,1
Style: AlertRed,Microsoft YaHei,94,&H002626FF,&H0000FFFF,&H00FFFFFF,&H80000000,-1,0,0,0,100,100,3,0,1,7,3,5,60,60,360,1
Style: CaptionWhite,Microsoft YaHei,54,&H00FFFFFF,&H000000FF,&H00000000,&H70000000,-1,0,0,0,100,100,1,0,1,4,2,7,56,56,160,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def _emit_sub_event(start_s: float, end_s: float, raw_text: str, sub_style: str) -> None:
        safe_txt = raw_text.replace("{", "").replace("}", "").replace("\n", "\\N")
        if sub_style == "alert_red":
            style = "AlertRed"
            fx = r"{\an5\pos(540,460)\fscx80\fscy80\t(0,110,\fscx118\fscy118)\t(110,220,\fscx100\fscy100)}"
        elif sub_style == "caption_white":
            style = "CaptionWhite"
            fx = r"{\fad(200,200)}"
        else:
            style = "PopYellow"
            fx = r"{\an5\pos(540,440)\fscx82\fscy82\t(0,110,\fscx114\fscy114)\t(110,210,\fscx100\fscy100)}"
        events.append(
            f"Dialogue: 0,{_fmt_ass_time(start_s)},{_fmt_ass_time(end_s)},{style},,0,0,0,,{fx}{safe_txt}"
        )

    events: List[str] = []
    cursor = 0.0
    for shot in project.shots:
        dur = max(2.0, float(shot.duration_sec))
        cue_subs = [
            c for c in (shot.cues or [])
            if (c.subtitle_text or "").strip() and c.subtitle_style != "none"
        ]
        if cue_subs:
            cue_subs.sort(key=lambda c: float(c.at_sec))
            for ci, c in enumerate(cue_subs):
                at_s = max(0.15, min(dur - 0.5, float(c.at_sec)))
                next_at = float(cue_subs[ci + 1].at_sec) - 0.12 if ci + 1 < len(cue_subs) else dur - 0.18
                start = cursor + at_s
                end = cursor + max(at_s + 0.6, min(at_s + 2.4, next_at, dur - 0.15))
                _emit_sub_event(start, end, c.subtitle_text.strip(), c.subtitle_style)
        else:
            text = (shot.subtitle_text or "").strip()
            if text and shot.subtitle_style != "none":
                start = cursor + 0.35
                end = min(cursor + dur - 0.25, start + 2.6)
                _emit_sub_event(start, end, text, shot.subtitle_style)
        cursor += dur

    out_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8-sig")
    return out_path


def _render_single_shot_clip(
    shot: Shot,
    project_dir: Path,
    width: int,
    height: int,
    fps: int,
    shot_idx: int = 0,
    total_shots: int = 1,
) -> Path:
    clips_dir = project_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    out_clip = clips_dir / f"clip_{shot.shot_id:02d}.mp4"

    settings = load_settings()
    dur = max(2.0, float(shot.duration_sec))
    audio_path = Path(shot.mixed_audio_path) if shot.mixed_audio_path else None

    # JianYing-style ~0.12s black fade transitions between segments to hide cross-shot background drift
    fade_filters: List[str] = []
    if settings.black_fade_transition and total_shots > 1:
        if shot_idx > 0:
            fade_filters.append("fade=t=in:st=0.02:d=0.12")
        if shot_idx < total_shots - 1:
            fade_filters.append(f"fade=t=out:st={max(0.2, dur - 0.16):.2f}:d=0.12")
    fade_suffix = ("," + ",".join(fade_filters)) if fade_filters else ""

    if shot.video_path and Path(shot.video_path).exists():
        # Normalize uploaded or AI-generated video clip to 9:16 1080x1920 30fps
        vid_path = Path(shot.video_path)
        has_native_audio = settings.preserve_video_audio and video_has_audio_stream(vid_path)
        in_w, in_h = _probe_video_resolution(vid_path)
        is_low_res = settings.upscale_low_res and min(in_w, in_h) > 0 and min(in_w, in_h) < 720
        if is_low_res:
            # Free local Lanczos upscale + gentle fur sharpening for 480P HappyWan / Seedance clips
            vf = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={width}:{height},unsharp=5:5:0.75:3:3:0.4,fps={fps}{fade_suffix},format=yuv420p"
            )
        else:
            vf = (
                f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},fps={fps}{fade_suffix},format=yuv420p"
            )
        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1",
            "-i", str(vid_path),
        ]
        if has_native_audio and audio_path and audio_path.exists():
            # Preserve the video's realistic native audio and blend cleanly with voiceover / SFX / BGM!
            has_voice = bool(shot.voice_path and Path(shot.voice_path).exists())
            native_vol = max(0.05, float(settings.video_audio_volume)) * (0.68 if has_voice else 1.0)
            fade_st = max(0.12, dur - 0.08)
            afilter = (
                f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                f"highpass=f=45,volume={native_vol:.3f},"
                f"afade=t=in:st=0:d=0.06,afade=t=out:st={fade_st:.2f}:d=0.08[va];"
                f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo[ma];"
                f"[va][ma]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0,"
                f"alimiter=limit=0.93:attack=5:release=50,atrim=duration={dur:.2f}[outa]"
            )
            cmd.extend(["-i", str(audio_path), "-filter_complex", afilter, "-map", "0:v:0", "-map", "[outa]"])
        elif has_native_audio:
            native_vol = max(0.05, float(settings.video_audio_volume))
            fade_st = max(0.12, dur - 0.08)
            afilter = (
                f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                f"highpass=f=45,volume={native_vol:.3f},"
                f"afade=t=in:st=0:d=0.06,afade=t=out:st={fade_st:.2f}:d=0.08,"
                f"alimiter=limit=0.93,atrim=duration={dur:.2f}[outa]"
            )
            cmd.extend(["-filter_complex", afilter, "-map", "0:v:0", "-map", "[outa]"])
        elif audio_path and audio_path.exists():
            cmd.extend(["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0"])
        else:
            cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v:0", "-map", "1:a:0"])

        cmd.extend([
            "-t", f"{dur:.2f}",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-shortest",
            str(out_clip),
        ])
        _run_ffmpeg(cmd)
        return out_clip

    # Image + smooth Ken Burns motion -> video clip
    if not shot.image_path or not Path(shot.image_path).exists():
        raise RuntimeError(f"镜头 #{shot.shot_id} 缺少视觉素材")

    frames = int(dur * fps)
    # Alternate subtle zoom-in and zoom-out across shots for lively rhythm
    if shot.shot_id % 2 == 1:
        zoom_expr = f"1+0.06*(on/{max(1, frames)})"
    else:
        zoom_expr = f"1.06-0.06*(on/{max(1, frames)})"

    vf = (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps}"
        f"{fade_suffix},format=yuv420p"
    )
    cmd = [
        "ffmpeg", "-y",
        "-i", str(shot.image_path),
    ]
    if audio_path and audio_path.exists():
        cmd.extend(["-i", str(audio_path), "-map", "0:v:0", "-map", "1:a:0"])
    else:
        cmd.extend(["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v:0", "-map", "1:a:0"])

    cmd.extend([
        "-t", f"{dur:.2f}",
        "-vf", vf,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-movflags", "+faststart",
        str(out_clip),
    ])
    _run_ffmpeg(cmd)
    return out_clip


async def compose_final_video(project: VideoProject, project_dir: Path) -> Path:
    """
    Render all shot clips, concatenate cleanly, and burn Douyin pop-up ASS subtitles
    into the final 9:16 1080x1920 MP4 ready for publishing.
    """
    settings = load_settings()
    W, H, fps = settings.video_width, settings.video_height, settings.video_fps

    # Render individual shot clips in parallel (bounded by semaphore to keep CPU happy)
    sem = asyncio.Semaphore(3)
    total_shots = len(project.shots)

    async def _worker(idx: int, shot: Shot) -> Path:
        async with sem:
            return await asyncio.to_thread(_render_single_shot_clip, shot, project_dir, W, H, fps, idx, total_shots)

    clip_paths = await asyncio.gather(*[_worker(i, s) for i, s in enumerate(project.shots)])

    concat_list = project_dir / "concat_list.txt"
    lines = [f"file '{p.resolve().as_posix()}'" for p in clip_paths]
    concat_list.write_text("\n".join(lines) + "\n", encoding="utf-8")

    raw_concat = project_dir / "concat_raw.mp4"
    final_mp4 = project_dir / "final_video.mp4"

    # Step 1: Fast lossless concat
    await asyncio.to_thread(
        _run_ffmpeg,
        [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", "concat_list.txt",
            "-c", "copy",
            "concat_raw.mp4",
        ],
        project_dir,
    )

    # Step 2: Burn Douyin ASS subtitles if enabled and any shot or cue subtitles exist
    has_subs = any(
        ((s.subtitle_text or "").strip() and s.subtitle_style != "none")
        or any((c.subtitle_text or "").strip() and c.subtitle_style != "none" for c in (s.cues or []))
        for s in project.shots
    )
    if settings.burn_subtitles and has_subs:
        build_douyin_ass_subtitles(project, project_dir / "subtitles.ass")
        await asyncio.to_thread(
            _run_ffmpeg,
            [
                "ffmpeg", "-y",
                "-i", "concat_raw.mp4",
                "-vf", "ass=subtitles.ass",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
                "-c:a", "copy",
                "-movflags", "+faststart",
                "final_video.mp4",
            ],
            project_dir,
        )
    else:
        if final_mp4.exists():
            final_mp4.unlink()
        raw_concat.replace(final_mp4)

    project.final_video_path = str(final_mp4)
    return final_mp4
