"""
Checks that the GPU actually computes, not just that CUDA is present.

torch.cuda.is_available() / onnxruntime's provider list only say a driver is there. A GPU
that is power-capped, wedged or shared with a stuck process accepts work and never returns
it, and the service then hangs on its first frame. The probe runs a small computation in a
child process with a timeout, so a hang kills the child, not this process.

Same file in object-detector/utils and face-recognizer/utils (separate images).
"""
import subprocess
import sys


def gpu_responds(probe_code, timeout_seconds, logger=None):
    """True when `probe_code` (python source) exits 0 within the timeout."""
    try:
        result = subprocess.run(
            [sys.executable, "-c", probe_code],
            capture_output=True, text=True, timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        if logger:
            logger.warning(f"GPU probe got no answer within {timeout_seconds:.0f}s "
                           "(GPU hung, power-capped or busy)")
        return False
    except Exception as e:  # e.g. the interpreter can't be started
        if logger:
            logger.warning(f"GPU probe could not run: {e}")
        return False
    if result.returncode != 0:
        if logger:
            tail = (result.stderr or result.stdout or "").strip().splitlines()[-1:] or ["no output"]
            logger.warning(f"GPU probe failed (exit {result.returncode}): {tail[0]}")
        return False
    return True
