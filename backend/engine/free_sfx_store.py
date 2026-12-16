from __future__ import annotations

import asyncio
import csv
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

import httpx

from backend.config import ASSETS_DIR, BGM_DIR, ROOT_DIR, SFX_DIR
from backend.engine.sfx_library import (
    BGM_CATALOG,
    SFX_CATALOG,
    mark_audio_real,
    register_custom_sfx,
    resolve_bgm_path,
    resolve_sfx_path,
)

FREE_SFX_REPO = "Robj1925/free-sfx-library"
FREE_SFX_CATALOG_CSV = ROOT_DIR / "backend" / "data" / "free_sfx_catalog.csv"
FREE_SFX_PREVIEW_CACHE = ASSETS_DIR / "_free_sfx_preview_cache"

RAW_MIRRORS = (
    f"https://raw.githubusercontent.com/{FREE_SFX_REPO}/main",
    f"https://cdn.jsdelivr.net/gh/{FREE_SFX_REPO}@main",
)

# Verified curated CC0 1.0 real audio mappings from Robj1925/free-sfx-library (7,863 sounds)
CURATED_FREE_SFX_MAP: Dict[str, str] = {
    "firecracker_boom": "sounds/plinkfx/explosion/firework-1.wav",
    "explosion_smoke": "sounds/soundkit/sfx/explosive-impact-whoosh.wav",
    "slap_hit": "sounds/plinkfx/hit/slap-1.wav",
    "heavy_bonk": "sounds/plinkfx/hit/bonk-1.wav",
    "bonk_hit": "sounds/plinkfx/hit/bonk-2.wav",
    "crash_splash": "sounds/plinkfx/nature/dive-splash-1.wav",
    "crash_thud": "sounds/plinkfx/world/thud-1.wav",
    "heavy_thud": "sounds/plinkfx/world/thud-2.wav",
    "kick_thud": "sounds/plinkfx/hit/kick-1.wav",
    "plate_crash": "sounds/plinkfx/world/crate-break-1.wav",
    "evil_laugh": "sounds/sound-cc0/wahaha.wav",
    "aiyounima_laugh": "sounds/lavender-cc0-sounds/BB_Retail Therapy Sample Pack/Laughing on Company Time.wav",
    "whistle_up": "sounds/sfx-kit/bounce-spin-zoom/move-spring.wav",
    "whistle_fall": "sounds/plinkfx/jump/fall-whistle-1.wav",
    "boing_fail": "sounds/plinkfx/jump/spring-1.wav",
    "sax_awkward": "sounds/soundkit/sfx/fail-party-horn-wah-wah.wav",
    "fart_flame": "sounds/lavender-cc0-sounds/BB_2HTC Samples Vol 4/Weird/2022-09-28 Two Prayers to the Wind Goddess - Farts.wav",
    "whoosh": "sounds/soundkit/sfx/bamboo-swoosh-3.wav",
    "cheer_clap": "sounds/sfx-kit/celebration/celebration-applause-big.wav",
    "cartoon_dizzy": "sounds/soundkit/sfx/cartoon-wink-sparkle.wav",
    "sneaky_tip": "sounds/plinkfx/footstep/step-wood-1.wav",
    "cat_scream": "sounds/plinkfx/creature/cat-meow-1.wav",
    "cat_hiss_angry": "sounds/lavender-cc0-sounds/MMRetroArcadeSoundsPack1_0_5/Misc/wav/Hiss1.wav",
    "cat_fight_scream": "sounds/lavender-cc0-sounds/80-CC0-creature-SFX/scream_01.ogg",
    "cat_meow_sad": "sounds/plinkfx/creature/cat-meow-2.wav",
    "dog_bark_chase": "sounds/plinkfx/creature/dog-bark-1.wav",
    "knife_chop": "sounds/lavender-cc0-sounds/Micro Pack - Kitchen Knives/Big Knife - Scrape 1.wav",
    "wok_clank": "sounds/lavender-cc0-sounds/kenney_rpgaudio/Audio/metalPot1.ogg",
    "wooden_lid_thud": "sounds/sfx-kit/foley/foley-wood-touch.wav",
    "water_splash": "sounds/sfx-kit/everyday-props/props-splash.wav",
    "water_rinse": "sounds/plinkfx/farm/watering-can-1.wav",
    "scoop_sand": "sounds/plinkfx/footstep/step-sand-1.wav",
    "fire_whoosh": "sounds/plinkfx/shoot/flamethrower-1.wav",
    "clink_bowls": "sounds/lavender-cc0-sounds/BB_Retail Therapy Sample Pack/Ceramic Bowl 1.wav",
    "crunch_eat": "sounds/lavender-cc0-sounds/LQ_interface/Crunch.flac",
    "fuse_burn": "sounds/plinkfx/explosion/bomb-fuse-1.wav",
    "engine_rev": "sounds/plinkfx/vehicle/engine-rev-1.wav",
    "tire_screech": "sounds/plinkfx/vehicle/tire-screech-1.wav",
    "chain_snap": "sounds/plinkfx/horror/chains-rattle-1.wav",
    "epic_drums": "sounds/soundkit/sfx/snare-drumroll.wav",
    "soup_bubble": "sounds/sfx-kit/pops/pop-large-bubble.wav",
}

