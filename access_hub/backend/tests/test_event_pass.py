"""
Event pass design tests (SQLite): PDF passes for every pass category and both
formats, organisation branding, event banner and pass settings, group and
per-attendee passes with personal QR codes, and passes with optional data missing.

Text inside PDFs is read with pypdf (requirements-dev.txt); those assertions
are skipped where it isn't installed.
"""
import base64
import re
from datetime import datetime, timedelta
from io import BytesIO

import pytest
from PIL import Image

from app import db
from app.models.event import EventRegistration
from app.services.event_pass import PassView, render_passes, templates, theme, views_for_registrations
from app.utils.event_helpers import PERSON_QR_PREFIX, QR_PREFIX
from test_event_management import event_payload, h, person, type_id, world  # noqa: F401 (fixture)

A4_SIZE = (595.28, 841.89)
TICKET_SIZE = (283.46, 637.80)
CATEGORIES = ('GENERAL', 'VIP', 'SPEAKER', 'STAFF', 'GROUP')


# --- Helpers -----------------------------------------------------------------

def pdf_reader(data):
    pypdf = pytest.importorskip('pypdf')
    return pypdf.PdfReader(BytesIO(data))


def pdf_text(data):
    return '\n'.join(page.extract_text() or '' for page in pdf_reader(data).pages)


def page_count(data):
    try:
        return len(pdf_reader(data).pages)
    except pytest.skip.Exception:
        return len(re.findall(rb'/Type\s*/Page[^s]', data))


def page_size(data):
    box = pdf_reader(data).pages[0].mediabox
    return round(float(box.width), 2), round(float(box.height), 2)


def image_data_url(fmt='PNG', size=(320, 120), color=(14, 116, 144, 255)):
    img = Image.new('RGBA' if fmt == 'PNG' else 'RGB', size, color if fmt == 'PNG' else color[:3])
    buf = BytesIO()
    img.save(buf, fmt)
    mime = 'png' if fmt == 'PNG' else 'jpeg'
    return f'data:image/{mime};base64,{base64.b64encode(buf.getvalue()).decode()}'


def pass_event_payload(**overrides):
    payload = event_payload(registration_types=[
        {'name': 'Delegate', 'kind': 'INDIVIDUAL', 'capacity': 50, 'pass_category': 'GENERAL'},
        {'name': 'VIP Delegate', 'kind': 'INDIVIDUAL', 'capacity': 10, 'pass_category': 'VIP',
         'access_areas': ['Main hall', 'VIP lounge', ' VIP lounge ', 'Priority entry']},
        {'name': 'Speaker', 'kind': 'INDIVIDUAL', 'pass_category': 'SPEAKER', 'access_areas': 'Main hall, Backstage'},
        {'name': 'Crew', 'kind': 'INDIVIDUAL', 'pass_category': 'STAFF', 'access_areas': ['All areas']},
        {'name': 'Team', 'kind': 'GROUP', 'min_participants': 2, 'max_participants_per_registration': 80},
    ])
    payload.update(overrides)
    return payload


def make_pass_event(client, world, **overrides):  # noqa: F811
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events', json=pass_event_payload(**overrides),
                      headers=h(world, 'admin_a'))
    assert res.status_code == 201, res.get_json()
    event = res.get_json()['data']
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/publish', headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    return res.get_json()['data']


def admin_register(client, world, event, type_name, people, **extra):  # noqa: F811
    body = {'registration_type_id': type_id(event, type_name), 'participants': people, 'confirm_duplicates': True,
            **extra}
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}/registrations', json=body,
                      headers=h(world, 'admin_a'))
    assert res.status_code == 201, res.get_json()
    return res.get_json()['data']


def ev_url(world, event):  # noqa: F811
    return f'/api/v2/organizations/{world["org_a"]}/events/{event["id"]}'


def group_people(n):
    return [person(i, designation='Engineer') for i in range(1, n + 1)]


