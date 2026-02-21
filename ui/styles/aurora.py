"""Aurora design-system constants.

All colour values, spacing units, font sizes, and category colours
used across the entire UI are defined here as Python constants.
The QSS stylesheet references these same hex values.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Base palette
# ---------------------------------------------------------------------------

BASE_BG = "#09090b"
SURFACE = "rgba(255, 255, 255, 0.02)"
SURFACE_LIGHT = "rgba(255, 255, 255, 0.05)"
GLASS_BG = "rgba(255, 255, 255, 0.02)"
GLASS_BORDER = "rgba(255, 255, 255, 0.05)"

# Gradient stops (disabled essentially)
PURPLE_1 = "#09090b"   
PURPLE_2 = "#09090b"   
PURPLE_3 = "#09090b"   

# Accent
CYAN = "#ffffff"       
CYAN_HOVER = "#ffffff"
CYAN_DIM = "rgba(255, 255, 255, 0.60)"

# Text
TEXT_PRIMARY = "rgba(255, 255, 255, 0.87)"
TEXT_SECONDARY = "rgba(255, 255, 255, 0.60)"
TEXT_DIM = "rgba(255, 255, 255, 0.38)"

# Category colours
CAT_ON_TASK = "#ffffff"
CAT_RELATED = "rgba(255, 255, 255, 0.60)"
CAT_NEUTRAL = "rgba(255, 255, 255, 0.38)"
CAT_DISTRACTING = "#ef4444"

CATEGORY_COLORS: dict[str, str] = {
    "on_task": CAT_ON_TASK,
    "related": CAT_RELATED,
    "neutral": CAT_NEUTRAL,
    "distracting": CAT_DISTRACTING,
}

# Nudge-level colours
NUDGE_GENTLE = "rgba(255,255,255,0.87)"
NUDGE_FIRM = "#ffffff"
NUDGE_STRONG = "#ef4444"

NUDGE_COLORS: dict[str, str] = {
    "gentle": NUDGE_GENTLE,
    "firm": NUDGE_FIRM,
    "strong": NUDGE_STRONG,
}

# ---------------------------------------------------------------------------
# Typography
# ---------------------------------------------------------------------------

FONT_FAMILY = "system-ui, sans-serif"
FONT_MONO = "ui-monospace, monospace"
FONT_SIZE_XS = 11
FONT_SIZE_SM = 12
FONT_SIZE_MD = 14
FONT_SIZE_LG = 18
FONT_SIZE_XL = 24
FONT_SIZE_XXL = 32

# ---------------------------------------------------------------------------
# Spacing & border-radius
# ---------------------------------------------------------------------------

RADIUS_SM = 6
RADIUS_MD = 12
RADIUS_LG = 16
RADIUS_XL = 20

SPACING_XS = 4
SPACING_SM = 8
SPACING_MD = 16
SPACING_LG = 24
SPACING_XL = 32

# ---------------------------------------------------------------------------
# Misc
# ---------------------------------------------------------------------------

SIDEBAR_WIDTH = 56
TRANSITION_MS = 200
ANIMATION_FPS = 60

# Bottom navigation
NAV_PILL_HEIGHT = 52
NAV_ICON_SIZE = 36

# Card styling
CARD_MARGIN = 48
CARD_RADIUS = 20
