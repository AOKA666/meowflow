from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class CharacterProfile(BaseModel):
    id: str
    name: str
    role: str = ""
    personality: str = ""
    appearance_zh: str = ""
    appearance_en: str = ""
    voice_id: str = "zh-CN-YunxiNeural"
    voice_rate: str = "+8%"
    voice_pitch: str = "+4Hz"
    reference_image: Optional[str] = None
    use_as_ref: bool = True
    default_states: List[str] = Field(default_factory=list)


class PropItem(BaseModel):
    id: str
    name: str
    category: Literal["running_gag", "branding", "scene", "costume"]
    description_zh: str
    prompt_zh: str
    prompt_en: str
    viral_effect: str


class StyleProfile(BaseModel):
    """
    Internal learned methodology profile stored silently on disk.
    UI only exposes clean name, sample count, and active selection—never dumps verbose theory.
    """
    style_id: str
    name: str
    sample_count: int = 0
    sample_files: List[str] = Field(default_factory=list)
    avg_duration_sec: float = 88.0
    avg_shot_sec: float = 5.0
    aspect_ratio: str = "9:16"
    is_builtin: bool = False
    created_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M"))
    # Hidden structured rules injected automatically into storyboard generation
    internal_rules: Dict[str, object] = Field(default_factory=dict)


class ShotCue(BaseModel):
    """Timed intra-shot micro-event for 10-45s multi-shot segments (exact subtitle/SFX/dialogue cue)."""
    at_sec: float = 0.5
    dialogue: str = ""
    speaker: str = "orange_cat"
    subtitle_text: str = ""
    subtitle_style: Literal["pop_yellow", "alert_red", "caption_white", "none"] = "pop_yellow"
    sfx_tag: str = ""


class Shot(BaseModel):
    shot_id: int
    act: int = Field(ge=1, le=5)
    act_name: str
    duration_sec: float = 12.0
    title: str
    visual_action: str
    characters: List[str] = Field(default_factory=list)
    props: List[str] = Field(default_factory=list)
    camera_movement: str = "中景固定，轻微手持写实抖动"
    image_prompt_zh: str
    image_prompt_en: str
    video_prompt_zh: str
    video_prompt_en: str
    dialogue: str = ""
    speaker: str = "orange_cat"
    subtitle_text: str = ""
    subtitle_style: Literal["pop_yellow", "alert_red", "caption_white", "none"] = "pop_yellow"
    sfx_tags: List[str] = Field(default_factory=list)
    cues: List[ShotCue] = Field(default_factory=list)
    bgm_mood: Literal["chase", "comedy", "asmr_cook", "awkward", "dramatic_cry", "fashion_runway", "none"] = "comedy"
    viral_hook_note: str = ""
    # Cost optimization: whether this shot needs full AI video or can use cheap I2I + motion
    use_ai_video: bool = True

    image_path: Optional[str] = None
    video_path: Optional[str] = None
    voice_path: Optional[str] = None
    foley_audio_path: Optional[str] = None
    mixed_audio_path: Optional[str] = None
    status: Literal["pending", "generating", "ready", "failed"] = "pending"
    error_message: Optional[str] = None


class VideoProject(BaseModel):
    project_id: str
    title: str
    dish: str
    style_id: str = "builtin_orange_cat_cooking"
    style_name: str = "胖橘夫妇田园做饭"
    hook_style: str = ""
    ending_style: str = ""
    aspect_ratio: Literal["9:16", "16:9"] = "9:16"
    target_duration_sec: float = 84.0
    pacing_mode: Literal["benchmark_10_15s", "happywan_45s", "short_5s"] = "benchmark_10_15s"
    production_mode: Literal["full_auto", "semi_auto"] = "semi_auto"
    status: Literal[
        "draft", "queued", "scripting", "voicing", "visualizing", "composing", "completed", "partial_failed", "failed"
    ] = "draft"
    progress: int = 0
    current_step: str = "准备就绪"
    created_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    updated_at: str = Field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    viral_score: int = 92
    tags: List[str] = Field(default_factory=list)
    cover_title: str = ""
    douyin_caption: str = ""
    used_gags: List[str] = Field(default_factory=list)

    shots: List[Shot] = Field(default_factory=list)
    final_video_path: Optional[str] = None
    jianying_draft_path: Optional[str] = None
    logs: List[str] = Field(default_factory=list)
    error_message: Optional[str] = None


class IdeaItem(BaseModel):
    idea_id: str = ""
    dish: str
    title: str = ""
    punchline: str = ""
    hook: str = ""
    conflict: str = ""
    ending: str = ""
    selected: bool = True


class BrainstormRequest(BaseModel):
    count: int = Field(default=3, ge=1, le=3)
    topic_hint: str = ""
    style_id: str = "builtin_orange_cat_cooking"
    exclude_dishes: List[str] = Field(default_factory=list)