# --- Pass categories and formats ---------------------------------------------

def test_types_carry_pass_category_and_access_areas(client, world):
    event = make_pass_event(client, world)
    types = {t['name']: t for t in event['registration_types']}
    assert types['Delegate']['pass_category'] == 'GENERAL'
    assert types['VIP Delegate']['access_areas'] == ['Main hall', 'VIP lounge', 'Priority entry']  # trimmed, deduped
    assert types['Speaker']['access_areas'] == ['Main hall', 'Backstage']  # comma string accepted
    assert types['Team']['pass_category'] == 'GROUP'  # defaulted from the group kind

    # An update that leaves the fields out keeps them (older clients)
    payload_types = [{k: v for k, v in t.items() if k not in ('pass_category', 'access_areas')}
                     for t in event['registration_types']]
    res = client.put(ev_url(world, event), json={'registration_types': payload_types}, headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    after = {t['name']: t for t in res.get_json()['data']['registration_types']}
    assert after['VIP Delegate']['pass_category'] == 'VIP'
    assert after['VIP Delegate']['access_areas'] == ['Main hall', 'VIP lounge', 'Priority entry']


def test_bad_pass_category_and_access_areas_are_field_errors(client, world):
    payload = pass_event_payload()
    payload['registration_types'][0]['pass_category'] = 'PLATINUM'
    payload['registration_types'][1]['access_areas'] = [f'Area {i}' for i in range(9)]
    res = client.post(f'/api/v2/organizations/{world["org_a"]}/events', json=payload, headers=h(world, 'admin_a'))
    assert res.status_code == 400
    errors = res.get_json()['errors']
    assert 'registration_types.0.pass_category' in errors
    assert 'registration_types.1.access_areas' in errors


@pytest.mark.parametrize('fmt,size', [('a4', A4_SIZE), ('ticket', TICKET_SIZE)])
def test_every_pass_category_renders_in_both_formats(client, world, fmt, size):
    event = make_pass_event(client, world)
    regs = {
        'GENERAL': admin_register(client, world, event, 'Delegate', [person(1, designation='CTO')]),
        'VIP': admin_register(client, world, event, 'VIP Delegate', [person(2)]),
        'SPEAKER': admin_register(client, world, event, 'Speaker', [person(3)]),
        'STAFF': admin_register(client, world, event, 'Crew', [person(4)]),
        'GROUP': admin_register(client, world, event, 'Team', group_people(3), company_name='Acme Ltd',
                                contact_name='Lead Person', contact_phone='9876500099'),
    }
    labels = {'GENERAL': 'GENERAL', 'VIP': 'VIP', 'SPEAKER': 'SPEAKER', 'STAFF': 'STAFF', 'GROUP': 'GROUP'}
    for category, reg in regs.items():
        res = client.get(f'{ev_url(world, event)}/registrations/{reg["id"]}/pass.pdf?format={fmt}',
                         headers=h(world, 'admin_a'))
        assert res.status_code == 200, (category, res.get_data()[:200])
        assert res.mimetype == 'application/pdf'
        assert res.headers['Content-Disposition'].startswith('attachment;')
        assert res.headers['Cache-Control'] == 'private, no-store'
        data = res.get_data()
        assert data.startswith(b'%PDF')
        assert page_size(data) == size
        text = pdf_text(data)
        assert labels[category] in text
        assert reg['registration_number'] in text
        assert 'AccessHub' in text and 'SPARQUER' in text
        assert 'Org A' in text
        # Contact details never go on the pass
        for p in reg['participants']:
            assert p['phone'] not in text
            assert (p['email'] or '@@') not in text
    assert 'VIP lounge' in pdf_text(client.get(
        f'{ev_url(world, event)}/registrations/{regs["VIP"]["id"]}/pass.pdf?format={fmt}',
        headers=h(world, 'admin_a')).get_data())


def test_attendee_downloads_pass_with_their_link(client, world):
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'Delegate', [person(1)])
    token = reg['pass_token']
    res = client.get(f'/api/v2/public/event-passes/{token}/pdf?format=ticket&inline=1')
    assert res.status_code == 200
    assert res.headers['Content-Disposition'].startswith('inline;')
    assert f'pass-{reg["registration_number"]}-ticket.pdf' in res.headers['Content-Disposition']
    assert client.get('/api/v2/public/event-passes/not-a-token/pdf').status_code == 404


