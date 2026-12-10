"""
Drawing helpers shared by the pass templates: text that fits, pills, the
vector QR code, images, the AccessHub mark, small line icons and the ticket
perforation. Everything draws in PDF points on a reportlab canvas.
"""
from io import BytesIO

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth

from . import theme

ELLIPSIS = '…'


# --- Text --------------------------------------------------------------------

def text_width(text, font, size, char_space=0):
    text = text or ''
    return stringWidth(text, font, size) + char_space * max(len(text) - 1, 0)


def fit_text(text, font, size, max_w, char_space=0):
    """The text, cut with an ellipsis if it is wider than max_w."""
    text = (text or '').strip()
    if text_width(text, font, size, char_space) <= max_w:
        return text
    while text and text_width(text + ELLIPSIS, font, size, char_space) > max_w:
        text = text[:-1]
    return text.rstrip() + ELLIPSIS if text else ''


def wrap(text, font, size, max_w, max_lines=None):
    """Word-wrap into lines no wider than max_w; the last kept line gets an
    ellipsis when text is left over. Long single words are broken."""
    words = (text or '').replace('\r', '').split()
    lines, current = [], ''
    for word in words:
        while text_width(word, font, size) > max_w and len(word) > 1:
            # break a word that can never fit on one line
            cut = len(word)
            while cut > 1 and text_width(word[:cut], font, size) > max_w:
                cut -= 1
            if current:
                lines.append(current)
                current = ''
            lines.append(word[:cut])
            word = word[cut:]
        candidate = f'{current} {word}'.strip()
        if text_width(candidate, font, size) <= max_w:
            current = candidate
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    if max_lines and len(lines) > max_lines:
        kept = lines[:max_lines]
        kept[-1] = fit_text(kept[-1] + ' ' + ' '.join(lines[max_lines:]), font, size, max_w)
        if not kept[-1].endswith(ELLIPSIS):
            kept[-1] = fit_text(kept[-1] + ELLIPSIS * 3, font, size, max_w)
        return kept
    return lines


def shrink_to_fit(text, font, max_size, min_size, max_w, max_lines):
    """(size, lines): the largest size at which the text fits in max_lines."""
    size = max_size
    while size > min_size:
        lines = wrap(text, font, size, max_w)
        if len(lines) <= max_lines:
            return size, lines
        size -= 0.5
    return min_size, wrap(text, font, min_size, max_w, max_lines)


def draw_text(c, x, y, text, font, size, color, align='left', char_space=0):
    if not text:
        return 0
    width = text_width(text, font, size, char_space)
    if align == 'right':
        x -= width
    elif align == 'center':
        x -= width / 2
    t = c.beginText()
    t.setTextOrigin(x, y)
    t.setFont(font, size)
    t.setFillColor(color)
    # Always set: character spacing is PDF text state and would carry over
    # from the previous text object into this one
    t.setCharSpace(char_space or 0)
    t.textOut(text)
    c.drawText(t)
    return width


def label(c, x, y, text, color=theme.INK_SUBTLE, size=6.6, align='left'):
    """Small caps label, letter-spaced."""
    return draw_text(c, x, y, (text or '').upper(), theme.FONTS['semibold'], size, color, align, char_space=size * 0.14)


# --- Shapes ------------------------------------------------------------------

def round_rect(c, x, y, w, h, r, fill=None, stroke=None, width=0.75, dash=None):
    c.saveState()
    if fill is not None:
        c.setFillColor(fill)
    if stroke is not None:
        c.setStrokeColor(stroke)
        c.setLineWidth(width)
    if dash:
        c.setDash(*dash)
    c.roundRect(x, y, w, h, r, stroke=1 if stroke is not None else 0, fill=1 if fill is not None else 0)
    c.restoreState()


def clip_round_rect(c, x, y, w, h, r):
    p = c.beginPath()
    p.roundRect(x, y, w, h, r)
    c.clipPath(p, stroke=0, fill=0)


def gradient_rect(c, x, y, w, h, colors, r=0, horizontal=True):
    c.saveState()
    clip_round_rect(c, x, y, w, h, r) if r else c.clipPath(_rect_path(c, x, y, w, h), stroke=0, fill=0)
    if horizontal:
        c.linearGradient(x, y, x + w, y, colors, extend=True)
    else:
        c.linearGradient(x, y + h, x, y, colors, extend=True)
    c.restoreState()


def _rect_path(c, x, y, w, h):
    p = c.beginPath()
    p.rect(x, y, w, h)
    return p


