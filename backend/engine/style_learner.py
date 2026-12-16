from __future__ import annotations

import asyncio
import json
import re
import subprocess
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from openai import AsyncOpenAI

from backend.config import STYLES_DIR, load_settings
from backend.engine.viral_dna import SCENE_STYLE_ANCHOR_EN, SCENE_STYLE_ANCHOR_ZH, VIRAL_FORMULA_SUMMARY
from backend.models import StyleProfile

BUILTIN_STYLE_ID = "builtin_orange_cat_cooking"


def ensure_builtin_style() -> StyleProfile:
    p = STYLES_DIR / f"{BUILTIN_STYLE_ID}.json"
    if p.exists():
        try:
            return StyleProfile(**json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            pass
    profile = StyleProfile(
        style_id=BUILTIN_STYLE_ID,
        name="胖橘夫妇田园做饭（默认）",
        sample_count=5,
        sample_files=[
            "古法叫花鸡.mp4",
            "辣椒炒鸡.mp4",
            "铁锅炖胖头鱼.mp4",
            "玉米煲老鸡.mp4",
            "红烧肉引发的不愉快.mp4",
        ],
        avg_duration_sec=92.0,
        avg_shot_sec=5.2,
        aspect_ratio="9:16",
        is_builtin=True,
        internal_rules={
            "scene_style_zh": SCENE_STYLE_ANCHOR_ZH,
            "scene_style_en": SCENE_STYLE_ANCHOR_EN,
            "formula": VIRAL_FORMULA_SUMMARY,
            "pacing_note": "0-3s强冲突钩子埋下伏笔，沿着单一清晰时间线推进厨房帮倒忙槽点，中段插入15-18秒治愈烹饪ASMR拉满食欲反差，结尾严密收回前文伏笔（杜绝无厘头强行反转）+猫台/真香彩蛋。",
        },
    )
    p.write_text(json.dumps(profile.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    return profile


def list_styles() -> List[StyleProfile]:
    ensure_builtin_style()
    items: List[StyleProfile] = []
    for f in STYLES_DIR.glob("*.json"):
        try:
            items.append(StyleProfile(**json.loads(f.read_text(encoding="utf-8"))))
        except Exception:
            continue
    items.sort(key=lambda s: (not s.is_builtin, s.created_at), reverse=False)
    return items


def load_style(style_id: str) -> StyleProfile:
    ensure_builtin_style()
    f = STYLES_DIR / f"{style_id}.json"
    if f.exists():
        try:
            return StyleProfile(**json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            pass
    return ensure_builtin_style()


def delete_style(style_id: str) -> bool:
    if style_id == BUILTIN_STYLE_ID:
        return False
    f = STYLES_DIR / f"{style_id}.json"
    if f.exists():
        f.unlink()
        # Clean uploaded sample folder if any
        sample_dir = STYLES_DIR / style_id
        if sample_dir.exists():
            import shutil
            shutil.rmtree(sample_dir, ignore_errors=True)
        return True
    return False


def _probe_video_metrics(video_path: Path) -> Dict[str, Any]:
    """Use ffprobe + ffmpeg scene detection to quietly measure pacing, duration, aspect ratio."""
    metrics: Dict[str, Any] = {
        "filename": video_path.name,
        "duration": 60.0,
        "width": 1080,
        "height": 1920,
        "estimated_shots": 12,
        "avg_shot_sec": 5.0,
    }
    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-select_streams", "v:0",
                "-show_entries", "stream=width,height:format=duration",
                "-of", "json",
                str(video_path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=15,
        )
        if proc.returncode == 0:
            info = json.loads(proc.stdout)
            streams = info.get("streams", [])
            if streams:
                metrics["width"] = int(streams[0].get("width", 1080))
                metrics["height"] = int(streams[0].get("height", 1920))
            dur = float(info.get("format", {}).get("duration", 60.0))
            metrics["duration"] = round(dur, 1)
    except Exception:
        pass

    # Fast lightweight scene-cut estimation (sampled at 1fps so it completes in ~1-2s)
    try:
        proc2 = subprocess.run(
            [
                "ffmpeg", "-i", str(video_path),
                "-vf", "fps=1,select='gt(scene,0.32)',showinfo",
                "-f", "null", "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
            timeout=25,
        )
        cuts = len(re.findall(r"pts_time:", proc2.stderr))
        est_shots = max(6, min(24, cuts + 1))
        metrics["estimated_shots"] = est_shots
        metrics["avg_shot_sec"] = round(max(2.5, min(8.0, metrics["duration"] / est_shots)), 1)
    except Exception:
        pass

    return metrics


async def learn_style_from_videos(
    style_name: str,
    video_paths: List[Path],
    user_note: str = "",
) -> StyleProfile:
    """
    Quietly analyze uploaded reference videos using FFmpeg pacing telemetry
    (+ configured LLM if available) and save a reusable internal StyleProfile.
    Methodology stays completely internal—ready to power future batch generations.
    """
    style_id = f"style_{datetime.now().strftime('%m%d_%H%M%S')}_{uuid.uuid4().hex[:5]}"
    all_metrics = [await asyncio.to_thread(_probe_video_metrics, vp) for vp in video_paths]

    avg_dur = round(sum(m["duration"] for m in all_metrics) / max(1, len(all_metrics)), 1)
    avg_shot = round(sum(m["avg_shot_sec"] for m in all_metrics) / max(1, len(all_metrics)), 1)
    w = all_metrics[0]["width"] if all_metrics else 1080
    h = all_metrics[0]["height"] if all_metrics else 1920
    aspect = "9:16" if h >= w else "16:9"

    internal_rules: Dict[str, Any] = {
        "style_name": style_name,
        "user_note": user_note,
        "metrics": all_metrics,
        "scene_style_zh": user_note.strip() or SCENE_STYLE_ANCHOR_ZH,
        "scene_style_en": SCENE_STYLE_ANCHOR_EN,
        "pacing_note": f"参考 {len(video_paths)} 条样片自动提取节奏：单条约 {avg_dur}s，平均 {avg_shot}s 切镜，高密度视觉冲突+强反转收尾。",
    }

    # If user configured an LLM, silently synthesize structured internal writing rules from sample metadata + user notes
    settings = load_settings()
    if settings.llm_provider == "openai_compatible" and settings.llm_api_key.strip():
        try:
            client = AsyncOpenAI(
                api_key=settings.llm_api_key.strip(),
                base_url=settings.llm_base_url.strip(),
                timeout=45.0,
            )
            prompt = (
                f"你是短视频导演系统内部规则引擎。用户导入了 {len(video_paths)} 条参考视频，风格命名：【{style_name}】。\n"
                f"视频文件名：{[p.name for p in video_paths]}\n"
                f"用户补充说明：{user_note or '无'}\n"
                f"自动测算节拍：平均总时长 {avg_dur}s，平均每镜 {avg_shot}s，画幅 {aspect}。\n"
                f"请静默提炼内部创作规则 JSON（仅输出 JSON）："
                f"{{\"scene_style_zh\":\"中文视觉风格锁定词\",\"scene_style_en\":\"English visual realism anchor\","
                f"\"pacing_note\":\"节奏与钩子内部指导\",\"recurring_elements\":[\"高频梗1\",\"高频梗2\"]}}"
            )
            resp = await client.chat.completions.create(
                model=settings.llm_model.strip(),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.6,
            )
            txt = resp.choices[0].message.content or ""
            m = re.search(r"\{[\s\S]*\}", txt)
            if m:
                parsed = json.loads(m.group(0))
                internal_rules.update(parsed)
        except Exception:
            pass

    profile = StyleProfile(
        style_id=style_id,
        name=style_name.strip() or f"导入风格_{datetime.now().strftime('%m%d')}",
        sample_count=len(video_paths),
        sample_files=[p.name for p in video_paths],
        avg_duration_sec=avg_dur,
        avg_shot_sec=avg_shot,
        aspect_ratio=aspect,
        is_builtin=False,
        internal_rules=internal_rules,
    )
    out_file = STYLES_DIR / f"{style_id}.json"
    out_file.write_text(json.dumps(profile.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    return profile