def test_pass_pdf_respects_org_isolation_and_module(client, world):
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'Delegate', [person(1)])
    url = f'{ev_url(world, event)}/registrations/{reg["id"]}/pass.pdf'
    assert client.get(url, headers=h(world, 'admin_b')).status_code == 403
    assert client.get(url, headers=h(world, 'security_a')).status_code == 403
    from app.models import Organization
    org = db.session.get(Organization, world['org_a'])
    org.enabled_features = {**org.enabled_features, 'event_management': False}
    db.session.commit()
    assert client.get(f'/api/v2/public/event-passes/{reg["pass_token"]}/pdf').status_code == 404


# --- Branding ------------------------------------------------------------------

def test_organisation_branding_round_trip(client, world):
    url = f'/api/v2/organizations/{world["org_a"]}/event-branding'
    empty = client.get(url, headers=h(world, 'admin_a')).get_json()['data']
    assert empty['has_logo'] is False and empty['primary_color'] is None

    res = client.put(url, json={'logo': image_data_url(), 'primary_color': '#0e7490', 'accent_color': '#2563EB'},
                     headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    data = res.get_json()['data']
    assert data['has_logo'] and data['primary_color'] == '#0E7490'
    logo = client.get(data['logo_url'])
    assert logo.status_code == 200 and logo.mimetype == 'image/png'
    assert 'immutable' in logo.headers['Cache-Control']
    Image.open(BytesIO(logo.get_data())).verify()

    # Sending the current URL back keeps the logo; null removes it
    same = client.put(url, json={'logo': data['logo_url']}, headers=h(world, 'admin_a')).get_json()['data']
    assert same['logo_url'] == data['logo_url']
    gone = client.put(url, json={'logo': None}, headers=h(world, 'admin_a')).get_json()['data']
    assert gone['has_logo'] is False
    assert client.get(data['logo_url']).status_code == 404


def test_branding_validation_and_permissions(client, world):
    url = f'/api/v2/organizations/{world["org_a"]}/event-branding'
    res = client.put(url, json={'primary_color': 'blue', 'logo': 'data:image/png;base64,bm90IGFuIGltYWdl'},
                     headers=h(world, 'admin_a'))
    assert res.status_code == 400
    assert set(res.get_json()['errors']) == {'primary_color', 'logo'}
    res = client.put(url, json={'logo': 'data:text/html;base64,PHNjcmlwdD4='}, headers=h(world, 'admin_a'))
    assert res.status_code == 400
    assert client.put(url, json={'primary_color': '#000000'}, headers=h(world, 'admin_b')).status_code == 403
    assert client.put(url, json={'primary_color': '#000000'}, headers=h(world, 'security_a')).status_code == 403


def test_logo_is_reencoded_and_resized(client, world):
    url = f'/api/v2/organizations/{world["org_a"]}/event-branding'
    big = image_data_url('JPEG', size=(2400, 900))
    data = client.put(url, json={'logo': big}, headers=h(world, 'admin_a')).get_json()['data']
    stored = Image.open(BytesIO(client.get(data['logo_url']).get_data()))
    assert stored.format == 'PNG' and max(stored.size) <= 800


def test_event_banner_and_pass_settings(client, world):
    event = make_pass_event(client, world)
    settings = {'entry_instructions': 'Use Gate 3.\nBring your laptop.', 'support_email': 'help@orga.test',
                'support_phone': '+91 40 1234 5678', 'support_website': 'orga.test/help'}
    res = client.put(ev_url(world, event), json={'banner_image': image_data_url('JPEG', size=(1800, 600)),
                                                 'pass_settings': settings}, headers=h(world, 'admin_a'))
    assert res.status_code == 200, res.get_json()
    updated = res.get_json()['data']
    assert updated['pass_settings'] == settings
    banner = client.get(updated['banner_url'])
    assert banner.status_code == 200 and banner.mimetype == 'image/jpeg'

    reg = admin_register(client, world, event, 'Delegate', [person(1)])
    pdf = client.get(f'{ev_url(world, event)}/registrations/{reg["id"]}/pass.pdf', headers=h(world, 'admin_a'))
    text = pdf_text(pdf.get_data())
    assert 'Use Gate 3.' in text
    # Support contacts are not printed on the pass; the footer credits SPARQUER AI
    assert 'help@orga.test' not in text and 'Support' not in text
    assert 'Engineered by SPARQUER AI' in text and 'Powered by' not in text

    # The attendee's pass page gets the same instructions and contacts
    public = client.get(f'/api/v2/public/event-passes/{reg["pass_token"]}').get_json()['data']
    assert public['instructions'][0] == 'Use Gate 3.'
    assert public['support']['email'] == 'help@orga.test'
    assert public['event']['banner_url'] == updated['banner_url']
    assert public['pass_category'] == 'GENERAL'
    assert public['attendee_detail'] is None

    # Leaving banner_image out keeps it; null removes it
    kept = client.put(ev_url(world, event), json={'venue': 'Hall 2'}, headers=h(world, 'admin_a')).get_json()['data']
    assert kept['banner_url'] == updated['banner_url']
    removed = client.put(ev_url(world, event), json={'banner_image': None}, headers=h(world, 'admin_a')).get_json()['data']
    assert removed['banner_url'] is None


def test_bad_pass_settings_are_field_errors(client, world):
    event = make_pass_event(client, world)
    res = client.put(ev_url(world, event), json={'pass_settings': {'support_email': 'nope', 'support_phone': 'call me',
                                                                   'support_website': 'not a url'}},
                     headers=h(world, 'admin_a'))
    assert res.status_code == 400
    assert set(res.get_json()['errors']) == {
        'pass_settings.support_email', 'pass_settings.support_phone', 'pass_settings.support_website'}


def test_support_falls_back_to_organisation_contacts(client, world):
    from app.models import Organization
    org = db.session.get(Organization, world['org_a'])
    org.contact_email = 'office@orga.test'
    db.session.commit()
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'Delegate', [person(1)])
    public = client.get(f'/api/v2/public/event-passes/{reg["pass_token"]}').get_json()['data']
    assert public['support']['email'] == 'office@orga.test'
    assert public['branding']['organization_name'] == 'Org A'


