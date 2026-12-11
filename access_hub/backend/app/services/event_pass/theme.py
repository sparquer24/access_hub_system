"""
Look of the event pass: palette, type and the style of each pass category.

AccessHub navy / indigo / blue on white carries the pass; the organisation's own
colours appear only as an accent (the band under the header and its monogram),
so every pass still reads as an AccessHub pass first.
"""
import os
import threading

from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

PLATFORM_NAME = 'AccessHub'
PLATFORM_BY = 'by SPARQUER'
PASS_CREDIT = 'Engineered by SPARQUER AI'  # footer line of every pass

# --- Palette -----------------------------------------------------------------
NAVY_950 = HexColor('#070B24')
NAVY_900 = HexColor('#0B1033')
NAVY_800 = HexColor('#141A4A')
INDIGO_700 = HexColor('#3730A3')
INDIGO_600 = HexColor('#4F46E5')
INDIGO_200 = HexColor('#C7D2FE')
INDIGO_100 = HexColor('#E0E7FF')
INDIGO_50 = HexColor('#EEF2FF')
BLUE_600 = HexColor('#2563EB')
BLUE_400 = HexColor('#60A5FA')
WHITE = HexColor('#FFFFFF')

INK = HexColor('#0F1A3D')       # primary text
INK_MUTED = HexColor('#46507A')  # secondary text
INK_SUBTLE = HexColor('#7480A6')  # labels
LINE = HexColor('#E1E5F2')
SURFACE = HexColor('#F6F7FC')
HEADER_LABEL = HexColor('#A5B4FC')  # small caps text on navy

# The AccessHub mark keeps its own pink -> purple gradient
MARK_FROM = HexColor('#DB2777')
MARK_TO = HexColor('#9333EA')

# --- Status ------------------------------------------------------------------
STATUS_STYLES = {
    'CONFIRMED': {'label': 'Confirmed', 'fill': HexColor('#DCFCE7'), 'text': HexColor('#166534'), 'icon': 'check'},
    'PENDING': {'label': 'Awaiting approval', 'fill': HexColor('#FEF3C7'), 'text': HexColor('#92400E'), 'icon': 'clock'},
    'PAYMENT_DUE': {'label': 'Awaiting payment', 'fill': HexColor('#FEF3C7'), 'text': HexColor('#92400E'), 'icon': 'clock'},
    'REJECTED': {'label': 'Not approved', 'fill': HexColor('#FEE2E2'), 'text': HexColor('#991B1B'), 'icon': 'cross'},
    'CANCELLED': {'label': 'Cancelled', 'fill': HexColor('#EEF0F5'), 'text': HexColor('#475569'), 'icon': 'cross'},
    'EVENT_CANCELLED': {'label': 'Event cancelled', 'fill': HexColor('#FEE2E2'), 'text': HexColor('#991B1B'), 'icon': 'cross'},
    'SAMPLE': {'label': 'Sample', 'fill': INDIGO_50, 'text': INDIGO_700, 'icon': 'check'},
}

# --- Pass categories ---------------------------------------------------------
# fill / text: the category badge; tint: its light background on white
CATEGORY_STYLES = {
    'GENERAL': {'label': 'General', 'long': 'General Admission', 'fill': HexColor('#2563EB'),
                'text': WHITE, 'tint': HexColor('#EFF6FF'), 'access': 'General admission'},
    'VIP': {'label': 'VIP', 'long': 'VIP Pass', 'fill': HexColor('#C9A227'),
            'text': HexColor('#1C1503'), 'tint': HexColor('#FEF9E7'), 'access': 'VIP access'},
    'SPEAKER': {'label': 'Speaker', 'long': 'Speaker Pass', 'fill': HexColor('#7C3AED'),
                'text': WHITE, 'tint': HexColor('#F5F3FF'), 'access': 'Speaker access'},
    'STAFF': {'label': 'Staff', 'long': 'Staff Pass', 'fill': HexColor('#0F766E'),
              'text': WHITE, 'tint': HexColor('#F0FDFA'), 'access': 'Staff access'},
    'GROUP': {'label': 'Group', 'long': 'Group Pass', 'fill': HexColor('#4F46E5'),
              'text': WHITE, 'tint': HexColor('#EEF2FF'), 'access': 'Group admission'},
}


def category_style(category):
    return CATEGORY_STYLES.get((category or '').upper(), CATEGORY_STYLES['GENERAL'])


def readable_on(hex_color):
    """White or navy text, whichever reads better on this fill."""
    try:
        c = HexColor(hex_color)
    except (ValueError, TypeError):
        return WHITE
    lum = 0.2126 * c.red + 0.7152 * c.green + 0.0722 * c.blue
    return NAVY_900 if lum > 0.62 else WHITE


def safe_color(hex_color, fallback):
    try:
        return HexColor(hex_color) if hex_color else fallback
    except (ValueError, TypeError):
        return fallback


# --- Type --------------------------------------------------------------------
FONT_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), '..', '..', 'assets', 'fonts'))

# role -> (file, fallback built-in font)
_FONT_FILES = {
    # Poppins for all text on the pass; the registration number stays in JetBrains Mono
    'regular': ('Poppins-Regular.ttf', 'Helvetica'),
    'medium': ('Poppins-Medium.ttf', 'Helvetica'),
    'semibold': ('Poppins-SemiBold.ttf', 'Helvetica-Bold'),
    'bold': ('Poppins-Bold.ttf', 'Helvetica-Bold'),
    'display': ('Poppins-Bold.ttf', 'Helvetica-Bold'),
    'display_xb': ('Poppins-ExtraBold.ttf', 'Helvetica-Bold'),
    'mono': ('JetBrainsMono-Bold.ttf', 'Courier-Bold'),
    'mono_semibold': ('JetBrainsMono-SemiBold.ttf', 'Courier-Bold'),
}
FONTS = {}
_lock = threading.Lock()


def register_fonts():
    """Embed the product's fonts once; any that can't load fall back to the
    PDF built-ins, so a missing font file never stops a pass being made."""
    if FONTS:
        return FONTS
    with _lock:
        if FONTS:
            return FONTS
        resolved = {}
        for role, (filename, fallback) in _FONT_FILES.items():
            name = f'AH-{role}'
            try:
                if name not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(name, os.path.join(FONT_DIR, filename)))
                resolved[role] = name
            except Exception:  # noqa: BLE001 - unreadable/missing font file
                resolved[role] = fallback
        FONTS.update(resolved)
    return FONTS
