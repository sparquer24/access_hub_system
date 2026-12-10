"""Render PassViews to one PDF with a chosen template."""
from io import BytesIO

from reportlab.pdfgen import canvas

from . import theme
from .templates import get_template


def render_passes(views, fmt='a4', title=None):
    """PDF bytes: each pass starts on a new page (an A4 group pass may run on)."""
    views = list(views)
    if not views:
        raise ValueError('No passes to render')
    theme.register_fonts()
    template = get_template(fmt)

    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=template.page_size, pageCompression=1)
    first = views[0]
    c.setTitle(title or f'Event pass {first.registration_number} · {first.event_title}')
    c.setAuthor(f'{theme.PLATFORM_NAME} {theme.PLATFORM_BY}')
    c.setSubject(first.event_title)
    c.setCreator(f'{theme.PLATFORM_NAME} {theme.PLATFORM_BY}')
    c.setKeywords('event pass, ticket, AccessHub')

    for view in views:
        pages = template.plan(view)
        for number, page in enumerate(pages, start=1):
            c.setPageSize(template.page_size)
            template.draw(c, view, page, number, len(pages))
            c.showPage()
    c.save()
    return buffer.getvalue()