def test_branded_pass_renders_with_logo_and_colours(client, world):
    client.put(f'/api/v2/organizations/{world["org_a"]}/event-branding',
               json={'logo': image_data_url(), 'primary_color': '#FDE68A', 'accent_color': '#111827'},
               headers=h(world, 'admin_a'))
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'VIP Delegate', [person(1)])
    plain = render_passes(views_for_registrations([db.session.get(EventRegistration, reg['id'])]))
    assert plain.startswith(b'%PDF')
    assert b'/Subtype /Image' in plain  # the logo is embedded
    public = client.get(f'/api/v2/public/event-passes/{reg["pass_token"]}').get_json()['data']
    assert public['branding']['primary_color'] == '#FDE68A' and public['branding']['custom_colors']


# --- Groups and personal QR codes ---------------------------------------------

def test_group_pass_lists_attendees_and_per_attendee_passes(client, world):
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'Team', group_people(5), company_name='Acme Ltd',
                         contact_name='Lead Person', contact_phone='9876500099')
    url = f'{ev_url(world, event)}/registrations/{reg["id"]}/pass.pdf'
    one = client.get(url, headers=h(world, 'admin_a')).get_data()
    text = pdf_text(one)
    assert 'Acme Ltd' in text and 'Person 5' in text and 'admits 5 people' in text

    personal = client.get(f'{url}?per_attendee=1&format=ticket', headers=h(world, 'admin_a')).get_data()
    assert page_count(personal) == 5
    personal_text = pdf_text(personal)
    assert 'ATTENDEE 3 OF 5' in personal_text and 'admits 1 person' in personal_text


