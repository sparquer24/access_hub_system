import numpy as np
import cv2
import onnxruntime as ort
import os

from app.utils.model_threads import session_options

# IMPORTANT: preprocessing must match face_recognition_mastercode/face-recognizer/services/arcface.py
# exactly, otherwise enrollment and recognition embeddings are not comparable.


class FaceEmbedder:
    def __init__(self):
        model_path = os.path.join(os.path.dirname(__file__), "arc.onnx")
        options = session_options()
        # w600k_r50 declares a [1, 512] output; batched calls work correctly but make
        # onnxruntime log a shape warning on every call.
        options.log_severity_level = 3
        self.session = ort.InferenceSession(
            model_path,
            sess_options=options,
            providers=["CPUExecutionProvider"]
        )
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
            print(f"[ERROR] Failed to extract embeddings from arc.onnx: {e}")
            return None

    def get_embedding(self, face_bgr):
        embeddings = self.get_embeddings([face_bgr])
        return None if embeddings is None else embeddings[0]
