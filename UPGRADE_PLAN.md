# MewFlows v3.0 对标级系统改造执行方案

> **用途说明**：本文档基于对 5 条百万爆款「胖橘夫妇田园做饭短剧」的逐帧与 `ffprobe / blackdetect` 逆向分析，结合前期真实 API 跑通踩坑经验，整理为可直接交由 AI 编码助手按步骤落地的工程改造说明书。
> **执行原则**：保持当前浅色极简创作台 UI 风格（不展示方法论墙、无闪屏、API 密钥持久保存且显示已保存），以 **「10–15 秒多镜头长段对标流 + 单镜可控重转 + 极低综合成本」** 为核心目标。

---

## 一、对标逆向结论与改造核心方向

对标爆款样片（如《古法叫花鸡》106.2s）的真实生产结构：
- **不是 10–12 段 5 秒碎片拼凑**，而是 **7–9 段 × 10–15 秒多镜头连续小桥段**（每段内自动包含 2–3 个连贯切镜，如「撒尿和泥 → 闻爪 → 对视 → 土堆互殴」一气呵成）；
- **段与段之间**采用极干净的 **`0.10s–0.15s` 黑场叠化转场**，彻底掩盖跨段背景微漂移；
- **音频结构**以无声/弱原声视频 + 精准踩点喜剧音效（耳光、鹅笑、猫惨叫、做饭 Foley）+ 少量大黄字花字为主；
- **模型选型最优解**：
  - 编剧：`deepseek-chat`（< ¥0.01/条）
  - 首帧图：`中转站 gpt-6.1-sol`（自动附带角色库纯白底参考图，锁死猫脸）
  - 图生视频：支持 **Seedance 2.5 Flash（10–15s/30s，折扣平台低至 ¥0.05/s）**、**阿里百炼 `wan2.6-i2v-flash` / `wan2.6-r2v-flash`（15s 多镜头 + 无声省半价）**、**阿里百炼 `happywan`（480P ¥0.30/s + 本地免费超分，单次直出最长 45s）**。

---

## 二、6 大改造模块（按优先级 P0 → P2）

### 模块 1（P0）：升级分镜节奏为「三档模式」，默认 10–15 秒对标多镜头长段

**涉及文件**：`backend/models.py`、`backend/engine/storyboard.py`、`backend/engine/pipeline.py`、`frontend/index.html`、`frontend/app.js`

1. **数据模型变更（`backend/models.py`）**：
   - `BatchCreateRequest` 新增：
     ```python
     pacing_mode: Literal["benchmark_10_15s", "happywan_45s", "short_5s"] = "benchmark_10_15s"
     ```
   - `Shot` 新增可选段内微事件列表（支撑 10–15 秒长段内的多点音效与花字精准踩点）：
     ```python
     class ShotCue(BaseModel):
         at_sec: float = 0.5
         dialogue: str = ""
         speaker: str = "orange_cat"
         subtitle_text: str = ""
         subtitle_style: Literal["pop_yellow", "alert_red", "caption_white", "none"] = "pop_yellow"
         sfx_tag: str = ""

     # Shot 内新增字段：
     cues: List[ShotCue] = Field(default_factory=list)
     ```
2. **分镜编剧逻辑升级（`backend/engine/storyboard.py`）**：
   - **`benchmark_10_15s`（默认对标模式）**：
     - 全片拆为 **6–8 个完整喜剧小桥段**（每段 `duration_sec` 为 `10.0` 或 `12.0` 或 `15.0`，总时长 75–95s）；
     - `image_prompt_zh`：严格遵守 **第 0 秒纯静态起势定格画面**（只画动作发生前静止瞬间，绝不画连续动作）；
     - `video_prompt_zh`：升级为 **段内多机位时间戳剧本**，例如：
       `[0-4s] 中景，胖橘拿「八格亚露」瓶靠近鸡窝；[4-9s] 近景，强行喂鸡后母鸡晕倒；[9-13s] 中景，胖橘套上绿网袋拖走，手持微晃写实物理`。
     - 每段自动生成 2–3 条 `cues`（精确标注第几秒弹花字、第几秒播耳光/鹅笑音效）。
   - **`happywan_45s`（长段直出模式）**：
     - 全片拆为 **1–2 段（每段 30–45 秒）**，直接生成带 `[00:00-00:06]` 完整时间戳 + 原生声音描写的 HappyWan 专属剧本，并自动绑定角色库纯白底图，支持一键复制或直调百炼 `happywan` API。
   - **`short_5s`（兼容模式）**：保留原有的 8–12 镜 × 5 秒模式。