CURATED_FREE_BGM_MAP: Dict[str, str] = {
    "comedy": "sounds/soundkit/music-beds/happy-adventure.mp3",
    "asmr_cook": "sounds/soundkit/music-beds/peaceful-days.mp3",
    "chase": "sounds/soundkit/music-beds/power-of-the-beat.mp3",
    "awkward": "sounds/soundkit/music-beds/where-was-i.mp3",
    "dramatic_cry": "sounds/soundkit/music-beds/emotional-piano.mp3",
    "fashion_runway": "sounds/soundkit/music-beds/techno-drive.mp3",
}

# Chinese -> English keyword expansion so users can search 7,863 CC0 sounds in Chinese naturally
ZH_TO_EN_KEYWORDS: Dict[str, List[str]] = {
    "猫": ["cat", "meow", "hiss", "purr"],
    "惨叫": ["scream", "meow", "creature"],
    "哈气": ["hiss"],
    "狗": ["dog", "bark"],
    "鸟": ["bird", "chirp"],
    "耳光": ["slap", "hit", "punch"],
    "拖鞋": ["slap", "hit"],
    "敲": ["bonk", "knock", "wood"],
    "撞": ["bonk", "thud", "impact", "crash"],
    "摔": ["thud", "break", "crash"],
    "踢": ["kick", "hit"],
    "盘": ["ceramic", "glass", "break"],
    "碗": ["ceramic", "bowl", "glass", "clink"],
    "碰杯": ["clink", "glass", "ceramic"],
    "锅": ["pot", "metal", "kitchen"],
    "刀": ["knife", "chop", "axe"],
    "切菜": ["knife", "chop"],
    "炒菜": ["pot", "metal", "flame", "fire"],
    "火": ["fire", "flame", "firework", "fuse"],
    "鞭炮": ["firework", "explosion", "boom"],
    "爆炸": ["explosion", "boom", "impact"],
    "水": ["water", "splash", "drip", "watering"],
    "泼水": ["splash", "water"],
    "气泡": ["bubble", "pop"],
    "冒泡": ["bubble", "pop"],
    "笑": ["laugh", "wahaha"],
    "口哨": ["whistle"],
    "弹簧": ["spring", "bounce"],
    "萨克斯": ["wah", "horn", "fail"],
    "尴尬": ["wah", "fail", "horn", "buzzer"],
    "社死": ["wah", "fail", "horn"],
    "转场": ["whoosh", "swoosh", "riser"],
    "呼啸": ["whoosh", "swoosh", "wind"],
    "鼓掌": ["applause", "clap"],
    "击掌": ["clap", "applause"],
    "脚步": ["footstep", "step"],
    "木": ["wood", "knock", "crate"],
    "门": ["door"],
    "铃": ["bell", "ding", "chime"],
    "铁链": ["chain", "metal"],
    "刹车": ["tire", "screech"],
    "车": ["engine", "vehicle", "horn", "tire"],
    "放屁": ["fart"],
    "喷火": ["flamethrower", "flame", "fart"],
    "鼓": ["drum", "snare", "kick"],
    "背景": ["music-beds", "ambience", "pad"],
    "音乐": ["music-beds", "piano", "adventure", "peaceful"],
    "环境": ["ambience", "nature", "wind", "rain"],
    "风": ["wind", "whoosh"],
    "雨": ["rain", "water"],
    "搞笑": ["cartoon", "wah", "spring", "pop", "laugh", "bonk", "slap"],
    "沙": ["sand"],
    "吃": ["crunch", "bite"],
    "咬": ["bite", "crunch"],
    "引信": ["fuse"],
    "提示": ["notification", "ui", "pop", "ding"],
}

