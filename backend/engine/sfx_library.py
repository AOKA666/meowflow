from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path
from typing import Dict, List, Optional

from backend.config import BGM_DIR, SFX_DIR

SAMPLE_RATE = 44100

SFX_CATALOG: Dict[str, Dict[str, str]] = {
    # 爆炸/冲击类
    "firecracker_boom": {"name": "鞭炮炸响", "category": "impact", "desc": "开场炸鸡/放炮高能钩子"},
    "explosion_smoke": {"name": "烟雾爆轰", "category": "impact", "desc": "烧厨房/烟雾散开"},
    "slap_hit": {"name": "清脆耳光/甩拖鞋", "category": "comedy", "desc": "银渐层暴走扇胖橘"},
    "heavy_bonk": {"name": "木棍/拐杖闷敲", "category": "comedy", "desc": "打蜜蜂敲晕/撞门框"},
    "bonk_hit": {"name": "滑稽撞头咣当", "category": "comedy", "desc": "胖橘装逼撞头"},
    "crash_splash": {"name": "翻车摔泥沟", "category": "impact", "desc": "电动三轮翻泥水"},
    "crash_thud": {"name": "摔倒重击", "category": "impact", "desc": "三轮漂移摔院子"},
    "heavy_thud": {"name": "高空坠地闷响", "category": "impact", "desc": "胖橘天降砸晕鸡"},
    "kick_thud": {"name": "飞脚踹飞", "category": "comedy", "desc": "银渐层一脚踹飞胖橘"},
    "plate_crash": {"name": "瓷盘摔碎", "category": "impact", "desc": "红烧肉整盘摔地"},
    # 搞笑综艺类
    "evil_laugh": {"name": "魔性鹅笑/偷笑", "category": "comedy", "desc": "抖音高频搞笑笑声踩点"},
    "aiyounima_laugh": {"name": "爆笑起哄笑声", "category": "comedy", "desc": "神反转蹲地炫饭笑声"},
    "whistle_up": {"name": "滑稽升调口哨", "category": "comedy", "desc": "胖橘被抡飞上天"},
    "whistle_fall": {"name": "高空坠落降调哨", "category": "comedy", "desc": "从天而降"},
    "boing_fail": {"name": "弹簧翻车音", "category": "comedy", "desc": "抄网误罩自己人"},
    "sax_awkward": {"name": "社死萨克斯", "category": "comedy", "desc": "倒半罐盐死亡凝视瞬间"},
    "dramatic_cry": {"name": "抱头痛哭嚎啕", "category": "comedy", "desc": "喝猫台抱头痛哭名场面"},
    "fart_flame": {"name": "屁股喷火噗嗤", "category": "comedy", "desc": "吃辣喷火搞笑音"},
    "whoosh": {"name": "挥棒/疾风呼啸", "category": "transition", "desc": "动作转场与挥爪"},
    "cheer_clap": {"name": "击掌欢呼", "category": "comedy", "desc": "逃生成功击掌"},
    "cartoon_dizzy": {"name": "晕眩小鸟转圈", "category": "comedy", "desc": "敲晕瞬间"},
    "awkward_silence": {"name": "乌鸦飞过冷场", "category": "comedy", "desc": "闯祸后空气凝固"},
    "sneaky_tip": {"name": "鬼祟潜行脚步", "category": "comedy", "desc": "偷鸡偷菜前奏"},
    "gag_sound": {"name": "干呕作呕声", "category": "comedy", "desc": "被抹污渍干呕"},
    # 动物叫声类
    "cat_scream": {"name": "猫咪凄厉惨叫", "category": "animal", "desc": "胖橘挨打/被狗追"},
    "cat_hiss_angry": {"name": "暴躁母猫哈气", "category": "animal", "desc": "银渐层黑化暴走"},
    "cat_fight_scream": {"name": "双猫干架乱叫", "category": "animal", "desc": "土堆/泥沟互殴"},
    "cat_meow_sad": {"name": "委屈奶猫呜咽", "category": "animal", "desc": "胖橘受委屈撒娇"},
    "cat_purr_happy": {"name": "满足猫咪呼噜", "category": "animal", "desc": "闻香/干饭满足"},
    "cat_evil_laugh": {"name": "偷鸡得手贱笑", "category": "animal", "desc": "得逞偷笑"},
    "dog_bark_chase": {"name": "大黄狗狂吠追杀", "category": "animal", "desc": "村霸狗追赶"},
    "rooster_crow": {"name": "大公鸡怒鸣", "category": "animal", "desc": "复仇大公鸡进门"},
    "goose_honk": {"name": "村霸大鹅嘎嘎", "category": "animal", "desc": "大鹅围殴两猫"},
    "bee_buzz": {"name": "马蜂嗡嗡盘旋", "category": "animal", "desc": "蜜蜂停头顶名场面"},
    # 田园烹饪 Foley / ASMR 类
    "knife_chop": {"name": "菜刀咚咚切菜", "category": "cooking", "desc": "备菜高频节奏感"},
    "sizzle_cook": {"name": "热油滋滋翻炒", "category": "cooking", "desc": "大铁锅治愈 ASMR"},
    "wok_clank": {"name": "锅铲敲击大铁锅", "category": "cooking", "desc": "猫砂铲翻炒金属音"},
    "pour_liquid": {"name": "倒酒/倒水咕噜", "category": "cooking", "desc": "倒猫台去腥/倒酒进碗"},
    "steam_hiss": {"name": "掀锅盖白烟嘶嘶", "category": "cooking", "desc": "开盖热气暴击"},
    "soup_bubble": {"name": "老汤咕嘟冒泡", "category": "cooking", "desc": "煲汤炖鱼滚沸声"},
    "wooden_lid_thud": {"name": "木锅盖沉重盖上", "category": "cooking", "desc": "盖木盖节奏点"},
    "water_splash": {"name": "泼冷水哗啦", "category": "cooking", "desc": "红盆泼水叫醒"},
    "water_rinse": {"name": "水龙头冲洗哗哗", "category": "cooking", "desc": "洗猫砂铲名场面"},
    "scoop_sand": {"name": "猫砂铲沙沙铲屎", "category": "cooking", "desc": "猫砂盆铺垫彩蛋"},
    "fire_whoosh": {"name": "烈焰轰然喷发", "category": "cooking", "desc": "喷火烧厨房"},
    "fire_crackle": {"name": "柴火噼啪燃烧", "category": "cooking", "desc": "土灶治愈火声"},
    "pour_salt": {"name": "狂倒食盐沙沙声", "category": "cooking", "desc": "倒半罐盐堆雪山"},
    "clink_bowls": {"name": "粗瓷酒碗清脆碰杯", "category": "cooking", "desc": "两猫碰杯喝猫台"},
    "chopsticks_eat": {"name": "筷子扒饭吧唧声", "category": "cooking", "desc": "香香炫饭 ASMR"},
    "crunch_eat": {"name": "咔嚓狂啃辣椒", "category": "cooking", "desc": "偷吃小米辣"},
    "hairdryer_blow": {"name": "吹风机呼呼猛吹", "category": "cooking", "desc": "吹飞葱花"},
    "lighter_click": {"name": "打火机咔哒点火", "category": "cooking", "desc": "点鞭炮前奏"},
    "fuse_burn": {"name": "引信嘶嘶燃烧", "category": "cooking", "desc": "鞭炮倒计时紧张感"},
    "engine_rev": {"name": "农用三轮嗡嗡启动", "category": "cooking", "desc": "乡间飙车"},
    "bike_pedal": {"name": "儿童三轮吱呀狂蹬", "category": "cooking", "desc": "逃命蹬车"},
    "tire_screech": {"name": "急刹漂移尖啸", "category": "cooking", "desc": "院子漂移"},
    "chain_snap": {"name": "铁链咔嚓挣断", "category": "impact", "desc": "大黄狗挣脱链子"},
    "market_ambient": {"name": "农村菜市场人声", "category": "cooking", "desc": "买肉烟火气"},
    "chomp_bite": {"name": "大口咬肉咔嚓", "category": "cooking", "desc": "叼走五花肉"},
    "epic_drums": {"name": "史诗搞笑急鼓", "category": "comedy", "desc": "着火狂奔高潮"},
}