3. **前端创作工坊（`frontend/index.html`、`frontend/app.js`）**：
   - 将顶部「镜头数」下拉框替换为更直观的 **「成片节奏模式」** 下拉框：
     - `对标长段：7段×10-15秒多镜头（推荐）`
     - `HappyWan直出：2段×35-45秒`
     - `经典切片：10镜×5秒`

---

### 模块 2（P0）：单镜「重转视频」按钮 + 取消默认跳过混淆 + 费用透明弹窗

**涉及文件**：`backend/main.py`、`backend/models.py`、`backend/engine/visual_engine.py`、`frontend/app.js`

1. **新增单镜强制重转视频接口（`backend/main.py`）**：
   - `POST /api/projects/{project_id}/shots/{shot_id}/regenerate-video`
   - 仅对该 `shot_id` 调用 `generate_shot_video_from_image(shot, proj, pdir, force_regenerate=True)`，绝不触碰其他镜头。
2. **前端分镜卡片操作升级（`frontend/app.js`）**：
   - 每镜卡片左侧按钮统一为 3 个清晰操作：
     - `重画首帧`（先自动保存最新 `image_prompt_zh`，仅重画首帧图）
     - `重转视频`（先自动保存最新 `video_prompt_zh` 与 `duration_sec`，仅强制重转这一镜视频，局部无闪烁刷新）
     - `替换素材`（本地上传图片或 mp4 覆盖）
3. **修复“低成本动静混合”导致的误解**：
   - `AppSettings.low_cost_hybrid_mode` 默认改为 `False`（默认全镜头勾选 `use_ai_video=True`，避免用户误以为未勾选的 3 镜生成失败）；
   - 如用户手动开启「省钱动静混合模式」，在被跳过的镜头卡片上明确显示灰色徽章 **`静态运镜（已省视频费）`**，而不是留空让人误以为失败。
4. **点击「② 确认转视频并合成」前弹出精准账单确认**：
   - 前端计算：`待新生成 M 镜（共 X 秒），已存在视频将自动跳过 N 镜不重复扣费`，给出当前所选模型的预估费用区间，用户确认后再发请求。

---

### 模块 3（P0）：视频引擎全面适配 10–15s 多镜头与 HappyWan / Wan2.6-R2V / Seedance 2.5

**涉及文件**：`backend/models.py`、`backend/engine/visual_engine.py`、`frontend/index.html`、`frontend/app.js`

1. **阿里百炼通义万相升级（`dashscope_wanx`）**：
   - **图生视频（`wan2.6-i2v-flash` / `wan2.6-i2v`）**：
     - 根据 `shot.duration_sec` 动态传 `duration`（映射至模型支持的 `5` / `10` / `15` 秒）；
     - 当 `duration >= 10` 时自动传 `"shot_type": "multi"`（开启官方智能多镜头切镜）；
     - 增加配置项 `dashscope_audio: bool = False`（默认无声省 50%，允许用户按需勾选开启原生音效）。
   - **参考生视频（`wan2.6-r2v-flash`）**：
     - 支持直接将角色库纯白底图作为 `reference_images` 传入，跳过每镜单独画首帧图，直接出 10–15 秒多镜头。
   - **HappyWan 原生适配器（`dashscope_happywan`）**：
     - 调用百炼 `happywan` / `happywan-prime`，自动附带角色库所有启用角色的纯白底参考图（只传参考图不传参考视频，避免输入秒数双重计费）；
     - 支持选择 `480P`（¥0.30/s，性价比最高）或 `720P`（¥0.60/s），单次直出 15–45 秒带原生音画同步视频。
2. **Seedance API 升级（`volc_seedance`）**：
   - `duration` 上限放开至 `4–15` 秒（或 `30` 秒，适配 `doubao-seedance-2-5-flash` / `doubao-seedance-2-5`）；
   - `content` 数组支持同时传 `first_frame`（本镜首帧图）+ 角色库 `reference_image`（锁定长段动作中不换脸）。

---

### 模块 4（P1）：剪映级 0.12s 黑场转场 + 480P 免费本地超分 + 长段多点音频/字幕卡点

**涉及文件**：`backend/engine/video_composer.py`、`backend/engine/audio_engine.py`

1. **1:1 复刻对标「0.12s 黑场转场」**（`video_composer.py`）：
   - 在 `_render_single_shot_clip` 中为每个片段自动叠加：
     - 非首镜开头：`fade=t=in:st=0:d=0.12`
     - 非尾镜结尾：`fade=t=out:st={dur-0.12}:d=0.12`
   - 彻底消除不同镜头间背景微差异带来的生硬跳切感（可在接口配置里开关）。
2. **480P 低成本高清增强滤镜**（`video_composer.py`）：
   - 当输入视频分辨率低于 720p（如 HappyWan 480P 或 Seedance 480P）时，自动启用 `scale=1080:1920:flags=lanczos,unsharp=5:5:0.75:3:3:0.4` 轻量锐化上采样，保证抖音竖屏毛发清晰度，直接省 50% API 成本。
