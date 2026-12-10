"""Unit tests for face-recognizer/config.py session_providers() / disable_gpu()."""
import sys
from pathlib import Path

import pytest

_fr_path = str(Path(__file__).parents[2] / "face-recognizer")
if _fr_path not in sys.path:
    sys.path.insert(0, _fr_path)

import config  # noqa: E402

CUDA, CPU = "CUDAExecutionProvider", "CPUExecutionProvider"


@pytest.fixture(autouse=True)
def gpu_enabled(monkeypatch):
    monkeypatch.setattr(config, "_gpu_disabled_reason", None)


def test_cuda_gets_memory_options():
    providers = config.session_providers([CUDA, CPU], [CUDA, CPU])
    name, options = providers[0]
    assert name == CUDA
    assert options["arena_extend_strategy"] == "kSameAsRequested"
    assert providers[1] == CPU


def test_memory_cap_in_bytes():
    if config.GPU_MEM_LIMIT_MB > 0:
        options = config.session_providers([CUDA], [CUDA])[0][1]
        assert options["gpu_mem_limit"] == str(config.GPU_MEM_LIMIT_MB * 1024 * 1024)


def test_options_are_copied_per_session():
    a = config.session_providers([CUDA], [CUDA])[0][1]
    a["gpu_mem_limit"] = "1"
    assert config.CUDA_PROVIDER_OPTIONS.get("gpu_mem_limit") != "1"


def test_unavailable_providers_are_skipped():
    assert config.session_providers([CUDA, CPU], [CPU]) == [CPU]


def test_empty_falls_back_to_cpu():
    assert config.session_providers([], [CUDA, CPU]) == [CPU]
    assert config.session_providers(None, [CUDA, CPU]) == [CPU]


def test_disable_gpu_drops_cuda():
    config.disable_gpu("probe failed")
    assert config.gpu_disabled_reason() == "probe failed"
    assert config.session_providers([CUDA, CPU], [CUDA, CPU]) == [CPU]
