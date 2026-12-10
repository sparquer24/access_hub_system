"""
Event pass PDFs.

    view.py        PassView: what a pass shows, built from a registration (or a sample)
    theme.py       palette, fonts, pass category and status styles
    canvas_kit.py  drawing helpers (text fitting, QR, images, brand mark, icons)
    templates.py   page templates: 'a4' and 'ticket' (add more in TEMPLATES)
    render.py      PassViews -> PDF bytes

    pdf = render_passes([build_pass_view(registration)], fmt='ticket')
"""
from .render import render_passes
from .templates import TEMPLATES, get_template
from .view import PassView, build_pass_view, sample_pass_view, views_for_registrations

FORMATS = tuple(TEMPLATES)

__all__ = [
    'FORMATS', 'PassView', 'TEMPLATES', 'build_pass_view', 'get_template', 'render_passes', 'sample_pass_view',
    'views_for_registrations',
]