def pill(c, x, y, text, fill, color, font=None, size=7.2, h=17, pad_x=8, icon_name=None, align='left',
         char_space=None, stroke=None):
    """A rounded badge with its baseline box starting at (x, y) bottom-left.
    Returns its width. align='right' treats x as the right edge."""
    font = font or theme.FONTS['bold']
    char_space = size * 0.08 if char_space is None else char_space
    icon_w = (size + 3) if icon_name else 0
    w = text_width(text, font, size, char_space) + pad_x * 2 + icon_w
    if align == 'right':
        x -= w
    round_rect(c, x, y, w, h, h / 2, fill=fill, stroke=stroke, width=0.6)
    tx = x + pad_x
    if icon_name:
        icon(c, icon_name, tx, y + (h - size) / 2, size, color, weight=1.3)
        tx += icon_w
    draw_text(c, tx, y + (h - size * 0.72) / 2, text, font, size, color, char_space=char_space)
    return w


# --- QR ----------------------------------------------------------------------

def draw_qr(c, payload, x, y, size, color=theme.NAVY_900, level='Q'):
    """Vector QR code filling a size x size square (no quiet zone: callers
    leave white space around it)."""
    widget = QrCodeWidget(payload, barLevel=level, barBorder=0)
    widget.barFillColor = color
    widget.barStrokeColor = color
    widget.barStrokeWidth = 0.01
    x0, y0, x1, y1 = widget.getBounds()
    bw, bh = (x1 - x0) or 1, (y1 - y0) or 1
    drawing = Drawing(size, size, transform=[size / bw, 0, 0, size / bh, -x0 * size / bw, -y0 * size / bh])
    drawing.add(widget)
    renderPDF.draw(drawing, c, x, y)


# --- Images ------------------------------------------------------------------

def _reader(data):
    try:
        reader = ImageReader(BytesIO(data))
        iw, ih = reader.getSize()
        if iw and ih:
            return reader, iw, ih
    except Exception:  # noqa: BLE001 - a damaged image just isn't drawn
        pass
    return None, 0, 0


def draw_image_cover(c, data, x, y, w, h, r=0):
    """Fill the box with the image, cropping the overflow. False if unreadable."""
    reader, iw, ih = _reader(data) if data else (None, 0, 0)
    if not reader:
        return False
    scale = max(w / iw, h / ih)
    dw, dh = iw * scale, ih * scale
    c.saveState()
    clip_round_rect(c, x, y, w, h, r) if r else c.clipPath(_rect_path(c, x, y, w, h), stroke=0, fill=0)
    c.drawImage(reader, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh, mask='auto')
    c.restoreState()
    return True


def draw_image_contain(c, data, x, y, w, h, align='left'):
    """Fit the image inside the box. Returns the drawn width, or 0 if unreadable."""
    reader, iw, ih = _reader(data) if data else (None, 0, 0)
    if not reader:
        return 0
    scale = min(w / iw, h / ih)
    dw, dh = iw * scale, ih * scale
    dx = x if align == 'left' else (x + w - dw if align == 'right' else x + (w - dw) / 2)
    c.drawImage(reader, dx, y + (h - dh) / 2, dw, dh, mask='auto')
    return dw


# --- Brand -------------------------------------------------------------------

def brand_mark(c, x, y, size):
    """The AccessHub mark: a portal arch with a dot, on its pink -> purple tile."""
    s = size / 32.0
    c.saveState()
    clip_round_rect(c, x, y, size, size, 9 * s)
    c.linearGradient(x, y + size, x + size, y, (theme.MARK_FROM, theme.MARK_TO), extend=True)
    c.restoreState()

    def arch(left, right, top_r, width, alpha):
        # mark coordinates are y-down from the top of a 32 x 32 tile
        c.saveState()
        c.setStrokeColor(theme.WHITE)
        c.setStrokeAlpha(alpha)
        c.setLineWidth(width * s)
        c.setLineCap(1)
        p = c.beginPath()
        bottom = y + size - 24 * s
        mid = y + size - 15.5 * s
        p.moveTo(x + left * s, bottom)
        p.lineTo(x + left * s, mid)
        p.arcTo(x + left * s, mid - top_r * s, x + right * s, mid + top_r * s, startAng=180, extent=-180)
        p.lineTo(x + right * s, bottom)
        c.drawPath(p, stroke=1, fill=0)
        c.restoreState()

    arch(6.5, 25.5, 9.5, 1.6, 0.42)
    arch(10.5, 21.5, 5.5, 2.6, 1)
    c.saveState()
    c.setFillColor(theme.WHITE)
    c.circle(x + 16 * s, y + size - 17.5 * s, 2.3 * s, stroke=0, fill=1)
    c.restoreState()


