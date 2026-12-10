"""
Branding for event passes.

- The organisation's pass branding (logo, primary and accent colour) lives in
  `event_branding`, one row per organisation, managed from the Events section.
- Each event can add a banner and its own pass settings: entry instructions and
  support contacts (falling back to the organisation's contact details).

Images arrive as data URLs from the browser. They are decoded, checked and
re-encoded here (which also drops any metadata and anything that is not plain
pixels), then stored as a data URL again: a PNG logo, a JPEG banner.
"""
import base64
import binascii
import hashlib
import re
from io import BytesIO

from ..extensions import db
from ..models.event import EventBranding
from ..utils.event_helpers import EMAIL_RE, PHONE_CHARS_RE
from ..utils.exceptions import ValidationError

HEX_RE = re.compile(r'^#[0-9A-Fa-f]{6}$')
DATA_URL_RE = re.compile(r'^data:image/(png|jpe?g|webp);base64,(.+)$', re.S | re.I)
URL_RE = re.compile(r'^(https?://)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(/\S*)?$')

IMAGE_RULES = {
    # max upload bytes, longest side after resize, output format
    'logo': {'max_bytes': 2 * 1024 * 1024, 'max_side': 800, 'format': 'PNG'},
    'banner': {'max_bytes': 6 * 1024 * 1024, 'max_side': 2400, 'format': 'JPEG'},
}
MAX_PIXELS = 40_000_000  # refuse decompression bombs before resizing

PASS_SETTING_LIMITS = {'entry_instructions': 800, 'support_email': 255, 'support_phone': 32, 'support_website': 200}

# AccessHub's own palette: what a pass uses when the organisation set nothing
DEFAULT_PRIMARY = '#3730A3'  # indigo
DEFAULT_ACCENT = '#2563EB'   # blue


def _invalid(errors):
    return ValidationError('Please fix the highlighted fields', payload={'errors': errors})


# --- Images ------------------------------------------------------------------

