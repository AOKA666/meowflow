from __future__ import annotations

import json
from typing import Any, Dict, List
from backend.config import IP_BIBLE_FILE
from backend.models import CharacterProfile, PropItem

# ---------------------------------------------------------------------------
# Distilled Viral DNA from the 5 reference videos
# ---------------------------------------------------------------------------

VIRAL_FORMULA_SUMMARY: Dict[str, Any] = {
    "niche_name": "AI萌宠田园做饭短剧（胖橘夫妇宇宙）",
    "target_duration": "75s - 105s（12-16 镜，单镜 5-6s）",
    "aspect_ratio": "9:16 竖屏手机实拍感",
    "core_pillars": [
        {
            "title": "黄金 3 秒强刺激钩子",
            "detail": "绝不铺垫！开场第 1 镜直接上极端视觉冲突（鞭炮炸鸡、电动三轮翻泥沟、涂便便恶作剧、偷鸡被狗狂追），拉爆前 3 秒留存率。",
        },
        {
            "title": "强反差双猫 CP 人设",
            "detail": "银渐层（冷静掌厨+暴躁武力媳妇）× 胖橘（憨傻帮倒忙+作死受气包+舔脸撒娇老公），几乎零台词也能靠表情与肢体传递 100% 喜剧张力。",
        },
        {
            "title": "高频宇宙彩蛋道具（评论区诱饵）",
            "detail": "『猫砂铲当锅铲』5 条出现 4 条，『猫台』酒坛、『八格亚露』瓶、『木乃伊绷带』高频复现，精准触发观众评论区玩梗与追更黏性。",
        },
        {
            "title": "情绪过山车：暴躁喜剧 × 治愈 ASMR",
            "detail": "前 50 秒高频打闹/作死/互殴，中后段切入 20 秒极致写实柴火做饭 ASMR（油滋滋响、翻炒、掀木锅盖冒白烟），形成强烈食欲反差。",
        },
        {
            "title": "哑剧化 4 层音轨（跨语言通吃）",
            "detail": "不靠冗长解说！采用『写实烹饪 Foley + 1~4 字暴躁极短人声/猫叫 + 抖音爆款喜剧音效踩点 + 情绪反转 BGM』，完播与复看率极高。",
        },
        {
            "title": "神反转彩蛋结局（促点赞转发）",
            "detail": "辛苦做出硬菜后突然翻车（公鸡大鹅上门抢走、屁股喷火再烧房、倒半罐盐后看走秀干饭、红烧肉摔地上直接蹲地吃），给足情绪记忆点。",
        },
    ],
    "five_act_structure": [
        {"act": 1, "name": "黄金开场钩子", "time_range": "0-10s", "shots": 2, "goal": "极端视觉冲击或恶作剧开场，3秒锁住滑动手指"},
        {"act": 2, "name": "硬核食材获取", "time_range": "10-28s", "shots": 3, "goal": "偷/钓/抢核心食材 + 与村霸动物追逐或挨揍"},
        {"act": 3, "name": "备菜作死翻车", "time_range": "28-50s", "shots": 3, "goal": "胖橘连续帮倒忙（吹飞葱花/误伤媳妇/搞破坏），银渐层暴走惩罚"},
        {"act": 4, "name": "田园治愈烹饪", "time_range": "50-72s", "shots": 3, "goal": "柴火土灶+大铁锅+猫砂铲炒菜+猫台去腥+掀锅盖白烟 ASMR 食欲暴击"},
        {"act": 5, "name": "神反转大结局", "time_range": "72-90s", "shots": 2, "goal": "终极反转（烧房/抢菜/摔盘/装逼干饭）+ 喝猫台痛哭或温馨撒娇彩蛋"},
    ],
}

SCENE_STYLE_ANCHOR_ZH = (
    "中国北方/西南农村红砖老院子，手机实拍记录感，自然日光，水泥地与红砖墙，极其写实的猫咪毛发质感与物理光影，9:16竖屏"
)
SCENE_STYLE_ANCHOR_EN = (
    "candid smartphone footage in a rustic Chinese rural red-brick courtyard, natural overcast daylight, "
    "hyper-realistic cat fur texture, authentic physical lighting, handheld camera realism, live-action viral short video style, vertical 9:16"
)

