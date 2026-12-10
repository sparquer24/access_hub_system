"""
Face alignment for ArcFace.

ArcFace (w600k_r50) was trained on faces warped so that the eyes, nose and mouth
corners land on fixed positions in a 112x112 image. Feeding it a plain resized
bounding-box crop costs a lot of accuracy, so every face is aligned first:

  1. SCRFD (det_10g.onnx, same InsightFace buffalo_l pack as the ArcFace model)
     finds the 5 facial landmarks inside a padded crop around the YOLO box.
  2. A similarity transform (rotation + uniform scale + shift) maps those
     landmarks onto the ArcFace reference points, and the face is warped to 112x112.

The SCRFD decoding and the reference landmarks follow InsightFace (MIT licence).

IMPORTANT: this file is duplicated in access_hub/backend/app/utils/face_align.py.
Enrollment and recognition must align faces identically, so keep both copies in sync.
"""
import os

import cv2  # type: ignore
import numpy as np
import onnxruntime as ort  # type: ignore
from config import ORT_THREADS, session_providers  # type: ignore

# ArcFace reference landmark positions in a 112x112 image:
# left eye, right eye, nose tip, left mouth corner, right mouth corner.
ARCFACE_REF_LANDMARKS = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)

ALIGNED_SIZE = 112


def _similarity_transform(src, dst):
    """
    Least-squares similarity transform (Umeyama) mapping src points onto dst.
    Returns a 2x3 matrix for cv2.warpAffine.
    """
    num, dim = src.shape
    src_mean = src.mean(axis=0)
    dst_mean = dst.mean(axis=0)
    src_demean = src - src_mean
    dst_demean = dst - dst_mean

    A = dst_demean.T @ src_demean / num
    d = np.ones((dim,), dtype=np.float64)
    if np.linalg.det(A) < 0:
        d[dim - 1] = -1

    T = np.eye(dim + 1, dtype=np.float64)
    U, S, V = np.linalg.svd(A)
    rank = np.linalg.matrix_rank(A)
    if rank == 0:
        return None
    if rank == dim - 1:
        if np.linalg.det(U) * np.linalg.det(V) > 0:
            T[:dim, :dim] = U @ V
        else:
            s = d[dim - 1]
            d[dim - 1] = -1
            T[:dim, :dim] = U @ np.diag(d) @ V
            d[dim - 1] = s
    else:
        T[:dim, :dim] = U @ np.diag(d) @ V

    scale = 1.0 / src_demean.var(axis=0).sum() * (S @ d)
    T[:dim, dim] = dst_mean - scale * (T[:dim, :dim] @ src_mean)
    T[:dim, :dim] *= scale
    return T[:2]


def norm_crop(image_bgr, landmarks):
    """Warp a face to the 112x112 ArcFace layout using its 5 landmarks."""
    M = _similarity_transform(np.asarray(landmarks, dtype=np.float64), ARCFACE_REF_LANDMARKS.astype(np.float64))
    if M is None:
        return None
    return cv2.warpAffine(image_bgr, M, (ALIGNED_SIZE, ALIGNED_SIZE), borderValue=0.0)


def _nms(dets, thresh):
    x1, y1, x2, y2, scores = dets[:, 0], dets[:, 1], dets[:, 2], dets[:, 3], dets[:, 4]
    areas = (x2 - x1 + 1) * (y2 - y1 + 1)
    order = scores.argsort()[::-1]
    keep = []
    while order.size > 0:
        i = order[0]
        keep.append(i)
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        w = np.maximum(0.0, xx2 - xx1 + 1)
        h = np.maximum(0.0, yy2 - yy1 + 1)
        ovr = (w * h) / (areas[i] + areas[order[1:]] - w * h)
        order = order[np.where(ovr <= thresh)[0] + 1]
    return keep


