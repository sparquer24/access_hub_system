"""
Pass templates. A template turns a PassView into one or more PDF pages:

    plan(view)  -> the pages this pass needs (a big group's attendee list can run on)
    draw(c, view, page, page_no, page_count)

Add a format by subclassing PassTemplate and registering it in TEMPLATES.
Sections are written so they can run against NullCanvas first: that measures a
layout (heights, what fits) without drawing, and the real draw follows it.
"""
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm

from . import canvas_kit as kit
from . import theme
from .theme import FONTS

HEADER_GRADIENT = (theme.NAVY_950, theme.NAVY_900, HexColor('#1E1B66'))


class NullCanvas:
    """Accepts any canvas call and does nothing: used to measure layouts."""

    def __getattr__(self, _name):
        return self

    def __call__(self, *args, **kwargs):
        return self


NULL = NullCanvas()


def _live(c):
    return not isinstance(c, NullCanvas)


# --- Shared sections ---------------------------------------------------------

def header(c, view, x, top, w, *, pad, mark, title_max, title_min, title_lines, band, banner_backdrop=False):
    """Navy header: AccessHub lockup, 'Event pass' + category badge, event title.
    Returns its height including the organisation's accent band."""
    cat = theme.category_style(view.pass_category)
    inner_w = w - 2 * pad
    tsize, tlines = kit.shrink_to_fit(view.event_title, FONTS['display_xb'], title_max, title_min, inner_w, title_lines)
    line_h = tsize * 1.18
    eyebrow = (view.event_category or '').strip()
    eyebrow_h = (mark * 0.3 + 8) if eyebrow else 0
    h = pad + mark + pad * 0.9 + eyebrow_h + line_h * (len(tlines) - 1) + tsize * 0.9 + pad
    bottom = top - h

    if _live(c):
        drew_banner = False
        if banner_backdrop and view.banner:
            drew_banner = kit.draw_image_cover(c, view.banner, x, bottom, w, h)
        if drew_banner:
            # Navy scrim keeps white type readable over any picture
            c.saveState()
            c.clipPath(_rect(c, x, bottom, w, h), stroke=0, fill=0)
            c.setFillColor(theme.NAVY_950)
            c.setFillAlpha(0.62)
            c.rect(x, bottom, w, h, stroke=0, fill=1)
            c.restoreState()
        else:
            kit.gradient_rect(c, x, bottom, w, h, HEADER_GRADIENT)
            kit.arch_motif(c, x + w - pad * 1.6, bottom, [h * 0.34, h * 0.52, h * 0.7, h * 0.88, h * 1.06],
                           theme.WHITE, alpha=0.075, width=1.1)

        kit.brand_lockup(c, x + pad, top - pad - mark, mark=mark, tone='light')
        pill_h = mark * 0.8
        pill_w = kit.pill(c, x + w - pad, top - pad - mark + (mark - pill_h) / 2, cat['label'].upper(),
                          cat['fill'], cat['text'], size=pill_h * 0.42, h=pill_h, pad_x=pill_h * 0.5, align='right')
        kit.label(c, x + w - pad - pill_w - 8, top - pad - mark + (mark - mark * 0.3 * 0.72) / 2 - 0.4,
                  'Event pass', color=theme.HEADER_LABEL, size=mark * 0.3, align='right')

        y = top - pad - mark - pad * 0.9
        if eyebrow:
            y -= mark * 0.3
            kit.label(c, x + pad, y, kit.fit_text(eyebrow.upper(), FONTS['semibold'], mark * 0.3, inner_w),
                      color=theme.HEADER_LABEL, size=mark * 0.3)
            y -= 8
        y -= tsize * 0.9
        for i, line in enumerate(tlines):
            kit.draw_text(c, x + pad, y - i * line_h, line, FONTS['display_xb'], tsize, theme.WHITE)

        # The organisation's colours: a slim band, AccessHub stays in charge
        kit.gradient_rect(c, x, bottom - band, w, band,
                          (theme.safe_color(view.primary_color, theme.INDIGO_700),
                           theme.safe_color(view.accent_color, theme.BLUE_600)))
    return h + band