DEFAULT_CHARACTERS: List[CharacterProfile] = [
    CharacterProfile(
        id="silver_cat",
        name="银渐层（大厨媳妇）",
        role="常驻女主 / 掌厨大厨",
        personality="冷静精致、厨艺精湛、轻微洁癖，被胖橘惹毛时瞬间暴走",
        appearance_zh="标准角色定妆参考图，纯白色无缝棚拍背景（#FFFFFF纯白底，无任何墙面、地面杂物或多余阴影），画面中央仅有一只圆润蓬松的银渐层英短猫，雪白底毛带银灰色背部条纹，大绿蓝眼睛，表情高冷严肃；自然正面端坐全身照，平视镜头，无多余动作，爪子空空如也严禁拿任何道具、食物或饰品；均匀柔和棚拍白光，超写实真猫摄影毛发细节，无文字无水印，9:16竖屏。",
        appearance_en="a chubby fluffy silver-shaded British Shorthair cat with white coat and subtle silver-grey dorsal stripes, sharp expressive blue-green eyes",
        voice_id="zh-CN-XiaoyiNeural",
        voice_rate="+10%",
        voice_pitch="+6Hz",
        default_states=["高冷掌厨", "眯眼死亡凝视", "暴怒哈气", "缠绷带哭泣"],
    ),
    CharacterProfile(
        id="orange_cat",
        name="胖橘（作死老公）",
        role="常驻男主 / 帮厨受气包",
        personality="憨傻嘴馋、爱帮倒忙、常年缠绷带挨打，闯祸后立刻舔脸撒娇",
        appearance_zh="标准角色定妆参考图，纯白色无缝棚拍背景（#FFFFFF纯白底，无任何墙面、地面杂物或多余阴影），画面中央仅有一只圆滚滚的大橘猫（胖橘），金橘色虎斑条纹，圆脸大腮帮子，表情呆萌狡黠；自然正面端坐全身照，平视镜头，无多余动作，爪子空空如也严禁拿任何道具、食物或饰品；均匀柔和棚拍白光，超写实真猫摄影毛发细节，无文字无水印，9:16竖屏。",
        appearance_en="a plump chubby ginger tabby orange cat with round cheeks and warm orange stripes, goofy mischievous expression",
        voice_id="zh-CN-YunxiNeural",
        voice_rate="+12%",
        voice_pitch="+5Hz",
        default_states=["鬼祟偷笑", "嘴馋流口水", "头缠绷带打石膏", "委屈舔脸撒娇"],
    ),
]

DEFAULT_PROPS: List[PropItem] = [
    PropItem(
        id="cat_litter_scoop",
        name="猫砂铲锅铲",
        category="running_gag",
        description_zh="不锈钢网格猫砂铲，刚铲完猫砂冲水挂墙，下一秒被银渐层顺手拿来当锅铲翻炒/捞肉",
        prompt_zh="一把金属网格不锈钢猫砂铲被当作锅铲在黑铁锅里翻炒菜肴",
        prompt_en="a stainless-steel slotted metal cat litter scoop hilariously used as a cooking spatula inside a sizzling iron wok",
        viral_effect="全系列第一评论区爆梗！观众必刷『那不是猫砂铲吗！』『有味道了』",
    ),
    PropItem(
        id="maotai_jar",
        name="「猫台」酒坛/白酒",
        category="branding",
        description_zh="粗陶棕色酒坛或透明白酒瓶，正面贴着菱形泛黄白纸手写黑体『猫台』二字，既用于烹饪去腥又用于结尾碰杯浇愁",
        prompt_zh="一个棕色粗陶酒坛，正面贴着菱形白纸黑字写着「猫台」",
        prompt_en="a rustic brown ceramic liquor jar with a diamond-shaped paper label reading Chinese characters '猫台' (Meow-tai)",
        viral_effect="强账号视觉符号与谐音梗，形成系列IP辨识度",
    ),
    PropItem(
        id="bageyalu_bottle",
        name="「八格亚露」神秘瓶",
        category="branding",
        description_zh="塑料挤瓶或深色玻璃瓶，贴着白底黑字『八格亚露』标签，可当迷药、蘸料或特调饮品",
        prompt_zh="一个贴着白底黑字「八格亚露」标签的玻璃瓶",
        prompt_en="a bottle labeled with bold Chinese characters '八格亚露' on a white label",
        viral_effect="无厘头恶搞道具，提升二次传播记忆点",
    ),
    PropItem(
        id="bandage_mummy",
        name="绷带木乃伊套装",
        category="costume",
        description_zh="胖橘每次翻车挨揍后的经典战损皮肤：头部缠白绷带、前爪打石膏吊带，甚至全身木乃伊拄木双拐",
        prompt_zh="头部缠着白色纱布绷带、前爪打着石膏吊带甚至拄着简易木双拐的胖橘",
        prompt_en="the chubby orange cat wrapped in white medical bandages around its head and arm sling cast, hobbling on tiny wooden crutches",
        viral_effect="视觉战损递进喜剧，一眼就能让观众笑喷",
    ),
    PropItem(
        id="rural_stove",
        name="柴火土灶与大铁锅木盖",
        category="scene",
        description_zh="农村红砖泥土砌成的柴火土灶，熊熊木柴火苗，黑口大铁锅配十字把手旧木锅盖",
        prompt_zh="农村砖砌柴火土灶上燃着明亮木柴火焰，黑色大铁锅热气腾腾，配厚重十字把手旧木锅盖",
        prompt_en="a traditional rustic Chinese brick wood-fired earthen stove with crackling firewood flames, a large cast-iron wok steaming heavily with a rustic wooden cross-handle lid",
        viral_effect="极致乡土烟火气与AI猫咪超写实画风形成巨大反差萌",
    ),
]

