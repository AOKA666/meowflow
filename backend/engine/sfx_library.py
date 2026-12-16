from __future__ import annotations

import hashlib
import json
import math
import random
import re
import struct
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.config import BGM_DIR, SFX_DIR

SAMPLE_RATE = 44100
REAL_MANIFEST_FILE = SFX_DIR.parent / ".real_audio_manifest.json"
CUSTOM_SFX_CATALOG_FILE = SFX_DIR.parent / ".custom_sfx_catalog.json"

# Every SFX tag carries a studio-grade English Foley prompt + natural duration + mixing role
# ("ambient" = background bed mixed softly with smooth fades; "spot" = crisp action/comedy hit)
SFX_CATALOG: Dict[str, Dict[str, Any]] = {
    # 爆炸/冲击类
    "firecracker_boom": {
        "name": "鞭炮炸响", "category": "impact", "role": "spot", "dur": 1.6,
        "desc": "开场炸鸡/放炮高能钩子",
        "prompt_en": "Realistic loud Chinese firecracker explosion outdoors in a rural brick courtyard, sharp crack and natural echo, dry field recording, no music",
    },
    "explosion_smoke": {
        "name": "烟雾爆轰", "category": "impact", "role": "spot", "dur": 2.0,
        "desc": "烧厨房/烟雾散开",
        "prompt_en": "Deep muffled kitchen puff explosion followed by whooshing smoke and settling debris, realistic foley sound effect, no music",
    },
    "slap_hit": {
        "name": "清脆耳光/甩拖鞋", "category": "comedy", "role": "spot", "dur": 0.7,
        "desc": "银渐层暴走扇胖橘",
        "prompt_en": "Crisp comical light slap smack with a soft rubber slipper, punchy short foley hit, clean studio recording, no music",
    },
    "heavy_bonk": {
        "name": "木棍/拐杖闷敲", "category": "comedy", "role": "spot", "dur": 0.8,
        "desc": "打蜜蜂敲晕/撞门框",
        "prompt_en": "Comical hollow wooden bonk knock sound effect, crisp organic wood thump, dry foley, no music",
    },
    "bonk_hit": {
        "name": "滑稽撞头咣当", "category": "comedy", "role": "spot", "dur": 0.8,
        "desc": "胖橘装逼撞头",
        "prompt_en": "Funny light metal pot bonk clonk sound, comedic head bump foley, clean natural resonance, no music",
    },
    "crash_splash": {
        "name": "翻车摔泥沟", "category": "impact", "role": "spot", "dur": 1.8,
        "desc": "电动三轮翻泥水",
        "prompt_en": "Heavy muddy water splash and small cart tumbling into a rural mud puddle, realistic outdoor wet foley, no music",
    },
    "crash_thud": {
        "name": "摔倒重击", "category": "impact", "role": "spot", "dur": 1.0,
        "desc": "三轮漂移摔院子",
        "prompt_en": "Heavy thud impact of tumbling onto concrete courtyard ground with light clatter, realistic outdoor foley, no music",
    },
    "heavy_thud": {
        "name": "高空坠地闷响", "category": "impact", "role": "spot", "dur": 1.0,
        "desc": "胖橘天降砸晕鸡",
        "prompt_en": "Heavy soft body landing thump on dirt ground outdoors, realistic low impact foley, no music",
    },
    "kick_thud": {
        "name": "飞脚踹飞", "category": "comedy", "role": "spot", "dur": 0.8,
        "desc": "银渐层一脚踹飞胖橘",
        "prompt_en": "Quick whoosh followed by a soft comedic kick thump, crisp short action foley, no music",
    },
    "plate_crash": {
        "name": "瓷盘摔碎", "category": "impact", "role": "spot", "dur": 1.4,
        "desc": "红烧肉整盘摔地",
        "prompt_en": "Ceramic dinner plate smashing and shattering into pieces on a concrete courtyard floor, realistic crisp foley, no music",
    },
    # 搞笑综艺类
    "evil_laugh": {
        "name": "魔性鹅笑/偷笑", "category": "comedy", "role": "spot", "dur": 1.8,
        "desc": "抖音高频搞笑笑声踩点",
        "prompt_en": "Short cheeky mischievous snicker giggle chuckle, playful comedy sound effect, natural acoustics, no music",
    },
    "aiyounima_laugh": {
        "name": "爆笑起哄笑声", "category": "comedy", "role": "spot", "dur": 2.0,
        "desc": "神反转蹲地炫饭笑声",
        "prompt_en": "Small cheerful group bursting into brief spontaneous laughter, light natural comedy reaction, no music",
    },
    "whistle_up": {
        "name": "滑稽升调口哨", "category": "comedy", "role": "spot", "dur": 1.1,
        "desc": "胖橘被抡飞上天",
        "prompt_en": "Classic playful slide whistle ascending smoothly upward, crisp clean acoustic slide whistle, no music",
    },
    "whistle_fall": {
        "name": "高空坠落降调哨", "category": "comedy", "role": "spot", "dur": 1.2,
        "desc": "从天而降",
        "prompt_en": "Classic playful slide whistle descending smoothly downward like falling, clean acoustic slide whistle, no music",
    },
    "boing_fail": {
        "name": "弹簧翻车音", "category": "comedy", "role": "spot", "dur": 1.0,
        "desc": "抄网误罩自己人",
        "prompt_en": "Natural jaw harp spring boing twang comedy fail sound effect, clean acoustic recording, no music",
    },
    "sax_awkward": {
        "name": "社死萨克斯", "category": "comedy", "role": "spot", "dur": 2.5,
        "desc": "倒半罐盐死亡凝视瞬间",
        "prompt_en": "Short comical awkward sad trombone wah-wah descending brass sting, crisp acoustic brass, clean recording",
    },
    "dramatic_cry": {
        "name": "抱头痛哭嚎啕", "category": "comedy", "role": "spot", "dur": 2.4,
        "desc": "喝猫台抱头痛哭名场面",
        "prompt_en": "Comical exaggerated weeping sobbing sigh in a humorous dramatic style, clean recording, no music",
    },
    "fart_flame": {
        "name": "屁股喷火噗嗤", "category": "comedy", "role": "spot", "dur": 1.5,
        "desc": "吃辣喷火搞笑音",
        "prompt_en": "Comical sudden puff ignition followed by a brief jet flame whoosh burst, crisp foley, no music",
    },
    "whoosh": {
        "name": "挥棒/疾风呼啸", "category": "transition", "role": "spot", "dur": 0.7,
        "desc": "动作转场与挥爪",
        "prompt_en": "Fast clean air swoosh whoosh whip transition sound effect, natural crisp foley, no music",
    },
    "cheer_clap": {
        "name": "击掌欢呼", "category": "comedy", "role": "spot", "dur": 1.0,
        "desc": "逃生成功击掌",
        "prompt_en": "Crisp single high-five clap followed by two quick cheerful claps outdoors, natural foley, no music",
    },
    "cartoon_dizzy": {
        "name": "晕眩小鸟转圈", "category": "comedy", "role": "spot", "dur": 1.5,
        "desc": "敲晕瞬间",
        "prompt_en": "Light playful acoustic xylophone trill and gentle bird chirps indicating comedic dizziness, clean recording",
    },
    "awkward_silence": {
        "name": "乌鸦飞过冷场", "category": "comedy", "role": "spot", "dur": 2.2,
        "desc": "闯祸后空气凝固",
        "prompt_en": "Quiet rural outdoor breeze with a single distant crow cawing twice in awkward silence, realistic field recording, no music",
    },
    "sneaky_tip": {
        "name": "鬼祟潜行脚步", "category": "comedy", "role": "spot", "dur": 1.8,
        "desc": "偷鸡偷菜前奏",
        "prompt_en": "Soft quick tiptoe footsteps sneaking quietly across rural dirt and gravel, close natural foley, no music",
    },
    "gag_sound": {
        "name": "干呕作呕声", "category": "comedy", "role": "spot", "dur": 1.0,
        "desc": "被抹污渍干呕",
        "prompt_en": "Short humorous disgusted cough gag reaction sound, light comedic foley, no music",
    },
    # 动物叫声类
    "cat_scream": {
        "name": "猫咪凄厉惨叫", "category": "animal", "role": "spot", "dur": 1.4,
        "desc": "胖橘挨打/被狗追",
        "prompt_en": "Realistic startled domestic cat loud dramatic yowl meow outdoors, authentic cat vocalization, dry natural acoustics, no music",
    },
    "cat_hiss_angry": {
        "name": "暴躁母猫哈气", "category": "animal", "role": "spot", "dur": 1.3,
        "desc": "银渐层黑化暴走",
        "prompt_en": "Realistic angry domestic cat sharp hiss and low growl, close natural mic recording, dry acoustics, no music",
    },
    "cat_fight_scream": {
        "name": "双猫干架乱叫", "category": "animal", "role": "spot", "dur": 2.0,
        "desc": "土堆/泥沟互殴",
        "prompt_en": "Two domestic cats squabbling with overlapping dramatic meows, hisses and scuffling paws on dirt, authentic outdoor recording, no music",
    },
    "cat_meow_sad": {
        "name": "委屈奶猫呜咽", "category": "animal", "role": "spot", "dur": 1.4,
        "desc": "胖橘受委屈撒娇",
        "prompt_en": "Cute sad pitiful domestic cat soft whimpering meow begging for sympathy, authentic close mic cat sound, no music",
    },
    "cat_purr_happy": {
        "name": "满足猫咪呼噜", "category": "animal", "role": "ambient", "dur": 2.2,
        "desc": "闻香/干饭满足",
        "prompt_en": "Warm contented domestic cat gentle purring and soft happy chirp, close intimate mic recording, no music",
    },
    "cat_evil_laugh": {
        "name": "偷鸡得手贱笑", "category": "animal", "role": "spot", "dur": 1.4,
        "desc": "得逞偷笑",
        "prompt_en": "Playful cheeky cat chirping chatter trill sounding mischievous and smug, natural close mic recording, no music",
    },
    "dog_bark_chase": {
        "name": "大黄狗狂吠追杀", "category": "animal", "role": "spot", "dur": 2.0,
        "desc": "村霸狗追赶",
        "prompt_en": "Energetic rural village guard dog barking loudly while running across a dirt yard, authentic outdoor recording, no music",
    },
    "rooster_crow": {
        "name": "大公鸡怒鸣", "category": "animal", "role": "spot", "dur": 2.0,
        "desc": "复仇大公鸡进门",
        "prompt_en": "Loud authentic rural rooster crowing and flapping wings aggressively in a farm courtyard, natural outdoor recording, no music",
    },
    "goose_honk": {
        "name": "村霸大鹅嘎嘎", "category": "animal", "role": "spot", "dur": 1.8,
        "desc": "大鹅围殴两猫",
        "prompt_en": "Angry farm white goose honking loudly and flapping wings while chasing outdoors, realistic rural field recording, no music",
    },
    "bee_buzz": {
        "name": "马蜂嗡嗡盘旋", "category": "animal", "role": "ambient", "dur": 2.2,
        "desc": "蜜蜂停头顶名场面",
        "prompt_en": "Realistic close-up angry wasp or bee buzzing hovering near the ear outdoors, natural outdoor foley, no music",
    },
    # 田园烹饪 Foley / ASMR 类
    "knife_chop": {
        "name": "菜刀咚咚切菜", "category": "cooking", "role": "ambient", "dur": 2.2,
        "desc": "备菜高频节奏感",
        "prompt_en": "Rhythmic realistic Chinese cleaver chopping fresh vegetables on a thick wooden chopping block, crisp cooking ASMR foley, no music",
    },
    "sizzle_cook": {
        "name": "热油滋滋翻炒", "category": "cooking", "role": "ambient", "dur": 3.0,
        "desc": "大铁锅治愈 ASMR",
        "prompt_en": "Realistic hot oil sizzling intensely and stir-frying food in a heavy cast-iron wok over a rural wood fire, warm crispy cooking ASMR, no music",
    },
    "wok_clank": {
        "name": "锅铲敲击大铁锅", "category": "cooking", "role": "spot", "dur": 1.6,
        "desc": "猫砂铲翻炒金属音",
        "prompt_en": "Metal spatula scraping and clanking briskly against a seasoned iron wok while stir-frying, realistic kitchen foley, no music",
    },
    "pour_liquid": {
        "name": "倒酒/倒水咕噜", "category": "cooking", "role": "spot", "dur": 2.0,
        "desc": "倒猫台去腥/倒酒进碗",
        "prompt_en": "Realistic liquid pouring smoothly from a ceramic bottle into a bowl with gentle glugging sound, crisp close foley, no music",
    },
    "steam_hiss": {
        "name": "掀锅盖白烟嘶嘶", "category": "cooking", "role": "spot", "dur": 2.0,
        "desc": "开盖热气暴击",
        "prompt_en": "Hot steam rushing and hissing gently as a heavy lid is lifted from a boiling iron pot, cozy cooking ASMR foley, no music",
    },
    "soup_bubble": {
        "name": "老汤咕嘟冒泡", "category": "cooking", "role": "ambient", "dur": 3.0,
        "desc": "煲汤炖鱼滚沸声",
        "prompt_en": "Thick hearty stew and broth simmering and bubbling steadily in a big iron pot over wood fire, warm cooking ASMR, no music",
    },
    "wooden_lid_thud": {
        "name": "木锅盖沉重盖上", "category": "cooking", "role": "spot", "dur": 1.0,
        "desc": "盖木盖节奏点",
        "prompt_en": "Heavy rustic wooden pot lid placed firmly onto a cast iron wok with a solid muffled clunk, realistic kitchen foley, no music",
    },
    "water_splash": {
        "name": "泼冷水哗啦", "category": "cooking", "role": "spot", "dur": 1.5,
        "desc": "红盆泼水叫醒",
        "prompt_en": "Bucket of cold water splashing heavily onto concrete courtyard ground, crisp realistic outdoor water foley, no music",
    },
    "water_rinse": {
        "name": "水龙头冲洗哗哗", "category": "cooking", "role": "ambient", "dur": 2.4,
        "desc": "洗猫砂铲名场面",
        "prompt_en": "Fresh outdoor tap water running and rinsing a metal kitchen utensil in a basin, realistic natural foley, no music",
    },
    "scoop_sand": {
        "name": "猫砂铲沙沙铲屎", "category": "cooking", "role": "spot", "dur": 1.6,
        "desc": "猫砂盆铺垫彩蛋",
        "prompt_en": "Metal scoop digging and sifting through dry grainy cat litter pebbles, crisp close-up foley, no music",
    },
    "fire_whoosh": {
        "name": "烈焰轰然喷发", "category": "cooking", "role": "spot", "dur": 1.6,
        "desc": "喷火烧厨房",
        "prompt_en": "Sudden roaring wok flame flare-up whoosh over hot oil, realistic fiery cooking foley, no music",
    },
    "fire_crackle": {
        "name": "柴火噼啪燃烧", "category": "cooking", "role": "ambient", "dur": 3.2,
        "desc": "土灶治愈火声",
        "prompt_en": "Cozy rural wood stove firewood crackling and popping gently with warm hearth rumble, relaxing ASMR recording, no music",
    },
    "pour_salt": {
        "name": "狂倒食盐沙沙声", "category": "cooking", "role": "spot", "dur": 1.8,
        "desc": "倒半罐盐堆雪山",
        "prompt_en": "Heavy stream of coarse salt pouring continuously from a jar into a pile in a pan, crisp close granular ASMR foley, no music",
    },
    "clink_bowls": {
        "name": "粗瓷酒碗清脆碰杯", "category": "cooking", "role": "spot", "dur": 1.0,
        "desc": "两猫碰杯喝猫台",
        "prompt_en": "Two rustic thick ceramic Chinese bowls clinking together warmly in a toast, realistic crisp foley, no music",
    },
    "chopsticks_eat": {
        "name": "筷子扒饭吧唧声", "category": "cooking", "role": "ambient", "dur": 2.2,
        "desc": "香香炫饭 ASMR",
        "prompt_en": "Appetizing chopsticks clicking softly against a ceramic bowl with happy slurping and chewing food ASMR, realistic foley, no music",
    },
    "crunch_eat": {
        "name": "咔嚓狂啃辣椒", "category": "cooking", "role": "spot", "dur": 1.4,
        "desc": "偷吃小米辣",
        "prompt_en": "Loud crispy crunchy bite into a fresh crisp chili pepper, close-up eating ASMR foley, no music",
    },
    "hairdryer_blow": {
        "name": "吹风机呼呼猛吹", "category": "cooking", "role": "ambient", "dur": 2.2,
        "desc": "吹飞葱花",
        "prompt_en": "Electric hairdryer blowing strong warm air steadily at close range, realistic household appliance foley, no music",
    },
    "lighter_click": {
        "name": "打火机咔哒点火", "category": "cooking", "role": "spot", "dur": 0.9,
        "desc": "点鞭炮前奏",
        "prompt_en": "Crisp flint lighter flick click followed by a small flame ignition whoosh, close-up foley, no music",
    },
    "fuse_burn": {
        "name": "引信嘶嘶燃烧", "category": "cooking", "role": "ambient", "dur": 2.0,
        "desc": "鞭炮倒计时紧张感",
        "prompt_en": "Burning firecracker fuse hissing and sparkling rapidly with tense fizzle, realistic close-up foley, no music",
    },
    "engine_rev": {
        "name": "农用三轮嗡嗡启动", "category": "cooking", "role": "spot", "dur": 2.0,
        "desc": "乡间飙车",
        "prompt_en": "Small rural electric or diesel utility tricycle motor starting up and revving outdoors on a village road, realistic recording, no music",
    },
    "bike_pedal": {
        "name": "儿童三轮吱呀狂蹬", "category": "cooking", "role": "ambient", "dur": 2.0,
        "desc": "逃命蹬车",
        "prompt_en": "Squeaky small tricycle wheels pedaling fast across a rural concrete path, realistic outdoor foley, no music",
    },
    "tire_screech": {
        "name": "急刹漂移尖啸", "category": "cooking", "role": "spot", "dur": 1.2,
        "desc": "院子漂移",
        "prompt_en": "Short sharp rubber tire brake skid screech on concrete ground outdoors, realistic foley, no music",
    },
    "chain_snap": {
        "name": "铁链咔嚓挣断", "category": "impact", "role": "spot", "dur": 1.1,
        "desc": "大黄狗挣脱链子",
        "prompt_en": "Heavy metal chain rattling taut and snapping sharply outdoors, crisp metallic foley, no music",
    },
    "market_ambient": {
        "name": "农村菜市场人声", "category": "cooking", "role": "ambient", "dur": 3.0,
        "desc": "买肉烟火气",
        "prompt_en": "Lively outdoor Chinese rural morning market ambience with distant chatter, rustling bags and soft footsteps, realistic field recording, no music",
    },
    "chomp_bite": {
        "name": "大口咬肉咔嚓", "category": "cooking", "role": "spot", "dur": 1.0,
        "desc": "叼走五花肉",
        "prompt_en": "Quick playful crisp chomp bite crunch sound effect, close natural foley, no music",
    },
    "epic_drums": {
        "name": "史诗搞笑急鼓", "category": "comedy", "role": "spot", "dur": 2.2,
        "desc": "着火狂奔高潮",
        "prompt_en": "Fast energetic Chinese traditional wooden percussion and snare drum chase roll, crisp acoustic drums",
    },
}

