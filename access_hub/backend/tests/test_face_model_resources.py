"""
Resource use of the backend's face models (app/utils/face_prototype.py, model_threads.py):
they are dropped after FACE_MODEL_IDLE_SECONDS without use, never while a photo is being
processed, and run with a capped number of CPU threads. Models are faked.
"""
import pytest

from app.utils import face_prototype as fp
from app.utils import model_threads


class _Fake:
    loads = 0

    def __init__(self, *args, **kwargs):
        type(self).loads += 1


@pytest.fixture
def fake_models(monkeypatch):
    """Fake model classes, an empty model cache and no reaper thread."""
    _Fake.loads = 0
    monkeypatch.setattr(fp, "ObjectDetector", _Fake)
    monkeypatch.setattr(fp, "FaceEmbedder", _Fake)
    monkeypatch.setattr(fp, "FaceAligner", _Fake)
    monkeypatch.setattr(fp, "_start_reaper", lambda: None)
    monkeypatch.setattr(fp, "MODEL_IDLE_SECONDS", 600.0)
    for name, value in (("_detector", None), ("_embedder", None), ("_aligner", None), ("_in_use", 0)):
        monkeypatch.setattr(fp, name, value)
    monkeypatch.setattr(fp.time, "monotonic", lambda: 1000.0)
    return _Fake


class TestIdleRelease:
    def test_loaded_once_and_reused(self, fake_models):
        first = fp._models()
        assert fp._models() == first
        assert fake_models.loads == 3

    def test_kept_while_recently_used(self, fake_models):
        fp._models()
        assert fp.release_idle_models(now=1000.0 + 599) is False
        assert fp._detector is not None

    def test_dropped_after_the_idle_time(self, fake_models):
        fp._models()
        assert fp.release_idle_models(now=1000.0 + 600) is True
        assert (fp._detector, fp._embedder, fp._aligner) == (None, None, None)

    def test_loaded_again_after_being_dropped(self, fake_models):
        fp._models()
        fp.release_idle_models(now=2000.0)
        fp._models()
        assert fake_models.loads == 6

    def test_never_dropped_while_in_use(self, fake_models):
        with fp._models_in_use():
            assert fp.release_idle_models(now=1_000_000.0) is False
            assert fp._detector is not None
        assert fp._in_use == 0

    def test_idle_clock_restarts_when_a_call_ends(self, fake_models, monkeypatch):
        with fp._models_in_use():
            monkeypatch.setattr(fp.time, "monotonic", lambda: 5000.0)   # a long call
        assert fp.release_idle_models(now=5000.0 + 10) is False
        assert fp.release_idle_models(now=5000.0 + 600) is True

    def test_in_use_count_survives_an_error(self, fake_models):
        with pytest.raises(ValueError):
            with fp._models_in_use():
                raise ValueError("bad photo")
        assert fp._in_use == 0

    def test_nothing_loaded_counts_as_released(self, fake_models):
        assert fp.release_idle_models(now=0.0) is True
        assert fake_models.loads == 0


class TestModelThreads:
    def test_two_threads_by_default(self, monkeypatch):
        monkeypatch.delenv("FACE_MODEL_THREADS", raising=False)
        assert model_threads.model_threads() == 2

    @pytest.mark.parametrize("value, expected", [("4", 4), ("0", 0), ("-1", 0), ("lots", 2)])
    def test_setting(self, monkeypatch, value, expected):
        monkeypatch.setenv("FACE_MODEL_THREADS", value)
        assert model_threads.model_threads() == expected

    def test_session_options_cap_threads_and_stop_spinning(self, monkeypatch):
        monkeypatch.setenv("FACE_MODEL_THREADS", "3")
        options = model_threads.session_options()
        assert options.intra_op_num_threads == 3
        assert options.get_session_config_entry("session.intra_op.allow_spinning") == "0"

    def test_zero_leaves_the_thread_count_alone(self, monkeypatch):
        monkeypatch.setenv("FACE_MODEL_THREADS", "0")
        assert model_threads.session_options().intra_op_num_threads == 0  # onnxruntime: 0 = default