def _iou(a, b):
    xx1, yy1 = max(a[0], b[0]), max(a[1], b[1])
    xx2, yy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, xx2 - xx1) * max(0.0, yy2 - yy1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


class SCRFD:
    """Minimal SCRFD (det_10g) face + 5-landmark detector."""

    STRIDES = (8, 16, 32)
    NUM_ANCHORS = 2

    def __init__(self, model_path, providers):
        options = ort.SessionOptions()
        # det_10g declares output shapes for a 640x640 input; running it at other sizes
        # works correctly but makes onnxruntime log a shape warning on every call.
        options.log_severity_level = 3
        options.intra_op_num_threads = ORT_THREADS
        options.add_session_config_entry("session.intra_op.allow_spinning", "0")
        try:
            available = ort.get_available_providers()
            active_providers = session_providers(providers, available)
            self.session = ort.InferenceSession(model_path, sess_options=options, providers=active_providers)
        except Exception:
            self.session = ort.InferenceSession(model_path, sess_options=options, providers=["CPUExecutionProvider"])
        self.input_name = self.session.get_inputs()[0].name
        self.output_names = [o.name for o in self.session.get_outputs()]
        if len(self.output_names) != 9:
            raise ValueError(f"{model_path} is not a SCRFD model with landmarks (expected 9 outputs)")
        self.batched = len(self.session.get_outputs()[0].shape) == 3
        self._anchor_cache = {}

    def _anchor_centers(self, height, width, stride):
        key = (height, width, stride)
        if key not in self._anchor_cache:
            centers = np.stack(np.mgrid[:height, :width][::-1], axis=-1).astype(np.float32)
            centers = (centers * stride).reshape((-1, 2))
            centers = np.stack([centers] * self.NUM_ANCHORS, axis=1).reshape((-1, 2))
            self._anchor_cache[key] = centers
        return self._anchor_cache[key]

    def detect(self, image_bgr, input_size=(640, 640), score_thresh=0.5, nms_thresh=0.4):
        """
        Returns (boxes, landmarks): boxes is (N, 5) [x1, y1, x2, y2, score],
        landmarks is (N, 5, 2), both in image_bgr coordinates.
        """
        in_w, in_h = input_size
        h, w = image_bgr.shape[:2]
        if h / w > in_h / in_w:
            new_h, new_w = in_h, max(1, int(in_h * w / h))
        else:
            new_w, new_h = in_w, max(1, int(in_w * h / w))
        scale = new_h / h

        canvas = np.zeros((in_h, in_w, 3), dtype=np.uint8)
        canvas[:new_h, :new_w] = cv2.resize(image_bgr, (new_w, new_h))
        blob = cv2.dnn.blobFromImage(canvas, 1.0 / 128, (in_w, in_h), (127.5, 127.5, 127.5), swapRB=True)
        outs = self.session.run(self.output_names, {self.input_name: blob})

        all_scores, all_boxes, all_kps = [], [], []
        for idx, stride in enumerate(self.STRIDES):
            scores = outs[idx]
            box_preds = outs[idx + 3]
            kps_preds = outs[idx + 6]
            if self.batched:
                scores, box_preds, kps_preds = scores[0], box_preds[0], kps_preds[0]
            box_preds = box_preds * stride
            kps_preds = kps_preds * stride

            centers = self._anchor_centers(in_h // stride, in_w // stride, stride)
            pos = np.where(scores.reshape(-1) >= score_thresh)[0]
            if pos.size == 0:
                continue
            c = centers[pos]
            b = box_preds[pos]
            boxes = np.stack([c[:, 0] - b[:, 0], c[:, 1] - b[:, 1], c[:, 0] + b[:, 2], c[:, 1] + b[:, 3]], axis=-1)
            k = kps_preds[pos].reshape((-1, 5, 2)) + c[:, None, :]
            all_scores.append(scores.reshape(-1)[pos])
            all_boxes.append(boxes)
            all_kps.append(k)

        if not all_scores:
            return np.zeros((0, 5), dtype=np.float32), np.zeros((0, 5, 2), dtype=np.float32)

        scores = np.concatenate(all_scores)
        boxes = np.concatenate(all_boxes) / scale
        kps = np.concatenate(all_kps) / scale
        dets = np.hstack([boxes, scores[:, None]]).astype(np.float32)
        keep = _nms(dets, nms_thresh)
        return dets[keep], kps[keep].astype(np.float32)


class FaceAligner:
    """
    Turns a detector bounding box into an aligned 112x112 BGR face, or None when
    no confident landmarks are found (profile, heavy blur, occlusion, not a face).
    """

    def __init__(self, model_path=None, providers=None, margin=0.3, input_size=192, score_thresh=0.5):
        if model_path is None:
            model_path = os.path.join(os.path.dirname(__file__), "det.onnx")
        if providers is None:
            providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        self.detector = SCRFD(model_path, providers)
        self.margin = margin
        self.input_size = input_size
        self.score_thresh = score_thresh

    def find_landmarks(self, image_bgr, box_xyxy):
        """5 landmarks (full-image coordinates) of the face that best overlaps box_xyxy."""
        H, W = image_bgr.shape[:2]
        x1, y1, x2, y2 = [float(v) for v in box_xyxy]
        side = max(x2 - x1, y2 - y1) * (1 + 2 * self.margin)
        cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        rx1, ry1 = int(max(0, cx - side / 2)), int(max(0, cy - side / 2))
        rx2, ry2 = int(min(W, cx + side / 2)), int(min(H, cy + side / 2))
        region = image_bgr[ry1:ry2, rx1:rx2]
        if region.size == 0:
            return None

        boxes, kps = self.detector.detect(
            region, (self.input_size, self.input_size), score_thresh=self.score_thresh
        )
        if len(boxes) == 0:
            return None

        target = (x1 - rx1, y1 - ry1, x2 - rx1, y2 - ry1)
        overlaps = [_iou(b[:4], target) for b in boxes]
        best = int(np.argmax(overlaps))
        if overlaps[best] < 0.3:
            return None
        return kps[best] + np.array([rx1, ry1], dtype=np.float32)

    def align(self, image_bgr, box_xyxy):
        landmarks = self.find_landmarks(image_bgr, box_xyxy)
        if landmarks is None:
            return None
        return norm_crop(image_bgr, landmarks)

    def align_with_landmarks(self, image_bgr, box_xyxy):
        """(aligned 112x112 face, 5 landmarks in image coordinates), or (None, None)."""
        landmarks = self.find_landmarks(image_bgr, box_xyxy)
        if landmarks is None:
            return None, None
        aligned = norm_crop(image_bgr, landmarks)
        return (aligned, landmarks) if aligned is not None else (None, None)