PRESET_DISHES: List[Dict[str, Any]] = [
    {
        "dish": "古法炭烤叫花鸡",
        "ingredient": "老母鸡",
        "ingredient_en": "plump farm hen",
        "hook_style": "鞭炮陷阱炸晕食材",
        "prep_disaster": "胖橘站土堆顶上撒尿和泥被抓现行",
        "ending_style": "大公鸡带两只大鹅上门寻仇抢走大餐，双猫缠绷带喝猫台痛哭",
    },
    {
        "dish": "爆炒辣椒炒鸡",
        "ingredient": "土公鸡",
        "ingredient_en": "country rooster",
        "hook_style": "翻墙扔大炮仗直接把鸡炸成褪毛光鸡",
        "prep_disaster": "胖橘偷吃小米辣生火时一口喷火把厨房烧成废墟",
        "ending_style": "吃辣屁股喷火冲进屋再次烧光房子，废墟前喝猫台痛哭",
    },
    {
        "dish": "铁锅炖大胖头鱼",
        "ingredient": "大胖头鱼",
        "ingredient_en": "huge fresh bighead carp fish",
        "hook_style": "河边钓鱼被大鱼拖下水，自拍炫耀手滑把手机甩河里",
        "prep_disaster": "胖橘敲鱼头敲到媳妇爪子，吹风机把切好的葱花全吹飞",
        "ending_style": "倒半罐盐挨耳光后，雨天摆大桌配猫台看大电视时尚走秀优雅干饭",
    },
    {
        "dish": "砂锅玉米煲老鸡",
        "ingredient": "老母鸡与甜玉米",
        "ingredient_en": "old hen and golden corn cobs",
        "hook_style": "抄网捕鸡反而罩住媳妇，胖橘被抡飞上天从天而降砸晕老母鸡",
        "prep_disaster": "全身绷带拄拐的胖橘抡拐杖帮媳妇打蜜蜂结果把媳妇敲晕，被吊电线杆",
        "ending_style": "胖橘连喝两碗想跑被银渐层一弹弓精准击倒，前面两猫淡定喝汤",
    },
    {
        "dish": "柴火秘制红烧肉",
        "ingredient": "极品五花肉",
        "ingredient_en": "thick layered pork belly slabs",
        "hook_style": "开电动三轮车拍蜜蜂互殴直接翻进泥水沟（倒叙：猪圈偷肉被猪追）",
        "prep_disaster": "抢着切五花肉把菜碗全打翻在地，挨连环耳光",
        "ending_style": "端菜上桌整盘摔地，胖橘狂舔媳妇脸求原谅，两猫淡定蹲地上拌米饭捡着吃",
    },
    {
        "dish": "麻辣爆炒小龙虾",
        "ingredient": "野生大龙虾",
        "ingredient_en": "bucket of live red crayfish",
        "hook_style": "胖橘拿脚趾当诱饵钓龙虾，被十只大钳子夹满全身跳魔性迪斯科",
        "prep_disaster": "刷龙虾时胖橘把整瓶洗衣液当料酒倒进盆里吹出满院泡泡",
        "ending_style": "龙虾被邻居蓝猫顺手端走，胖橘偷吃最辣一只辣到喷射起飞",
    },
    {
        "dish": "炭火滋滋烤羊排",
        "ingredient": "大块带骨羊排",
        "ingredient_en": "meaty lamb ribs rack",
        "hook_style": "两猫伪装成草垛偷羊，被大绵羊一头顶飞撞穿红砖墙",
        "prep_disaster": "胖橘用鼓风机猛吹炭火，把银渐层吹成黑炭非洲猫",
        "ending_style": "羊排烤成黄金流油，大黄狗带着全村土狗围院门，双猫连夜打包上房顶喝猫台",
    },
    {
        "dish": "酸菜铁锅炖大鹅",
        "ingredient": "村霸大白鹅",
        "ingredient_en": "dominant white farm goose",
        "hook_style": "两猫拿着『八格亚露』试图套麻袋偷村霸大鹅，反被大鹅追着满村飞",
        "prep_disaster": "胖橘腌酸菜站在大缸边滑倒掉进酸菜缸，浑身挂满酸菜丝",
        "ending_style": "开锅香气四溢，村霸大鹅竟然从锅盖旁探出头来——原来炖的是萝卜！两猫惊呆",
    },
    {
        "dish": "农家腊肉竹筒焖饭",
        "ingredient": "烟熏腊肉与鲜竹筒",
        "ingredient_en": "smoked Chinese cured pork bacon and green bamboo tubes",
        "hook_style": "砍竹子时胖橘把竹子砍倒砸中蜂窝，两猫被蛰成包子脸狂奔",
        "prep_disaster": "胖橘洗米用力过猛把整盆大米扬成了院子里的漫天大雪",
        "ending_style": "竹筒烤太久砰一声像礼炮炸开，米饭糊了胖橘一脸，银渐层淡定拿勺从它脸上舀着吃",
    },
    {
        "dish": "秘制糖醋大排骨",
        "ingredient": "新鲜大猪排",
        "ingredient_en": "fresh pork spare ribs",
        "hook_style": "菜市场双猫配合，银渐层付钱讲价，胖橘趁机叼走一整扇排骨被肉贩追三条街",
        "prep_disaster": "炒糖色时胖橘把整袋白糖全倒锅里，铁锅直接拉出三米长蜘蛛网拔丝缠住两猫",
        "ending_style": "排骨酸甜诱人，两猫戴上墨镜搬出复古收音机在农村土院里吃出米其林西餐仪式感",
    },
]