def brand_lockup(c, x, y, mark=22, tone='light', show_by=True):
    """Mark + 'AccessHub' wordmark + 'by SPARQUER'. (x, y) is the mark's bottom-left.
    Returns the lockup width."""
    brand_mark(c, x, y, mark)
    word_color = theme.WHITE if tone == 'light' else theme.INK
    by_color = theme.HEADER_LABEL if tone == 'light' else theme.INK_SUBTLE
    tx = x + mark + mark * 0.36
    size = mark * 0.62
    font = theme.FONTS['display_xb']
    if show_by:
        base = y + mark * 0.42
        w1 = draw_text(c, tx, base, 'Access', font, size, word_color)
        w2 = draw_text(c, tx + w1, base, 'Hub', font, size, word_color if tone == 'light' else theme.INDIGO_600)
        by_size = mark * 0.29
        w3 = draw_text(c, tx, y + mark * 0.02, theme.PLATFORM_BY.upper(), theme.FONTS['semibold'], by_size, by_color,
                       char_space=by_size * 0.18)
        return (tx - x) + max(w1 + w2, w3)
    base = y + (mark - size * 0.72) / 2
    w1 = draw_text(c, tx, base, 'Access', font, size, word_color)
    w2 = draw_text(c, tx + w1, base, 'Hub', font, size, word_color if tone == 'light' else theme.INDIGO_600)
    return (tx - x) + w1 + w2


def arch_motif(c, cx, base_y, radii, color, alpha=0.08, width=1.2):
    """Concentric arches (the mark's portal) as quiet decoration."""
    c.saveState()
    c.setStrokeColor(color)
    c.setStrokeAlpha(alpha)
    c.setLineWidth(width)
    for r in radii:
        c.arc(cx - r, base_y - r, cx + r, base_y + r, startAng=0, extent=180)
    c.restoreState()


def monogram(c, x, y, size, name, fill):
    """Initials in a rounded tile: the organisation's mark when it has no logo."""
    words = [w for w in (name or '').replace('-', ' ').split() if w[:1].isalnum()]
    initials = ''.join(w[0] for w in words[:2]).upper() or '•'
    hex_fill = fill.hexval()[2:] if hasattr(fill, 'hexval') else None
    round_rect(c, x, y, size, size, size * 0.26, fill=fill)
    text_color = theme.readable_on(f'#{hex_fill}') if hex_fill else theme.WHITE
    fsize = size * (0.42 if len(initials) > 1 else 0.5)
    draw_text(c, x + size / 2, y + (size - fsize * 0.72) / 2, initials, theme.FONTS['display_xb'], fsize, text_color,
              align='center')


def watermark(c, page_w, page_h, text='SAMPLE'):
    c.saveState()
    c.translate(page_w / 2, page_h / 2)
    c.rotate(32)
    c.setFillColor(theme.INDIGO_600)
    c.setFillAlpha(0.07)
    size = min(page_w, page_h) * 0.24
    draw_text(c, 0, -size * 0.36, text, theme.FONTS['display_xb'], size, theme.INDIGO_600, align='center',
              char_space=size * 0.08)
    c.restoreState()


def perforation(c, x, y, w, notch_r=7, page_bg=theme.WHITE, line=theme.LINE):
    """Dashed tear line across a card with half-circle notches at both edges."""
    c.saveState()
    c.setStrokeColor(line)
    c.setLineWidth(0.9)
    c.setDash(3.2, 3.2)
    c.line(x + notch_r + 4, y, x + w - notch_r - 4, y)
    c.restoreState()
    for cx in (x, x + w):
        c.saveState()
        c.setFillColor(page_bg)
        c.setStrokeColor(line)
        c.setLineWidth(0.75)
        c.circle(cx, y, notch_r, stroke=0, fill=1)
        start = -90 if cx == x else 90
        c.arc(cx - notch_r, y - notch_r, cx + notch_r, y + notch_r, startAng=start, extent=180)
        c.restoreState()


# --- Icons -------------------------------------------------------------------