def _rect(c, x, y, w, h):
    p = c.beginPath()
    p.rect(x, y, w, h)
    return p


def org_row(c, view, x, top, w, *, pad, h, logo_h, logo_w, name_size, status=True, divider=True):
    """'Hosted by' + the organisation's logo (or monogram) and name; status badge on the right."""
    if _live(c):
        cy = top - h / 2
        lx = x + pad
        drawn = kit.draw_image_contain(c, view.org_logo, lx, cy - logo_h / 2, logo_w, logo_h) if view.org_logo else 0
        if not drawn:
            kit.monogram(c, lx, cy - logo_h / 2, logo_h, view.org_name or 'Event',
                         theme.safe_color(view.primary_color, theme.INDIGO_700))
            drawn = logo_h
        status_w = 0
        if status:
            st = theme.STATUS_STYLES.get(view.display_status, theme.STATUS_STYLES['PENDING'])
            ph = name_size * 1.85
            status_w = kit.pill(c, x + w - pad, cy - ph / 2, st['label'].upper(), st['fill'], st['text'],
                                size=name_size * 0.62, h=ph, pad_x=ph * 0.45, icon_name=st['icon'], align='right')
        tx = lx + drawn + max(logo_h * 0.35, 9)
        avail = x + w - pad - tx - (status_w + 12 if status_w else 0)
        kit.label(c, tx, cy + name_size * 0.35, 'Hosted by', size=max(name_size * 0.56, 5.6))
        kit.draw_text(c, tx, cy - name_size * 0.95,
                      kit.fit_text(view.org_name or 'Event organiser', FONTS['semibold'], name_size, avail),
                      FONTS['semibold'], name_size, theme.INK)
        if divider:
            c.saveState()
            c.setStrokeColor(theme.LINE)
            c.setLineWidth(0.75)
            c.line(x + pad, top - h, x + w - pad, top - h)
            c.restoreState()
    return h


def detail_block(c, x, top, w, icon_name, label_text, lines, *, icon_size=9, label_size=6.4, gap=4.5):
    """Icon + small caps label, then value lines: (text, font_role, size, color, max_lines)."""
    indent = icon_size + 7
    h = label_size + gap
    rendered = []
    for text, role, size, color, max_lines in lines:
        if not text:
            continue
        wrapped = kit.wrap(text, FONTS[role], size, w - indent, max_lines)
        rendered.append((wrapped, role, size, color))
        h += size * 1.28 * len(wrapped)
    if _live(c):
        kit.icon(c, icon_name, x, top - label_size - 1.2, icon_size, theme.INDIGO_600, weight=1.1)
        kit.label(c, x + indent, top - label_size, label_text, size=label_size)
        y = top - label_size - gap
        for wrapped, role, size, color in rendered:
            for line in wrapped:
                y -= size * 1.02
                kit.draw_text(c, x + indent, y, line, FONTS[role], size, color)
                y -= size * 0.26
    return h


def attendee_label(view):
    if view.is_personal:
        return f'Attendee {view.attendee_position} of {view.participant_count}'
    return 'Group' if view.is_group else 'Attendee'


def attendee_lines(view, big, small):
    lines = [(view.holder_name or 'Attendee', 'bold', big, theme.INK, 2)]
    if view.holder_detail:
        lines.append((view.holder_detail, 'regular', small, theme.INK_MUTED, 2))
    if view.is_personal and view.group_name:
        lines.append((f'Part of {view.group_name}', 'medium', small, theme.INK_MUTED, 1))
    return lines


def pass_type_text(view):
    cat = theme.category_style(view.pass_category)
    name = (view.type_name or '').strip()
    if not name or name.lower() in (cat['label'].lower(), cat['long'].lower()):
        return cat['long']
    return f'{name} · {cat["long"]}'


