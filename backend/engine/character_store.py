from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from backend.config import CHARACTERS_DIR
from backend.engine.viral_dna import load_ip_bible, save_ip_bible
from backend.models import CharacterProfile, Shot


def list_characters() -> List[CharacterProfile]:
    bible = load_ip_bible()
    chars: List[CharacterProfile] = []
    for raw in bible.get("characters", []):
        c = CharacterProfile(**raw)
        # Verify reference image still exists on disk; auto-fallback to bundled assets/characters/<id>.(png|jpg|webp)
        if c.reference_image and not Path(c.reference_image).exists():
            c.reference_image = None
        if not c.reference_image:
            for ext in (".png", ".jpg", ".jpeg", ".webp"):
                cand = CHARACTERS_DIR / f"{c.id}{ext}"
                if cand.exists():
                    c.reference_image = str(cand.resolve())
                    break
        chars.append(c)
    return chars


def save_characters(chars: List[CharacterProfile]) -> List[CharacterProfile]:
    bible = load_ip_bible()
    bible["characters"] = [c.model_dump() for c in chars]
    save_ip_bible(bible)
    return chars


def get_character(char_id: str) -> Optional[CharacterProfile]:
    return next((c for c in list_characters() if c.id == char_id), None)


def upsert_character(payload: Dict[str, Any]) -> CharacterProfile:
    chars = list_characters()
    cid = (payload.get("id") or "").strip() or f"char_{uuid.uuid4().hex[:6]}"
    existing_idx = next((i for i, c in enumerate(chars) if c.id == cid), None)

    if existing_idx is not None:
        base = chars[existing_idx].model_dump()
        for k, v in payload.items():
            if k in base and v is not None:
                base[k] = v
        updated = CharacterProfile(**base)
        chars[existing_idx] = updated
    else:
        payload = dict(payload)
        payload["id"] = cid
        updated = CharacterProfile(**payload)
        chars.append(updated)

    save_characters(chars)
    return updated


def delete_character(char_id: str) -> bool:
    chars = list_characters()
    new_chars = [c for c in chars if c.id != char_id]
    if len(new_chars) == len(chars):
        return False
    # Clean saved ref image if stored in CHARACTERS_DIR
    for ext in (".png", ".jpg", ".jpeg", ".webp"):
        p = CHARACTERS_DIR / f"{char_id}{ext}"
        if p.exists():
            p.unlink(missing_ok=True)
    save_characters(new_chars)
    return True


def set_character_reference_image(char_id: str, image_path: Path) -> Optional[CharacterProfile]:
    chars = list_characters()
    for i, c in enumerate(chars):
        if c.id == char_id:
            c.reference_image = str(image_path.resolve())
            c.use_as_ref = True
            chars[i] = c
            save_characters(chars)
            return c
    return None


def resolve_shot_character_refs(shot: Shot) -> List[Tuple[CharacterProfile, Path]]:
    """
    Match characters appearing in this shot (by shot.characters ID or name mention in prompt)
    and return their active reference photos so image generation locks their exact identity.
    """
    all_chars = list_characters()
    active_with_img = [
        (c, Path(c.reference_image))
        for c in all_chars
        if c.use_as_ref and c.reference_image and Path(c.reference_image).exists()
    ]
    if not active_with_img:
        return []

    matched: List[Tuple[CharacterProfile, Path]] = []
    prompt_blob = f"{shot.title} {shot.visual_action} {shot.image_prompt_zh}"
    shot_ids = set(shot.characters or [])

    for c, img_p in active_with_img:
        short_name = c.name.split("（")[0].split("(")[0].strip()
        if c.id in shot_ids or (short_name and short_name in prompt_blob):
            matched.append((c, img_p))

    # Fallback: if no specific match, attach up to first 2 lead characters with ref photos
    if not matched:
        matched = active_with_img[:2]

    return matched[:4]
