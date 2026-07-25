"""
constants.py — كل الألوان والثوابت والإعدادات + نظام السمات (Dark / Light)
"""
from pathlib import Path
import sys

# ── App info ──────────────────────────────────────────────────────────────────
APP_NAME    = "Omar Gym Manager System"
APP_VERSION = "4.0"
DB_FILE     = "gym_manager.db"

# ── Paths ─────────────────────────────────────────────────────────────────────
BARCODES_DIR = Path("barcodes")
PHOTOS_DIR   = Path("photos")
BACKUP_DIR   = Path("backups")
MAX_BACKUPS  = 7

# ══════════════════════════════════════════════════════════════════════════════
#  THEME SYSTEM
# ══════════════════════════════════════════════════════════════════════════════

THEMES = {
    "dark": {
        "BG_DEEP":     "#050510",
        "BG_DARK":     "#080818",
        "BG_CARD":     "#0e0e22",
        "BG_CARD2":    "#111128",
        "BG_PANEL":    "#0a0a1a",
        "BG_SIDEBAR":  "#07070f",

        "NEON":        "#39FF14",
        "NEON_DIM":    "#1f8c0a",
        "CYAN":        "#00E5FF",
        "GOLD":        "#FFD700",
        "ORANGE":      "#FF8C00",
        "RED":         "#FF3333",
        "RED_DIM":     "#3a0808",
        "PURPLE":      "#9B59FF",
        "GREEN_ROW":   "#0a1a0a",

        "BORDER":      "#1a1a35",
        "BORDER_LIT":  "#252545",
        "BORDER_OK":   "#1a3a1a",

        "TEXT_MID":    "#999999",
        "TEXT_DIM":    "#555577",

        "CTK_MODE":    "dark",
    },
    "light": {
        "BG_DEEP":     "#F0F2F5",
        "BG_DARK":     "#E8EBF0",
        "BG_CARD":     "#FFFFFF",
        "BG_CARD2":    "#F5F7FA",
        "BG_PANEL":    "#EDF0F5",
        "BG_SIDEBAR":  "#E0E4EC",

        "NEON":        "#0D8A00",
        "NEON_DIM":    "#2AAD1B",
        "CYAN":        "#0080AA",
        "GOLD":        "#B8860B",
        "ORANGE":      "#D46A00",
        "RED":         "#D42020",
        "RED_DIM":     "#FFE0E0",
        "PURPLE":      "#6C3FB5",
        "GREEN_ROW":   "#E8F5E9",

        "BORDER":      "#C8CDD5",
        "BORDER_LIT":  "#B0B5C0",
        "BORDER_OK":   "#A5D6A7",

        "TEXT_MID":    "#555555",
        "TEXT_DIM":    "#888899",

        "CTK_MODE":    "light",
    },
}

# ── Current theme name (default) ──
CURRENT_THEME = "dark"

# ── Active color values (start with dark) ─────────────────────────────────────
BG_DEEP    = "#050510"
BG_DARK    = "#080818"
BG_CARD    = "#0e0e22"
BG_CARD2   = "#111128"
BG_PANEL   = "#0a0a1a"
BG_SIDEBAR = "#07070f"

NEON       = "#39FF14"
NEON_DIM   = "#1f8c0a"
CYAN       = "#00E5FF"
GOLD       = "#FFD700"
ORANGE     = "#FF8C00"
RED        = "#FF3333"
RED_DIM    = "#3a0808"
PURPLE     = "#9B59FF"
GREEN_ROW  = "#0a1a0a"

BORDER      = "#1a1a35"
BORDER_LIT  = "#252545"
BORDER_OK   = "#1a3a1a"

TEXT_MID    = "#999999"
TEXT_DIM    = "#555577"

# ── Fonts ─────────────────────────────────────────────────────────────────────
FA     = ("Cairo", 14)
FA_SM  = ("Cairo", 12)
FA_LG  = ("Cairo", 18, "bold")
FA_XL  = ("Cairo", 22, "bold")
MONO   = ("Courier New", 12)

