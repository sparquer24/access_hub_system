"""
Live camera view: the latest frame and face results of a camera, read from the Redis
that the face recognizer publishes to (face-recognizer/core/live_view.py).

The recognizer only publishes for cameras that someone is watching, so every read
here also renews the camera's "watched" key. Viewers get frames pushed over Socket.IO
(app/events/live_view.py); GET /api/v2/cameras/<id>/live is the polling fallback.
"""

import base64
import json
import os
import time

import redis

from ..models import Employee, OrganizationVisitor

# Redis keys shared with the face recognizer
WATCH_KEY = "live:watch:{}"
FRAME_KEY = "live:frame:{}"
META_KEY = "live:meta:{}"
# Fallback written by the camera's frame extractor while the view is open: the plain
# stream, without recognition (used when the face recognizer isn't publishing).
STREAM_KEY = "cam:live:{}"

# The recognizer keeps publishing this long after the last viewer request,
# so a viewer that briefly stops polling (hidden tab, slow network) resumes instantly.
WATCH_SECONDS = 15
# Names are looked up once per person per this many seconds, not on every frame.
NAME_CACHE_SECONDS = 60


class LiveViewService:
    _redis = None
    _names = {}  # (person_type, person_id) -> (name, looked_up_at)

    @classmethod
    def is_configured(cls):
        return bool(os.getenv("LIVE_VIEW_REDIS_URL"))

    @classmethod
    def _client(cls):
        if cls._redis is None:
            cls._redis = redis.Redis.from_url(
                os.getenv("LIVE_VIEW_REDIS_URL"), socket_timeout=1, socket_connect_timeout=1
            )
        return cls._redis

    @classmethod
    def _name(cls, person_type, person_id):
        key = (person_type, person_id)
        cached = cls._names.get(key)
        if cached and time.time() - cached[1] < NAME_CACHE_SECONDS:
            return cached[0]
        if person_type == "employee":
            person = Employee.query.filter_by(id=person_id).first()
            name = person.full_name if person else None
        else:
            person = OrganizationVisitor.query.filter_by(id=person_id).first()
            name = person.name if person else None
        cls._names[key] = (name, time.time())
        return name

    @classmethod
    def _faces(cls, faces, camera):
        """The camera's overlay settings decide what of each face leaves the server."""
        if not camera.face_overlay_enabled:
            return []
        out = []
        for face in faces:
            item = {"box": face["box"], "status": face["status"], "event": face.get("event", False)}
            if face.get("body_box"):
                item["body_box"] = face["body_box"]
            if face.get("track_id") is not None:
                item["track_id"] = face["track_id"]
            if face["status"] == "known":
                item["person_type"] = face.get("person_type")
                if camera.overlay_show_names:
                    item["name"] = cls._name(face["person_type"], face["person_id"])
            if camera.overlay_show_confidence:
                item["score"] = face.get("score")
            out.append(item)
        return out

    @classmethod
    def read(cls, camera_id, organization_id=None):
        """
        Renew the camera's watch key and return its latest (meta, jpeg),
        or (None, None) when the pipeline has no recent frame.

        The face recognizer's frame (with faces) is preferred. When it has none (recognizer
        not running, or the camera's detection is off), the frame extractor's plain stream
        frame is used; its meta has source="stream" and no faces. That frame is only used
        when it was stamped with the camera's own organization.
        """
        r = cls._client()
        pipe = r.pipeline(transaction=False)
        pipe.set(WATCH_KEY.format(camera_id), "1", ex=WATCH_SECONDS)
        # One atomic read, so the frame matches the faces sent with it
        pipe.mget(META_KEY.format(camera_id), FRAME_KEY.format(camera_id))
        pipe.hmget(STREAM_KEY.format(camera_id), "jpeg", "ts", "organization_id")
        _, (raw_meta, jpeg), (stream_jpeg, stream_ts, stream_org) = pipe.execute()

        if raw_meta is not None and jpeg is not None:
            meta = json.loads(raw_meta)
            meta.setdefault("source", "recognition")
            return meta, jpeg

        stream_org = stream_org.decode() if isinstance(stream_org, bytes) else stream_org
        if stream_jpeg and stream_ts and (organization_id is None or stream_org == organization_id):
            width, height = cls._jpeg_size(stream_jpeg)
            return {"ts": float(stream_ts), "width": width, "height": height, "faces": [],
                    "source": "stream"}, stream_jpeg
        return None, None

    @staticmethod
    def _jpeg_size(jpeg):
        """(width, height) from a JPEG's SOF header, without decoding it."""
        i = 2
        try:
            while i < len(jpeg) - 9:
                if jpeg[i] != 0xFF:
                    i += 1
                    continue
                marker = jpeg[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    return int.from_bytes(jpeg[i + 7:i + 9], "big"), int.from_bytes(jpeg[i + 5:i + 7], "big")
                i += 2 + int.from_bytes(jpeg[i + 2:i + 4], "big")
        except (IndexError, TypeError):
            pass
        return 0, 0

    @classmethod
    def describe(cls, camera, meta):
        """The frame's details for a viewer, without the image."""
        now = time.time()
        ts = float(meta["ts"]) if meta.get("ts") is not None else now
        age_seconds = round(max(0.0, now - ts), 2)
        return {
            "available": True,
            "ts": ts,
            "capture_time": ts,
            "age_seconds": age_seconds,
            "width": meta.get("width"),
            "height": meta.get("height"),
            "faces": cls._faces(meta.get("faces", []), camera),
            # "recognition" = annotated by the face recognizer; "stream" = plain camera frame
            "source": meta.get("source", "recognition"),
        }

    @classmethod
    def get_latest(cls, camera, since=None):
        """
        Latest frame of `camera` for the viewer. `since` is the ts of the frame the
        viewer already shows; when nothing newer exists the image is left out.
        """
        meta, jpeg = cls.read(camera.id, camera.organization_id)
        if meta is None:
            return {"available": False}

        changed = since is None or meta["ts"] != since
        return {
            **cls.describe(camera, meta),
            "changed": changed,
            "image": base64.b64encode(jpeg).decode("ascii") if changed else None,
        }