def icon(c, name, x, y, size, color, weight=1.0):
    """Simple line icons drawn in a size x size box at (x, y) bottom-left."""
    s = size / 12.0
    c.saveState()
    c.setStrokeColor(color)
    c.setFillColor(color)
    c.setLineWidth(weight * s * 1.05)
    c.setLineCap(1)
    c.setLineJoin(1)
    X = lambda v: x + v * s  # noqa: E731
    Y = lambda v: y + v * s  # noqa: E731
    if name == 'calendar':
        c.roundRect(X(1.2), Y(1.2), 9.6 * s, 8.8 * s, 1.6 * s, stroke=1, fill=0)
        c.line(X(1.2), Y(7.2), X(10.8), Y(7.2))
        c.line(X(4), Y(11), X(4), Y(9))
        c.line(X(8), Y(11), X(8), Y(9))
    elif name == 'clock':
        c.circle(X(6), Y(6), 4.9 * s, stroke=1, fill=0)
        c.line(X(6), Y(6), X(6), Y(9))
        c.line(X(6), Y(6), X(8.2), Y(4.8))
    elif name == 'pin':
        p = c.beginPath()
        p.moveTo(X(6), Y(0.8))
        p.curveTo(X(2.4), Y(4.8), X(1.8), Y(6.8), X(1.8), Y(7.6))
        p.curveTo(X(1.8), Y(10.2), X(3.8), Y(11.4), X(6), Y(11.4))
        p.curveTo(X(8.2), Y(11.4), X(10.2), Y(10.2), X(10.2), Y(7.6))
        p.curveTo(X(10.2), Y(6.8), X(9.6), Y(4.8), X(6), Y(0.8))
        c.drawPath(p, stroke=1, fill=0)
        c.circle(X(6), Y(7.6), 1.6 * s, stroke=1, fill=0)
    elif name == 'user':
        c.circle(X(6), Y(8.4), 2.5 * s, stroke=1, fill=0)
        c.arc(X(1.6), Y(-2.4), X(10.4), Y(6.6), startAng=0, extent=180)
    elif name == 'users':
        c.circle(X(4.6), Y(8.2), 2.2 * s, stroke=1, fill=0)
        c.arc(X(0.8), Y(-2.2), X(8.4), Y(5.8), startAng=0, extent=180)
        c.arc(X(6.8), Y(6.2), X(10.6), Y(10.2), startAng=-60, extent=250)
        c.arc(X(8), Y(-1.4), X(11.8), Y(5.4), startAng=0, extent=95)
    elif name == 'ticket':
        p = c.beginPath()
        p.moveTo(X(1), Y(2.5))
        p.lineTo(X(11), Y(2.5))
        p.lineTo(X(11), Y(4.8))
        p.arcTo(X(9.8), Y(4.8), X(12.2), Y(7.2), startAng=270, extent=-180)
        p.lineTo(X(11), Y(9.5))
        p.lineTo(X(1), Y(9.5))
        p.lineTo(X(1), Y(7.2))
        p.arcTo(X(-0.2), Y(4.8), X(2.2), Y(7.2), startAng=90, extent=-180)
        p.close()
        c.drawPath(p, stroke=1, fill=0)
    elif name == 'shield':
        p = c.beginPath()
        p.moveTo(X(6), Y(11.2))
        p.lineTo(X(10.4), Y(9.4))
        p.curveTo(X(10.4), Y(5), X(9), Y(2.4), X(6), Y(0.8))
        p.curveTo(X(3), Y(2.4), X(1.6), Y(5), X(1.6), Y(9.4))
        p.close()
        c.drawPath(p, stroke=1, fill=0)
        c.line(X(4), Y(6), X(5.5), Y(4.6))
        c.line(X(5.5), Y(4.6), X(8.2), Y(7.6))
    elif name == 'mail':
        c.roundRect(X(1), Y(2.4), 10 * s, 7.4 * s, 1.3 * s, stroke=1, fill=0)
        p = c.beginPath()
        p.moveTo(X(1.4), Y(9.2))
        p.lineTo(X(6), Y(5.6))
        p.lineTo(X(10.6), Y(9.2))
        c.drawPath(p, stroke=1, fill=0)
    elif name == 'phone':
        c.roundRect(X(3.2), Y(0.8), 5.6 * s, 10.4 * s, 1.4 * s, stroke=1, fill=0)
        c.line(X(5.2), Y(2.4), X(6.8), Y(2.4))
    elif name == 'globe':
        c.circle(X(6), Y(6), 4.9 * s, stroke=1, fill=0)
        c.ellipse(X(3.8), Y(1.1), X(8.2), Y(10.9), stroke=1, fill=0)
        c.line(X(1.1), Y(6), X(10.9), Y(6))
    elif name == 'check':
        p = c.beginPath()
        p.moveTo(X(2), Y(6.2))
        p.lineTo(X(4.8), Y(3.4))
        p.lineTo(X(10), Y(8.8))
        c.drawPath(p, stroke=1, fill=0)
    elif name == 'cross':
        c.line(X(3), Y(3), X(9), Y(9))
        c.line(X(3), Y(9), X(9), Y(3))
    elif name == 'key':
        c.circle(X(3.8), Y(6), 2.6 * s, stroke=1, fill=0)
        c.line(X(6.4), Y(6), X(11), Y(6))
        c.line(X(9.4), Y(6), X(9.4), Y(4.2))
        c.line(X(11), Y(6), X(11), Y(4.2))
    c.restoreState()