# ── WhatsApp templates ────────────────────────────────────────────────────────
WA_TEMPLATES = {
    "expiry_3":  "مرحباً {name} 👋\nنذكرك أن اشتراكك في {gym} سينتهي خلال 3 أيام بتاريخ {date}.\nنتمنى تجديده قريباً 💪",
    "expiry_7":  "مرحباً {name} 👋\nاشتراكك في {gym} سينتهي خلال 7 أيام بتاريخ {date}.\nلا تفوّت الاستمرار معنا 🏋",
    "expired":   "مرحباً {name} 👋\nاشتراكك في {gym} قد انتهى بتاريخ {date}.\nنسعد بعودتك — تواصل معنا للتجديد 💪",
    "debt":      "مرحباً {name} 👋\nنذكرك بوجود مبلغ متبقي بقيمة {debt} ج.م في {gym}.\nنرجو التسوية في أقرب وقت 🙏",
}

# ── Color variable names that get swapped on theme change ─────────────────────
_COLOR_KEYS = [
    "BG_DEEP", "BG_DARK", "BG_CARD", "BG_CARD2", "BG_PANEL", "BG_SIDEBAR",
    "NEON", "NEON_DIM", "CYAN", "GOLD", "ORANGE", "RED", "RED_DIM",
    "PURPLE", "GREEN_ROW",
    "BORDER", "BORDER_LIT", "BORDER_OK",
    "TEXT_MID", "TEXT_DIM",
]


def apply_theme(theme_name: str):
    """
    Apply a theme globally. Updates this module's globals and all
    modules that did `from constants import *`.
    """
    global CURRENT_THEME
    if theme_name not in THEMES:
        return
    CURRENT_THEME = theme_name
    palette = THEMES[theme_name]

    # 1) Update this module's own globals
    this_module = sys.modules[__name__]
    for key in _COLOR_KEYS:
        setattr(this_module, key, palette[key])

    # 2) Update every other loaded module that imported our color names
    for mod_name, mod in list(sys.modules.items()):
        if mod is None or mod is this_module:
            continue
        for key in _COLOR_KEYS:
            if hasattr(mod, key):
                try:
                    setattr(mod, key, palette[key])
                except (AttributeError, TypeError):
                    pass

    # 3) Update customtkinter appearance mode
    try:
        import customtkinter as ctk
        ctk.set_appearance_mode(palette.get("CTK_MODE", "dark"))
    except Exception:
        pass


def get_current_theme() -> str:
    """Return the currently active theme name."""
    return CURRENT_THEME


# ══════════════════════════════════════════════════════════════════════════════
#  MONKEY PATCH CUSTOMTKINTER INPUTS TO SUPPORT LIGHT/DARK TEXT COLORS AUTOMATICALLY
# ══════════════════════════════════════════════════════════════════════════════
try:
    import customtkinter as ctk

    # 1) Patch CTkEntry
    original_entry_init = ctk.CTkEntry.__init__
    def patched_entry_init(self, *args, **kwargs):
        if "text_color" in kwargs:
            val = kwargs["text_color"]
            if val in ("#fff", "#ffffff", "white", "#FFFFFF"):
                kwargs["text_color"] = ("#000000", "#ffffff")
        else:
            kwargs["text_color"] = ("#000000", "#ffffff")
        original_entry_init(self, *args, **kwargs)
    ctk.CTkEntry.__init__ = patched_entry_init

    # 2) Patch CTkComboBox
    original_combo_init = ctk.CTkComboBox.__init__
    def patched_combo_init(self, *args, **kwargs):
        if "text_color" in kwargs:
            val = kwargs["text_color"]
            if val in ("#fff", "#ffffff", "white", "#FFFFFF"):
                kwargs["text_color"] = ("#000000", "#ffffff")
        else:
            kwargs["text_color"] = ("#000000", "#ffffff")

        if "dropdown_text_color" in kwargs:
            val = kwargs["dropdown_text_color"]
            if val in ("#fff", "#ffffff", "white", "#FFFFFF"):
                kwargs["dropdown_text_color"] = ("#000000", "#ffffff")
        else:
            kwargs["dropdown_text_color"] = ("#000000", "#ffffff")
        original_combo_init(self, *args, **kwargs)
    ctk.CTkComboBox.__init__ = patched_combo_init

except Exception:
    pass
