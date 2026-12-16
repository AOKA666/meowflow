from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import io
import json
import re
import textwrap
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from PIL import Image, ImageDraw, ImageFont

from backend.config import CHARACTERS_DIR, load_settings
from backend.engine.character_store import get_character, resolve_shot_character_refs, set_character_reference_image
from backend.models import CharacterProfile, Shot, VideoProject

# Act visual palette (warm cinematic dark cards)
ACT_PALETTES: Dict[int, Tuple[Tuple[int, int, int], Tuple[int, int, int], str]] = {
    1: ((28, 16, 18), (239, 68, 68), "ACT 1 · 黄金3秒钩子"),
    2: ((24, 20, 14), (245, 158, 11), "ACT 2 · 食材历险记"),
    3: ((24, 15, 28), (168, 85, 247), "ACT 3 · 备菜作死翻车"),
    4: ((14, 26, 22), (16, 185, 129), "ACT 4 · 柴火治愈ASMR"),
    5: ((18, 20, 32), (59, 130, 246), "ACT 5 · 神反转彩蛋"),
}

CHAR_LABELS = {
    "silver_cat": ("银渐层 · 大厨媳妇", (226, 232, 240)),
    "orange_cat": ("胖橘 · 作死老公", (251, 146, 60)),
    "yellow_dog": ("大黄狗 · 村霸", (234, 179, 8)),
    "rooster_gang": ("大公鸡 & 大鹅", (248, 113, 113)),
    "blue_cat": ("蓝猫 · 蹭饭邻居", (148, 163, 184)),
}

PROP_LABELS = {
    "cat_litter_scoop": "🧹 猫砂铲锅铲",
    "maotai_jar": "🏺 「猫台」酒坛",
    "bageyalu_bottle": "🧪 「八格亚露」",
    "bandage_mummy": "🩹 绷带木乃伊",
    "rural_stove": "🔥 农村柴火土灶",
}


def _find_cjk_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/msyhbd.ttc" if bold else "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/simsun.ttc",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _wrap_cjk(text: str, width: int = 18) -> List[str]:
    lines: List[str] = []
    for para in text.splitlines():
        if not para.strip():
            continue
        buf = ""
        count = 0.0
        for ch in para:
            w = 1.0 if ord(ch) > 127 else 0.55
            if count + w > width:
                lines.append(buf)
                buf = ch
                count = w
            else:
                buf += ch
                count += w
        if buf:
            lines.append(buf)
    return lines


