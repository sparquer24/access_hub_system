"""
CPU threads for the backend's face models (enrollment and the photo check).

Left alone, PyTorch and onnxruntime each start one worker thread per CPU, and onnxruntime's
idle workers keep spinning on the CPU for a while after every call. The backend shares the
machine with the camera pipeline, so an enrollment then fights the detectors for every core:
measured under a 2-CPU budget, one face detection took 2.4-2.6 s with the defaults and
0.3-0.45 s with 2 threads and no spinning. The pipeline's own models already run this way.

FACE_MODEL_THREADS: threads per model (default 2; 0 = the libraries' defaults).
"""
import os

import onnxruntime as ort

DEFAULT_THREADS = 2


def model_threads():
    try:
        return max(0, int(os.environ.get("FACE_MODEL_THREADS", DEFAULT_THREADS)))
    except ValueError:
        return DEFAULT_THREADS


def session_options():
    """onnxruntime SessionOptions with the thread cap and without busy-waiting workers."""
    options = ort.SessionOptions()
    threads = model_threads()
    if threads:
        options.intra_op_num_threads = threads
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return options
