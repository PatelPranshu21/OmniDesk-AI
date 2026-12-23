import base64
import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.message import Message

# Matches Meta's Base64-decoded Instagram DM IDs:
#   new_ig_dm_item:1:IGMessageID:<ig_account_id>:<thread_id>:<msg_id>
#   ig_dm_item:1:IGMessageID:<ig_account_id>:<thread_id>:<msg_id>
# Tolerates Meta's occasional 1-2 byte encoding quirks in the literal prefix while
# strictly requiring the 3-part numeric IGMessageID tuple.
_CANONICAL_IG_RE = re.compile(
    r"^(?:new_)?ig_dm_item:\d+:IGMessageID:(\d{6,}:\d{6,}:\d{6,})$"
)

_META_Z_UNESCAPE = {"A": "Z", "B": "+", "C": "/", "D": "="}
_META_Z_RE = re.compile(r"Z([ABCD])")


def _decode_meta_b64(raw: str) -> str | None:
    """Decodes Meta's Z-escaped Base64 (ZA->Z, ZB->+, ZC->/, ZD->=) or standard Base64."""
    for candidate in (
        _META_Z_RE.sub(lambda m: _META_Z_UNESCAPE[m.group(1)], raw),
        raw,
    ):
        padded = candidate + ("=" * ((4 - len(candidate) % 4) % 4))
        try:
            decoded = base64.b64decode(padded, validate=True).decode("utf-8")
            if _CANONICAL_IG_RE.match(decoded):
                return decoded
        except Exception:
            continue
    return None


def extract_canonical_ig_message_id(raw_mid: str | None) -> str | None:
    """Safely extracts the canonical 3-part numeric IGMessageID from a Meta Instagram mid.

    Supports both Send API (`new_ig_dm_item`) and webhook (`ig_dm_item`) Z-escaped or standard Base64 formats.
    Returns None for invalid Base64, non-Instagram IDs, or malformed/incomplete suffixes.
    """
    if not raw_mid or not isinstance(raw_mid, str):
        return None

    cleaned = raw_mid.strip()
    if len(cleaned) < 20:
        return None

    decoded = _decode_meta_b64(cleaned)
    if not decoded:
        return None

    match = _CANONICAL_IG_RE.match(decoded)
    return match.group(1) if match else None


def resolve_instagram_message(
    db: Session,
    org_id: uuid.UUID,
    channel_id: uuid.UUID,
    platform_message_id: str,
    direction: str | None = None,
) -> tuple[Message | None, str]:
    """Resolves an Instagram message within (org_id, channel_id).

    Priority 1: Exact platform_message_id match.
    Priority 2: Canonical IGMessageID match (new_ig_dm_item <-> ig_dm_item).
    """
    exact_stmt = select(Message).where(
        Message.organization_id == org_id,
        Message.channel_id == channel_id,
        Message.platform_message_id == platform_message_id,
    )
    if direction:
        exact_stmt = exact_stmt.where(Message.direction == direction)

    exact = db.scalar(exact_stmt)
    if exact:
        return exact, "exact"

    target_canonical = extract_canonical_ig_message_id(platform_message_id)
    if not target_canonical:
        return None, "none"

    cand_stmt = (
        select(Message)
        .where(
            Message.organization_id == org_id,
            Message.channel_id == channel_id,
            Message.platform_message_id.is_not(None),
        )
        .order_by(Message.created_at.desc())
        .limit(200)
    )
    if direction:
        cand_stmt = cand_stmt.where(Message.direction == direction)

    for candidate in db.scalars(cand_stmt).all():
        if extract_canonical_ig_message_id(candidate.platform_message_id) == target_canonical:
            return candidate, "canonical_ig_id"

    return None, "none"
