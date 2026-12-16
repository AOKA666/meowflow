from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from backend.models import AppSettings

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
PROJECTS_DIR = DATA_DIR / "projects"
STYLES_DIR = DATA_DIR / "styles"
ASSETS_DIR = ROOT_DIR / "assets"
SFX_DIR = ASSETS_DIR / "sfx"
BGM_DIR = ASSETS_DIR / "bgm"
CHARACTERS_DIR = ASSETS_DIR / "characters"
FRONTEND_DIR = ROOT_DIR / "frontend"
SETTINGS_FILE = DATA_DIR / "settings.json"
IP_BIBLE_FILE = DATA_DIR / "ip_bible.json"

for _d in (DATA_DIR, PROJECTS_DIR, STYLES_DIR, ASSETS_DIR, SFX_DIR, BGM_DIR, CHARACTERS_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def mask_secret(val: str) -> str:
    s = (val or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return s[:2] + "****"
    return f"{s[:4]}****{s[-4:]}"


def load_settings() -> AppSettings:
    if SETTINGS_FILE.exists():
        try:
            raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            return AppSettings(**raw)
        except Exception:
            pass
    settings = AppSettings()
    save_settings(settings)
    return settings


def save_settings(settings: AppSettings) -> AppSettings:
    settings.last_saved_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    SETTINGS_FILE.write_text(
        json.dumps(settings.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return settings


def settings_with_status(settings: AppSettings) -> Dict[str, Any]:
    """Return full settings plus explicit masked saved-status flags so UI clearly shows saved keys."""
    data = settings.model_dump()
    data["saved_status"] = {
        "llm_api_key": {"saved": bool(settings.llm_api_key.strip()), "masked": mask_secret(settings.llm_api_key)},
        "relay_api_key": {"saved": bool(settings.relay_api_key.strip()), "masked": mask_secret(settings.relay_api_key)},
        "seedance_api_key": {"saved": bool(settings.seedance_api_key.strip()), "masked": mask_secret(settings.seedance_api_key)},
        "dashscope_api_key": {"saved": bool(settings.dashscope_api_key.strip()), "masked": mask_secret(settings.dashscope_api_key)},
        "kling_access_key": {"saved": bool(settings.kling_access_key.strip()), "masked": mask_secret(settings.kling_access_key)},
        "kling_secret_key": {"saved": bool(settings.kling_secret_key.strip()), "masked": mask_secret(settings.kling_secret_key)},
        "siliconflow_api_key": {"saved": bool(settings.siliconflow_api_key.strip()), "masked": mask_secret(settings.siliconflow_api_key)},
        "tts_api_key": {"saved": bool(settings.tts_api_key.strip()), "masked": mask_secret(settings.tts_api_key)},
        "sfx_api_key": {"saved": bool(settings.sfx_api_key.strip()), "masked": mask_secret(settings.sfx_api_key)},
        "custom_webhook_url": {"saved": bool(settings.custom_webhook_url.strip()), "masked": settings.custom_webhook_url.strip()},
    }
    return data
