import numpy as np
import cv2  # type: ignore
import onnxruntime as ort  # type: ignore
import os
from config import ORT_THREADS, ONNX_PROVIDERS, session_providers  # type: ignore
from utils.logger import setup_logger  # type: ignore

# IMPORTANT: preprocessing must match access_hub/backend/app/utils/arcface.py exactly,
# otherwise enrollment and recognition embeddings are not comparable.

logger = setup_logger("ArcFace")


class FaceEmbedder:
    def __init__(self):
        model_path = os.path.join(os.path.dirname(__file__), "arc.onnx")

        options = ort.SessionOptions()
        # w600k_r50 declares a [1, 512] output; batched calls work correctly but make
        # onnxruntime log a shape warning on every call.
        options.log_severity_level = 3
        options.intra_op_num_threads = ORT_THREADS
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")

        # Prefer GPU (unless USE_GPU=false), fallback to CPU safely
        try:
            available = ort.get_available_providers()
            providers = session_providers(ONNX_PROVIDERS, available)
            self.session = ort.InferenceSession(model_path, sess_options=options, providers=providers)
        except Exception as e:
            logger.warning(f"Failed to initialize CUDA provider ({e}), falling back to CPUExecutionProvider")
            self.session = ort.InferenceSession(model_path, sess_options=options, providers=["CPUExecutionProvider"])

        logger.info(f"Active ONNX providers for ArcFace: {self.session.get_providers()}")

        self.input_name = self.session.get_inputs()[0].name
        self.output_name = self.session.get_outputs()[0].name

    def get_embeddings(self, faces_bgr):
        """
        Embeds a list of BGR faces (ideally 112x112 aligned by FaceAligner) in one
        model call. Returns an (N, 512) float32 array, or None on failure.
        """
        if not faces_bgr:
            return np.zeros((0, 512), dtype=np.float32)
        # w600k_r50 expects RGB, NCHW, pixels scaled to [-1, 1]: (x - 127.5) / 127.5
        blob = cv2.dnn.blobFromImages(
            faces_bgr, 1.0 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True
        )
        try:
            outputs = self.session.run([self.output_name], {self.input_name: blob})
            return np.asarray(outputs[0], dtype=np.float32)
        except Exception as e:
            logger.error(f"Failed to extract embeddings from arc.onnx: {e}")
            return None

    def get_embedding(self, face_bgr):
        embeddings = self.get_embeddings([face_bgr])
        return None if embeddings is None else embeddings[0]