def normalize_image(value, kind, field):
    """Data URL from the browser -> (normalised data URL, short version hash).
    Raises a field error when the file is not a usable image."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    rules = IMAGE_RULES[kind]
    match = DATA_URL_RE.match((value or '').strip())
    if not match:
        raise _invalid({field: 'Upload a PNG, JPG or WebP image'})
    try:
        raw = base64.b64decode(match.group(2), validate=False)
    except (binascii.Error, ValueError):
        raise _invalid({field: 'This image could not be read'})
    if len(raw) > rules['max_bytes']:
        raise _invalid({field: f'Use an image under {rules["max_bytes"] // (1024 * 1024)} MB'})
    try:
        image = Image.open(BytesIO(raw))
        if image.width * image.height > MAX_PIXELS:
            raise _invalid({field: 'This image is too large'})
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise _invalid({field: 'This image could not be read'})
    image = ImageOps.exif_transpose(image)
    if image.width < 16 or image.height < 16:
        raise _invalid({field: 'This image is too small'})
    image.thumbnail((rules['max_side'], rules['max_side']), Image.LANCZOS)

    out = BytesIO()
    if rules['format'] == 'PNG':
        image = image.convert('RGBA')
        image.save(out, 'PNG', optimize=True)
        mime = 'image/png'
    else:
        if image.mode in ('RGBA', 'LA', 'P'):
            rgba = image.convert('RGBA')
            flat = Image.new('RGB', rgba.size, (255, 255, 255))
            flat.paste(rgba, mask=rgba.split()[-1])
            image = flat
        else:
            image = image.convert('RGB')
        image.save(out, 'JPEG', quality=86, optimize=True, progressive=True)
        mime = 'image/jpeg'
    data = out.getvalue()
    return f'data:{mime};base64,{base64.b64encode(data).decode("ascii")}', hashlib.sha1(data).hexdigest()[:12]


def image_bytes(data_url):
    """(bytes, mime) from a stored data URL, or (None, None)."""
    match = DATA_URL_RE.match(data_url or '')
    if not match:
        return None, None
    try:
        return base64.b64decode(match.group(2)), f'image/{match.group(1).lower().replace("jpg", "jpeg")}'
    except (binascii.Error, ValueError):
        return None, None


# --- Colours -----------------------------------------------------------------

def normalize_color(value, field, errors):
    if value in (None, ''):
        return None
    text = str(value).strip()
    if not HEX_RE.match(text):
        errors[field] = 'Use a colour like #1E3A8A'
        return None
    return text.upper()


# --- Organisation branding ---------------------------------------------------

def get_branding(organization_id):
    return db.session.get(EventBranding, organization_id)


def logo_url(organization_id, branding):
    if not branding or not branding.logo_version:
        return None
    return f'/api/v2/public/event-assets/org/{organization_id}/logo?v={branding.logo_version}'


def branding_to_dict(organization_id, branding=None, include_logo=False):
    branding = branding if branding is not None else get_branding(organization_id)
    data = {
        'primary_color': branding.primary_color if branding else None,
        'accent_color': branding.accent_color if branding else None,
        'has_logo': bool(branding and branding.logo_version),
        'logo_url': logo_url(organization_id, branding),
        'defaults': {'primary_color': DEFAULT_PRIMARY, 'accent_color': DEFAULT_ACCENT},
    }
    if include_logo:
        data['logo'] = branding.logo if branding and branding.logo_version else None
    return data


def update_branding(organization_id, payload):
    """payload: primary_color, accent_color (hex or empty), logo (data URL, or null to remove)."""
    branding = get_branding(organization_id) or EventBranding(organization_id=organization_id)
    errors = {}
    for field in ('primary_color', 'accent_color'):
        if field in payload:
            color = normalize_color(payload.get(field), field, errors)
            if field not in errors:
                setattr(branding, field, color)
    if 'logo' in payload:
        if payload.get('logo') in (None, ''):
            branding.logo, branding.logo_version = None, None
        elif not str(payload['logo']).startswith('/api/'):  # the current logo's URL sent back unchanged
            try:
                branding.logo, branding.logo_version = normalize_image(payload['logo'], 'logo', 'logo')
            except ValidationError as exc:
                errors.update(exc.payload['errors'])
    if errors:
        db.session.rollback()
        raise _invalid(errors)
    db.session.add(branding)
    db.session.commit()
    return branding


# --- Event pass settings -----------------------------------------------------

def normalize_pass_settings(raw, errors):
    raw = raw if isinstance(raw, dict) else {}
    out = {}
    for key, limit in PASS_SETTING_LIMITS.items():
        value = (str(raw.get(key) or '')).strip()
        if not value:
            continue
        field = f'pass_settings.{key}'
        if len(value) > limit:
            errors[field] = f'Use at most {limit} characters'
        elif key == 'support_email' and not EMAIL_RE.match(value):
            errors[field] = 'Enter a valid email address'
        elif key == 'support_phone' and not PHONE_CHARS_RE.match(value):
            errors[field] = 'Use digits, spaces and + ( ) - only'
        elif key == 'support_website' and not URL_RE.match(value):
            errors[field] = 'Enter a web address like example.com/help'
        else:
            out[key] = value
    return out


def pass_settings_to_dict(event):
    settings = event.pass_settings if isinstance(event.pass_settings, dict) else {}
    return {key: settings.get(key) or '' for key in PASS_SETTING_LIMITS}


def banner_url(event):
    if not event.banner_version:
        return None
    return f'/api/v2/public/event-assets/event/{event.id}/banner?v={event.banner_version}'


def apply_banner(event, payload, errors):
    """'banner_image' in the event payload: data URL to set, null/'' to remove,
    or the current banner URL / absent to keep it."""
    if 'banner_image' not in payload:
        return
    value = payload.get('banner_image')
    if value in (None, ''):
        event.banner_image, event.banner_version = None, None
    elif str(value).startswith('/api/'):
        return
    else:
        try:
            event.banner_image, event.banner_version = normalize_image(value, 'banner', 'banner_image')
        except ValidationError as exc:
            errors.update(exc.payload['errors'])


def public_branding(event):
    """What the attendee's pass page needs to draw the organisation's block."""
    org = event.organization
    branding = get_branding(event.organization_id)
    return {
        'organization_name': org.name if org else None,
        'logo_url': logo_url(event.organization_id, branding),
        'primary_color': (branding.primary_color if branding else None) or DEFAULT_PRIMARY,
        'accent_color': (branding.accent_color if branding else None) or DEFAULT_ACCENT,
        'custom_colors': bool(branding and (branding.primary_color or branding.accent_color)),
    }


def support_contacts(event):
    """Event's support contacts, each falling back to the organisation's."""
    settings = pass_settings_to_dict(event)
    org = event.organization
    return {
        'email': settings['support_email'] or (org.contact_email if org else None) or None,
        'phone': settings['support_phone'] or (org.contact_phone if org else None) or None,
        'website': settings['support_website'] or (org.website if org else None) or None,
    }