def test_large_group_attendee_list_runs_onto_more_pages(client, world):
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'Team', group_people(70), company_name='Big Co',
                         contact_name='Lead Person', contact_phone='9876500099')
    a4 = client.get(f'{ev_url(world, event)}/registrations/{reg["id"]}/pass.pdf', headers=h(world, 'admin_a')).get_data()
    assert page_count(a4) >= 2
    assert 'Person 70' in pdf_text(a4)
    ticket = client.get(f'{ev_url(world, event)}/registrations/{reg["id"]}/pass.pdf?format=ticket',
                        headers=h(world, 'admin_a')).get_data()
    assert page_count(ticket) == 1


def test_small_group_with_banner_stays_on_one_a4_sheet(client, world):
    event = make_pass_event(client, world)
    client.put(ev_url(world, event), json={'banner_image': image_data_url('JPEG', size=(1800, 600))},
               headers=h(world, 'admin_a'))
    reg = admin_register(client, world, event, 'Team', group_people(6), company_name='Acme Ltd',
                         contact_name='Lead Person', contact_phone='9876500099')
    a4 = client.get(f'{ev_url(world, event)}/registrations/{reg["id"]}/pass.pdf', headers=h(world, 'admin_a')).get_data()
    assert page_count(a4) == 1
    assert 'Person 6' in pdf_text(a4)


def test_personal_qr_checks_in_only_that_person(client, world):
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'Team', group_people(3), company_name='Acme Ltd',
                         contact_name='Lead Person', contact_phone='9876500099')
    registration = db.session.get(EventRegistration, reg['id'])
    views = views_for_registrations([registration], per_attendee=True)
    codes = [v.qr for v in views]
    assert len(set(codes)) == 3 and all(c.startswith(PERSON_QR_PREFIX + '.') for c in codes)

    lookup = f'{ev_url(world, event)}/check-in/lookup'
    look = client.post(lookup, json={'code': codes[1]}, headers=h(world, 'security_a')).get_json()['data']
    assert look['valid'] and look['registration']['id'] == reg['id']
    second = reg['participants'][1]['id']
    assert look['scanned_participant_id'] == second

    done = client.post(f'{ev_url(world, event)}/check-in', json={'registration_id': reg['id'], 'participant_ids': [second]},
                       headers=h(world, 'security_a'))
    assert done.status_code == 200, done.get_json()
    again = client.post(lookup, json={'code': codes[1]}, headers=h(world, 'security_a')).get_json()['data']
    assert again['reason'] == 'ALREADY_CHECKED_IN'
    others = client.post(lookup, json={'code': codes[0]}, headers=h(world, 'security_a')).get_json()['data']
    assert others['valid'] and others['reason'] is None  # the rest of the group can still come in

    # Tampering fails; a new registration QR retires the personal ones too
    head, pid, version, sig = codes[0].split('.')
    assert client.post(lookup, json={'code': f'{head}.{pid}.{version}.{sig[::-1]}'},
                       headers=h(world, 'security_a')).get_json()['data']['reason'] == 'INVALID_QR'
    client.post(f'{ev_url(world, event)}/registrations/{reg["id"]}/reissue-qr', headers=h(world, 'admin_a'))
    assert client.post(lookup, json={'code': codes[0]},
                       headers=h(world, 'security_a')).get_json()['data']['reason'] == 'QR_REPLACED'


