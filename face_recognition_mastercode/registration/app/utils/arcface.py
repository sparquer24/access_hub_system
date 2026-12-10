import numpy as np
import cv2
from deepface import DeepFace

class FaceEmbedder:
    def __init__(self):
        self.model_name = "ArcFace"

    def get_embedding(self, face_bgr):
        # DeepFace expects RGB images
        face_rgb = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2RGB)
        face_rgb = cv2.resize(face_rgb, (112, 112))  # ArcFace expects 112x112
        face_rgb = face_rgb / 255.0  # Optional: normalize

        try:
            result = DeepFace.represent(
                img_path=face_rgb,
                model_name=self.model_name,
                enforce_detection=False,
                detector_backend='skip'
            )
            return np.array(result[0]["embedding"], dtype=np.float32)
        except Exception as e:
            print(f"[ERROR] Failed to extract embedding: {e}")
            return None