# Combinatorial beat pools for arbitrary custom dishes
HOOK_BEATS = [
    {
        "name": "鞭炮奇袭钩子",
        "shot1_action": "胖橘鬼鬼祟祟在泥地上点燃大号红鞭炮，眼神极其认真狡黠，翻墙扔进院子",
        "shot1_en": "chubby orange cat mischievously lighting a chunky red firecracker with a lighter near a brick wall and tossing it over",
        "shot1_sfx": ["lighter_click", "fuse_burn", "firecracker_boom"],
        "shot1_dialogue": "",
        "shot1_sub": "",
        "shot2_action": "一声巨响烟雾散去，目标食材{ingredient}直接被震晕翻白眼，两只猫立刻翻墙扛起猎物狂奔",
        "shot2_en": "cartoonish dramatic puff of white smoke clears revealing stunned {ingredient_en}, orange cat grabs it and vaults back over the brick wall",
        "shot2_sfx": ["explosion_smoke", "cat_evil_laugh"],
        "shot2_dialogue": "到手了，快撤！",
        "shot2_sub": "快撤！",
        "speaker": "orange_cat",
    },
    {
        "name": "三轮翻沟倒叙钩子",
        "shot1_action": "银渐层戴着酷酷的姿势骑着蓝色农用电动三轮车在乡间土路飞驰，胖橘站在后车斗里鬼鬼祟祟伸爪拍向银渐层头顶的蜜蜂",
        "shot1_en": "silver cat driving a dusty blue electric rural tricycle on a country dirt road while orange cat stands in the cargo bed slapping a bee on silver cat's head",
        "shot1_sfx": ["engine_rev", "bee_buzz", "slap_hit"],
        "shot1_dialogue": "你个狗东西！",
        "shot1_sub": "你个狗！",
        "speaker": "silver_cat",
        "shot2_action": "银渐层瞬间暴走弃车回头和胖橘在车斗里疯狂互殴，三轮车失控一头扎进路边泥水沟，两猫滚成泥猴还在打",
        "shot2_en": "both cats furiously wrestling inside the moving tricycle cargo bed, vehicle swerves and flips into a muddy roadside ditch, mud-covered cats still fighting",
        "shot2_sfx": ["crash_splash", "cat_fight_scream"],
        "shot2_dialogue": "",
        "shot2_sub": "愤怒源于半小时前...",
        "sub_style": "caption_white",
    },
    {
        "name": "抄网乌龙天降钩子",
        "shot1_action": "两猫躲在大树后埋伏{ingredient}，银渐层猛扑上去，胖橘举着大号金属抄网冲过来结果一网兜直接把银渐层罩在地上",
        "shot1_en": "silver cat and orange cat ambushing {ingredient_en} behind a tree, orange cat swings a large fishing net but accidentally traps silver cat under the hoop",
        "shot1_sfx": ["whoosh", "boing_fail", "evil_laugh"],
        "shot1_dialogue": "有完没完！",
        "shot1_sub": "有完没完？",
        "speaker": "silver_cat",
        "shot2_action": "暴怒的银渐层抄起网兜反手把胖橘抡圆甩上高空，胖橘在蓝天中划出夸张抛物线尖叫着从天而降，精准砸晕目标{ingredient}",
        "shot2_en": "furious silver cat swings orange cat sky-high with the net, orange cat flies across blue sky and crashes down right onto the {ingredient_en} knocking it out",
        "shot2_sfx": ["whistle_up", "whistle_fall", "heavy_thud", "cat_scream"],
        "shot2_dialogue": "啊——救命！",
        "shot2_sub": "啊——！",
        "speaker": "orange_cat",
    },
    {
        "name": "恶作剧抹嘴开场钩子",
        "shot1_action": "两猫在砖墙拐角盯梢，银渐层一脸冷漠用爪子沾了地上不明污渍，顺手直接抹在胖橘嘴巴上",
        "shot1_en": "silver cat and orange cat peeking around a brick wall corner, silver cat deadpan wipes a paw smudge straight onto orange cat's mouth",
        "shot1_sfx": ["sneaky_tip", "evil_laugh"],
        "shot1_dialogue": "",
        "shot1_sub": "",
        "shot2_action": "胖橘瞪大双眼瞬间呆住，接着疯狂干呕作呕，银渐层淡定收回爪子指着前方的{ingredient}发号施令",
        "shot2_en": "orange cat widens eyes in horror and gags dramatically while silver cat calmly points toward {ingredient_en}",
        "shot2_sfx": ["gag_sound", "cat_meow_sad"],
        "shot2_dialogue": "呕…又是我上？",
        "shot2_sub": "又是你？！",
        "speaker": "orange_cat",
    },
]