class BatchCreateRequest(BaseModel):
    dishes: List[str] = Field(default_factory=list)
    ideas: List[IdeaItem] = Field(default_factory=list)
    style_id: str = "builtin_orange_cat_cooking"
    auto_run: bool = True
    production_mode: Literal["full_auto", "semi_auto"] = "semi_auto"
    pacing_mode: Literal["benchmark_10_15s", "happywan_45s", "short_5s"] = "benchmark_10_15s"
    shot_count: int = Field(default=7, ge=1, le=20)
    use_llm: bool = True
    ending_preference: Optional[str] = None
    include_cat_litter_scoop: bool = True
    include_maotai_prop: bool = True


class AppSettings(BaseModel):
    # LLM settings
    llm_provider: Literal["builtin_template", "openai_compatible"] = "builtin_template"
    llm_base_url: str = "https://api.deepseek.com/v1"
    llm_api_key: str = ""
    llm_model: str = "deepseek-chat"

    # Visual generation settings (Decoupled Image Engine vs Video Engine!)
    image_provider: Literal[
        "openai_relay",
        "dashscope_wanx",
        "siliconflow_image",
        "preview_animatic",
        "custom_webhook",
    ] = "openai_relay"
    video_provider: Literal[
        "volc_seedance",
        "dashscope_wanx",
        "dashscope_happywan",
        "kling_api",
        "custom_webhook",
        "manual_only",
    ] = "volc_seedance"
    # Legacy field kept for backward compatibility
    visual_provider: Literal[
        "preview_animatic",
        "openai_relay",
        "dashscope_wanx",
        "kling_api",
        "siliconflow_image",
        "custom_webhook",
    ] = "dashscope_wanx"

    # OpenAI Relay Image Provider (supports Responses API + character reference images)
    relay_base_url: str = "https://zapi.deuo.top/v1"
    relay_api_key: str = ""
    relay_model: str = "gpt-6.1-sol"
    relay_wire_api: Literal["responses", "images_api", "chat_completions"] = "responses"
    relay_extra_headers_json: str = '{"x-openai-actor-authorization": "local-image-extension"}'
    use_character_refs: bool = True

    # Low-cost hybrid toggle: default False so all shots generate AI video unless user explicitly opts in
    low_cost_hybrid_mode: bool = False
    default_production_mode: Literal["full_auto", "semi_auto"] = "semi_auto"
    default_pacing_mode: Literal["benchmark_10_15s", "happywan_45s", "short_5s"] = "benchmark_10_15s"

    # Volcengine Ark / Third-party Seedance I2V API
    seedance_base_url: str = "https://ark.cn-beijing.volces.com/api/v3"
    seedance_api_key: str = ""
    seedance_model: str = "doubao-seedance-2-5-flash"
    seedance_resolution: Literal["480p", "720p", "1080p"] = "720p"
    seedance_generate_audio: bool = False

    # Alibaba Cloud DashScope (Wan 2.6 I2V/R2V + HappyWan 45s)
    dashscope_api_key: str = ""
    dashscope_base_url: str = "https://dashscope.aliyuncs.com"
    dashscope_t2i_model: str = "wanx2.1-t2i-turbo"
    dashscope_i2v_model: str = "wan2.6-i2v-flash"
    dashscope_resolution: Literal["480P", "720P", "1080P"] = "720P"
    dashscope_audio: bool = False
    happywan_model: str = "happywan"
    happywan_resolution: Literal["480P", "720P", "1080P"] = "480P"
    kling_access_key: str = ""
    kling_secret_key: str = ""
    kling_base_url: str = "https://api.klingai.com"
    siliconflow_api_key: str = ""
    siliconflow_image_model: str = "Kwai-Kolors/Kolors"
    custom_webhook_url: str = ""

    # Audio / TTS / Natural SFX settings
    tts_provider: Literal["edge_tts", "openai_tts", "minimax_tts"] = "edge_tts"
    tts_api_key: str = ""
    tts_base_url: str = "https://api.openai.com/v1"
    sfx_provider: Literal[
        "custom_only",
        "fal_mmaudio",
        "elevenlabs",
        "local_webhook",
        "none",
        "builtin_synth",
    ] = "custom_only"
    sfx_api_key: str = ""
    sfx_api_base_url: str = ""
    preserve_video_audio: bool = True
    video_audio_volume: float = 0.85
    use_builtin_synth_bgm: bool = False
    tts_voices: Dict[str, str] = Field(default_factory=lambda: {
        "silver_cat": "zh-CN-XiaoyiNeural",
        "orange_cat": "zh-CN-YunxiNeural",
        "narrator": "zh-CN-YunyangNeural",
        "neighbor_cat": "zh-CN-YunjianNeural",
        "rooster": "zh-CN-liaoning-XiaobeiNeural",
    })
    bgm_volume: float = 0.22
    sfx_volume: float = 0.85
    voice_volume: float = 1.25

    # Video compositor settings
    video_width: int = 1080
    video_height: int = 1920
    video_fps: int = 30
    black_fade_transition: bool = True
    upscale_low_res: bool = True
    burn_subtitles: bool = True
    auto_export_jianying: bool = True
    jianying_drafts_dir: str = ""
    max_concurrent_jobs: int = 2
    last_saved_at: str = ""