_CATALOG_CACHE: Optional[List[Dict[str, Any]]] = None
_CATALOG_BY_PATH: Dict[str, Dict[str, Any]] = {}


def _detect_system_proxy() -> Optional[str]:
    """Detect active HTTP proxy from environment or Windows Internet Settings so GitHub downloads work seamlessly."""
    for env_k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY"):
        val = (os.environ.get(env_k) or "").strip()
        if val:
            return val
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings",
            ) as key:
                enabled, _ = winreg.QueryValueEx(key, "ProxyEnable")
                if enabled:
                    srv, _ = winreg.QueryValueEx(key, "ProxyServer")
                    srv_str = str(srv).strip()
                    if srv_str:
                        if "=" in srv_str:
                            # Format like "http=127.0.0.1:7890;https=127.0.0.1:7890"
                            for part in srv_str.split(";"):
                                if part.lower().startswith("https=") or part.lower().startswith("http="):
                                    srv_str = part.split("=", 1)[1].strip()
                                    break
                        return srv_str if "://" in srv_str else f"http://{srv_str}"
        except Exception:
            pass
    return None


def _make_async_client(timeout: float = 45.0) -> httpx.AsyncClient:
    proxy = _detect_system_proxy()
    kwargs: Dict[str, Any] = {"timeout": timeout, "follow_redirects": True}
    if proxy:
        kwargs["proxy"] = proxy
    return httpx.AsyncClient(**kwargs)