CHASE_BEATS = [
    {
        "name": "儿童三轮车大逃亡",
        "action_a": "银渐层拼命蹬着一辆红色儿童三轮车在砖墙乡道上狂飙，胖橘缩在后座死死抱着{ingredient}，大黄狗挣脱铁链在后面疯狂追赶",
        "en_a": "silver cat furiously pedaling a tiny red kids tricycle down a brick-walled village lane, orange cat clinging to the back seat hugging {ingredient_en} while a fierce yellow guard dog chases behind",
        "dialogue_a": "快点！咬屁股了！",
        "sub_a": "快点！",
        "speaker_a": "orange_cat",
        "sfx_a": ["dog_bark_chase", "bike_pedal", "cat_scream"],
        "action_b": "三轮车一个极限漂移摔进自家院子，两猫累瘫在地大口喘气对视一眼，突然站起来默契击掌欢呼",
        "en_b": "the red tricycle drifts sharply into their courtyard and tips over, both cats lie panting on concrete, glance at each other, then jump up for a victorious double high-five",
        "dialogue_b": "",
        "sub_b": "",
        "sfx_b": ["tire_screech", "crash_thud", "cheer_clap"],
        "action_c": "胖橘得意忘形在镜头前炫耀战利品{ingredient}，结果因为站不稳脑袋直接撞在院子木门框上肿起大包",
        "en_c": "orange cat struts proudly showing off {ingredient_en} then clumsily bonks its head on the wooden doorframe",
        "dialogue_c": "",
        "sub_c": "",
        "sfx_c": ["bonk_hit", "evil_laugh"],
    },
    {
        "name": "翻墙偷菜卖队友",
        "action_a": "胖橘头缠绷带臂打石膏，和银渐层偷偷潜入大黄狗看守的院子抢夺{ingredient}，顺手拿配菜砸向狂吠的大黄狗",
        "en_a": "bandaged orange cat and silver cat sneaking into a rural yard guarded by a chained yellow dog to grab {ingredient_en}, tossing vegetables to distract the barking dog",
        "dialogue_a": "稳住，链子够不着！",
        "sub_a": "稳住！",
        "speaker_a": "orange_cat",
        "sfx_a": ["dog_bark_chase", "whoosh"],
        "action_b": "咔嚓一声铁链挣断！两猫抱起{ingredient}疯狂冲向红砖墙，银渐层身手敏捷一跃翻墙逃走，打石膏的胖橘爬墙滑落下来",
        "en_b": "the dog snaps its chain loose, both cats bolt with {ingredient_en} to the red brick wall; silver cat vaults smoothly over while cast-wearing orange cat slips and falls back",
        "dialogue_b": "快救我！别丢下我！",
        "sub_b": "快救我！",
        "speaker_b": "orange_cat",
        "sfx_b": ["chain_snap", "cat_scream", "dog_bark_chase"],
        "action_c": "大黄狗一口叼住胖橘后颈往回拖，胖橘四脚朝天绝望伸爪；转场后胖橘已缠成全身木乃伊拄着双拐一瘸一拐回到院子",
        "en_c": "yellow dog drags helpless orange cat back by the scruff; cut to orange cat fully wrapped like a mummy hobbling back into the courtyard on tiny wooden crutches",
        "dialogue_c": "",
        "sub_c": "",
        "sfx_c": ["cat_meow_sad", "evil_laugh"],
    },
    {
        "name": "菜市场双猫零元购",
        "action_a": "热闹嘈杂的农村露天菜市场肉摊前，银渐层双脚直立抱起胖橘递到案板边，胖橘一口死死咬住最大块{ingredient}",
        "en_a": "busy Chinese outdoor farmers market stall, silver cat stands upright lifting orange cat up to the butcher table so orange cat can chomp onto a huge piece of {ingredient_en}",
        "dialogue_a": "",
        "sub_a": "",
        "sfx_a": ["market_ambient", "chomp_bite"],
        "action_b": "银渐层淡定把胖橘往地上一扔，自己掏出零钱极其礼貌地向摊主买了一小袋配菜，转身就走",
        "en_b": "silver cat calmly drops orange cat onto the wet concrete floor with the giant loot, politely hands cash to the butcher for a tiny bag, and strolls away",
        "dialogue_b": "老板，买这个！",
        "sub_b": "",
        "speaker_b": "silver_cat",
        "sfx_b": ["slap_hit", "evil_laugh"],
        "action_c": "胖橘从地上狼狈爬起，嘴里依然死死叼着比脑袋还大的{ingredient}摇摇晃晃跟在银渐层屁股后面往家赶",
        "en_c": "orange cat scrambles up from the ground still clutching the oversized {ingredient_en} in its mouth, waddling behind silver cat",
        "dialogue_c": "",
        "sub_c": "",
        "sfx_c": ["cat_meow_sad"],
    },
]

