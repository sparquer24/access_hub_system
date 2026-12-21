"""Run the local Access Hub rehearsal in separate processes for each model stub."""
import os
import secrets
import subprocess
import sys
import tempfile
from datetime import datetime
from html import escape
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'access_hub' / 'backend'
VISION = ROOT / 'face_recognition_mastercode'
CHECKS = [
    ('Camera events, enrollment, organization controls and timers', BACKEND, 'test_internal_events'),
    ('Organization onboarding and 60 synthetic events', BACKEND, 'test_demo_onboarding'),
    ('Face recognition in crowds', VISION, 'test_face_recognizer_crowd'),
    ('Face embedding batches', VISION, 'test_face_recognizer_arcface_batch'),
    ('Person boxes and object detection', VISION, 'test_object_detector_consumer'),
    ('Frame extraction settings', VISION, 'test_frame_extractor_config'),
    ('Notifications and review status', BACKEND, 'test_push_alerts'),
]


def main():
    results = ROOT / 'demo-results'
    results.mkdir(exist_ok=True)
    run = Path(tempfile.mkdtemp(prefix=datetime.now().strftime('%Y%m%d-%H%M%S-'), dir=results))
    env = dict(os.environ, DATABASE_URL='sqlite:///:memory:', ENVIRONMENT='dev',
               VAPID_PUBLIC_KEY='', VAPID_PRIVATE_KEY='', REDIS_URL='', CAMERA_STATE_REDIS_URL='',
               LIVE_VIEW_REDIS_URL='', CAMERA_HEALTH_SWEEP_SECONDS='0', EVENT_PAYMENT_SYNC_SECONDS='0',
               SECRET_KEY=secrets.token_urlsafe(40), JWT_SECRET_KEY=secrets.token_urlsafe(40),
               INTERNAL_SERVICE_KEY='test-service-key', ACCESS_HUB_DEMO_DIR=str(run),
               YOLO_CONFIG_DIR=str(run), PYTHONUTF8='1', PYTEST_ADDOPTS='')
    deps = ROOT / '.pytest_cache' / 'accesshub-deps'
    if deps.is_dir():
        env['PYTHONPATH'] = str(deps) + os.pathsep + env.get('PYTHONPATH', '')
    rows = []
    total = 0
    ok = True
    for title, cwd, module in CHECKS:
        print(title, flush=True)
        xml = run / (module + '.xml')
        test = ('tests/' if cwd == BACKEND else 'tests/unit/') + module + '.py'
        command = [sys.executable, '-m', 'pytest', '-q', '--disable-warnings', '--tb=short',
                   '--show-capture=no', '-p', 'no:cacheprovider', '--junitxml', str(xml), test]
        result = subprocess.run(command, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        cases = ElementTree.parse(xml).findall('.//testcase') if xml.exists() else []
        passed = sum(all(c.find(tag) is None for tag in ('failure', 'error', 'skipped')) for c in cases)
        success = result.returncode == 0 and passed == len(cases) and passed > 0
        total += passed
        ok &= success
        status = 'Passed' if success else 'Check required'
        print(f'{status}  {passed}/{len(cases)}', flush=True)
        if not success:
            print(result.stdout.decode('utf8', 'replace')[-1600:], flush=True)
        items = ''.join(f'<li>{"Review · " if any(c.find(t) is not None for t in ("failure", "error", "skipped")) else ""}'
                        f'{escape(c.get("name", ""))}</li>' for c in cases)
        rows.append(f'<details><summary><b>{status} &nbsp; {passed}/{len(cases)}</b> {title}</summary>'
                    f'<ul>{items}</ul></details>')
    report = f"""<!doctype html><meta charset="utf-8"><title>Access Hub demo</title>
    <style>body{{background:#f2f6f9;color:#133350;font:17px/1.6 system-ui;margin:5% auto;
    max-width:850px;padding:16px}}details{{background:white;border-radius:12px;padding:14px;
    margin:8px 0}}summary{{cursor:pointer}}b{{color:#09685d;margin-right:12px}}
    li{{font:14px/1.8 monospace;overflow-wrap:anywhere}}</style>
    Access Hub · Offline rehearsal · {run.name}
    <h1>Demo Lab &nbsp; / &nbsp; DEMO20</h1>
    <h2>{total} checks passed {'✓' if ok else '· Review required'}</h2>
    <p>The scenario expects 20 employee check-ins, 20 registered visitor sightings and 20
    unverified tracks with separate evidence and notifications. A repeated track should reuse its alert.</p>
    {''.join(rows)}
    <p>These checks use generated records, simulated model outputs and an isolated SQLite database.
    They do not measure live camera accuracy or device delivery. No live account was created.</p>"""
    (run / 'index.html').write_text(report, encoding='utf8')
    (results / 'index.html').write_text(report, encoding='utf8')
    print(run / 'index.html')
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