def qr_note(view):
    if view.sample:
        return 'Sample QR · not valid for entry'
    if not view.qr:
        return 'QR issued once approved' if view.status == 'PENDING' else 'Not valid for entry'
    if view.is_personal:
        return 'Personal QR · admits 1 person'
    if view.is_group:
        return f'Group QR · admits {view.participant_count} people'
    return 'Signed QR · verified at entry'


def qr_block(c, view, cx, top, box, *, qr_pad, number_size, show_status=False):
    """QR (or why there is none), registration number and a note, centred on cx."""
    h = box + 12 + 6.4 + 5 + number_size + 9 + 7.4
    if show_status:
        h += 8 + number_size * 1.15
    if not _live(c):
        return h
    x = cx - box / 2
    kit.round_rect(c, x, top - box, box, box, box * 0.075, fill=theme.WHITE, stroke=theme.LINE, width=0.9)
    inner = box - 2 * qr_pad
    if view.qr:
        kit.draw_qr(c, view.qr, x + qr_pad, top - box + qr_pad, inner)
    else:
        kit.round_rect(c, x + qr_pad, top - box + qr_pad, inner, inner, box * 0.05, stroke=theme.INDIGO_200,
                       width=1, dash=(3, 3))
        msg = ('Your QR code appears here once the organiser approves this registration.'
               if view.status == 'PENDING' else 'No QR code: this pass can’t be used for entry.')
        size = max(box * 0.052, 7)
        lines = kit.wrap(msg, FONTS['medium'], size, inner - 24, 4)
        y = top - box / 2 + (len(lines) * size * 1.3) / 2 - size
        for i, line in enumerate(lines):
            kit.draw_text(c, cx, y - i * size * 1.3, line, FONTS['medium'], size, theme.INK_SUBTLE, align='center')
    y = top - box - 12 - 6.4
    kit.label(c, cx, y, 'Registration no.', size=6.4, align='center')
    y -= 5 + number_size
    kit.draw_text(c, cx, y, view.registration_number, FONTS['mono'], number_size, theme.INK, align='center',
                  char_space=number_size * 0.12)
    y -= 9 + 7.4 * 0.7
    note = qr_note(view)
    note_w = kit.text_width(note, FONTS['medium'], 7.4) + 11
    kit.icon(c, 'shield', cx - note_w / 2, y - 1, 8, theme.INDIGO_600, weight=1.1)
    kit.draw_text(c, cx - note_w / 2 + 11, y, note, FONTS['medium'], 7.4, theme.INK_SUBTLE)
    if show_status:
        st = theme.STATUS_STYLES.get(view.display_status, theme.STATUS_STYLES['PENDING'])
        ph = number_size * 1.15
        y -= 8 + ph
        width = kit.text_width(st['label'].upper(), FONTS['bold'], ph * 0.42, ph * 0.42 * 0.08) + ph * 0.9 + ph * 0.42 + 3
        kit.pill(c, cx - width / 2, y, st['label'].upper(), st['fill'], st['text'], size=ph * 0.42, h=ph,
                 pad_x=ph * 0.45, icon_name=st['icon'])
    return h


def access_chips(c, view, x, top, w, *, size, chip_h, gap=6, label_size=6.4, max_rows=3):
    """'Access' label and a chip per area (or the category's default)."""
    areas = view.access_areas or [theme.category_style(view.pass_category)['access']]
    font = FONTS['semibold']
    rows, row, row_w = [], [], 0
    for area in areas:
        text = kit.fit_text(area, font, size, w - 30)
        cw = kit.text_width(text, font, size, size * 0.02) + chip_h * 0.6 * 2 + size + 3
        if row and row_w + gap + cw > w:
            rows.append(row)
            row, row_w = [], 0
        row.append((text, cw))
        row_w += (gap if row_w else 0) + cw
    if row:
        rows.append(row)
    if len(rows) > max_rows:
        rows = rows[:max_rows]
        last = rows[-1]
        hidden = len(areas) - sum(len(r) for r in rows)

        def more_w(n):
            return kit.text_width(f'+{n}', font, size) + chip_h * 0.6 * 2 + size + 3

        # make room on the last row for a '+N' chip
        while len(last) > 1 and sum(cw for _, cw in last) + gap * len(last) + more_w(hidden) > w:
            last.pop()
            hidden += 1
        last.append((f'+{hidden}', more_w(hidden)))
    h = label_size + 6 + len(rows) * chip_h + (len(rows) - 1) * gap
    if _live(c):
        kit.icon(c, 'key', x, top - label_size - 1.2, 9, theme.INDIGO_600, weight=1.1)
        kit.label(c, x + 16, top - label_size, 'Access', size=label_size)
        y = top - label_size - 6 - chip_h
        for r in rows:
            cx = x
            for text, cw in r:
                kit.pill(c, cx, y, text, theme.INDIGO_50, theme.INDIGO_700, font=font, size=size, h=chip_h,
                         pad_x=chip_h * 0.6, icon_name='check', char_space=size * 0.02, stroke=theme.INDIGO_100)
                cx += cw + gap
            y -= chip_h + gap
    return h