def test_qr_payloads_hold_no_personal_data(client, world):
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'Team', group_people(2), company_name='Acme Ltd',
                         contact_name='Lead Person', contact_phone='9876500099')
    registration = db.session.get(EventRegistration, reg['id'])
    codes = [v.qr for v in views_for_registrations([registration], per_attendee=True)] + [reg['qr']]
    uuid = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
    shape = re.compile(rf'^({QR_PREFIX}|{PERSON_QR_PREFIX})\.{uuid}\.\d+\.[A-Za-z0-9_-]{{22}}$')
    for code in codes:
        assert shape.match(code), code
        for p in reg['participants']:
            for value in (p['full_name'], p['phone'], p['email'], reg['registration_number'], 'Acme'):
                assert value.lower() not in code.lower()


# --- Optional data missing ------------------------------------------------------

def test_pending_pass_with_no_optional_data_still_renders(client, world):
    event = make_pass_event(client, world, title='X1', venue='', registration_types=[
        {'name': 'Invite only', 'kind': 'INDIVIDUAL', 'requires_approval': True}])
    res = client.post(f'/api/v2/public/events/{event["slug"]}/registrations',
                      json={'registration_type_id': type_id(event, 'Invite only'), 'participants': [{'full_name': 'Al', 'phone': '9876543210'}]})
    assert res.status_code == 201, res.get_json()
    token = res.get_json()['data']['pass_token']
    for fmt in ('a4', 'ticket'):
        data = client.get(f'/api/v2/public/event-passes/{token}/pdf?format={fmt}').get_data()
        text = pdf_text(data)
        assert 'AWAITING APPROVAL' in text
        assert 'QR' in text


def test_cancelled_event_pass_says_so(client, world):
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'Delegate', [person(1)])
    client.post(f'{ev_url(world, event)}/cancel', headers=h(world, 'admin_a'))
    data = client.get(f'/api/v2/public/event-passes/{reg["pass_token"]}/pdf').get_data()
    assert 'EVENT CANCELLED' in pdf_text(data)


def test_templates_survive_extreme_and_missing_values():
    """No database: worst-case strings, a damaged logo, unknown category."""
    long = 'Lorem ipsum dolor sit amet consectetur adipiscing elit ' * 6
    views = [
        PassView(event_title=long[:200], registration_number='AAA-BBBB', venue=long[:255], event_category=long[:80],
                 start=datetime(2027, 1, 1, 9), end=datetime(2027, 1, 3, 18), timezone='Asia/Kolkata',
                 org_name=long[:255], org_logo=b'not an image', banner=b'\x89PNG broken', primary_color='nonsense',
                 pass_category='UNKNOWN', access_areas=[('Area ' + 'x' * 34)] * 8, holder_name=long[:150],
                 holder_detail=long[:150], instructions=[long[:300]] * 6, support_email='a' * 60 + '@x.test',
                 qr='AHEV1.x.1.y', issued_at=datetime(2026, 12, 8)),
        PassView(event_title='', registration_number=''),  # almost nothing at all
        PassView(event_title='Unicode – “quotes” · Café · Ünïcödé · Привет', registration_number='ÜÜÜ-ÄÄÄÄ',
                 holder_name='Zoë Ångström', participant_count=2, participants=[('Zoë', None), ('Åsa', 'Ops')]),
    ]
    for fmt in ('a4', 'ticket'):
        data = render_passes(views, fmt=fmt)
        assert data.startswith(b'%PDF')
        assert page_count(data) >= 3