PREP_DISASTER_BEATS = [
    {
        "name": "打蜜蜂误伤+吊电线杆",
        "shot1_action": "院子木桌旁银渐层正专注咚咚咚切{ingredient}，一只大马蜂嗡嗡飞来停在银渐层头顶，银渐层吓得僵住不敢动",
        "shot1_en": "silver cat chopping {ingredient_en} earnestly on a rustic wooden cutting board, a buzzing wasp lands right on top of silver cat's head, silver cat freezes in terror",
        "shot1_sfx": ["knife_chop", "bee_buzz"],
        "shot1_dialogue": "别动！我来帮你！",
        "shot1_sub": "别动！",
        "speaker": "orange_cat",
        "shot2_action": "胖橘一脸正义感高举木棍/拐杖全力一挥帮媳妇打蜜蜂，咣当一声把银渐层直接敲翻晕倒在地，蜜蜂安然飞走",
        "shot2_en": "orange cat heroically swings a wooden stick to swat the bee but whacks silver cat straight on the head knocking silver cat out cold on the ground",
        "shot2_sfx": ["heavy_bonk", "cartoon_dizzy", "evil_laugh"],
        "shot2_dialogue": "嘿呀！",
        "shot2_sub": "嘿！",
        "speaker2": "orange_cat",
        "shot3_action": "胖橘拿红塑料盆泼一盆冷水把银渐层浇醒，银渐层瞬间黑化暴走，直接把胖橘五花大绑用滑轮吊在了院子木电线杆半空中",
        "shot3_en": "orange cat splashes a red basin of cold water on silver cat; enraged silver cat ties orange cat up with rope and hoists orange cat high onto a courtyard wooden utility pole",
        "shot3_sfx": ["water_splash", "cat_hiss_angry", "cat_fight_scream", "evil_laugh"],
        "shot3_dialogue": "还做不做饭了？！",
        "shot3_sub": "去你丫的！",
        "speaker3": "silver_cat",
    },
    {
        "name": "吹风机吹葱+猫砂铲神反转",
        "shot1_action": "银渐层在矮木桌上认真咚咚咚把葱姜蒜小米辣切得整整齐齐，胖橘披着毛巾站在旁边拿出吹风机对着自己大吹造型",
        "shot1_en": "silver cat neatly mincing green onions and garlic on a cutting board while orange cat wears a towel around its neck using a hairdryer right next to the board",
        "shot1_sfx": ["knife_chop", "hairdryer_blow"],
        "shot1_dialogue": "",
        "shot1_sub": "",
        "speaker": "orange_cat",
        "shot2_action": "吹风机猛风一歪，把案板上切好的所有葱花蒜末瞬间吹得漫天飞舞全糊在银渐层脸上，银渐层一跃扑过桌子按住胖橘一顿暴揍",
        "shot2_en": "hairdryer blast blows all the minced scallions straight into silver cat's face; silver cat leaps over the table tackling orange cat into a chaotic wrestling brawl",
        "shot2_sfx": ["whoosh", "cat_fight_scream", "slap_hit"],
        "shot2_dialogue": "有完没完？！",
        "shot2_sub": "有完没完！",
        "speaker2": "silver_cat",
        "shot3_action": "【经典彩蛋镜头】胖橘委屈去猫砂盆方便完，认认真真拿不锈钢猫砂铲铲出猫砂倒进垃圾桶，水龙头冲两下挂在红砖墙挂钩上；下一秒银渐层顺手取下猫砂铲带进厨房当锅铲",
        "shot3_en": "signature running gag: orange cat scoops a clump from its litter box using a metal slotted cat litter scoop, rinses it briefly under a yard faucet and hangs it on the brick wall; silver cat immediately grabs the litter scoop to cook with",
        "shot3_sfx": ["scoop_sand", "water_rinse", "evil_laugh"],
        "shot3_dialogue": "",
        "shot3_sub": "",
        "speaker3": "silver_cat",
    },
    {
        "name": "偷吃辣椒喷火烧厨房",
        "shot1_action": "银渐层切好{ingredient}与红彤彤的小米辣，胖橘趁媳妇不注意鬼祟偷抓一把小米辣躲在角落猫抓板上咔嚓咔嚓全塞嘴里",
        "shot1_en": "while silver cat chops {ingredient_en} and red chili peppers, orange cat sneaks a handful of hot red chilies and crunches them secretly on a yellow cat scratcher",
        "shot1_sfx": ["knife_chop", "crunch_eat"],
        "shot1_dialogue": "",
        "shot1_sub": "",
        "speaker": "orange_cat",
        "shot2_action": "土灶前银渐层指着灶膛催促胖橘点火，胖橘憋红了脸深吸一口气，对着灶膛轰隆一声喷出三米长烈焰，直接把整个灶房烧成了冒烟废墟",
        "shot2_en": "silver cat orders orange cat to light the brick stove; orange cat inhales and breathes a massive comic gout of chili fire, accidentally burning the whole rustic kitchen shed into charred ruins",
        "shot2_sfx": ["fire_whoosh", "explosion_smoke", "cat_scream"],
        "shot2_dialogue": "快点火啊！",
        "shot2_sub": "快点火啊！",
        "speaker2": "silver_cat",
        "shot3_action": "两只猫呆坐在焦黑废墟前，突然站起身互相给对方甩巴掌又委屈抱头痛哭，最后银渐层罚胖橘直接仰躺在大铁锅底下啃辣椒当人体燃气灶喷火加热",
        "shot3_en": "both cats sit stunned before the charred kitchen, slap each other in panic, then silver cat makes orange cat lie on its back beneath a tripod wok breathing steady flame like a gas burner",
        "shot3_sfx": ["slap_hit", "cat_meow_sad", "fire_crackle"],
        "shot3_dialogue": "点火！",
        "shot3_sub": "点火",
        "speaker3": "silver_cat",
    },
]

