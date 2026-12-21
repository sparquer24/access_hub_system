"""Running the backend as several gunicorn workers (app/utils/scaling.py)."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.events import live_view
from app.utils import scaling
from app.utils.scaling import Leader


class FakeRedis:
    """Just enough Redis for the lock: SET NX EX and the renew/release scripts (told apart by text)."""

    def __init__(self):
        self.data = {}
        self.down = False

    def set(self, key, value, nx=False, ex=None):
        if self.down:
            raise ConnectionError('redis down')
        if nx and key in self.data:
            return None
        self.data[key] = value
        return True

    def register_script(self, script):
        renew = 'expire' in script

        def run(keys, args):
            if self.down:
                raise ConnectionError('redis down')
            if self.data.get(keys[0]) != args[0]:
                return 0
            if not renew:
                del self.data[keys[0]]
            return 1
        return run


@pytest.fixture
def many_workers(monkeypatch):
    monkeypatch.setenv('GUNICORN_WORKERS', '3')


def test_one_worker_is_always_the_leader_and_needs_no_redis(monkeypatch):
    monkeypatch.delenv('GUNICORN_WORKERS', raising=False)
    monkeypatch.delenv('REDIS_URL', raising=False)
    assert Leader('x').held() is True
    assert scaling.socketio_queue_url() is None


def test_message_queue_only_with_several_workers(monkeypatch):
    monkeypatch.setenv('SOCKETIO_REDIS_URL', 'redis://r:6379/3')
    monkeypatch.setenv('GUNICORN_WORKERS', '1')
    assert scaling.socketio_queue_url() is None
    monkeypatch.setenv('GUNICORN_WORKERS', '4')
    assert scaling.socketio_queue_url() == 'redis://r:6379/3'


@pytest.mark.parametrize('value', ['', 'abc', '0', '-2'])
def test_bad_worker_count_means_one(monkeypatch, value):
    monkeypatch.setenv('GUNICORN_WORKERS', value)
    assert scaling.worker_count() == 1


def test_only_one_worker_leads_and_a_standby_takes_over(many_workers):
    redis = FakeRedis()
    a, b = Leader('job', 30, client=redis), Leader('job', 30, client=redis)
    assert a.held(now=0) is True
    assert b.held(now=0) is False
    assert a.held(now=10) is True            # the leader renews
    redis.data.clear()                       # its lock lapsed (the leader died)
    assert b.held(now=40) is True
    assert a.held(now=41) is False           # the old leader has to give way


def test_release_hands_over_at_once(many_workers):
    redis = FakeRedis()
    a, b = Leader('job', 30, client=redis), Leader('job', 30, client=redis)
    a.held()
    a.release()
    assert b.held() is True


def test_release_never_removes_someone_elses_lock(many_workers):
    redis = FakeRedis()
    a = Leader('job', 30, client=redis)
    a.held()
    redis.data['leader:job'] = 'someone-else'
    a.release()
    assert redis.data['leader:job'] == 'someone-else'


def test_leader_rides_out_a_short_redis_outage_but_not_a_long_one(many_workers):
    redis = FakeRedis()
    leader = Leader('job', 30, client=redis)
    assert leader.held(now=0) is True
    redis.down = True
    assert leader.held(now=20) is True       # the lock is still ours for 30 s
    assert leader.held(now=31) is False      # after that someone else may have it


def test_without_redis_a_follower_never_starts_leading(many_workers, monkeypatch):
    monkeypatch.delenv('REDIS_URL', raising=False)
    assert Leader('job', 30).held() is False


# -- live view delivery --------------------------------------------------------------------

@pytest.fixture
def emitted(monkeypatch):
    calls = []
    monkeypatch.setattr(live_view, 'socketio',
                        SimpleNamespace(emit=lambda event, payload, to=None: calls.append((event, to))))
    monkeypatch.setattr(live_view, '_viewers', {'cam1': {'sid-a', 'sid-b'}, 'cam2': {'sid-c'}})
    return calls


def test_single_worker_emits_once_to_the_camera_room(emitted, monkeypatch):
    monkeypatch.setenv('GUNICORN_WORKERS', '1')
    live_view._deliver('cam1', {'x': 1})
    assert emitted == [('live_view_frame', 'live_cam1')]


def test_several_workers_emit_only_to_their_own_viewers(emitted, many_workers):
    # A room spans every worker through the queue: each worker sending to it would send duplicates
    live_view._deliver('cam1', {'x': 1})
    assert sorted(to for _, to in emitted) == ['sid-a', 'sid-b']


def test_no_local_viewers_sends_nothing(emitted, many_workers):
    live_view._deliver('nobody', {'x': 1})
    assert emitted == []


# -- gunicorn.conf.py ----------------------------------------------------------------------

def _gunicorn_conf():
    path = Path(__file__).parents[1] / 'gunicorn.conf.py'
    spec = importlib.util.spec_from_file_location('gunicorn_conf_under_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_gunicorn_uses_the_requested_workers_when_redis_is_configured(monkeypatch):
    monkeypatch.setenv('GUNICORN_WORKERS', '4')
    monkeypatch.setenv('SOCKETIO_REDIS_URL', 'redis://r:6379/3')
    assert _gunicorn_conf().workers == 4


def test_gunicorn_falls_back_to_one_worker_without_the_message_queue(monkeypatch, capsys):
    monkeypatch.setenv('GUNICORN_WORKERS', '4')
    monkeypatch.delenv('SOCKETIO_REDIS_URL', raising=False)
    assert _gunicorn_conf().workers == 1
    assert 'SOCKETIO_REDIS_URL' in capsys.readouterr().out
    import os
    assert os.environ['GUNICORN_WORKERS'] == '1'   # the app must agree: no queue, no election
