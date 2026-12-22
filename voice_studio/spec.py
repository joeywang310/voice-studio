"""Shared validation constants. Keep native imports out of the agent schema."""

MOODS = {
    "natural": "自然",
    "wonder": "好奇",
    "spark": "惊喜",
    "hush": "悄悄话",
    "tender": "温柔",
}
LANGUAGES = ("chinese", "english")
ID_PATTERN = r"[a-z][a-z0-9_-]{0,39}"
MAX_LINES = 80
MAX_CHARACTERS = 6000
MAX_LINE = 240
MAX_VARIANTS = 6
MAX_ITEMS = 5000
MIN_CLIPS = 3
MAX_CLIPS = 24
MAX_SECONDS = 15
MIN_SECONDS = 0.5
MAX_REFERENCE_SECONDS = 30
MAX_EPOCHS = 12
DEFAULT_EPOCHS = 5
RATE = 24000
BATCH_FIELDS = (
    "id",
    "voice",
    "text",
    "spokenText",
    "seed",
    "tempo",
    "pause",
    "mood",
    "strength",
    "referenceOnly",
)
