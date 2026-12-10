"""
Per-test-module isolation of the services' top-level packages.

Every service (face-recognizer, object-detector, frame-extractor, ...) is its own
Docker image with top-level packages named `core`, `utils`, `services` and a
module named `config`. In one pytest process those names collide: whichever
service's `core.consumer` is imported first is what every later test file gets,
and module-level stubs (`sys.modules["cv2"] = MagicMock()`) leak between files.

So for every test module:
  * before it is imported (collection), the shared names, mock stubs and service
    directories on sys.path are cleared, so it imports its own service fresh;
  * after it is imported, the modules it ended up with are snapshotted;
  * before its tests run, that snapshot is restored, because patch("core.x...")
    strings and lazy imports are resolved at run time, after other files were collected.
"""
import sys
from pathlib import Path
from unittest.mock import NonCallableMock

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_SERVICE_DIRS = {str(p) for p in _ROOT.iterdir() if p.is_dir() and not p.name.startswith((".", "tests"))}
_SHARED_TOP_LEVEL = {"core", "utils", "services", "config", "db", "app", "main"}

_contexts = {}  # test module path -> (modules snapshot, service dirs on sys.path)


def _is_isolated(name, module):
    return name.split(".", 1)[0] in _SHARED_TOP_LEVEL or isinstance(module, NonCallableMock)


def _same_path(a, b):
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def _is_service_dir(entry):
    return any(_same_path(entry, d) for d in _SERVICE_DIRS)


def _reset():
    for name in [n for n, m in list(sys.modules.items()) if _is_isolated(n, m)]:
        del sys.modules[name]
    sys.path[:] = [p for p in sys.path if not _is_service_dir(p)]


def _snapshot():
    modules = {n: m for n, m in sys.modules.items() if _is_isolated(n, m)}
    paths = [p for p in sys.path if _is_service_dir(p)]
    return modules, paths


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    if not isinstance(collector, pytest.Module):
        yield
        return
    _reset()
    yield
    _contexts[str(collector.path)] = _snapshot()


@pytest.fixture(autouse=True, scope="module")
def _restore_service_modules(request):
    context = _contexts.get(str(request.node.path))
    if context is not None:
        modules, paths = context
        _reset()
        sys.modules.update(modules)
        sys.path[:0] = paths
    yield
    # Keep what this module imported lazily at run time for its own later tests only.
    if context is not None:
        _contexts[str(request.node.path)] = _snapshot()


@pytest.fixture(autouse=True)
def _rabbitmq_credentials(monkeypatch):
    """The services require RabbitMQ credentials from the environment."""
    monkeypatch.setenv("RABBITMQ_USER", "test")
    monkeypatch.setenv("RABBITMQ_PASSWORD", "test")