3. **长段多时间点音频与字幕混音**（`audio_engine.py` & `video_composer.py`）：
   - 当 `shot.cues` 非空时，按每条 cue 的 `at_sec` 精确 `adelay` 合成对应 TTS 短台词与 SFX 音效，并在 `subtitles.ass` 中按 `cursor + cue.at_sec` 精准弹出大黄字/红字花字；
   - 若视频本身带有原生音频（如 HappyWan 或开启了 `generate_audio=True`），提供原声混合保留选项（`keep_source_audio: bool`，原声音量 0.85 + 搞笑音效叠加 0.9 + 轻 BGM 0.15），不再覆盖掉模型生成的切菜炒菜原声！

---

### 模块 5（P1）：中转站生图稳定性加固（防 502 与防覆盖好图）

**涉及文件**：`backend/engine/visual_engine.py`

1. **自动重试机制**：
   - 在 `_generate_openai_relay_image` 中针对 `HTTP 429 / 500 / 502 / 503 / 504` 以及“流式空包（`流式响应未包含图片数据`）”增加 **自动重试 2 次**（退避等待 `3s → 6s`）。
2. **失败不覆盖已有真图**：
   - 在 `generate_shot_image_only` 的 `except` 分支中：如果该镜头原先已经存在 `_keyframe.png` 或 `_custom.*` 真实图片，**严禁回退覆盖成 `shot_XX_card.jpg` 分镜文字卡**，只把报错写入 `shot.error_message` 提示用户单点重画即可。

---

### 模块 6（P2）：批量并发与后台任务健壮性

**涉及文件**：`backend/engine/pipeline.py`

- 对 `run_stage_images` / `run_stage_videos` 的外层加上 `try/except` 兜底，防止任意未捕获异常导致项目永久卡在 `visualizing` 状态；
- 当整个项目只有部分镜头成功、部分镜头失败时，项目状态清晰标记为 `partial_failed` 或 `draft` 并在横幅提示“8/10 成功，2 镜失败可单独重试”，支持一键「仅重试失败镜头」。

---

## 三、分步执行顺序与验收清单（交给我执行时直接照此推进）

### 执行顺序
1. **Step 1**：更新 `backend/models.py`、`backend/config.py`（新增 `pacing_mode`、`ShotCue`、`dashscope_audio`、`keep_source_audio`、`black_fade_transition`，调整 `low_cost_hybrid_mode` 默认值为 `False`）。
2. **Step 2**：升级 `backend/engine/storyboard.py`（支持 `benchmark_10_15s` 与 `happywan_45s` 双新模式 + 自动产出段内多时间戳脚本与 `cues`）。
3. **Step 3**：升级 `backend/engine/visual_engine.py`（中转站 502 自动重试 + 失败保护不覆盖真图；Wan 2.6 `10-15s multi-shot`、HappyWan 480P/720P 多图参考、Seedance 15-30s + 参考图适配）。
4. **Step 4**：升级 `backend/engine/audio_engine.py` 与 `backend/engine/video_composer.py`（多时间点 `cues` 混音/字幕、保留视频原声开关、`0.12s` 剪映黑场转场、480P 锐化上采样）。
5. **Step 5**：更新 `backend/main.py` 与 `frontend/`（新增单镜 `重转视频` 接口与按钮、节奏模式选择、确认弹窗费用预估、`静态运镜` 状态徽章）。
6. **Step 6**：端到端自动化验证测试。

### 验收标准（全部通过才算完工）
- [ ] 新建 `benchmark_10_15s` 项目：产出 7–8 段（每段 10–15s），每段 `image_prompt_zh` 为纯静态第 0 秒起势，`video_prompt_zh` 含段内多机位时间戳，`cues` 含多时间点花字与音效。
- [ ] 新建 `happywan_45s` 项目：产出 1–2 段完整 30–45s 剧本，可直接一键复制或调用 `happywan`。
- [ ] 单镜点击「重转视频」：自动先保存修改后的 `video_prompt_zh`，仅重跑该镜不碰其他镜头，页面局部无闪烁刷新。
- [ ] 点击「② 确认转视频并合成」：弹窗准确显示“将跳过 N 镜已有视频，仅生成 M 镜共 X 秒”。
- [ ] 中转站模拟 502 失败：自动重试 2 次；彻底失败时不覆盖已有 `_keyframe.png`。
- [ ] FFmpeg 成片实测：`ffprobe` 验证 1080×1920 30fps、`blackdetect` 检出各段间 `0.12s` 丝滑黑场转场、多点花字与原声/音效混音正常。