BGM_CATALOG: Dict[str, Dict[str, str]] = {
    "chase": {"name": "紧张追逐急鼓 BGM", "desc": "偷鸡逃命、大黄狗追杀"},
    "comedy": {"name": "轻快沙雕日常 BGM", "desc": "备菜作死、日常互动"},
    "asmr_cook": {"name": "治愈田园轻吉他 BGM", "desc": "柴火土灶烹饪、食欲展示"},
    "awkward": {"name": "社死悬疑萨克斯 BGM", "desc": "倒半罐盐、闯祸对视"},
    "dramatic_cry": {"name": "悲情反转二胡/钢琴 BGM", "desc": "废墟喝猫台抱头痛哭"},
    "fashion_runway": {"name": "时尚T台走秀电音 BGM", "desc": "雨中看走秀优雅干饭"},
}


def _load_real_manifest() -> Dict[str, Dict[str, str]]:
    if REAL_MANIFEST_FILE.exists():
        try:
            data = json.loads(REAL_MANIFEST_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return {"sfx": dict(data.get("sfx", {})), "bgm": dict(data.get("bgm", {}))}
        except Exception:
            pass
    return {"sfx": {}, "bgm": {}}


def _save_real_manifest(manifest: Dict[str, Dict[str, str]]) -> None:
    REAL_MANIFEST_FILE.parent.mkdir(parents=True, exist_ok=True)
    REAL_MANIFEST_FILE.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def load_custom_sfx_catalog() -> Dict[str, Dict[str, Any]]:
    if CUSTOM_SFX_CATALOG_FILE.exists():
        try:
            data = json.loads(CUSTOM_SFX_CATALOG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except Exception:
            pass
    return {}


def save_custom_sfx_catalog(catalog: Dict[str, Dict[str, Any]]) -> None:
    CUSTOM_SFX_CATALOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    CUSTOM_SFX_CATALOG_FILE.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")


def get_all_sfx_catalog() -> Dict[str, Dict[str, Any]]:
    merged = dict(SFX_CATALOG)
    merged.update(load_custom_sfx_catalog())
    return merged


def mark_audio_real(kind: str, tag: str, source: str = "custom") -> None:
    """Record a sound asset as genuine (user-uploaded or AI-generated) rather than synthetic placeholder."""
    m = _load_real_manifest()
    m.setdefault(kind, {})[tag] = source
    _save_real_manifest(m)


def unmark_audio_real(kind: str, tag: str) -> None:
    m = _load_real_manifest()
    if tag in m.get(kind, {}):
        m[kind].pop(tag, None)
        _save_real_manifest(m)


_FILENAME_PRESET_KEYWORDS: List[tuple[str, List[str]]] = [
    ("firecracker_boom", ["鞭炮", "爆竹", "炸响", "爆炸"]),
    ("explosion_smoke", ["烟雾", "爆轰", "起火"]),
    ("slap_hit", ["耳光", "巴掌", "拖鞋", "扇脸", "抽打"]),
    ("heavy_bonk", ["闷敲", "木棍", "敲头", "敲晕", "棒击"]),
    ("bonk_hit", ["撞头", "咣当", "哐当"]),
    ("plate_crash", ["摔碎", "瓷盘", "碎盘", "盘子碎", "摔碗"]),
    ("evil_laugh", ["鹅笑", "偷笑", "贱笑", "阴笑"]),
    ("aiyounima_laugh", ["爆笑", "大笑", "起哄", "哈哈哈", "笑声"]),
    ("whistle_up", ["升调口哨", "飞上天", "上滑哨"]),
    ("whistle_fall", ["降调哨", "坠落哨", "掉落哨", "下坠"]),
    ("boing_fail", ["弹簧", "翻车", "duang"]),
    ("sax_awkward", ["萨克斯", "社死", "尴尬"]),
    ("dramatic_cry", ["痛哭", "大哭", "嚎啕", "哭声"]),
    ("fart_flame", ["喷火", "放屁", "噗嗤"]),
    ("whoosh", ["呼啸", "转场", "挥棒", "嗖", "飞过"]),
    ("cheer_clap", ["击掌", "鼓掌", "欢呼"]),
    ("awkward_silence", ["乌鸦", "冷场", "尴尬沉默"]),
    ("sneaky_tip", ["潜行", "脚步", "鬼祟", "踮脚"]),
    ("cat_scream", ["猫惨叫", "猫咪惨叫", "惨叫", "猫叫"]),
    ("cat_hiss_angry", ["哈气", "暴躁猫", "母猫"]),
    ("cat_fight_scream", ["干架", "猫打架", "互殴"]),
    ("cat_meow_sad", ["奶猫", "委屈", "呜咽", "撒娇"]),
    ("cat_purr_happy", ["呼噜", "猫咪满足"]),
    ("dog_bark_chase", ["狗叫", "狂吠", "大黄狗", "汪汪"]),
    ("rooster_crow", ["公鸡", "鸡叫", "打鸣"]),
    ("goose_honk", ["大鹅", "鹅叫", "嘎嘎"]),
    ("bee_buzz", ["蜜蜂", "马蜂", "嗡嗡"]),
    ("knife_chop", ["切菜", "菜刀", "咚咚切"]),
    ("sizzle_cook", ["热油", "滋滋", "炒菜", "翻炒", "油锅"]),
    ("wok_clank", ["锅铲", "铁锅", "敲锅"]),
    ("pour_liquid", ["倒酒", "倒水", "倒油", "咕噜"]),
    ("steam_hiss", ["掀锅盖", "蒸汽", "白烟", "嘶嘶"]),
    ("soup_bubble", ["冒泡", "滚沸", "炖汤", "咕嘟"]),
    ("wooden_lid_thud", ["木锅盖", "盖锅盖", "锅盖"]),
    ("water_splash", ["泼水", "水花", "哗啦", "落水"]),
    ("water_rinse", ["冲洗", "水龙头", "洗菜", "流水"]),
    ("scoop_sand", ["猫砂", "铲屎", "沙沙"]),
    ("fire_whoosh", ["烈焰", "火焰喷发", "大火"]),
    ("fire_crackle", ["柴火", "噼啪", "土灶火"]),
    ("pour_salt", ["倒盐", "撒盐", "食盐"]),
    ("clink_bowls", ["碰杯", "干杯", "酒碗"]),
    ("chopsticks_eat", ["扒饭", "吧唧", "干饭", "吃播"]),
    ("crunch_eat", ["咔嚓", "啃", "嚼碎"]),
    ("hairdryer_blow", ["吹风机", "猛吹"]),
    ("lighter_click", ["打火机", "点火"]),
    ("market_ambient", ["菜市场", "集市", "人声"]),
]


def match_preset_sfx_tag(filename_stem: str) -> Optional[str]:
    """Match an uploaded filename to a built-in preset SFX tag if it clearly matches."""
    stem = (filename_stem or "").strip()
    low = stem.lower()
    if low in SFX_CATALOG:
        return low
    for tag, meta in SFX_CATALOG.items():
        if meta["name"] in stem or stem in meta["name"]:
            return tag
    for tag, kws in _FILENAME_PRESET_KEYWORDS:
        for kw in kws:
            if kw in stem or kw in low:
                return tag
    return None


def make_custom_sfx_tag(name: str) -> str:
    """Create a stable, filesystem-safe tag ID for a user-uploaded custom SFX."""
    clean = re.sub(r"[^a-zA-Z0-9_]+", "_", name.strip().lower()).strip("_")
    h = hashlib.md5(name.strip().encode("utf-8")).hexdigest()[:6]
    if clean:
        return f"user_{clean[:20]}_{h}"
    return f"user_sfx_{h}"


def register_custom_sfx(
    name: str,
    role: str = "spot",
    category: str = "custom",
    desc: str = "",
    tag: Optional[str] = None,
) -> str:
    clean_name = (name or "").strip() or "自定义音效"
    final_tag = (tag or "").strip() or make_custom_sfx_tag(clean_name)
    if final_tag not in SFX_CATALOG:
        custom_cat = load_custom_sfx_catalog()
        custom_cat[final_tag] = {
            "name": clean_name,
            "category": category or "custom",
            "role": "ambient" if role == "ambient" else "spot",
            "dur": 2.5 if role == "ambient" else 1.5,
            "desc": (desc or clean_name).strip(),
            "prompt_en": f"Realistic natural foley sound effect: {clean_name}",
            "is_user_defined": True,
        }
        save_custom_sfx_catalog(custom_cat)
    mark_audio_real("sfx", final_tag, source="custom")
    return final_tag


def delete_real_audio(kind: str, tag: str) -> bool:
    """Delete a custom-created SFX or remove the uploaded real override for a preset tag."""
    target_dir = SFX_DIR if kind == "sfx" else BGM_DIR
    removed = False
    for ext in (".mp3", ".m4a", ".ogg", ".flac", ".wav"):
        p = target_dir / f"{tag}{ext}"
        if p.exists():
            # For preset tags, keep/regenerate synth placeholder wav cleanly only if needed; delete real file
            if tag not in (SFX_CATALOG if kind == "sfx" else BGM_CATALOG) or ext != ".wav" or is_real_audio(kind, tag, p):
                p.unlink(missing_ok=True)
                removed = True
    unmark_audio_real(kind, tag)
    if kind == "sfx":
        custom_cat = load_custom_sfx_catalog()
        if tag in custom_cat:
            custom_cat.pop(tag, None)
            save_custom_sfx_catalog(custom_cat)
            removed = True
    return removed


def get_sfx_meta(tag: str) -> Dict[str, Any]:
    all_cat = get_all_sfx_catalog()
    return all_cat.get(tag, {
        "name": tag,
        "category": "comedy",
        "role": "spot",
        "dur": 1.5,
        "desc": tag,
        "prompt_en": f"Realistic natural foley sound effect of {tag.replace('_', ' ')}, dry studio recording, no music",
    })


def list_real_sfx_for_prompt() -> List[Dict[str, str]]:
    """Return all genuine uploaded/AI-generated SFX (tag + Chinese name + desc) so the LLM prioritizes them!"""
    all_cat = get_all_sfx_catalog()
    items: List[Dict[str, str]] = []
    for tag, meta in all_cat.items():
        if resolve_sfx_path(tag, allow_builtin_synth=False) is not None:
            items.append({
                "tag": tag,
                "name": str(meta.get("name", tag)),
                "desc": str(meta.get("desc", "")),
                "role": str(meta.get("role", "spot")),
            })
    return items


def list_real_bgm_for_prompt() -> List[Dict[str, str]]:
    """Return all genuine uploaded real BGM moods so the LLM prioritizes them."""
    items: List[Dict[str, str]] = []
    for mood, meta in BGM_CATALOG.items():
        if resolve_bgm_path(mood, allow_builtin_synth=False) is not None:
            items.append({"mood": mood, "name": meta["name"], "desc": meta["desc"]})
    return items


def match_sfx_tag_smart(raw_tag: str) -> str:
    """
    Resolve a storyboard SFX tag (English tag, Chinese name, or custom sound name)
    against the user's real uploaded SFX library first, then built-in presets.
    """
    raw = (raw_tag or "").strip()
    if not raw:
        return ""
    low = raw.lower()
    all_cat = get_all_sfx_catalog()

    # 1. Exact tag match (preset or user custom)
    if raw in all_cat:
        return raw
    if low in all_cat:
        return low

    # 2. Match against user's ALREADY-UPLOADED real SFX names first (highest reuse priority)
    for tag, meta in all_cat.items():
        if resolve_sfx_path(tag, allow_builtin_synth=False) is None:
            continue
        name = str(meta.get("name", "")).strip()
        if name and (name == raw or raw in name or name in raw):
            return tag

    # 3. Match built-in preset tags by Chinese name or keyword rules
    preset = match_preset_sfx_tag(raw)
    if preset:
        return preset

    # 4. Match any registered custom SFX name
    for tag, meta in load_custom_sfx_catalog().items():
        name = str(meta.get("name", "")).strip()
        if name and (name == raw or raw in name or name in raw):
            return tag

    # 5. Keep canonical tag (normalized if ASCII, else clean custom tag preserving name)
    if re.fullmatch(r"[a-zA-Z0-9_\-]+", raw):
        return low
    return raw


def analyze_project_sfx_match(shots: List[Any]) -> Dict[str, Any]:
    """
    Inspect every shot's sfx_tags against the local real SFX library:
    - matched: real uploaded/cached SFX ready to reuse automatically (zero API)
    - missing: SFX not yet in local real library -> prompt user to upload ONCE & reuse forever
    - shot_sfx_status: per-shot badge details
    """
    all_cat = get_all_sfx_catalog()
    matched_map: Dict[str, Dict[str, Any]] = {}
    missing_map: Dict[str, Dict[str, Any]] = {}
    shot_sfx_status: Dict[str, List[Dict[str, Any]]] = {}

    for s in shots:
        sid = int(getattr(s, "shot_id", 0))
        tags = list(getattr(s, "sfx_tags", []) or [])
        for cue in list(getattr(s, "cues", []) or []):
            ct = (getattr(cue, "sfx_tag", "") or "").strip() if not isinstance(cue, dict) else str(cue.get("sfx_tag", "")).strip()
            if ct:
                tags.append(ct)
        per_shot: List[Dict[str, Any]] = []
        seen_in_shot = set()

        for raw_t in tags:
            tag = match_sfx_tag_smart(raw_t)
            if not tag or tag in seen_in_shot:
                continue
            seen_in_shot.add(tag)

            meta = all_cat.get(tag) or {
                "name": raw_t if raw_t != tag else tag,
                "desc": "分镜新增音效，上传一次后自动入库永久复用",
                "role": "spot",
                "category": "custom",
            }
            real_p = resolve_sfx_path(tag, allow_builtin_synth=False)
            is_hit = real_p is not None

            per_shot.append({
                "tag": tag,
                "name": str(meta.get("name", tag)),
                "role": str(meta.get("role", "spot")),
                "matched": is_hit,
                "url": f"/assets/sfx/{real_p.name}" if real_p else None,
            })

            if is_hit and real_p:
                entry = matched_map.setdefault(tag, {
                    "tag": tag,
                    "name": str(meta.get("name", tag)),
                    "role": str(meta.get("role", "spot")),
                    "url": f"/assets/sfx/{real_p.name}",
                    "filename": real_p.name,
                    "shot_ids": [],
                })
                if sid not in entry["shot_ids"]:
                    entry["shot_ids"].append(sid)
            else:
                entry = missing_map.setdefault(tag, {
                    "tag": tag,
                    "name": str(meta.get("name", tag)),
                    "desc": str(meta.get("desc", "")),
                    "role": str(meta.get("role", "spot")),
                    "shot_ids": [],
                })
                if sid not in entry["shot_ids"]:
                    entry["shot_ids"].append(sid)

        shot_sfx_status[str(sid)] = per_shot

    matched_list = list(matched_map.values())
    missing_list = list(missing_map.values())
    available_real = list_real_sfx_for_prompt()

    return {
        "matched": matched_list,
        "missing": missing_list,
        "matched_count": len(matched_list),
        "missing_count": len(missing_list),
        "total_unique": len(matched_list) + len(missing_list),
        "shot_sfx_status": shot_sfx_status,
        "available_real": available_real,
    }


def get_sfx_prompt_en(tag: str) -> str:
    return str(get_sfx_meta(tag).get("prompt_en") or f"Realistic natural foley sound effect of {tag.replace('_', ' ')}, no music")


def is_ambient_sfx(tag: str) -> bool:
    return get_sfx_meta(tag).get("role") == "ambient"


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
    else:
        bpm = 126
        bass_notes = [261.6, 293.7, 329.6, 392.0, 329.6, 293.7, 261.6, 196.0]

    beat_sec = 60.0 / bpm
    for i in range(n):
        t = i / sr
        beat_pos = (t % beat_sec) / beat_sec
        step = int(t / beat_sec) % len(bass_notes)
        f = bass_notes[step]

        env = math.exp(-beat_pos * (4.5 if mood != "dramatic_cry" else 1.8))
        tone = (
            math.sin(2 * math.pi * f * t) * 0.45
            + math.sin(2 * math.pi * f * 2 * t) * 0.18
            + (math.sin(2 * math.pi * f * 1.5 * t) * 0.12 if mood in ("asmr_cook", "comedy") else 0.0)
        ) * env

        kick = 0.0
        if mood in ("chase", "fashion_runway", "comedy") and beat_pos < 0.14:
            kf = 120 * math.exp(-beat_pos * 28) + 42
            kick = math.sin(2 * math.pi * kf * beat_pos) * math.exp(-beat_pos * 22) * 0.55

        fade = min(1.0, t * 2.0) * min(1.0, (dur - t) * 2.0)
        out[i] = (tone * 0.55 + kick * 0.45) * 0.65 * fade
    return out


def ensure_builtin_audio_assets() -> None:
    """Create fallback synthesized SFX & BGM placeholder files only if missing."""
    for tag in SFX_CATALOG:
        if resolve_sfx_path(tag, allow_builtin_synth=True) is None:
            _write_wav(SFX_DIR / f"{tag}.wav", _synth_sfx_samples(tag))

    for mood in BGM_CATALOG:
        if resolve_bgm_path(mood, allow_builtin_synth=True) is None:
            _write_wav(BGM_DIR / f"{mood}.wav", _synth_bgm_samples(mood))


def is_real_audio(kind: str, tag: str, path: Optional[Path]) -> bool:
    """Return True if this asset is a genuine real audio file (user upload or AI-generated), not a legacy synth wav."""
    if not path or not path.exists():
        return False
    if path.suffix.lower() in (".mp3", ".m4a", ".ogg", ".flac"):
        return True
    manifest = _load_real_manifest()
    return tag in manifest.get(kind, {})


def resolve_sfx_path(tag: str, allow_builtin_synth: bool = False) -> Optional[Path]:
    """
    Resolve an SFX audio file.
    By default (allow_builtin_synth=False), returns ONLY genuine uploaded or AI-generated real SFX
    so legacy sine-wave placeholder beeps never ruin natural video audio.
    """
    for ext in (".mp3", ".m4a", ".ogg", ".flac", ".wav"):
        candidate = SFX_DIR / f"{tag}{ext}"
        if candidate.exists() and candidate.stat().st_size > 100:
            if allow_builtin_synth or is_real_audio("sfx", tag, candidate):
                return candidate
    return None


def resolve_bgm_path(mood: str, allow_builtin_synth: bool = False) -> Optional[Path]:
    for ext in (".mp3", ".m4a", ".ogg", ".flac", ".wav"):
        candidate = BGM_DIR / f"{mood}{ext}"
        if candidate.exists() and candidate.stat().st_size > 100:
            if allow_builtin_synth or is_real_audio("bgm", mood, candidate):
                return candidate
    return None


def list_audio_library() -> Dict[str, Any]:
    ensure_builtin_audio_assets()
    manifest = _load_real_manifest()
    all_cat = get_all_sfx_catalog()
    sfx_items = []
    for tag, meta in all_cat.items():
        real_p = resolve_sfx_path(tag, allow_builtin_synth=False)
        any_p = real_p or resolve_sfx_path(tag, allow_builtin_synth=True)
        src = manifest.get("sfx", {}).get(tag, "custom" if real_p else "builtin_synth")
        sfx_items.append({
            "tag": tag,
            "name": meta["name"],
            "category": meta.get("category", "custom"),
            "role": meta.get("role", "spot"),
            "desc": meta.get("desc", ""),
            "prompt_en": meta.get("prompt_en", ""),
            "filename": any_p.name if any_p else None,
            "is_custom": bool(real_p),
            "is_user_defined": bool(meta.get("is_user_defined")),
            "source": src if real_p else "builtin_synth",
            "url": f"/assets/sfx/{any_p.name}" if any_p else None,
        })
    # Sort uploaded/real SFX to the very top so users see their active library immediately!
    sfx_items.sort(key=lambda x: (0 if x["is_custom"] else 1, 0 if x["is_user_defined"] else 1))

    bgm_items = []
    for mood, meta in BGM_CATALOG.items():
        real_p = resolve_bgm_path(mood, allow_builtin_synth=False)
        any_p = real_p or resolve_bgm_path(mood, allow_builtin_synth=True)
        src = manifest.get("bgm", {}).get(mood, "custom" if real_p else "builtin_synth")
        bgm_items.append({
            "mood": mood,
            "name": meta["name"],
            "desc": meta["desc"],
            "filename": any_p.name if any_p else None,
            "is_custom": bool(real_p),
            "source": src if real_p else "builtin_synth",
            "url": f"/assets/bgm/{any_p.name}" if any_p else None,
        })
    return {
        "sfx": sfx_items,
        "bgm": bgm_items,
        "real_sfx_count": sum(1 for x in sfx_items if x["is_custom"]),
        "real_bgm_count": sum(1 for x in bgm_items if x["is_custom"]),
    }
