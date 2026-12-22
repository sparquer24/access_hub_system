"""Private uploads. Persist only normalized pixels, never executable document content."""
import base64
import hmac
import io
import json
import math
import threading

from cryptography.fernet import Fernet
from flask import current_app
from PIL import Image, ImageOps

from ..extensions import db
from ..models import OnboardingFile
from ..utils.exceptions import ValidationError, NotFoundError

POSES = ('front', 'left', 'right', 'up', 'down')
DOCUMENTS = ('identity', 'address_proof')
MAX_BYTES = 5 * 1024 * 1024
_pdf_lock = threading.Lock()  # PDFium must not run concurrently in one process.


def _cipher(application_id, kind):
    context = f'onboarding:v1:{application_id}:{kind}'.encode()
    key = hmac.digest(current_app.secret_key.encode(), context, 'sha256')
    return Fernet(base64.urlsafe_b64encode(key))


def answers(row):
    if not row.draft:
        return {}
    return json.loads(_cipher(row.id, 'draft').decrypt(row.draft))


def save_answers(row, data):
    row.draft = _cipher(row.id, 'draft').encrypt(json.dumps(data).encode())


def read_file(row, kind):
    item = db.session.get(OnboardingFile, (row.id, kind))
    if not item:
        raise NotFoundError('Upload')
    return _cipher(row.id, kind).decrypt(item.content)


def _pdf(raw):
    import pypdfium2 as pdfium
    with _pdf_lock:
        with pdfium.PdfDocument(raw) as doc:
            if not 1 <= len(doc) <= 2:
                raise ValidationError('Upload one or two pages per document.')
            pages = []
            for n in range(len(doc)):
                page = doc[n]
                width, height = page.get_size()
                if not all(math.isfinite(v) and 10 <= v <= 10000 for v in (width, height)):
                    raise ValidationError('Invalid PDF page size.')
                bitmap = page.render(scale=1800 / max(width, height))
                pages.append(bitmap.to_pil().convert('RGB'))
                bitmap.close()
                page.close()
    image = Image.new('RGB', (max(p.width for p in pages), sum(p.height for p in pages)), 'white')
    y = 0
    for p in pages:
        image.paste(p, (0, y))
        y += p.height
    return image


def normalize(raw, kind):
    if not raw or len(raw) > MAX_BYTES:
        raise ValidationError('Choose a nonempty file up to 5 MB.')
    try:
        if kind in DOCUMENTS and raw.startswith(b'%PDF-'):
            image = _pdf(raw)
        else:
            with Image.open(io.BytesIO(raw), formats=['JPEG', 'PNG']) as source:
                if source.width * source.height > 20000000 or min(source.size) < 100:
                    raise ValidationError('Choose an image at least 100 pixels wide and tall, up to 20 MP.')
                size = 1800 if kind in DOCUMENTS else 1000
                source.thumbnail((size, size))
                image = ImageOps.exif_transpose(source).convert('RGB')
        output = io.BytesIO()
        image.save(output, 'JPEG', quality=90)
        return output.getvalue()
    except ValidationError:
        raise
    except Exception as exc:
        formats = 'JPEG, PNG or PDF' if kind in DOCUMENTS else 'JPEG or PNG'
        raise ValidationError(f'Cannot read this file. Choose a valid {formats}.') from exc


def check_pose(kind, content, checks):
    from ..utils.face_prototype import check_photo, decode_image_b64
    pose = check_photo(decode_image_b64(base64.b64encode(content).decode()))
    if not pose['usable'] or pose['faces'] != 1 or pose['yaw'] is None or pose['pitch'] is None:
        raise ValidationError(pose.get('message') or 'Keep one face in view and try again.')
    if kind == 'front':
        if abs(pose['yaw']) > .15 or not .30 <= pose['pitch'] <= .70:
            raise ValidationError('Look straight at the camera with your head level.')
    else:
        axis, minimum, opposite = {
            'left': ('yaw', .15, None), 'right': ('yaw', .15, 'left'),
            'up': ('pitch', .06, None), 'down': ('pitch', .06, 'up'),
        }[kind]
        base = checks['front'][axis]
        delta = pose[axis] - base
        if abs(delta) < minimum:
            raise ValidationError('Move your head a little further and try again.')
        if opposite and delta * (checks[opposite][axis] - base) >= 0:
            raise ValidationError('Move in the opposite direction to the previous photo.')
    return {key: float(pose[key]) for key in ('yaw', 'pitch')}


def upload(row, kind, raw):
    if kind not in ('portrait', *row.job['documents'], *POSES):
        raise ValidationError('Unexpected upload.')
    content = normalize(raw, kind)
    if kind in POSES:
        if [key for key in POSES if key not in row.checks][:1] != [kind]:
            raise ValidationError('Follow the guided capture in order.')
        result = check_pose(kind, content, row.checks)
    else:
        result = True
    db.session.merge(OnboardingFile(application_id=row.id, kind=kind,
                                    content=_cipher(row.id, kind).encrypt(content)))
    row.checks = {**row.checks, kind: result}


def discard(row, kinds):
    OnboardingFile.query.filter_by(application_id=row.id).filter(
        OnboardingFile.kind.in_(kinds)).delete(synchronize_session='fetch')
    row.checks = {k: v for k, v in row.checks.items() if k not in kinds}


def enrollment_photos(row):
    return [base64.b64encode(read_file(row, pose)).decode() for pose in POSES if pose in row.checks]