ENDING_BEATS = [
    {
        "name": "村霸上门抢饭+绷带喝猫台",
        "shot1_action": "香喷喷的{dish}刚端上老木桌，两猫刚咽口水准备开吃，院门被砰一声踹开！大公鸡带着两只展翅怒吼的村霸大鹅杀进院子，把两猫逼到红砖墙角一顿疯狂围殴，叼走整盘大餐扬长而去",
        "shot1_en": "just as the steaming {dish} hits the wooden table, the courtyard gate bursts open; a fierce rooster and two giant flapping geese storm in, cornering both cats against the brick wall, beating them up and stealing the feast",
        "shot1_sfx": ["rooster_crow", "goose_honk", "cat_fight_scream"],
        "shot1_dialogue": "上！给我抢！",
        "shot1_sub": "上！",
        "speaker1": "rooster",
        "shot2_action": "黄昏院子里，满头满身缠着白色绷带的银渐层和胖橘坐在空荡荡的木桌前，桌中央摆着棕色陶土「猫台」酒坛，两猫端起粗瓷碗一饮而尽，随后抱在一起仰天放声痛哭",
        "shot2_en": "at dusk, both cats covered in head and arm bandages sit at the empty wooden table with a ceramic '猫台' liquor jar, downing bowls of liquor together before hugging and bawling loudly",
        "shot2_sfx": ["pour_liquid", "clink_bowls", "dramatic_cry"],
        "shot2_dialogue": "",
        "shot2_sub": "",
        "speaker2": "orange_cat",
        "bgm_mood": "dramatic_cry",
    },
    {
        "name": "倒半罐盐+雨中看走秀干饭",
        "shot1_action": "掀开锅盖香气四溢，胖橘热情跑过来帮着撒盐，结果手一抖把半玻璃罐白花花的盐全倒在{dish}上堆成雪山！诡异萨克斯响起，银渐层死亡凝视，胖橘心虚流口水，啪一声被一巴掌扇飞",
        "shot1_en": "orange cat eagerly helps season the steaming {dish} but accidentally dumps half a glass jar of white salt forming a snow pile on top; intense awkward stare down as orange cat drools nervously before silver cat slaps it flying",
        "shot1_sfx": ["pour_salt", "sax_awkward", "slap_hit", "evil_laugh"],
        "shot1_dialogue": "",
        "shot1_sub": "",
        "speaker1": "silver_cat",
        "shot2_action": "画风瞬间突变时尚电音！细雨蒙蒙的农村阳台上摆起老木桌，桌上是热气腾腾的{dish}、陶土「猫台」酒坛与「八格亚露」酒瓶，背后栏杆挂着超大液晶电视播放时尚T台走秀，两猫淡定碰杯优雅干饭",
        "shot2_en": "abrupt stylish shift to trendy runway music: on a rainy rural terrace, both cats sit at a wooden table with steaming {dish}, '猫台' ceramic jar and '八格亚露' bottle while a huge wall-mounted TV behind them plays a fashion runway show; both cats clink bowls and dine like royalty",
        "shot2_sfx": ["pour_liquid", "clink_bowls"],
        "shot2_dialogue": "",
        "shot2_sub": "",
        "speaker2": "silver_cat",
        "bgm_mood": "fashion_runway",
    },
    {
        "name": "摔盘撒娇+蹲地炫饭彩蛋",
        "shot1_action": "胖橘满脸骄傲端着色泽红亮诱人的{dish}放到木桌边缘，一不留神咣当一声整盘菜连盘子直接摔在水泥地上！空气瞬间凝固，银渐层眼神发寒，胖橘立刻扑上去死死抱住媳妇狂舔脸颊撒娇求饶",
        "shot1_en": "orange cat proudly places the glossy delicious {dish} too close to the table edge and the whole plate crashes onto the concrete floor; tense silence until orange cat frantically hugs silver cat and licks her cheek apologetically",
        "shot1_sfx": ["plate_crash", "awkward_silence", "evil_laugh"],
        "shot1_dialogue": "",
        "shot1_sub": "",
        "speaker1": "orange_cat",
        "shot2_action": "下一秒画风爆笑反转：两只猫居然毫不嫌弃直接蹲在水泥地上，各自端着白米饭拿筷子淡定夹起地上的{dish}大口香香炫饭，吃饱后躺在竹椅上打呼噜，胖橘打哈欠喷口气又被银渐层一脚踹下椅子",
        "shot2_en": "hilarious cut: both cats squat unfazed right on the concrete ground holding bowls of steamed white rice and chopsticks, happily eating the dropped {dish} off the floor, followed by napping on bamboo chairs until orange cat yawns bad breath and gets kicked off",
        "shot2_sfx": ["aiyounima_laugh", "chopsticks_eat", "kick_thud"],
        "shot2_dialogue": "哎哟真香！",
        "shot2_sub": "",
        "speaker2": "orange_cat",
        "bgm_mood": "comedy",
    },
    {
        "name": "吃辣喷火再烧房+喝猫台",
        "shot1_action": "色泽诱人的{dish}配着「猫台」上桌，银渐层难得温柔用筷子夹起一大块喂进胖橘嘴里；胖橘嚼了两下眼睛瞪圆，下一秒屁股噗噗喷出熊熊火柱，吓得尖叫冲进屋里把刚修好的房子再次烧成冲天大火",
        "shot1_en": "silver cat tenderly feeds a spicy bite of {dish} to orange cat with chopsticks next to a '猫台' liquor bottle; orange cat's tail bursts into rocket flames from the spice, sprinting into the brick house and setting the whole roof ablaze",
        "shot1_sfx": ["fart_flame", "fire_whoosh", "epic_drums", "cat_scream"],
        "shot1_dialogue": "辣辣辣着火啦！",
        "shot1_sub": "着火啦！",
        "speaker1": "orange_cat",
        "shot2_action": "焦黑冒烟的房梁废墟前，两只被熏得灰头土脸的猫相对而坐，倒满两碗「猫台」闷头一口干了，同时双手抱头撕心裂肺放声大哭",
        "shot2_en": "in front of the smoking charred ruins of their house, soot-covered silver cat and orange cat pour two bowls from the '猫台' jar, chug them down, grab their heads with both paws and wail hysterically",
        "shot2_sfx": ["pour_liquid", "clink_bowls", "dramatic_cry"],
        "shot2_dialogue": "",
        "shot2_sub": "",
        "speaker2": "silver_cat",
        "bgm_mood": "dramatic_cry",
    },
]


def load_ip_bible() -> Dict[str, Any]:
    if IP_BIBLE_FILE.exists():
        try:
            return json.loads(IP_BIBLE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    data = {
        "viral_formula": VIRAL_FORMULA_SUMMARY,
        "scene_style_zh": SCENE_STYLE_ANCHOR_ZH,
        "scene_style_en": SCENE_STYLE_ANCHOR_EN,
        "characters": [c.model_dump() for c in DEFAULT_CHARACTERS],
        "props": [p.model_dump() for p in DEFAULT_PROPS],
        "preset_dishes": PRESET_DISHES,
    }
    save_ip_bible(data)
    return data


def save_ip_bible(data: Dict[str, Any]) -> Dict[str, Any]:
    IP_BIBLE_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return data
