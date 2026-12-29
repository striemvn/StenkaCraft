import os


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc


BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

# These are product features, not host-specific settings. Keeping the list
# fixed prevents stale environment variables on hosting platforms from
# silently hiding newly supported tile counts.
ALLOWED_PARTS = (3, 4, 6, 8, 9, 10, 12, 16)
# Both layouts are part of the supported product behavior.
SUPPORTED_COLUMNS = (2, 3)
TILE_W = _int_env("TILE_W", 1080)
TILE_H = _int_env("TILE_H", 1350)
STORY_W = _int_env("STORY_W", 1080)
STORY_H = _int_env("STORY_H", 1920)
TOP_OFFSET = _int_env("TOP_OFFSET", 285)
GAP = _int_env("GAP", 6)

MAX_UPLOAD_MB = _int_env("MAX_UPLOAD_MB", 12)
MAX_IMAGE_PIXELS = _int_env("MAX_IMAGE_PIXELS", 8_000_000)
JPEG_QUALITY = _int_env("JPEG_QUALITY", 94)
BLUR_RADIUS = _int_env("BLUR_RADIUS", 32)

if any(not any(parts % cols == 0 for cols in SUPPORTED_COLUMNS) for parts in ALLOWED_PARTS):
    raise ValueError("Every supported tile count must fit at least one supported column layout")
if min(TILE_W, TILE_H, STORY_W, STORY_H, MAX_UPLOAD_MB, MAX_IMAGE_PIXELS) < 1:
    raise ValueError("Image dimensions and upload/pixel limits must be positive")
if STORY_W < TILE_W or STORY_H < TILE_H:
    raise ValueError("Story canvas must be at least as large as one tile")
if GAP < 0:
    raise ValueError("GAP cannot be negative")
if not 0 <= TOP_OFFSET <= STORY_H - TILE_H:
    raise ValueError("TOP_OFFSET places the tile outside the story canvas")
if not 1 <= JPEG_QUALITY <= 100:
    raise ValueError("JPEG_QUALITY must be between 1 and 100")
if BLUR_RADIUS < 0:
    raise ValueError("BLUR_RADIUS cannot be negative")