BGM_CATALOG: Dict[str, Dict[str, str]] = {
    "chase": {"name": "紧张追逐急鼓 BGM", "desc": "偷鸡逃命、大黄狗追杀"},
    "comedy": {"name": "轻快沙雕日常 BGM", "desc": "备菜作死、日常互动"},
    "asmr_cook": {"name": "治愈田园轻吉他 BGM", "desc": "柴火土灶烹饪、食欲展示"},
    "awkward": {"name": "社死悬疑萨克斯 BGM", "desc": "倒半罐盐、闯祸对视"},
    "dramatic_cry": {"name": "悲情反转二胡/钢琴 BGM", "desc": "废墟喝猫台抱头痛哭"},
    "fashion_runway": {"name": "时尚T台走秀电音 BGM", "desc": "雨中看走秀优雅干饭"},
}


def _write_wav(path: Path, samples: List[float], sample_rate: int = SAMPLE_RATE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        clamped = [max(-0.95, min(0.95, s)) for s in samples]
        data = struct.pack(f"<{len(clamped)}h", *[int(s * 32767) for s in clamped])
        wf.writeframes(data)


def _synth_sfx_samples(tag: str) -> List[float]:
    rng = random.Random(hash(tag) & 0xFFFFFFFF)
    sr = SAMPLE_RATE

    def env_exp(t: float, decay: float) -> float:
        return math.exp(-t * decay)

    if tag in ("firecracker_boom", "explosion_smoke", "fire_whoosh", "chain_snap"):
        dur = 1.2 if tag != "chain_snap" else 0.55
        n = int(sr * dur)
        out = []
        lp = 0.0
        for i in range(n):
            t = i / sr
            noise = rng.uniform(-1, 1)
            lp = lp * 0.88 + noise * 0.12
            boom = math.sin(2 * math.pi * (95 * math.exp(-t * 4) + 35) * t) * env_exp(t, 3.8)
            crack = noise * env_exp(t, 14.0) * 0.85
            out.append((boom * 0.75 + lp * env_exp(t, 2.5) * 0.8 + crack) * 0.85)
        return out

    if tag in ("slap_hit", "heavy_bonk", "bonk_hit", "kick_thud", "heavy_thud", "crash_thud", "wooden_lid_thud", "plate_crash"):
        dur = 0.45 if tag != "plate_crash" else 0.85
        n = int(sr * dur)
        out = []
        for i in range(n):
            t = i / sr
            if tag == "slap_hit":
                sig = rng.uniform(-1, 1) * env_exp(t, 28) + math.sin(2 * math.pi * 240 * t) * env_exp(t, 35) * 0.5
            elif tag == "plate_crash":
                sig = (
                    rng.uniform(-1, 1) * env_exp(t, 8) * 0.5
                    + math.sin(2 * math.pi * 2400 * t) * env_exp(t, 10) * 0.35
                    + math.sin(2 * math.pi * 3870 * t) * env_exp(t, 12) * 0.3
                    + math.sin(2 * math.pi * 5120 * t) * env_exp(t, 14) * 0.25
                )
            else:
                f = 180 * math.exp(-t * 14) + 55
                sig = math.sin(2 * math.pi * f * t) * env_exp(t, 10) + rng.uniform(-0.3, 0.3) * env_exp(t, 25)
            out.append(sig * 0.9)
        return out

    if tag in ("whistle_up", "whistle_fall", "boing_fail", "cartoon_dizzy"):
        dur = 0.95
        n = int(sr * dur)
        out = []
        phase = 0.0
        for i in range(n):
            t = i / sr
            if tag == "whistle_up":
                f = 420 + 1450 * (t / dur)
            elif tag == "whistle_fall":
                f = 1850 - 1500 * (t / dur)
            elif tag == "boing_fail":
                f = 220 + 180 * math.sin(2 * math.pi * 12 * t) * env_exp(t, 2.2)
            else:
                f = 750 + 260 * math.sin(2 * math.pi * 9 * t)
            phase += 2 * math.pi * f / sr
            amp = math.sin(math.pi * t / dur) ** 0.4 * 0.65
            out.append(math.sin(phase) * amp)
        return out

    if tag in ("sax_awkward", "dramatic_cry"):
        dur = 2.0
        n = int(sr * dur)
        notes = [311.1, 349.2, 392.0, 349.2, 293.7] if tag == "sax_awkward" else [523.2, 493.9, 440.0, 392.0, 349.2]
        out = []
        phase = 0.0
        for i in range(n):
            t = i / sr
            idx = min(len(notes) - 1, int(t / dur * len(notes)))
            f = notes[idx] * (1.0 + 0.025 * math.sin(2 * math.pi * 5.5 * t))
            phase += 2 * math.pi * f / sr
            # Rich harmonic brass/reed timbre
            sig = (math.sin(phase) + 0.45 * math.sin(2 * phase) + 0.25 * math.sin(3 * phase)) * 0.35
            out.append(sig * min(1.0, t * 8) * min(1.0, (dur - t) * 5))
        return out

    if tag in ("knife_chop", "wok_clank", "clink_bowls", "lighter_click", "cheer_clap"):
        dur = 1.4 if tag in ("knife_chop", "wok_clank") else 0.55
        n = int(sr * dur)
        out = [0.0] * n
        hits = [0.05, 0.28, 0.50, 0.72, 0.95, 1.15] if tag in ("knife_chop", "wok_clank") else [0.05, 0.22]
        for h in hits:
            start = int(h * sr)
            for j in range(int(0.18 * sr)):
                if start + j >= n:
                    break
                tj = j / sr
                if tag in ("wok_clank", "clink_bowls"):
                    f1, f2 = (1450, 2380) if tag == "clink_bowls" else (920, 1680)
                    s = (math.sin(2 * math.pi * f1 * tj) + 0.6 * math.sin(2 * math.pi * f2 * tj)) * env_exp(tj, 18) * 0.5
                else:
                    s = (math.sin(2 * math.pi * 320 * tj) * 0.5 + rng.uniform(-0.7, 0.7)) * env_exp(tj, 42) * 0.75
                out[start + j] += s
        return out

    if tag in ("sizzle_cook", "steam_hiss", "water_splash", "water_rinse", "pour_liquid", "pour_salt", "scoop_sand", "fire_crackle", "hairdryer_blow", "fuse_burn", "soup_bubble"):
        dur = 2.2
        n = int(sr * dur)
        out = []
        hp_prev = 0.0
        for i in range(n):
            t = i / sr
            noise = rng.uniform(-1, 1)
            hp = noise - 0.85 * hp_prev
            hp_prev = noise
            if tag in ("pour_liquid", "soup_bubble"):
                bub = math.sin(2 * math.pi * (280 + 220 * math.sin(2 * math.pi * 6.5 * t)) * t) * 0.35
                s = bub + hp * 0.18
            elif tag == "hairdryer_blow":
                s = math.sin(2 * math.pi * 160 * t) * 0.25 + noise * 0.3
            elif tag == "fire_crackle":
                pop = (rng.uniform(-1, 1) if rng.random() < 0.002 else 0.0) * 0.9
                s = hp * 0.14 + pop
            else:
                s = hp * 0.38
            fade = min(1.0, t * 6) * min(1.0, (dur - t) * 5)
            out.append(s * fade)
        return out

    if tag in ("cat_scream", "cat_hiss_angry", "cat_fight_scream", "cat_meow_sad", "rooster_crow", "goose_honk", "dog_bark_chase", "evil_laugh", "aiyounima_laugh"):
        dur = 1.15
        n = int(sr * dur)
        out = []
        phase = 0.0
        for i in range(n):
            t = i / sr
            if "laugh" in tag:
                pulse = max(0.0, math.sin(2 * math.pi * 7.5 * t))
                f = 520 + 260 * pulse
                phase += 2 * math.pi * f / sr
                s = (math.sin(phase) + 0.5 * math.sin(2 * phase)) * pulse * 0.42
            elif tag == "dog_bark_chase":
                pulse = max(0.0, math.sin(2 * math.pi * 4.5 * t)) ** 2
                f = 180 + 130 * pulse
                phase += 2 * math.pi * f / sr
                s = (math.sin(phase) * 0.6 + rng.uniform(-0.3, 0.3)) * pulse * 0.65
            elif tag in ("cat_scream", "cat_fight_scream"):
                f = 950 + 550 * math.sin(2 * math.pi * 3.5 * t) - 250 * (t / dur)
                phase += 2 * math.pi * f / sr
                s = (math.sin(phase) + 0.4 * math.sin(2 * phase) + 0.2 * rng.uniform(-1, 1)) * 0.45
            elif tag == "cat_hiss_angry":
                s = rng.uniform(-0.5, 0.5) * math.sin(math.pi * t / dur)
            else:
                f = 620 - 180 * (t / dur) + 80 * math.sin(2 * math.pi * 4 * t)
                phase += 2 * math.pi * f / sr
                s = (math.sin(phase) + 0.35 * math.sin(2 * phase)) * math.sin(math.pi * t / dur) * 0.45
            out.append(s)
        return out

    # Default pleasant comic pop/whoosh
    dur = 0.65
    n = int(sr * dur)
    out = []
    phase = 0.0
    for i in range(n):
        t = i / sr
        f = 350 + 500 * math.sin(math.pi * t / dur)
        phase += 2 * math.pi * f / sr
        out.append(math.sin(phase) * math.sin(math.pi * t / dur) * 0.45)
    return out


def _synth_bgm_samples(mood: str, dur: float = 12.0) -> List[float]:
    sr = SAMPLE_RATE
    n = int(sr * dur)
    out = [0.0] * n

    if mood == "chase":
        bpm = 152
        bass_notes = [146.8, 146.8, 174.6, 196.0, 146.8, 146.8, 220.0, 196.0]
    elif mood == "fashion_runway":
        bpm = 124
        bass_notes = [110.0, 110.0, 130.8, 146.8, 110.0, 110.0, 164.8, 146.8]
    elif mood == "dramatic_cry":
        bpm = 72
        bass_notes = [220.0, 196.0, 174.6, 164.8, 146.8, 164.8, 174.6, 164.8]
    elif mood == "awkward":
        bpm = 96
        bass_notes = [155.6, 146.8, 138.6, 130.8, 155.6, 164.8, 146.8, 130.8]
    elif mood == "asmr_cook":
        bpm = 92
        bass_notes = [261.6, 329.6, 392.0, 329.6, 293.7, 349.2, 440.0, 392.0]
    else:  # comedy
        bpm = 126
        bass_notes = [261.6, 293.7, 329.6, 392.0, 329.6, 293.7, 261.6, 196.0]

    beat_sec = 60.0 / bpm
    for i in range(n):
        t = i / sr
        beat_pos = (t % beat_sec) / beat_sec
        step = int(t / beat_sec) % len(bass_notes)
        f = bass_notes[step]

        # Plucked/soft synth lead
        env = math.exp(-beat_pos * (4.5 if mood != "dramatic_cry" else 1.8))
        tone = (
            math.sin(2 * math.pi * f * t) * 0.45
            + math.sin(2 * math.pi * f * 2 * t) * 0.18
            + (math.sin(2 * math.pi * f * 1.5 * t) * 0.12 if mood in ("asmr_cook", "comedy") else 0.0)
        ) * env

        # Soft percussive kick for upbeat moods
        kick = 0.0
        if mood in ("chase", "fashion_runway", "comedy") and beat_pos < 0.14:
            kf = 120 * math.exp(-beat_pos * 28) + 42
            kick = math.sin(2 * math.pi * kf * beat_pos) * math.exp(-beat_pos * 22) * 0.55

        fade = min(1.0, t * 2.0) * min(1.0, (dur - t) * 2.0)
        out[i] = (tone * 0.55 + kick * 0.45) * 0.65 * fade
    return out


def ensure_builtin_audio_assets() -> None:
    """Create ready-to-use synthesized SFX & BGM assets if missing."""
    for tag in SFX_CATALOG:
        # Respect any user-provided mp3/wav/ogg
        if resolve_sfx_path(tag) is None:
            _write_wav(SFX_DIR / f"{tag}.wav", _synth_sfx_samples(tag))

    for mood in BGM_CATALOG:
        if resolve_bgm_path(mood) is None:
            _write_wav(BGM_DIR / f"{mood}.wav", _synth_bgm_samples(mood))


def resolve_sfx_path(tag: str) -> Optional[Path]:
    # Prefer user-uploaded mp3/m4a/ogg, then custom wav, then builtin wav
    for ext in (".mp3", ".m4a", ".ogg", ".wav"):
        candidate = SFX_DIR / f"{tag}{ext}"
        if candidate.exists() and candidate.stat().st_size > 100:
            return candidate
    return None


def resolve_bgm_path(mood: str) -> Optional[Path]:
    for ext in (".mp3", ".m4a", ".ogg", ".wav"):
        candidate = BGM_DIR / f"{mood}{ext}"
        if candidate.exists() and candidate.stat().st_size > 100:
            return candidate
    return None


def list_audio_library() -> Dict[str, List[Dict[str, object]]]:
    ensure_builtin_audio_assets()
    sfx_items = []
    for tag, meta in SFX_CATALOG.items():
        p = resolve_sfx_path(tag)
        sfx_items.append({
            "tag": tag,
            "name": meta["name"],
            "category": meta["category"],
            "desc": meta["desc"],
            "filename": p.name if p else None,
            "is_custom": bool(p and p.suffix.lower() != ".wav"),
            "url": f"/assets/sfx/{p.name}" if p else None,
        })
    bgm_items = []
    for mood, meta in BGM_CATALOG.items():
        p = resolve_bgm_path(mood)
        bgm_items.append({
            "mood": mood,
            "name": meta["name"],
            "desc": meta["desc"],
            "filename": p.name if p else None,
            "is_custom": bool(p and p.suffix.lower() != ".wav"),
            "url": f"/assets/bgm/{p.name}" if p else None,
        })
    return {"sfx": sfx_items, "bgm": bgm_items}