def render_storyboard_card(shot: Shot, project: VideoProject, out_path: Path) -> Path:
    """Render a crisp 1080x1920 vertical studio storyboard animatic keyframe."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    W, H = 1080, 1920
    bg_rgb, accent_rgb, act_label = ACT_PALETTES.get(shot.act, ((20, 20, 26), (249, 115, 22), f"ACT {shot.act}"))

    img = Image.new("RGB", (W, H), bg_rgb)
    draw = ImageDraw.Draw(img)

    # Subtle vertical gradient bands
    for y in range(0, H, 8):
        ratio = y / H
        r = int(bg_rgb[0] * (1 - ratio * 0.4) + accent_rgb[0] * ratio * 0.14)
        g = int(bg_rgb[1] * (1 - ratio * 0.4) + accent_rgb[1] * ratio * 0.14)
        b = int(bg_rgb[2] * (1 - ratio * 0.4) + accent_rgb[2] * ratio * 0.14)
        draw.rectangle([0, y, W, y + 8], fill=(r, g, b))

    # Decorative rural viewfinder frame
    pad = 54
    draw.rounded_rectangle(
        [pad, 130, W - pad, H - 180],
        radius=36,
        outline=(accent_rgb[0], accent_rgb[1], accent_rgb[2]),
        width=4,
        fill=(18, 19, 25),
    )

    f_badge = _find_cjk_font(34, bold=True)
    f_shot = _find_cjk_font(86, bold=True)
    f_title = _find_cjk_font(52, bold=True)
    f_body = _find_cjk_font(38, bold=False)
    f_small = _find_cjk_font(30, bold=False)
    f_mono = _find_cjk_font(26, bold=False)

    # Top bar: Project Dish + Aspect tag
    draw.text((pad, 62), f"MEWFLOWS · {project.dish}", fill=(220, 224, 232), font=f_small)
    draw.text((W - pad - 240, 62), "9:16 竖屏成片", fill=accent_rgb, font=f_small)

    # Act pill badge inside card
    draw.rounded_rectangle([pad + 42, 178, pad + 470, 246], radius=24, fill=accent_rgb)
    draw.text((pad + 68, 192), act_label, fill=(255, 255, 255), font=f_badge)

    # Shot number & duration on top right
    draw.text((W - pad - 260, 170), f"#{shot.shot_id:02d}", fill=(255, 255, 255), font=f_shot)
    draw.text((W - pad - 155, 268), f"{shot.duration_sec:.1f}s", fill=(180, 188, 204), font=f_small)

    # Shot Title
    y = 315
    for line in _wrap_cjk(shot.title, width=16)[:2]:
        draw.text((pad + 42, y), line, fill=(255, 255, 255), font=f_title)
        y += 68

    # Character badges
    y += 18
    cx = pad + 42
    for cid in shot.characters[:3]:
        label, col = CHAR_LABELS.get(cid, (cid, (200, 200, 210)))
        tw = int(len(label) * 30) + 42
        if cx + tw > W - pad - 40:
            cx = pad + 42
            y += 60
        draw.rounded_rectangle([cx, y, cx + tw, y + 48], radius=16, fill=(36, 40, 52), outline=col, width=2)
        draw.text((cx + 18, y + 8), label, fill=col, font=f_mono)
        cx += tw + 16
    y += 74

    # Visual Action Box (main storyboard stage)
    box_top = y
    box_bottom = box_top + 580
    draw.rounded_rectangle(
        [pad + 38, box_top, W - pad - 38, box_bottom],
        radius=26,
        fill=(26, 28, 38),
        outline=(64, 70, 88),
        width=2,
    )
    draw.text((pad + 68, box_top + 26), "【画面动作与分镜构图】", fill=accent_rgb, font=f_small)
    ay = box_top + 80
    for line in _wrap_cjk(shot.visual_action, width=20)[:9]:
        draw.text((pad + 68, ay), line, fill=(240, 242, 248), font=f_body)
        ay += 52

    # Props & Camera strip
    y = box_bottom + 36
    if shot.props:
        prop_txt = "  ".join(PROP_LABELS.get(p, p) for p in shot.props)
        draw.text((pad + 42, y), f"彩蛋道具：{prop_txt}", fill=(253, 224, 71), font=f_small)
        y += 50

    draw.text((pad + 42, y), f"运镜提示：{shot.camera_movement[:24]}", fill=(148, 163, 184), font=f_small)
    y += 54

    # Audio & SFX strip
    sfx_txt = ", ".join(shot.sfx_tags[:3]) if shot.sfx_tags else "环境写实 Foley"
    draw.text((pad + 42, y), f"四层音轨：BGM[{shot.bgm_mood}] · SFX[{sfx_txt}]", fill=(125, 211, 252), font=f_mono)
    y += 48

    if shot.dialogue:
        draw.rounded_rectangle(
            [pad + 38, y, W - pad - 38, y + 96],
            radius=20,
            fill=(48, 36, 18),
            outline=(250, 204, 21),
            width=2,
        )
        draw.text((pad + 64, y + 26), f"配音台词：「{shot.dialogue}」", fill=(254, 240, 138), font=f_badge)
        y += 120

    # Viral Hook Note at bottom of card
    if shot.viral_hook_note:
        note_y = max(y + 10, H - 350)
        draw.rounded_rectangle(
            [pad + 38, note_y, W - pad - 38, note_y + 132],
            radius=20,
            fill=(24, 34, 30),
            outline=(34, 197, 94),
            width=2,
        )
        draw.text((pad + 64, note_y + 18), "爆点留存设计：", fill=(74, 222, 128), font=f_mono)
        ny = note_y + 56
        for line in _wrap_cjk(shot.viral_hook_note, width=25)[:2]:
            draw.text((pad + 64, ny), line, fill=(220, 252, 231), font=f_small)
            ny += 36

    draw.text(
        (pad, H - 120),
        "提示：可直接在分镜台上传可灵/万相/即梦素材，或配置API自动生视频",
        fill=(140, 148, 165),
        font=f_mono,
    )

    img.save(str(out_path), quality=92)
    return out_path


async def _generate_dashscope_visual(shot: Shot, project_dir: Path, api_key: str, t2i_model: str, i2v_model: str) -> Tuple[Optional[Path], Optional[Path]]:
    """
    Alibaba Cloud DashScope (通义万相 / 千问同源模型) T2I + optional I2V async pipeline.
    Generates photorealistic 9:16 keyframe image first, then submits I2V task if configured.
    """
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable",
    }
    media_dir = project_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    img_out = media_dir / f"shot_{shot.shot_id:02d}_keyframe.png"
    vid_out = media_dir / f"shot_{shot.shot_id:02d}_ai.mp4"

    async with httpx.AsyncClient(timeout=90.0) as client:
        # Step 1: Text-to-Image keyframe (9:16 -> 768*1344) with strict anti-anime negative prompt
        clean_prompt = (
            shot.image_prompt_zh
            .replace("无卡通感", "")
            .replace("可拟人化双脚站立操作厨具", "真实肥胖英短猫两脚直立在桌边")
            .replace("可拟人化双脚站立端盘拿工具", "真实肥胖橘猫两脚直立在桌边")
            .replace("拟人化", "")
        )
        prefix = (
            "真实棚拍纪实高清照片，纯白无缝背景，均匀柔和棚拍灯光，"
            if "纯白" in clean_prompt
            else "真实手机实拍纪实照片，自然日光，真实农村院子实景摄影，"
        )
        t2i_payload = {
            "model": t2i_model or "wanx2.1-t2i-turbo",
            "input": {
                "prompt": f"{prefix}{clean_prompt}",
                "negative_prompt": "卡通, 动漫, 二次元, 3D渲染, CG动画, 插画, 人类, 人物, 漫画风, 油画, 畸形, 多余爪子, 模糊, 杂乱背景, 手持道具, 玩具, 食物, 文字水印",
            },
            "parameters": {"size": "768*1344", "n": 1},
        }
        r = await client.post(
            "https://dashscope.aliyuncs.com/api/v1/services/aigc/text2image/image-synthesis",
            headers=headers,
            json=t2i_payload,
        )
        if r.status_code >= 400:
            raise RuntimeError(f"DashScope T2I HTTP {r.status_code}: {r.text[:240]}")
        task_id = r.json().get("output", {}).get("task_id")
        if not task_id:
            raise RuntimeError(f"DashScope T2I 无 task_id: {r.text[:200]}")

        img_url = None
        for _ in range(45):
            await asyncio.sleep(2.5)
            poll = await client.get(
                f"https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            out = poll.json().get("output", {})
            st = out.get("task_status")
            if st == "SUCCEEDED":
                results = out.get("results", [])
                if results:
                    img_url = results[0].get("url")
                break
            if st in ("FAILED", "CANCELED"):
                raise RuntimeError(f"DashScope T2I 失败: {out}")

        if not img_url:
            raise RuntimeError("DashScope T2I 超时未返回图片")

        img_bytes = (await client.get(img_url)).content
        img_out.write_bytes(img_bytes)

        # Step 2: Image-to-Video if i2v_model specified
        if i2v_model and i2v_model.strip():
            i2v_payload = {
                "model": i2v_model.strip(),
                "input": {
                    "img_url": img_url,
                    "prompt": shot.video_prompt_zh,
                },
                "parameters": {"resolution": "720P", "prompt_extend": True, "audio": False},
            }
            r2 = await client.post(
                "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis",
                headers=headers,
                json=i2v_payload,
            )
            if r2.status_code == 200:
                v_task = r2.json().get("output", {}).get("task_id")
                if v_task:
                    for _ in range(90):
                        await asyncio.sleep(4.0)
                        vp = await client.get(
                            f"https://dashscope.aliyuncs.com/api/v1/tasks/{v_task}",
                            headers={"Authorization": f"Bearer {api_key}"},
                        )
                        vout = vp.json().get("output", {})
                        vst = vout.get("task_status")
                        if vst == "SUCCEEDED" and vout.get("video_url"):
                            vid_bytes = (await client.get(vout["video_url"])).content
                            vid_out.write_bytes(vid_bytes)
                            return img_out, vid_out
                        if vst in ("FAILED", "CANCELED"):
                            break

        return img_out, None


async def _generate_siliconflow_image(shot: Shot, project_dir: Path, api_key: str, model: str) -> Path:
    media_dir = project_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    img_out = media_dir / f"shot_{shot.shot_id:02d}_keyframe.png"

    async with httpx.AsyncClient(timeout=90.0) as client:
        r = await client.post(
            "https://api.siliconflow.cn/v1/images/generations",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model or "Kwai-Kolors/Kolors",
                "prompt": shot.image_prompt_zh,
                "image_size": "768x1344",
                "num_inference_steps": 25,
            },
        )
        r.raise_for_status()
        data = r.json()
        url = data["images"][0]["url"]
        img_out.write_bytes((await client.get(url)).content)
    return img_out


def _make_kling_jwt(access_key: str, secret_key: str) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode()).rstrip(b"=")
    now = int(time.time())
    payload = base64.urlsafe_b64encode(
        json.dumps({"iss": access_key, "exp": now + 1800, "nbf": now - 5}).encode()
    ).rstrip(b"=")
    signing_input = header + b"." + payload
    sig = base64.urlsafe_b64encode(
        hmac.new(secret_key.encode(), signing_input, hashlib.sha256).digest()
    ).rstrip(b"=")
    return (signing_input + b"." + sig).decode()


async def _generate_kling_video(shot: Shot, project_dir: Path, ak: str, sk: str, base_url: str) -> Optional[Path]:
    token = _make_kling_jwt(ak, sk)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    media_dir = project_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    vid_out = media_dir / f"shot_{shot.shot_id:02d}_kling.mp4"

    async with httpx.AsyncClient(timeout=90.0) as client:
        r = await client.post(
            f"{base_url.rstrip('/')}/v1/videos/text2video",
            headers=headers,
            json={
                "model_name": "kling-v1-6",
                "prompt": shot.video_prompt_en or shot.video_prompt_zh,
                "aspect_ratio": "9:16",
                "duration": "5",
                "mode": "std",
            },
        )
        r.raise_for_status()
        task_id = r.json().get("data", {}).get("task_id")
        if not task_id:
            raise RuntimeError(f"Kling API 无 task_id: {r.text[:200]}")

        for _ in range(90):
            await asyncio.sleep(5.0)
            poll = await client.get(
                f"{base_url.rstrip('/')}/v1/videos/text2video/{task_id}",
                headers=headers,
            )
            d = poll.json().get("data", {})
            if d.get("task_status") == "succeed":
                videos = d.get("task_result", {}).get("videos", [])
                if videos and videos[0].get("url"):
                    vid_out.write_bytes((await client.get(videos[0]["url"])).content)
                    return vid_out
            if d.get("task_status") == "failed":
                raise RuntimeError(f"Kling 生成失败: {d.get('task_status_msg')}")
    return None


async def _seedance_i2v_from_local_image(
    shot: Shot,
    image_path: Optional[Path],
    project_dir: Path,
    base_url: str,
    api_key: str,
    model: str,
    resolution: str = "720p",
    generate_audio: bool = False,
    use_character_refs: bool = True,
) -> Optional[Path]:
    """
    Submit confirmed local first-frame image (+ optional character reference portraits)
    to Volcengine Ark / compatible Seedance 2.5 Video Generation API (supports 4-30s!).
    """
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    media_dir = project_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    vid_out = media_dir / f"shot_{shot.shot_id:02d}_seedance.mp4"

    prompt_txt = (shot.video_prompt_zh or shot.visual_action).strip()
    ref_chars = resolve_shot_character_refs(shot) if use_character_refs else []
    if ref_chars:
        ref_note = "；".join(f"参考图{i}为【{c.name}】" for i, (c, _) in enumerate(ref_chars[:2], start=1))
        prompt_txt = f"【角色外貌锁定：{ref_note}，忽略参考图纯白底背景】\n{prompt_txt}"

    content: List[Dict[str, Any]] = [
        {"type": "text", "text": prompt_txt}
    ]
    if image_path and image_path.exists():
        content.append({
            "type": "image_url",
            "image_url": {"url": _image_to_data_uri(image_path)},
            "role": "first_frame",
        })
    for _, ref_p in ref_chars[:2]:
        content.append({
            "type": "image_url",
            "image_url": {"url": _ref_image_to_data_uri(ref_p)},
            "role": "reference_image",
        })

    model_id = (model or "doubao-seedance-2-5-flash").strip()
    max_dur = 30 if ("2-5" in model_id or "2.5" in model_id or "flash" in model_id.lower()) else 15
    dur = max(4, min(max_dur, int(round(shot.duration_sec))))
    endpoint = f"{base_url.rstrip('/')}/contents/generations/tasks"
    payload = {
        "model": model_id,
        "content": content,
        "ratio": "9:16",
        "resolution": resolution or "720p",
        "duration": dur,
        "generate_audio": bool(generate_audio),
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        r = await client.post(endpoint, headers=headers, json=payload)
        if r.status_code == 400 and len(content) > 2:
            # Graceful fallback if relay/model does not accept combined first_frame + reference_image
            payload["content"] = [c for c in content if c.get("role") != "reference_image"]
            r = await client.post(endpoint, headers=headers, json=payload)
        if r.status_code >= 400:
            raise RuntimeError(f"Seedance API HTTP {r.status_code}: {r.text[:260]}")
        data = r.json()
        task_id = data.get("id") or data.get("task_id") or data.get("data", {}).get("id")
        if not task_id:
            raise RuntimeError(f"Seedance 未返回 task id: {r.text[:240]}")

        for _ in range(120):
            await asyncio.sleep(4.0)
            poll = await client.get(f"{endpoint}/{task_id}", headers=headers)
            if poll.status_code >= 400:
                continue
            pd = poll.json()
            st = str(pd.get("status") or pd.get("data", {}).get("status") or "").lower()
            if st in ("succeeded", "succeed", "completed", "success"):
                v_url = (
                    (pd.get("content") or {}).get("video_url")
                    or pd.get("video_url")
                    or (pd.get("data") or {}).get("video_url")
                    or ((pd.get("data") or {}).get("content") or {}).get("video_url")
                )
                if v_url:
                    vid_out.write_bytes((await client.get(v_url)).content)
                    return vid_out
                raise RuntimeError(f"Seedance 成功但无 video_url: {str(pd)[:240]}")
            if st in ("failed", "cancelled", "canceled", "expired"):
                raise RuntimeError(f"Seedance 生成失败: {pd.get('error') or str(pd)[:240]}")
    return None


def _map_wan26_duration(sec: float) -> int:
    """Map shot duration to official Wan 2.6 supported durations: 5 / 10 / 15 seconds."""
    if sec <= 7.5:
        return 5
    if sec <= 12.5:
        return 10
    return 15


async def _dashscope_i2v_from_local_image(
    shot: Shot,
    image_path: Optional[Path],
    project_dir: Path,
    api_key: str,
    i2v_model: str,
    base_url: str = "https://dashscope.aliyuncs.com",
    resolution: str = "720P",
    audio: bool = False,
    use_character_refs: bool = True,
) -> Optional[Path]:
    """
    Submit confirmed local keyframe (or character reference portraits for wan2.6-r2v-flash)
    to DashScope Wan 2.6 Video Synthesis API with dynamic 5/10/15s duration & multi-shot support.
    """
    root = (base_url or "https://dashscope.aliyuncs.com").rstrip("/")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable",
    }
    media_dir = project_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    vid_out = media_dir / f"shot_{shot.shot_id:02d}_i2v.mp4"

    model_name = (i2v_model or "wan2.6-i2v-flash").strip()
    is_r2v = "r2v" in model_name.lower()
    dur = _map_wan26_duration(float(shot.duration_sec))
    res_upper = (resolution or "720P").upper()
    if res_upper not in ("480P", "720P", "1080P"):
        res_upper = "720P"

    inp: Dict[str, Any] = {"prompt": shot.video_prompt_zh or shot.visual_action}
    if is_r2v:
        # Reference-to-Video: pass pure white-bg character library portraits directly (no per-shot keyframe needed!)
        ref_chars = resolve_shot_character_refs(shot) if use_character_refs else []
        ref_urls = [_ref_image_to_data_uri(p) for _, p in ref_chars[:4]]
        if not ref_urls and image_path and image_path.exists():
            ref_urls = [_ref_image_to_data_uri(image_path)]
        if ref_chars:
            anchor = "；".join(f"参考图{i}是【{c.name}】" for i, (c, _) in enumerate(ref_chars[:4], start=1))
            inp["prompt"] = f"【角色参考：{anchor}，请忽略白底背景在真实农村场景中演绎】\n{inp['prompt']}"
        if ref_urls:
            inp["reference_images"] = ref_urls
    elif image_path and image_path.exists():
        inp["img_url"] = _image_to_data_uri(image_path)

    params: Dict[str, Any] = {
        "resolution": res_upper,
        "duration": dur,
        "prompt_extend": True,
        "audio": bool(audio),
        "watermark": False,
    }
    if dur >= 10:
        params["shot_type"] = "multi"
    if is_r2v:
        params["aspect_ratio"] = "9:16"

    async with httpx.AsyncClient(timeout=120.0) as client:
        r = await client.post(
            f"{root}/api/v1/services/aigc/video-generation/video-synthesis",
            headers=headers,
            json={"model": model_name, "input": inp, "parameters": params},
        )
        if r.status_code >= 400:
            raise RuntimeError(f"DashScope Wanx HTTP {r.status_code}: {r.text[:260]}")
        v_task = r.json().get("output", {}).get("task_id")
        if not v_task:
            raise RuntimeError(f"DashScope Wanx 无 task_id: {r.text[:200]}")

        for _ in range(120):
            await asyncio.sleep(4.0)
            vp = await client.get(
                f"{root}/api/v1/tasks/{v_task}",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            vout = vp.json().get("output", {})
            vst = vout.get("task_status")
            if vst == "SUCCEEDED" and vout.get("video_url"):
                vid_out.write_bytes((await client.get(vout["video_url"])).content)
                return vid_out
            if vst in ("FAILED", "CANCELED"):
                raise RuntimeError(f"DashScope Wanx 失败: {vout}")
    return None


async def _dashscope_happywan_video(
    shot: Shot,
    project_dir: Path,
    api_key: str,
    model: str = "happywan",
    resolution: str = "480P",
    base_url: str = "https://dashscope.aliyuncs.com",
    use_character_refs: bool = True,
) -> Optional[Path]:
    """
    Native Alibaba DashScope HappyWan / HappyWan-Prime adapter:
    - Attaches character library pure-white-bg portraits ONLY (never reference videos, avoiding double input billing)
    - Supports 480P (¥0.30/s + local free upscale) or 720P (¥0.60/s), 5-45s continuous native audio-video output
    """
    root = (base_url or "https://dashscope.aliyuncs.com").rstrip("/")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable",
    }
    media_dir = project_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    vid_out = media_dir / f"shot_{shot.shot_id:02d}_happywan.mp4"

    ref_chars = resolve_shot_character_refs(shot) if use_character_refs else []
    refers: List[Dict[str, str]] = []
    prompt_prefix = ""
    if ref_chars:
        labels = []
        for idx, (char, img_p) in enumerate(ref_chars[:6], start=1):
            refers.append({"url": _ref_image_to_data_uri(img_p), "type": "image"})
            labels.append(f"Image {idx}（图{idx}）是【{char.name}】")
        prompt_prefix = (
            f"严格保持参考图角色外貌一致：{'；'.join(labels)}。"
            f"参考图纯白底仅用于锁定外貌，正片必须全部在真实农村红砖院子实景中自然呈现，严禁出现纯白背景。\n"
        )

    res_upper = (resolution or "480P").upper()
    if res_upper not in ("480P", "720P", "1080P"):
        res_upper = "480P"
    dur = max(5, min(45, int(round(shot.duration_sec))))

    inp: Dict[str, Any] = {
        "prompt": f"{prompt_prefix}{shot.video_prompt_zh or shot.visual_action}",
    }
    if refers:
        inp["refers"] = refers

    payload = {
        "model": (model or "happywan").strip(),
        "input": inp,
        "parameters": {
            "resolution": res_upper,
            "ratio": "9:16",
            "duration": dur,
            "generate_audio": True,
            "prompt_extend": True,
            "watermark": False,
        },
    }

    async with httpx.AsyncClient(timeout=180.0) as client:
        r = await client.post(
            f"{root}/api/v1/services/aigc/video-generation/video-synthesis",
            headers=headers,
            json=payload,
        )
        if r.status_code >= 400:
            raise RuntimeError(f"DashScope HappyWan HTTP {r.status_code}: {r.text[:260]}")
        v_task = r.json().get("output", {}).get("task_id")
        if not v_task:
            raise RuntimeError(f"DashScope HappyWan 无 task_id: {r.text[:200]}")

        # HappyWan 45s clips may take up to ~8-10 minutes
        for _ in range(180):
            await asyncio.sleep(5.0)
            vp = await client.get(
                f"{root}/api/v1/tasks/{v_task}",
                headers={"Authorization": f"Bearer {api_key}"},
            )
            if vp.status_code >= 400:
                continue
            vout = vp.json().get("output", {})
            vst = vout.get("task_status")
            if vst == "SUCCEEDED" and vout.get("video_url"):
                vid_out.write_bytes((await client.get(vout["video_url"])).content)
                return vid_out
            if vst in ("FAILED", "CANCELED"):
                raise RuntimeError(f"DashScope HappyWan 失败: {vout}")
    return None


async def _kling_i2v_from_local_image(
    shot: Shot,
    image_path: Path,
    project_dir: Path,
    ak: str,
    sk: str,
    base_url: str,
) -> Optional[Path]:
    """Submit a confirmed local keyframe image to Kling Image-to-Video API."""
    token = _make_kling_jwt(ak, sk)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    media_dir = project_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    vid_out = media_dir / f"shot_{shot.shot_id:02d}_kling_i2v.mp4"
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")

    async with httpx.AsyncClient(timeout=90.0) as client:
        r = await client.post(
            f"{base_url.rstrip('/')}/v1/videos/image2video",
            headers=headers,
            json={
                "model_name": "kling-v1-6",
                "image": b64,
                "prompt": shot.video_prompt_en or shot.video_prompt_zh,
                "duration": "5",
                "mode": "std",
            },
        )
        r.raise_for_status()
        task_id = r.json().get("data", {}).get("task_id")
        if not task_id:
            raise RuntimeError(f"Kling I2V 无 task_id: {r.text[:200]}")

        for _ in range(90):
            await asyncio.sleep(5.0)
            poll = await client.get(
                f"{base_url.rstrip('/')}/v1/videos/image2video/{task_id}",
                headers=headers,
            )
            d = poll.json().get("data", {})
            if d.get("task_status") == "succeed":
                videos = d.get("task_result", {}).get("videos", [])
                if videos and videos[0].get("url"):
                    vid_out.write_bytes((await client.get(videos[0]["url"])).content)
                    return vid_out
            if d.get("task_status") == "failed":
                raise RuntimeError(f"Kling I2V 失败: {d.get('task_status_msg')}")
    return None


def _parse_relay_headers(settings) -> Dict[str, str]:
    headers = {
        "Authorization": f"Bearer {settings.relay_api_key.strip()}",
        "Content-Type": "application/json",
    }
    raw = (settings.relay_extra_headers_json or "").strip()
    if raw:
        try:
            extra = json.loads(raw)
            if isinstance(extra, dict):
                for k, v in extra.items():
                    headers[str(k)] = str(v)
        except Exception:
            pass
    return headers


def _image_to_data_uri(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    mime = "jpeg" if ext in ("jpg", "jpeg") else ("webp" if ext == "webp" else "png")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/{mime};base64,{b64}"


def _compress_ref_image_bytes(path: Path, max_side: int = 1024) -> Tuple[bytes, str, str]:
    """Downscale & JPEG-compress character reference images (~2MB PNG -> ~100KB JPEG) to prevent relay chunked-read drops."""
    try:
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            rgb.save(buf, format="JPEG", quality=88, optimize=True)
            return buf.getvalue(), "image/jpeg", f"{path.stem}.jpg"
    except Exception:
        ext = path.suffix.lower().lstrip(".")
        mime = "image/jpeg" if ext in ("jpg", "jpeg") else ("image/webp" if ext == "webp" else "image/png")
        return path.read_bytes(), mime, path.name


def _ref_image_to_data_uri(path: Path) -> str:
    raw, mime, _ = _compress_ref_image_bytes(path)
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:{mime};base64,{b64}"


async def _extract_image_bytes_from_response(data: Any, client: httpx.AsyncClient) -> Optional[bytes]:
    """
    Flexibly extract generated image bytes from OpenAI Responses API, Images API,
    or Chat Completions multimodal relay outputs.
    """
    if isinstance(data, dict):
        # 1. OpenAI Responses API: output[] -> image_generation_call.result (base64)
        for item in data.get("output", []) or []:
            if not isinstance(item, dict):
                continue
            if item.get("type") == "image_generation_call" and item.get("result"):
                return base64.b64decode(item["result"])
            # Some relays embed image inside message content blocks
            for block in item.get("content", []) or []:
                if not isinstance(block, dict):
                    continue
                if block.get("b64_json"):
                    return base64.b64decode(block["b64_json"])
                img_url = block.get("image_url")
                if isinstance(img_url, dict):
                    img_url = img_url.get("url")
                if isinstance(img_url, str) and img_url:
                    res = await _decode_or_download_image(img_url, client)
                    if res:
                        return res
                txt = block.get("text") or ""
                if txt:
                    res = await _extract_image_from_text(txt, client)
                    if res:
                        return res

        # 2. OpenAI Images API: data[0].b64_json or data[0].url
        for d in data.get("data", []) or []:
            if isinstance(d, dict):
                if d.get("b64_json"):
                    return base64.b64decode(d["b64_json"])
                if d.get("url"):
                    res = await _decode_or_download_image(d["url"], client)
                    if res:
                        return res

        # 3. Chat Completions API: choices[0].message.content / images
        for ch in data.get("choices", []) or []:
            msg = ch.get("message", {}) if isinstance(ch, dict) else {}
            for img in msg.get("images", []) or []:
                url = img.get("image_url", {}).get("url") if isinstance(img, dict) else img
                if isinstance(url, str):
                    res = await _decode_or_download_image(url, client)
                    if res:
                        return res
            content = msg.get("content")
            if isinstance(content, str):
                res = await _extract_image_from_text(content, client)
                if res:
                    return res
            elif isinstance(content, list):
                for part in content:
                    if isinstance(part, dict):
                        url = part.get("image_url", {}).get("url") if isinstance(part.get("image_url"), dict) else part.get("image_url")
                        if isinstance(url, str):
                            res = await _decode_or_download_image(url, client)
                            if res:
                                return res
                        if part.get("text"):
                            res = await _extract_image_from_text(part["text"], client)
                            if res:
                                return res
    return None


async def _decode_or_download_image(url_or_b64: str, client: httpx.AsyncClient) -> Optional[bytes]:
    s = url_or_b64.strip()
    if s.startswith("data:image/"):
        m = re.match(r"data:image/[^;]+;base64,(.+)", s, re.S)
        if m:
            return base64.b64decode(m.group(1))
    if s.startswith("http://") or s.startswith("https://"):
        r = await client.get(s)
        if r.status_code == 200 and len(r.content) > 500:
            return r.content
    return None


async def _extract_image_from_text(text: str, client: httpx.AsyncClient) -> Optional[bytes]:
    # Check embedded base64 data URI
    m_b64 = re.search(r"data:image/[a-zA-Z0-9+]+;base64,[A-Za-z0-9+/=\s]+", text)
    if m_b64:
        raw = re.sub(r"\s+", "", m_b64.group(0))
        return await _decode_or_download_image(raw, client)
    # Check markdown image URL or bare https image URL
    m_md = re.search(r"!\[[^\]]*\]\((https?://[^\s)]+)\)", text)
    if m_md:
        return await _decode_or_download_image(m_md.group(1), client)
    m_url = re.search(r"https?://[^\s\"'<>)]+\.(?:png|jpg|jpeg|webp)(?:\?[^\s\"'<>)]*)?", text, re.I)
    if m_url:
        return await _decode_or_download_image(m_url.group(0), client)
    return None


async def _generate_openai_relay_image(
    prompt: str,
    ref_chars: List[Tuple[CharacterProfile, Path]],
    out_path: Path,
) -> Path:
    """
    Generate a photorealistic 9:16 keyframe using the user's OpenAI Relay API
    (e.g. https://zapi.deuo.top/v1, model gpt-6.1-sol, wire_api='responses'),
    explicitly attaching every character's reference image for identity consistency!
    """
    settings = load_settings()
    base_url = settings.relay_base_url.rstrip("/")
    headers = _parse_relay_headers(settings)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    clean_prompt = (
        prompt
        .replace("无卡通感", "")
        .replace("拟人化", "")
    )
    if ref_chars:
        ref_desc = "；".join(
            f"参考图{i}是【{c.name}】" for i, (c, _) in enumerate(ref_chars, start=1)
        )
        full_prompt = (
            f"请生成一张9:16竖屏、真实手机实拍纪实照片风格的高清静态首帧图（严禁卡通、动漫、二次元或3D渲染风）。\n"
            f"【角色一致性铁律】必须严格保持以下参考图中每个角色的真实长相、脸型、毛色花纹、瞳色与体型完全一致：{ref_desc}。\n"
            f"【背景隔离】参考图的纯白背景仅用于锁定角色外貌，绝对不要把白色背景带入本镜，本镜必须呈现真实的农村实拍场景。\n"
            f"【静态首帧原则】这只是视频第0秒的静态起势定格瞬间，画面必须清晰静止，只呈现事件发生前的初始站位与准备姿态，禁止把多个连续动作画在同一张图里，无动态模糊。\n"
            f"【本镜静态画面】{clean_prompt}"
        )
    else:
        full_prompt = clean_prompt

    async with httpx.AsyncClient(timeout=180.0) as client:
        wire = settings.relay_wire_api

        # Mode A: OpenAI Responses API with SSE streaming (stream=True required by relays like zapi.deuo.top!)
        if wire == "responses":
            content_blocks: List[Dict[str, Any]] = []
            for idx, (char, img_p) in enumerate(ref_chars, start=1):
                content_blocks.append({"type": "input_text", "text": f"角色参考图 {idx}：{char.name}"})
                content_blocks.append({"type": "input_image", "image_url": _ref_image_to_data_uri(img_p)})
            content_blocks.append({"type": "input_text", "text": full_prompt})

            async def _call_responses_stream(tools_spec: List[Dict[str, Any]]) -> Tuple[int, str, Optional[bytes]]:
                payload: Dict[str, Any] = {
                    "model": settings.relay_model.strip() or "gpt-6.1-sol",
                    "input": [{"role": "user", "content": content_blocks}],
                    "tools": tools_spec,
                    "stream": True,
                }
                final_b64: Optional[str] = None
                partial_b64: Optional[str] = None
                completed_resp: Optional[Dict[str, Any]] = None
                text_chunks: List[str] = []
                raw_preview: List[str] = []
                created_tools_empty = False
                is_codex_node = False
                stream_error: str = ""

                async with client.stream("POST", f"{base_url}/responses", headers=headers, json=payload) as r:
                    if r.status_code >= 400:
                        err_body = (await r.aread()).decode("utf-8", errors="ignore")
                        return r.status_code, err_body[:300], None

                    async for line in r.aiter_lines():
                        if not line:
                            continue
                        if len(raw_preview) < 8:
                            raw_preview.append(line[:200])
                        if not line.startswith("data:"):
                            continue
                        data_str = line[5:].strip()
                        if not data_str or data_str == "[DONE]":
                            continue
                        try:
                            ev = json.loads(data_str)
                        except Exception:
                            continue

                        ev_type = ev.get("type", "")
                        if ev_type == "codex.response.metadata":
                            is_codex_node = True
                        if ev_type == "response.created" and isinstance(ev.get("response"), dict):
                            srv_tools = ev["response"].get("tools")
                            if isinstance(srv_tools, list) and len(srv_tools) == 0:
                                created_tools_empty = True
                        if ev_type in ("error", "response.failed"):
                            err_obj = ev.get("error") or (ev.get("response") or {}).get("error") or ev
                            stream_error = str(err_obj)[:240]
                        # 1. Partial image event
                        if ev.get("partial_image_b64"):
                            partial_b64 = ev["partial_image_b64"]
                        # 2. Completed image_generation_call item
                        item = ev.get("item")
                        if isinstance(item, dict) and item.get("type") == "image_generation_call" and item.get("result"):
                            final_b64 = item["result"]
                        # 3. Direct result field on image_generation_call.completed
                        if "image_generation" in ev_type and ev.get("result"):
                            final_b64 = ev["result"]
                        # 4. Text deltas (in case relay outputs image URL/data-uri in text)
                        if ev_type == "response.output_text.delta" and ev.get("delta"):
                            text_chunks.append(str(ev["delta"]))
                        # 5. Full response.completed payload
                        if isinstance(ev.get("response"), dict) and ev_type in ("response.completed", "response.done"):
                            completed_resp = ev["response"]
                        # Also handle non-SSE single JSON response if relay ignored stream
                        if "output" in ev and not ev_type:
                            completed_resp = ev

                if final_b64:
                    return 200, "", base64.b64decode(final_b64)
                if completed_resp:
                    extracted = await _extract_image_bytes_from_response(completed_resp, client)
                    if extracted:
                        return 200, "", extracted
                if partial_b64:
                    return 200, "", base64.b64decode(partial_b64)
                full_text = "".join(text_chunks).strip()
                if full_text:
                    extracted = await _extract_image_from_text(full_text, client)
                    if extracted:
                        return 200, "", extracted
                    reason = "中转站路由到了无生图工具的 Codex 节点（tools=[]），" if (is_codex_node or created_tools_empty) else ""
                    return 200, f"{reason}模型仅返回文本：{full_text[:180]}", None
                if stream_error:
                    return 200, f"流式错误：{stream_error}", None
                return 200, f"流式响应未包含图片数据，片段：{' | '.join(raw_preview)[:260]}", None

            last_err = ""
            img_bytes: Optional[bytes] = None
            tool_specs = [
                [{"type": "image_generation", "size": "1024x1536", "quality": "medium"}],
                [{"type": "image_generation"}],
                [{"type": "image_generation", "size": "1024x1536", "quality": "medium"}],
            ]
            backoff_delays = (3.0, 6.0)
            for attempt, spec in enumerate(tool_specs, start=1):
                try:
                    status_code, err_msg, img_bytes = await _call_responses_stream(spec)
                except (httpx.RemoteProtocolError, httpx.ReadError, httpx.TimeoutException, httpx.ConnectError) as net_exc:
                    last_err = f"第{attempt}次流式传输中断：{net_exc}"
                    if attempt < len(tool_specs):
                        await asyncio.sleep(backoff_delays[min(attempt - 1, len(backoff_delays) - 1)])
                        continue
                    raise RuntimeError(f"中转站 Responses 重试2次仍中断：{last_err}") from net_exc

                if img_bytes:
                    break
                last_err = f"HTTP {status_code}: {err_msg}" if status_code >= 400 else err_msg
                retryable_http = status_code in (429, 500, 502, 503, 504) or (status_code == 400 and attempt == 1)
                if attempt < len(tool_specs) and (status_code == 200 or retryable_http):
                    await asyncio.sleep(backoff_delays[min(attempt - 1, len(backoff_delays) - 1)])
                    continue
                if status_code >= 400 and not retryable_http:
                    break

            if not img_bytes:
                raise RuntimeError(f"中转站 Responses 重试2次仍未返回图片：{last_err}")
            out_path.write_bytes(img_bytes)
            return out_path

        # Mode B: Standard OpenAI Images API (/images/edits when ref images exist, else /images/generations)
        if wire == "images_api":
            last_err = ""
            backoff_delays = (3.0, 6.0)
            for attempt in range(1, 4):
                try:
                    if ref_chars:
                        edit_headers = {k: v for k, v in headers.items() if k.lower() != "content-type"}
                        files = []
                        for _, img_p in ref_chars:
                            raw_bytes, mime, fname = _compress_ref_image_bytes(img_p)
                            files.append(("image[]", (fname, raw_bytes, mime)))
                        form = {
                            "model": settings.relay_model.strip() or "gpt-image-2.5",
                            "prompt": full_prompt,
                            "size": "1024x1536",
                        }
                        r = await client.post(f"{base_url}/images/edits", headers=edit_headers, data=form, files=files)
                    else:
                        r = await client.post(
                            f"{base_url}/images/generations",
                            headers=headers,
                            json={
                                "model": settings.relay_model.strip() or "gpt-image-2.5",
                                "prompt": full_prompt,
                                "size": "1024x1536",
                                "n": 1,
                            },
                        )
                except (httpx.RemoteProtocolError, httpx.ReadError, httpx.TimeoutException, httpx.ConnectError) as net_exc:
                    last_err = f"网络传输中断：{net_exc}"
                    if attempt < 3:
                        await asyncio.sleep(backoff_delays[attempt - 1])
                        continue
                    raise RuntimeError(f"中转站 Images 重试2次后仍失败：{last_err}") from net_exc

                if r.status_code >= 400:
                    last_err = f"HTTP {r.status_code}: {r.text[:260]}"
                    if r.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                        await asyncio.sleep(backoff_delays[attempt - 1])
                        continue
                    raise RuntimeError(f"中转站 Images {last_err}")

                img_bytes = await _extract_image_bytes_from_response(r.json(), client)
                if img_bytes:
                    out_path.write_bytes(img_bytes)
                    return out_path
                last_err = f"未返回图片：{r.text[:260]}"
                if attempt < 3:
                    await asyncio.sleep(backoff_delays[attempt - 1])
            raise RuntimeError(f"中转站 Images {last_err}")

        # Mode C: Chat Completions Multimodal Image Output (with 429/5xx retry)
        content_parts: List[Dict[str, Any]] = []
        for idx, (char, img_p) in enumerate(ref_chars, start=1):
            content_parts.append({"type": "text", "text": f"角色参考图 {idx}：{char.name}"})
            content_parts.append({"type": "image_url", "image_url": {"url": _ref_image_to_data_uri(img_p)}})
        content_parts.append({"type": "text", "text": full_prompt})
        last_err = ""
        backoff_delays = (3.0, 6.0)
        for attempt in range(1, 4):
            try:
                r = await client.post(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": settings.relay_model.strip() or "gpt-6.1-sol",
                        "messages": [{"role": "user", "content": content_parts}],
                    },
                )
            except (httpx.RemoteProtocolError, httpx.ReadError, httpx.TimeoutException, httpx.ConnectError) as net_exc:
                last_err = str(net_exc)
                if attempt < 3:
                    await asyncio.sleep(backoff_delays[attempt - 1])
                    continue
                raise RuntimeError(f"中转站 Chat 重试2次后仍中断：{last_err}") from net_exc
            if r.status_code >= 400:
                last_err = f"HTTP {r.status_code}: {r.text[:260]}"
                if r.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                    await asyncio.sleep(backoff_delays[attempt - 1])
                    continue
                raise RuntimeError(f"中转站 Chat {last_err}")
            img_bytes = await _extract_image_bytes_from_response(r.json(), client)
            if img_bytes:
                out_path.write_bytes(img_bytes)
                return out_path
            last_err = f"未返回图片：{r.text[:260]}"
            if attempt < 3:
                await asyncio.sleep(backoff_delays[attempt - 1])
        raise RuntimeError(f"中转站 Chat {last_err}")


async def list_relay_models() -> List[str]:
    """Discover available models from the user's relay /v1/models endpoint."""
    settings = load_settings()
    if not settings.relay_api_key.strip():
        raise ValueError("请先填写并保存中转站 API Key")
    base_url = settings.relay_base_url.rstrip("/")
    headers = _parse_relay_headers(settings)
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.get(f"{base_url}/models", headers=headers)
        if r.status_code >= 400:
            raise RuntimeError(f"拉取模型列表失败 HTTP {r.status_code}: {r.text[:200]}")
        data = r.json()
        models = [m.get("id") for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
        return sorted(models)


async def generate_character_portrait(char_id: str) -> CharacterProfile:
    """1-click generate a photorealistic portrait for a character and lock it into the Character Library."""
    char = get_character(char_id)
    if not char:
        raise ValueError("角色不存在")
    settings = load_settings()
    out_path = CHARACTERS_DIR / f"{char_id}.png"
    # Use the character's editable portrait prompt directly (auto-append white-bg constraint only if user omitted it)
    base_desc = (char.appearance_zh or char.name).strip()
    if "纯白" in base_desc or "白底" in base_desc:
        prompt = base_desc
    else:
        prompt = (
            f"标准角色定妆参考图，纯白色无缝棚拍背景（#FFFFFF纯白底，无任何墙面、地面杂物或多余阴影），"
            f"画面中央仅有唯一一只主体：{base_desc}。"
            f"自然正面端坐全身照，平视镜头，无多余动作，爪子空空如也严禁拿任何道具、食物或饰品。"
            f"均匀柔和棚拍白光，超写实真猫摄影毛发细节，无文字无水印，9:16竖屏。"
        )
    if settings.image_provider == "openai_relay" and settings.relay_api_key.strip():
        await _generate_openai_relay_image(prompt, [], out_path)
    elif settings.dashscope_api_key.strip():
        # Fallback to DashScope T2I if relay key not yet filled
        fake_shot = Shot(
            shot_id=0, act=1, act_name="定妆", title=char.name, visual_action=prompt,
            image_prompt_zh=prompt, image_prompt_en=char.appearance_en,
            video_prompt_zh="", video_prompt_en="",
        )
        img_p, _ = await _generate_dashscope_visual(
            fake_shot, CHARACTERS_DIR, settings.dashscope_api_key.strip(),
            settings.dashscope_t2i_model, "",
        )
        if img_p and img_p.exists():
            out_path.write_bytes(img_p.read_bytes())
            img_p.unlink(missing_ok=True)
    else:
        raise ValueError("请先在「接口配置」填写中转站或通义万相的生图 API Key")

    updated = set_character_reference_image(char_id, out_path)
    if not updated:
        raise RuntimeError("保存角色参考图失败")
    return updated


async def generate_shot_image_only(
    shot: Shot,
    project: VideoProject,
    project_dir: Path,
    force_regenerate: bool = False,
) -> None:
    """
    Stage 1 (Image-First): Generate ONLY the 9:16 first-frame keyframe image.
    Automatically attaches matching Character Library reference photos when using OpenAI Relay!
    """
    settings = load_settings()
    media_dir = project_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    # Keep user-uploaded real image unless forced
    if not force_regenerate and shot.image_path and Path(shot.image_path).exists():
        if "_custom" in Path(shot.image_path).name or "_keyframe" in Path(shot.image_path).name:
            shot.status = "ready"
            return

    shot.status = "generating"
    shot.error_message = None
    try:
        provider = settings.image_provider

        if provider == "openai_relay" and settings.relay_api_key.strip():
            ref_chars = resolve_shot_character_refs(shot) if settings.use_character_refs else []
            out_p = media_dir / f"shot_{shot.shot_id:02d}_keyframe.png"
            await _generate_openai_relay_image(shot.image_prompt_zh, ref_chars, out_p)
            shot.image_path = str(out_p)
            shot.status = "ready"
            return

        if provider == "dashscope_wanx" and settings.dashscope_api_key.strip():
            img_p, _ = await _generate_dashscope_visual(
                shot, project_dir, settings.dashscope_api_key.strip(),
                settings.dashscope_t2i_model, "",  # empty i2v_model => T2I ONLY!
            )
            if img_p:
                shot.image_path = str(img_p)
                shot.status = "ready"
                return

        if provider == "siliconflow_image" and settings.siliconflow_api_key.strip():
            img_p = await _generate_siliconflow_image(
                shot, project_dir, settings.siliconflow_api_key.strip(),
                settings.siliconflow_image_model,
            )
            shot.image_path = str(img_p)
            shot.status = "ready"
            return

        if provider == "custom_webhook" and settings.custom_webhook_url.strip():
            async with httpx.AsyncClient(timeout=120.0) as client:
                r = await client.post(
                    settings.custom_webhook_url.strip(),
                    json={"stage": "image", "project_id": project.project_id, "dish": project.dish, "shot": shot.model_dump()},
                )
                r.raise_for_status()
                res = r.json()
                if res.get("image_url"):
                    ip = media_dir / f"shot_{shot.shot_id:02d}_keyframe.png"
                    ip.write_bytes((await client.get(res["image_url"])).content)
                    shot.image_path = str(ip)
                    shot.status = "ready"
                    return

        card_path = media_dir / f"shot_{shot.shot_id:02d}_card.jpg"
        await asyncio.to_thread(render_storyboard_card, shot, project, card_path)
        shot.image_path = str(card_path)
        shot.status = "ready"
    except Exception as exc:
        # Module 5 safety: NEVER overwrite an existing real keyframe (_keyframe / _custom) with a fallback text card!
        existing_real = (
            shot.image_path
            and Path(shot.image_path).exists()
            and ("_keyframe" in Path(shot.image_path).name or "_custom" in Path(shot.image_path).name)
        )
        if existing_real:
            shot.error_message = f"重画失败（已保留原首帧真图）：{exc}"
            shot.status = "ready"
        else:
            card_path = media_dir / f"shot_{shot.shot_id:02d}_card.jpg"
            await asyncio.to_thread(render_storyboard_card, shot, project, card_path)
            shot.image_path = str(card_path)
            shot.error_message = f"生图回退为分镜卡：{exc}"
            shot.status = "failed"


async def generate_shot_video_from_image(
    shot: Shot,
    project: VideoProject,
    project_dir: Path,
    force_regenerate: bool = False,
) -> None:
    """
    Stage 2 (I2V / R2V / HappyWan): Convert a confirmed keyframe (or character portraits)
    into a 5-45s AI video clip using settings.video_provider.
    Respects low_cost_hybrid_mode unless force_regenerate=True (single-shot regen).
    """
    settings = load_settings()
    if not force_regenerate and shot.video_path and Path(shot.video_path).exists():
        shot.status = "ready"
        return

    if not force_regenerate and settings.low_cost_hybrid_mode and not shot.use_ai_video:
        shot.status = "ready"
        return

    img_path = Path(shot.image_path) if shot.image_path and Path(shot.image_path).exists() else None
    shot.status = "generating"
    shot.error_message = None

    try:
        provider = settings.video_provider
        if provider == "volc_seedance" and settings.seedance_api_key.strip():
            vid_p = await _seedance_i2v_from_local_image(
                shot, img_path, project_dir,
                settings.seedance_base_url.strip(),
                settings.seedance_api_key.strip(),
                settings.seedance_model.strip(),
                settings.seedance_resolution,
                settings.seedance_generate_audio,
                settings.use_character_refs,
            )
            if vid_p:
                shot.video_path = str(vid_p)
            shot.status = "ready"
            return

        if provider == "dashscope_happywan" and settings.dashscope_api_key.strip():
            vid_p = await _dashscope_happywan_video(
                shot,
                project_dir,
                settings.dashscope_api_key.strip(),
                model=settings.happywan_model,
                resolution=settings.happywan_resolution,
                base_url=settings.dashscope_base_url,
                use_character_refs=settings.use_character_refs,
            )
            if vid_p:
                shot.video_path = str(vid_p)
            shot.status = "ready"
            return

        if provider == "dashscope_wanx" and settings.dashscope_api_key.strip():
            is_r2v = "r2v" in (settings.dashscope_i2v_model or "").lower()
            if img_path or is_r2v:
                vid_p = await _dashscope_i2v_from_local_image(
                    shot,
                    img_path,
                    project_dir,
                    settings.dashscope_api_key.strip(),
                    settings.dashscope_i2v_model,
                    base_url=settings.dashscope_base_url,
                    resolution=settings.dashscope_resolution,
                    audio=settings.dashscope_audio,
                    use_character_refs=settings.use_character_refs,
                )
            else:
                _, vid_p = await _generate_dashscope_visual(
                    shot, project_dir, settings.dashscope_api_key.strip(),
                    settings.dashscope_t2i_model, settings.dashscope_i2v_model,
                )
            if vid_p:
                shot.video_path = str(vid_p)
            shot.status = "ready"
            return

        if provider == "kling_api" and settings.kling_access_key.strip() and settings.kling_secret_key.strip():
            if img_path:
                vid_p = await _kling_i2v_from_local_image(
                    shot, img_path, project_dir,
                    settings.kling_access_key.strip(), settings.kling_secret_key.strip(), settings.kling_base_url,
                )
            else:
                vid_p = await _generate_kling_video(
                    shot, project_dir,
                    settings.kling_access_key.strip(), settings.kling_secret_key.strip(), settings.kling_base_url,
                )
            if vid_p:
                shot.video_path = str(vid_p)
            shot.status = "ready"
            return

        if provider == "custom_webhook" and settings.custom_webhook_url.strip():
            async with httpx.AsyncClient(timeout=180.0) as client:
                r = await client.post(
                    settings.custom_webhook_url.strip(),
                    json={
                        "stage": "video",
                        "project_id": project.project_id,
                        "dish": project.dish,
                        "image_path": str(img_path) if img_path else None,
                        "shot": shot.model_dump(),
                    },
                )
                r.raise_for_status()
                res = r.json()
                if res.get("video_url"):
                    vp = project_dir / "media" / f"shot_{shot.shot_id:02d}_i2v.mp4"
                    vp.write_bytes((await client.get(res["video_url"])).content)
                    shot.video_path = str(vp)
            shot.status = "ready"
            return

        shot.error_message = "当前视频引擎未配置有效 Key（或为仅手动导入），请在接口配置填写 Key 或手动上传视频"
        shot.status = "failed"
    except Exception as exc:
        shot.error_message = f"图生视频失败（已保留原有素材）：{exc}"
        shot.status = "failed"


async def generate_shot_visual(
    shot: Shot,
    project: VideoProject,
    project_dir: Path,
    force_regenerate: bool = False,
) -> None:
    """
    Produce visual asset (image and/or video) for a single shot.
    Preserves user-uploaded clips unless force_regenerate=True.
    """
    settings = load_settings()
    media_dir = project_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)

    # Preserve custom uploaded media if present and not forced
    if not force_regenerate:
        if shot.video_path and Path(shot.video_path).exists():
            shot.status = "ready"
            return
        if shot.image_path and Path(shot.image_path).exists() and settings.visual_provider == "preview_animatic":
            shot.status = "ready"
            return

    shot.status = "generating"
    shot.error_message = None

    try:
        provider = settings.visual_provider
        if provider == "dashscope_wanx" and settings.dashscope_api_key.strip():
            # In low-cost hybrid mode, non-key shots skip expensive I2V and use cheap T2I + FFmpeg Ken Burns
            i2v_model = settings.dashscope_i2v_model if (not settings.low_cost_hybrid_mode or shot.use_ai_video) else ""
            img_p, vid_p = await _generate_dashscope_visual(
                shot, project_dir, settings.dashscope_api_key.strip(),
                settings.dashscope_t2i_model, i2v_model,
            )
            if img_p:
                shot.image_path = str(img_p)
            if vid_p:
                shot.video_path = str(vid_p)
            shot.status = "ready"
            return

        if provider == "siliconflow_image" and settings.siliconflow_api_key.strip():
            img_p = await _generate_siliconflow_image(
                shot, project_dir, settings.siliconflow_api_key.strip(),
                settings.siliconflow_image_model,
            )
            shot.image_path = str(img_p)
            shot.status = "ready"
            return

        if provider == "kling_api" and settings.kling_access_key.strip() and settings.kling_secret_key.strip():
            vid_p = await _generate_kling_video(
                shot, project_dir, settings.kling_access_key.strip(),
                settings.kling_secret_key.strip(), settings.kling_base_url,
            )
            if vid_p:
                shot.video_path = str(vid_p)
                shot.status = "ready"
                return

        if provider == "custom_webhook" and settings.custom_webhook_url.strip():
            async with httpx.AsyncClient(timeout=120.0) as client:
                r = await client.post(
                    settings.custom_webhook_url.strip(),
                    json={
                        "project_id": project.project_id,
                        "dish": project.dish,
                        "shot": shot.model_dump(),
                    },
                )
                r.raise_for_status()
                res = r.json()
                if res.get("video_url"):
                    vp = media_dir / f"shot_{shot.shot_id:02d}_webhook.mp4"
                    vp.write_bytes((await client.get(res["video_url"])).content)
                    shot.video_path = str(vp)
                    shot.status = "ready"
                    return
                if res.get("image_url"):
                    ip = media_dir / f"shot_{shot.shot_id:02d}_webhook.png"
                    ip.write_bytes((await client.get(res["image_url"])).content)
                    shot.image_path = str(ip)
                    shot.status = "ready"
                    return

        # Default / Fallback: fast studio storyboard card
        card_path = media_dir / f"shot_{shot.shot_id:02d}_card.jpg"
        await asyncio.to_thread(render_storyboard_card, shot, project, card_path)
        shot.image_path = str(card_path)
        shot.status = "ready"
    except Exception as exc:
        # Always fall back to storyboard card so batch pipelines never brick completely
        card_path = media_dir / f"shot_{shot.shot_id:02d}_card.jpg"
        await asyncio.to_thread(render_storyboard_card, shot, project, card_path)
        shot.image_path = str(card_path)
        shot.error_message = f"云端生成回退为分镜卡：{exc}"
        shot.status = "ready"