def bullets(c, items, x, top, w, *, size, max_lines_each=3, line_gap=1.38, bullet_color=theme.INDIGO_600):
    lh = size * line_gap
    blocks = [kit.wrap(item, FONTS['regular'], size, w - 10, max_lines_each) for item in items]
    h = sum(len(b) for b in blocks) * lh + max(len(blocks) - 1, 0) * size * 0.35
    if _live(c):
        y = top
        for block in blocks:
            for i, line in enumerate(block):
                y -= size * 1.0
                if i == 0:
                    c.saveState()
                    c.setFillColor(bullet_color)
                    c.circle(x + 2, y + size * 0.33, size * 0.17, stroke=0, fill=1)
                    c.restoreState()
                kit.draw_text(c, x + 10, y, line, FONTS['regular'], size, theme.INK_MUTED)
                y -= lh - size
            y -= size * 0.35
    return h


def footer_text(view):
    issued = view.issued_at
    when = f'{issued.day} {issued.strftime("%b %Y")}' if issued else ''
    return f'Issued {when} · Ref {view.registration_number}' if when else f'Ref {view.registration_number}'


# --- Templates ---------------------------------------------------------------

class PassTemplate:
    key = None
    label = None
    page_size = None
    description = ''

    def plan(self, view):
        return [{'kind': 'pass'}]

    def draw(self, c, view, page, page_no, page_count):
        raise NotImplementedError


