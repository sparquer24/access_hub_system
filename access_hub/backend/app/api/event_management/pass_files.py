"""Shared bits for routes that send pass PDFs and branding images."""
from flask import make_response, request

from ...services import event_branding_service as branding_svc
from ...services.event_pass import FORMATS

MAX_PASSES_PER_FILE = 1000


def pass_format():
    fmt = (request.args.get('format') or 'a4').lower()
    return fmt if fmt in FORMATS else 'a4'


def flag(name):
    return (request.args.get(name) or '').lower() in ('1', 'true', 'yes')


def pdf_response(data, filename):
    """inline=1 opens in the browser's viewer (preview); otherwise a download."""
    response = make_response(data)
    response.headers['Content-Type'] = 'application/pdf'
    disposition = 'inline' if flag('inline') else 'attachment'
    response.headers['Content-Disposition'] = f'{disposition}; filename="{filename}"'
    response.headers['Cache-Control'] = 'private, no-store'  # passes carry names and a live QR
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


def pdf_name(base, fmt):
    return f'{base}{"-ticket" if fmt == "ticket" else ""}.pdf'


def image_response(data_url, version):
    data, mime = branding_svc.image_bytes(data_url)
    if not data:
        return None
    response = make_response(data)
    response.headers['Content-Type'] = mime
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['ETag'] = version or ''
    # The URL carries the version, so a matching one can be cached for good
    if version and request.args.get('v') == version:
        response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
    else:
        response.headers['Cache-Control'] = 'public, max-age=300'
    return response