def test_every_ticket_fits_its_page():
    """The ticket's fitting steps leave the stub clear of the content."""
    tpl = templates.TEMPLATES['ticket']
    theme.register_fonts()
    view = PassView(event_title='A very long event title that goes on and on across lines ' * 2,
                    registration_number='AAA-BBBB', venue='Long venue name ' * 10, event_category='Conference',
                    start=datetime(2027, 1, 1, 9), end=datetime(2027, 1, 3, 18), holder_name='Name ' * 20,
                    holder_detail='Detail ' * 20, instructions=['Instruction text ' * 6] * 6,
                    support_email='e@x.test', support_phone='+1 555', support_website='x.test',
                    access_areas=['Area one', 'Area two', 'Area three', 'Area four', 'Area five'],
                    participant_count=12, participants=[(f'P{i}', None) for i in range(12)], qr='AHEV1.x.1.y')
    step = tpl._fit(view)
    content_bottom, stub_h, _ = tpl._layout(templates.NULL, view, *step)
    assert content_bottom - 8 >= stub_h, step


def test_missing_fonts_fall_back_to_builtins(monkeypatch):
    monkeypatch.setattr(theme, 'FONT_DIR', 'Z:/does/not/exist')
    saved = dict(theme.FONTS)
    theme.FONTS.clear()
    monkeypatch.setattr(theme.pdfmetrics, 'getRegisteredFontNames', lambda: [])
    try:
        fonts = theme.register_fonts()
        assert fonts['regular'] == 'Helvetica'
        assert render_passes([PassView(event_title='Fallback', registration_number='FBK-0001')]).startswith(b'%PDF')
    finally:
        theme.FONTS.clear()
        theme.FONTS.update(saved)


# --- Bulk and preview -----------------------------------------------------------

def test_bulk_passes_for_printing(client, world):
    event = make_pass_event(client, world)
    url = f'{ev_url(world, event)}/passes.pdf'
    assert client.get(url, headers=h(world, 'admin_a')).status_code == 404  # nothing yet
    admin_register(client, world, event, 'Delegate', [person(1)])
    admin_register(client, world, event, 'VIP Delegate', [person(2)])
    admin_register(client, world, event, 'Team', group_people(3), company_name='Acme Ltd',
                   contact_name='Lead Person', contact_phone='9876500099')
    assert page_count(client.get(f'{url}?format=ticket', headers=h(world, 'admin_a')).get_data()) == 3
    assert page_count(client.get(f'{url}?format=ticket&per_attendee=1', headers=h(world, 'admin_a')).get_data()) == 5
    vip_only = client.get(f'{url}?format=ticket&type_id={type_id(event, "VIP Delegate")}', headers=h(world, 'admin_a'))
    assert page_count(vip_only.get_data()) == 1
    assert client.get(url, headers=h(world, 'admin_b')).status_code == 403


@pytest.mark.parametrize('category', CATEGORIES)
def test_sample_preview_for_each_category(client, world, category):
    event = make_pass_event(client, world)
    res = client.get(f'{ev_url(world, event)}/pass-preview.pdf?category={category}&inline=1',
                     headers=h(world, 'admin_a'))
    assert res.status_code == 200
    text = pdf_text(res.get_data())
    assert 'SAMPLE' in text and category in text
    # The sample QR is refused at the gate
    look = client.post(f'{ev_url(world, event)}/check-in/lookup', json={'code': 'AHEV1.SAMPLE.0.not-a-valid-pass'},
                       headers=h(world, 'security_a')).get_json()['data']
    assert look['reason'] == 'INVALID_QR'


def test_registration_detail_includes_attendee_pass(client, world):
    event = make_pass_event(client, world)
    reg = admin_register(client, world, event, 'VIP Delegate', [person(1)])
    detail = client.get(f'{ev_url(world, event)}/registrations/{reg["id"]}', headers=h(world, 'admin_a')).get_json()['data']
    assert detail['pass']['pass_category'] == 'VIP'
    assert detail['pass']['attendee_detail'] is None  # person(1) has no designation
    assert detail['pass']['qr'] == detail['qr']
    assert 'pass_token' not in detail['pass']