class A4PassTemplate(PassTemplate):
    """A4 portrait: the pass as a card, then (for groups) the attendee list,
    running on to further pages when it is long."""
    key = 'a4'
    label = 'A4'
    page_size = A4
    description = 'A4 page for printing'

    M = 34            # page margin
    PAD = 24          # card padding
    QR_COL = 184
    ROW_H = 27        # attendee list row with a detail line
    ROW_H_NAMES = 19  # names only
    ROSTER_COLS = 3
    FOOTER_H = 30
    # Tried in order until the card fits above the footer: (banner height,
    # instructions kept, venue lines). Long venues and many instructions give way first.
    FIT_STEPS = ((132, 6, 3), (112, 5, 3), (96, 4, 2), (80, 3, 2), (0, 3, 2), (0, 2, 2), (0, 1, 1))

    @property
    def card_w(self):
        return self.page_size[0] - 2 * self.M

    def _sections(self, c, view, top, fit):
        """Run every card section from `top`; returns (card height, perforation y)."""
        banner_h, max_instructions, venue_lines = fit
        x, w, pad = self.M, self.card_w, self.PAD
        y = top
        y -= header(c, view, x, y, w, pad=pad, mark=24, title_max=26, title_min=17, title_lines=2, band=4)
        if banner_h and view.banner and kit._reader(view.banner)[0]:
            if _live(c):
                kit.draw_image_cover(c, view.banner, x, y - banner_h, w, banner_h)
            y -= banner_h
        y -= org_row(c, view, x, y, w, pad=pad, h=58, logo_h=32, logo_w=124, name_size=12)

        # Body: details on the left, QR on the right
        body_top = y - 20
        left_w = w - 2 * pad - self.QR_COL - pad
        ly = body_top
        d1, d2 = view.date_lines
        blocks = [('calendar', 'Date', [(d1, 'semibold', 12.5, theme.INK, 1), (d2, 'regular', 10.5, theme.INK_MUTED, 1)])]
        if view.time_line:
            blocks.append(('clock', 'Time', [(view.time_line, 'medium', 11.2, theme.INK, 2)]))
        if view.venue:
            blocks.append(('pin', 'Venue', [(view.venue, 'medium', 11, theme.INK, venue_lines)]))
        blocks.append(('users' if view.is_group else 'user', attendee_label(view), attendee_lines(view, 15, 9.8)))
        blocks.append(('ticket', 'Pass type', [(pass_type_text(view), 'semibold', 11, theme.INK, 2)]))
        for icon_name, lab, lines in blocks:
            ly -= detail_block(c, x + pad, ly, left_w, icon_name, lab, lines) + 12
        qr_h = qr_block(c, view, x + w - pad - self.QR_COL / 2, body_top, self.QR_COL, qr_pad=13, number_size=17)
        y = min(ly + 12, body_top - qr_h) - 18

        y -= access_chips(c, view, x + pad, y, w - 2 * pad, size=8, chip_h=19, max_rows=2) + 20

        # Stub below the perforation: entry instructions, full width (none: no stub)
        items = view.instructions[:max_instructions]
        if not items:
            return top - y, None
        perf_y = y
        stub_top = y - 20
        if _live(c):
            kit.label(c, x + pad, stub_top - 6.4, 'Entry instructions', size=6.4)
        h1 = 6.4 + 8 + bullets(c, items, x + pad, stub_top - 14.4, w - 2 * pad, size=8.6)
        y = stub_top - h1 - 20
        return top - y, perf_y

    def _fit(self, view, start=0):
        """The first FIT_STEPS entry (from `start`) whose card fits the page, with its height."""
        _, H = self.page_size
        room = H - 2 * self.M - self.FOOTER_H - 6
        for fit in self.FIT_STEPS[start:]:
            h, _ = self._sections(NULL, view, H - self.M, fit)
            if h <= room:
                return fit, h
        return self.FIT_STEPS[-1], h

    def _row_h(self, view):
        return self.ROW_H if any(detail for _, detail in view.participants) else self.ROW_H_NAMES

    def _first_page_capacity(self, card_h, view):
        _, H = self.page_size
        first = self._roster_capacity(H - self.M - card_h - 24 - (self.M + self.FOOTER_H), self._row_h(view))
        return first if first >= 4 else 0

    def _roster_capacity(self, available, row_h):
        rows = int(max(available - 30, 0) // row_h)
        return rows * self.ROSTER_COLS

    def plan(self, view):
        fit, card_h = self._fit(view)
        pages = [{'kind': 'pass', 'start': 0, 'end': 0, 'fit': fit}]
        names = view.participants if (view.is_group and not view.is_personal) else []
        if not names:
            return pages
        _, H = self.page_size
        first = self._first_page_capacity(card_h, view)
        if first < len(names) and fit[0]:
            # One sheet is handier for a group: give up banner height (only
            # that, the rest stays) if it lets the whole list fit on page one
            for banner_h in (96, 80, 0):
                if banner_h >= fit[0]:
                    continue
                step = (banner_h,) + tuple(fit[1:])
                h, _ = self._sections(NULL, view, H - self.M, step)
                if self._first_page_capacity(h, view) >= len(names):
                    fit, first = step, len(names)
                    pages[0]['fit'] = fit
                    break
        pages[0]['end'] = min(first, len(names))
        start = pages[0]['end']
        per_page = self._roster_capacity(H - self.M - 96 - (self.M + self.FOOTER_H), self._row_h(view))
        while start < len(names):
            end = min(start + per_page, len(names))
            pages.append({'kind': 'roster', 'start': start, 'end': end})
            start = end
        return pages

    def draw(self, c, view, page, page_no, page_count):
        W, H = self.page_size
        x, w = self.M, self.card_w
        if page['kind'] == 'pass':
            top = H - self.M
            fit = page.get('fit') or self._fit(view)[0]
            card_h, _ = self._sections(NULL, view, top, fit)
            c.saveState()
            kit.clip_round_rect(c, x, top - card_h, w, card_h, 16)
            c.setFillColor(theme.WHITE)
            c.rect(x, top - card_h, w, card_h, stroke=0, fill=1)
            _, perf_y = self._sections(NULL, view, top, fit)
            if perf_y is not None:
                c.setFillColor(theme.SURFACE)
                c.rect(x, top - card_h, w, perf_y - (top - card_h), stroke=0, fill=1)
            self._sections(c, view, top, fit)
            c.restoreState()
            kit.round_rect(c, x, top - card_h, w, card_h, 16, stroke=theme.LINE, width=0.9)
            if perf_y is not None:
                kit.perforation(c, x, perf_y, w, notch_r=8)
            if page['end'] > page['start']:
                self._roster(c, view, top - card_h - 26, page['start'], page['end'], continued=False)
        else:
            top = H - self.M
            kit.brand_lockup(c, x, top - 20, mark=20, tone='dark')
            heading = 'Attendee list · continued' if page['start'] > 0 else f'Attendee list ({len(view.participants)})'
            kit.label(c, x + w, top - 13, heading, align='right')
            title = kit.fit_text(f'{view.holder_name} · {view.event_title}', FONTS['display'], 15, w)
            kit.draw_text(c, x, top - 52, title, FONTS['display'], 15, theme.INK)
            self._roster(c, view, top - 70, page['start'], page['end'], continued=True)
        if view.sample:
            kit.watermark(c, W, H)
        self._footer(c, view, page_no, page_count)

    def _roster(self, c, view, top, start, end, continued):
        x, w = self.M, self.card_w
        names = view.participants
        if not continued:
            kit.icon(c, 'users', x, top - 8, 9.5, theme.INDIGO_600, weight=1.1)
            kit.label(c, x + 16, top - 7, f'Attendees on this pass ({len(names)})')
            top -= 24
        gap = 18
        cols = self.ROSTER_COLS
        col_w = (w - gap * (cols - 1)) / cols
        rows = -(-(end - start) // cols)  # filled column by column
        row_h = self._row_h(view)
        for i in range(start, end):
            k = i - start
            col, row = divmod(k, rows)
            cx = x + col * (col_w + gap)
            cy = top - row * row_h
            name, detail = names[i]
            c.saveState()
            c.setStrokeColor(theme.LINE)
            c.setLineWidth(0.6)
            c.line(cx, cy - row_h + 3, cx + col_w, cy - row_h + 3)
            c.restoreState()
            kit.draw_text(c, cx, cy - 11, f'{i + 1:>2}', FONTS['mono_semibold'], 8.5, theme.INK_SUBTLE)
            kit.draw_text(c, cx + 20, cy - 11, kit.fit_text(name, FONTS['semibold'], 10, col_w - 24),
                          FONTS['semibold'], 10, theme.INK)
            if detail:
                kit.draw_text(c, cx + 20, cy - 21, kit.fit_text(detail, FONTS['regular'], 7.8, col_w - 24),
                              FONTS['regular'], 7.8, theme.INK_SUBTLE)

    def _footer(self, c, view, page_no, page_count):
        W, _ = self.page_size
        x, w, y = self.M, self.card_w, self.M
        c.saveState()
        c.setStrokeColor(theme.LINE)
        c.setLineWidth(0.6)
        c.line(x, y + 16, x + w, y + 16)
        c.restoreState()
        kit.brand_mark(c, x, y, 10)
        kit.draw_text(c, x + 14, y + 2.4, theme.PASS_CREDIT, FONTS['semibold'], 7.2, theme.INK_MUTED)
        kit.draw_text(c, W / 2 + 20, y + 2.4, footer_text(view), FONTS['regular'], 7.2, theme.INK_SUBTLE,
                      align='center')
        kit.draw_text(c, x + w, y + 2.4, f'Page {page_no} of {page_count}', FONTS['regular'], 7.2,
                      theme.INK_SUBTLE, align='right')


class TicketPassTemplate(PassTemplate):
    """Compact ticket, 100 x 225 mm: about a phone screen's shape, so it reads
    well on a phone and prints as a ticket. Content gives way step by step when
    space runs short (fewer instructions, then a smaller QR) so it always fits."""
    key = 'ticket'
    label = 'Ticket'
    page_size = (100 * mm, 225 * mm)
    description = 'Compact ticket for phones and ticket printing'

    PAD = 18

    def _layout(self, c, view, qr_box, max_instructions, max_title_lines=3, venue_lines=2):
        W, H = self.page_size
        x, w, pad = 0, W, self.PAD
        y = H
        y -= header(c, view, x, y, w, pad=14, mark=17, title_max=18, title_min=12.5, title_lines=max_title_lines,
                    band=3, banner_backdrop=True)
        # Status sits under the QR on the ticket, so the organisation gets the whole row
        y -= org_row(c, view, x, y, w, pad=pad, h=40, logo_h=22, logo_w=70, name_size=9.6, status=False)
        y -= 12
        y -= self._qr_area(c, view, y, qr_box) + 12

        inner = w - 2 * pad
        gap = 8
        y -= detail_block(c, pad, y, inner, 'users' if view.is_group else 'user', attendee_label(view),
                          self._attendee_lines(view), icon_size=8.5, label_size=6, gap=3.5) + gap
        d1, d2 = view.date_lines
        half = (inner - 12) / 2
        date_lines = [(d1, 'semibold', 9.4, theme.INK, 1), (d2, 'regular', 8, theme.INK_MUTED, 1)]
        h_date = detail_block(c, pad, y, half, 'calendar', 'Date', date_lines, icon_size=8.5, label_size=6, gap=3.5)
        h_time = detail_block(c, pad + half + 12, y, half, 'clock', 'Time',
                              [(view.time_line or 'To be announced', 'medium', 8.6, theme.INK, 2)],
                              icon_size=8.5, label_size=6, gap=3.5)
        y -= max(h_date, h_time) + gap
        if view.venue:
            y -= detail_block(c, pad, y, inner, 'pin', 'Venue', [(view.venue, 'medium', 8.8, theme.INK, venue_lines)],
                              icon_size=8.5, label_size=6, gap=3.5) + gap
        y -= detail_block(c, pad, y, inner, 'ticket', 'Pass type', [(pass_type_text(view), 'semibold', 8.8, theme.INK, 1)],
                          icon_size=8.5, label_size=6, gap=3.5) + gap
        y -= access_chips(c, view, pad, y, inner, size=6.8, chip_h=15, gap=4, label_size=6, max_rows=1)
        content_bottom = y

        # Stub, anchored to the bottom of the ticket
        items = view.instructions[:max_instructions]
        stub_h = self._stub(NULL, view, items, 0)
        return content_bottom, stub_h, items

    def _qr_area(self, c, view, top, box):
        """QR centred; under it the registration number (left) and status (right)."""
        W, _ = self.page_size
        number_size = 14
        h = box + 10 + 6 + 4 + number_size
        if _live(c):
            x = (W - box) / 2
            kit.round_rect(c, x, top - box, box, box, box * 0.075, fill=theme.WHITE, stroke=theme.LINE, width=0.9)
            inner = box - 20
            if view.qr:
                kit.draw_qr(c, view.qr, x + 10, top - box + 10, inner)
            else:
                kit.round_rect(c, x + 10, top - box + 10, inner, inner, box * 0.05, stroke=theme.INDIGO_200,
                               width=1, dash=(3, 3))
                msg = ('Your QR code appears once the organiser approves this registration.'
                       if view.status == 'PENDING' else 'No QR code: this pass can’t be used for entry.')
                lines = kit.wrap(msg, FONTS['medium'], 7.6, inner - 20, 4)
                y = top - box / 2 + len(lines) * 9.9 / 2 - 7.6
                for i, line in enumerate(lines):
                    kit.draw_text(c, W / 2, y - i * 9.9, line, FONTS['medium'], 7.6, theme.INK_SUBTLE, align='center')
            y = top - box - 10 - 6
            kit.label(c, self.PAD, y, 'Registration no.', size=6)
            kit.draw_text(c, self.PAD, y - 4 - number_size * 0.8, view.registration_number, FONTS['mono'], number_size,
                          theme.INK, char_space=number_size * 0.1)
            st = theme.STATUS_STYLES.get(view.display_status, theme.STATUS_STYLES['PENDING'])
            kit.pill(c, W - self.PAD, top - h + 1, st['label'].upper(), st['fill'], st['text'], size=6.8, h=17,
                     pad_x=8, icon_name=st['icon'], align='right')
        return h

    def _attendee_lines(self, view):
        lines = attendee_lines(view, 12, 8)
        if view.is_group and not view.is_personal and view.participants:
            names = [n for n, _ in view.participants]
            shown = ', '.join(names[:3]) + (f' +{len(names) - 3} more' if len(names) > 3 else '')
            lines.append((shown, 'regular', 8, theme.INK_MUTED, 2))
        return lines

    def _stub(self, c, view, items, bottom):
        W, _ = self.page_size
        pad = self.PAD
        foot_h = 24
        inner = W - 2 * pad
        b_h = bullets(NULL, items, pad, 0, inner, size=7.4, max_lines_each=2) if items else 0
        h = 14 + (6 + 7 + b_h if items else 0) + 10 + foot_h
        if _live(c):
            top = bottom + h
            c.setFillColor(theme.SURFACE)
            c.rect(0, bottom, W, h, stroke=0, fill=1)
            y = top - 14
            if items:
                kit.label(c, pad, y - 6, 'Entry instructions', size=6)
                bullets(c, items, pad, y - 13, inner, size=7.4, max_lines_each=2)
                y -= 6 + 7 + b_h + 10
            # footer strip
            c.saveState()
            c.setStrokeColor(theme.LINE)
            c.setLineWidth(0.6)
            c.line(pad, bottom + foot_h, W - pad, bottom + foot_h)
            c.restoreState()
            kit.brand_mark(c, pad, bottom + 7, 9)
            kit.draw_text(c, pad + 12.5, bottom + 9.2, theme.PASS_CREDIT, FONTS['semibold'], 6.4, theme.INK_MUTED)
            note = qr_note(view)
            note_w = kit.draw_text(c, W - pad, bottom + 9.2, note, FONTS['medium'], 6.4, theme.INK_SUBTLE, align='right')
            kit.icon(c, 'shield', W - pad - note_w - 10, bottom + 8, 7.5, theme.INDIGO_600, weight=1.1)
        return h

    # (QR box, instructions kept, title lines, venue lines), tried in order
    FIT_STEPS = ((146, 3, 3, 2), (146, 2, 3, 2), (140, 2, 2, 2), (140, 1, 2, 1), (130, 1, 2, 1), (122, 0, 2, 1))

    def _fit(self, view):
        for step in self.FIT_STEPS:
            content_bottom, stub_h, _ = self._layout(NULL, view, *step)
            if content_bottom - 8 >= stub_h:
                return step
        return self.FIT_STEPS[-1]

    def draw(self, c, view, page, page_no, page_count):
        W, H = self.page_size
        step = self._fit(view)
        c.setFillColor(theme.WHITE)
        c.rect(0, 0, W, H, stroke=0, fill=1)
        content_bottom, stub_h, items = self._layout(NULL, view, *step)
        self._stub(c, view, items, 0)
        self._layout(c, view, *step)
        kit.perforation(c, 0, stub_h, W, notch_r=7)
        if view.sample:
            kit.watermark(c, W, H)


TEMPLATES = {t.key: t for t in (A4PassTemplate(), TicketPassTemplate())}


def get_template(key):
    return TEMPLATES.get((key or 'a4').lower()) or TEMPLATES['a4']