def load_free_sfx_catalog() -> List[Dict[str, Any]]:
    """Load and cache all 7,863 CC0 sound entries from backend/data/free_sfx_catalog.csv."""
    global _CATALOG_CACHE, _CATALOG_BY_PATH
    if _CATALOG_CACHE is not None:
        return _CATALOG_CACHE

    rows: List[Dict[str, Any]] = []
    by_path: Dict[str, Dict[str, Any]] = {}
    if not FREE_SFX_CATALOG_CSV.exists():
        _CATALOG_CACHE = []
        _CATALOG_BY_PATH = {}
        return []

    with FREE_SFX_CATALOG_CSV.open("r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            p = (row.get("path") or "").strip()
            if not p:
                continue
            try:
                dur = round(float(row.get("duration_s") or 0.0), 2)
            except ValueError:
                dur = 0.0
            fname = Path(p).name
            stem = Path(p).stem
            src = (row.get("source") or "").strip()
            cat = (row.get("category") or "").strip()
            fmt = (row.get("format") or Path(p).suffix.lstrip(".")).strip().lower()
            item = {
                "path": p,
                "name": stem,
                "filename": fname,
                "source": src,
                "category": cat,
                "duration_s": dur,
                "format": fmt,
                "search_blob": f"{p} {src} {cat} {stem}".lower(),
            }
            rows.append(item)
            by_path[p] = item

    _CATALOG_CACHE = rows
    _CATALOG_BY_PATH = by_path
    return rows


def get_free_sfx_meta() -> Dict[str, Any]:
    rows = load_free_sfx_catalog()
    sources: Dict[str, int] = {}
    cats: Dict[str, int] = {}
    for r in rows:
        sources[r["source"]] = sources.get(r["source"], 0) + 1
        cats[r["category"]] = cats.get(r["category"], 0) + 1
    top_sources = sorted(sources.items(), key=lambda x: -x[1])
    top_cats = sorted(cats.items(), key=lambda x: -x[1])[:35]

    valid_curated_sfx = {k: v for k, v in CURATED_FREE_SFX_MAP.items() if v in _CATALOG_BY_PATH}
    valid_curated_bgm = {k: v for k, v in CURATED_FREE_BGM_MAP.items() if v in _CATALOG_BY_PATH}
    return {
        "repo": f"https://github.com/{FREE_SFX_REPO}",
        "license": "CC0 1.0 / Public Domain / Unlicense（商用免费免署名）",
        "total_sounds": len(rows),
        "sources": [{"name": k, "count": v} for k, v in top_sources],
        "categories": [{"name": k, "count": v} for k, v in top_cats],
        "curated_sfx_count": len(valid_curated_sfx),
        "curated_bgm_count": len(valid_curated_bgm),
    }


def _expand_query_tokens(query: str) -> List[str]:
    q = (query or "").strip()
    if not q:
        return []
    tokens: List[str] = []
    # 1. If query matches a preset SFX tag, inject its curated keywords + English prompt keywords
    low = q.lower()
    if low in SFX_CATALOG:
        if low in CURATED_FREE_SFX_MAP:
            tokens.extend(re.findall(r"[a-z0-9]+", Path(CURATED_FREE_SFX_MAP[low]).stem.lower()))
        q = f"{q} {SFX_CATALOG[low].get('name', '')}"

    # 2. Expand Chinese terms -> English catalog terms
    for zh, en_list in ZH_TO_EN_KEYWORDS.items():
        if zh in q:
            tokens.extend(en_list)

    # 3. Extract raw ASCII words (excluding short stopwords)
    raw_words = re.findall(r"[a-zA-Z0-9\-]+", q.lower())
    for w in raw_words:
        if len(w) >= 2 and w not in ("sfx", "the", "and", "for", "with", "sound"):
            tokens.append(w)

    return list(dict.fromkeys(tokens))


def search_free_sfx(
    query: str = "",
    source: str = "",
    category: str = "",
    max_dur: float = 0.0,
    limit: int = 40,
    offset: int = 0,
    dedupe_ogg: bool = True,
) -> Dict[str, Any]:
    """Fast bilingual search across all 7,863 CC0 sounds in Robj1925/free-sfx-library."""
    rows = load_free_sfx_catalog()
    tokens = _expand_query_tokens(query)
    q_low = (query or "").strip().lower()
    src_f = (source or "").strip().lower()
    cat_f = (category or "").strip().lower()

    # Check if query directly matches a curated preset tag to boost the curated pick to #1
    curated_boost_path = CURATED_FREE_SFX_MAP.get(q_low) or CURATED_FREE_BGM_MAP.get(q_low) or ""

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for r in rows:
        if dedupe_ogg and r["source"] == "plinkfx" and r["path"].endswith(".ogg"):
            continue
        if src_f and r["source"].lower() != src_f:
            continue
        if cat_f and r["category"].lower() != cat_f:
            continue
        if max_dur > 0 and r["duration_s"] > max_dur:
            continue

        if not tokens and q_low:
            if q_low not in r["search_blob"]:
                continue
            score = 10.0
        elif tokens:
            blob = r["search_blob"]
            fname_low = r["name"].lower()
            score = 0.0
            for tok in tokens:
                if tok in fname_low:
                    score += 6.0
                elif tok in blob:
                    score += 2.5
            if score <= 0:
                continue
            # Prefer clean video-editing packs (sfx-kit, soundkit, plinkfx, sound-cc0, jinglescript)
            if r["source"] in ("sfx-kit", "soundkit", "sound-cc0", "jinglescript-sfx", "cc0-motion"):
                score += 1.8
            elif r["source"] == "plinkfx":
                score += 1.0
            if curated_boost_path and r["path"] == curated_boost_path:
                score += 50.0
        else:
            # No query: showcase top video-editing packs & music beds first
            priority_src = {
                "soundkit": 5.0,
                "sfx-kit": 4.5,
                "sound-cc0": 4.0,
                "jinglescript-sfx": 3.8,
                "cc0-motion": 3.5,
                "plinkfx": 3.0,
                "barty-motion-graphics": 2.5,
            }
            score = priority_src.get(r["source"], 1.0)

        scored.append((score, r))

    scored.sort(key=lambda x: (-x[0], x[1]["duration_s"], x[1]["path"]))
    total = len(scored)
    page = scored[offset : offset + max(1, min(100, limit))]
    items = [
        {
            "path": r["path"],
            "name": r["name"],
            "filename": r["filename"],
            "source": r["source"],
            "category": r["category"],
            "duration_s": r["duration_s"],
            "format": r["format"],
            "stream_url": f"/api/free-sfx/stream?path={quote(r['path'], safe='')}",
        }
        for _, r in page
    ]
    return {"total": total, "items": items, "expanded_tokens": tokens}


def _build_remote_urls(rel_path: str) -> List[str]:
    clean = rel_path.lstrip("/")
    quoted = quote(clean, safe="/")
    return [f"{mirror}/{quoted}" for mirror in RAW_MIRRORS]


async def fetch_free_sfx_bytes(rel_path: str) -> bytes:
    """Download raw audio bytes for a catalog entry (with local preview cache + multi-mirror fallback)."""
    load_free_sfx_catalog()
    if rel_path not in _CATALOG_BY_PATH:
        raise ValueError(f"音效路径不在 CC0 开源目录中: {rel_path}")

    FREE_SFX_PREVIEW_CACHE.mkdir(parents=True, exist_ok=True)
    safe_key = re.sub(r"[^a-zA-Z0-9._\-]+", "_", rel_path)
    cache_file = FREE_SFX_PREVIEW_CACHE / safe_key
    if cache_file.exists() and cache_file.stat().st_size > 100:
        return cache_file.read_bytes()

    last_err = ""
    async with _make_async_client(timeout=45.0) as client:
        for url in _build_remote_urls(rel_path):
            try:
                r = await client.get(url)
                if r.status_code == 200 and len(r.content) > 100:
                    cache_file.write_bytes(r.content)
                    return r.content
                last_err = f"HTTP {r.status_code} ({url})"
            except Exception as exc:
                last_err = f"{exc} ({url})"
    raise RuntimeError(f"从 CC0 开源音效库下载失败（请检查网络/代理）：{last_err}")


def _transcode_audio_to_mp3(raw_bytes: bytes, src_suffix: str, dst_mp3: Path) -> Path:
    dst_mp3.parent.mkdir(parents=True, exist_ok=True)
    if src_suffix.lower() == ".mp3":
        dst_mp3.write_bytes(raw_bytes)
        return dst_mp3
    with tempfile.NamedTemporaryFile(suffix=src_suffix or ".wav", delete=False) as tf:
        tmp_in = Path(tf.name)
        tmp_in.write_bytes(raw_bytes)
    try:
        proc = subprocess.run(
            [
                "ffmpeg", "-y",
                "-i", str(tmp_in),
                "-vn",
                "-ar", "48000", "-ac", "2",
                "-c:a", "libmp3lame", "-b:a", "192k",
                str(dst_mp3),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
        )
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg 音频转码失败: {proc.stderr[-300:]}")
        return dst_mp3
    finally:
        tmp_in.unlink(missing_ok=True)


async def import_free_sfx_to_library(
    rel_path: str,
    kind: str = "sfx",
    target_tag: str = "",
    custom_name: str = "",
    role: str = "spot",
) -> Dict[str, Any]:
    """
    Download ONE sound from Robj1925/free-sfx-library, convert to clean 48kHz MP3,
    and permanently store it in assets/sfx/ or assets/bgm/ so it works 100% offline forever!
    """
    load_free_sfx_catalog()
    entry = _CATALOG_BY_PATH.get(rel_path)
    if not entry:
        raise ValueError(f"未知的 CC0 音效路径: {rel_path}")

    raw_bytes = await fetch_free_sfx_bytes(rel_path)
    src_ext = Path(rel_path).suffix or ".wav"

    if kind == "bgm":
        mood = (target_tag or "comedy").strip()
        if mood not in BGM_CATALOG:
            raise ValueError(f"未知 BGM 情绪档位: {mood}")
        dest = BGM_DIR / f"{mood}.mp3"
        for old_ext in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
            old = BGM_DIR / f"{mood}{old_ext}"
            if old != dest and old.exists():
                old.unlink(missing_ok=True)
        await asyncio.to_thread(_transcode_audio_to_mp3, raw_bytes, src_ext, dest)
        mark_audio_real("bgm", mood, source="free_sfx_cc0")
        return {
            "kind": "bgm",
            "tag": mood,
            "name": BGM_CATALOG[mood]["name"],
            "filename": dest.name,
            "url": f"/assets/bgm/{dest.name}",
            "source_path": rel_path,
        }

    # SFX import: either bind to a preset/custom tag OR create a new custom SFX entry
    tag = (target_tag or "").strip()
    display_name = (custom_name or "").strip() or entry["name"]
    inferred_role = role if role in ("spot", "ambient") else ("ambient" if entry["duration_s"] >= 3.5 else "spot")

    if tag:
        if tag not in SFX_CATALOG:
            tag = register_custom_sfx(name=display_name, role=inferred_role, desc=f"CC0开源库：{entry['name']}", tag=tag)
        else:
            display_name = SFX_CATALOG[tag]["name"]
    else:
        tag = register_custom_sfx(name=display_name, role=inferred_role, desc=f"CC0开源库：{rel_path}")

    dest = SFX_DIR / f"{tag}.mp3"
    for old_ext in (".mp3", ".wav", ".m4a", ".ogg", ".flac"):
        old = SFX_DIR / f"{tag}{old_ext}"
        if old != dest and old.exists():
            old.unlink(missing_ok=True)
    await asyncio.to_thread(_transcode_audio_to_mp3, raw_bytes, src_ext, dest)
    mark_audio_real("sfx", tag, source="free_sfx_cc0")
    return {
        "kind": "sfx",
        "tag": tag,
        "name": display_name,
        "filename": dest.name,
        "url": f"/assets/sfx/{dest.name}",
        "source_path": rel_path,
    }


def find_best_free_sfx_for_tag(tag: str, name_hint: str = "") -> Optional[str]:
    """Return the best verified CC0 path in free_sfx_catalog.csv for a missing SFX tag, or None."""
    load_free_sfx_catalog()
    if tag in CURATED_FREE_SFX_MAP and CURATED_FREE_SFX_MAP[tag] in _CATALOG_BY_PATH:
        return CURATED_FREE_SFX_MAP[tag]
    q = f"{tag} {name_hint}".strip()
    res = search_free_sfx(query=q, max_dur=8.0, limit=5)
    if res["items"]:
        return str(res["items"][0]["path"])
    return None


async def install_curated_starter_pack(include_bgm: bool = True, only_missing: bool = True) -> Dict[str, Any]:
    """
    One-click download & cache the curated CC0 starter pack (~40 real SFX + 6 real MP3 BGMs)
    from Robj1925/free-sfx-library into local assets/sfx & assets/bgm for permanent offline reuse!
    """
    load_free_sfx_catalog()
    tasks: List[Tuple[str, str, str]] = []
    for tag, rel_path in CURATED_FREE_SFX_MAP.items():
        if rel_path not in _CATALOG_BY_PATH:
            continue
        if only_missing and resolve_sfx_path(tag, allow_builtin_synth=False) is not None:
            continue
        tasks.append(("sfx", tag, rel_path))

    if include_bgm:
        for mood, rel_path in CURATED_FREE_BGM_MAP.items():
            if rel_path not in _CATALOG_BY_PATH:
                continue
            if only_missing and resolve_bgm_path(mood, allow_builtin_synth=False) is not None:
                continue
            tasks.append(("bgm", mood, rel_path))

    if not tasks:
        return {"ok": True, "installed_sfx": 0, "installed_bgm": 0, "failed": [], "message": "精选 CC0 音效与 BGM 已全部就绪，无需重复下载"}

    sem = asyncio.Semaphore(4)
    ok_sfx: List[str] = []
    ok_bgm: List[str] = []
    failed: List[str] = []

    async def _one(kind: str, tag: str, rel_path: str) -> None:
        async with sem:
            try:
                await import_free_sfx_to_library(rel_path=rel_path, kind=kind, target_tag=tag)
                if kind == "bgm":
                    ok_bgm.append(tag)
                else:
                    ok_sfx.append(tag)
            except Exception as exc:
                failed.append(f"{tag}: {exc}")

    await asyncio.gather(*[_one(k, t, p) for k, t, p in tasks])
    return {
        "ok": True,
        "installed_sfx": len(ok_sfx),
        "installed_bgm": len(ok_bgm),
        "sfx_tags": ok_sfx,
        "bgm_moods": ok_bgm,
        "failed": failed[:10],
    }
