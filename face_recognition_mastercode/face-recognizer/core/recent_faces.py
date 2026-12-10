"""
Short-term memory of people identified in the last few minutes (re-identification).

A track only lives while its face keeps being detected. When a person turns away,
walks behind someone or leaves the frame for longer than TRACK_MAX_AGE_SECONDS, the
track ends, and their next appearance starts a new track that has to be identified
from scratch against the enrolled photo. Faces from a moving person are often small,
blurred or at an angle, so they can score below MATCH_THRESHOLD against an enrolled
photo taken in different light, and the person shows up as "unknown" although they
were identified a minute earlier.

This memory keeps the face embeddings of confirmed people for a few minutes. Those
faces come from the same cameras, light, day, clothes and glasses, so they resemble
the person's next appearance far more than the enrolled photo does. A good-quality
face that matched nobody among the enrolled photos is compared with them before it
is counted as unknown.

Only faces that matched the person's enrolled photo on their own, on a track that
was then confirmed as that person and passed the liveness check, go into memory.
Faces recognized from memory are never added back, so a mistake cannot spread from
one stored face to the next.

Memory is per organization (cameras only search their own organization's people) and
in this process only, like the tracker.
"""
from collections import deque

import numpy as np


def _unit(vector):
    v = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(v))
    return v / norm if norm > 0 else None


class RecentFaces:
    def __init__(self, ttl_seconds=900.0, max_per_person=20, threshold=0.5, margin=0.06):
        self.ttl = float(ttl_seconds)
        self.max_per_person = int(max_per_person)
        self.threshold = float(threshold)
        self.margin = float(margin)
        self._faces = {}  # scope -> {identity: deque[(ts, unit embedding)]}

    @property
    def enabled(self):
        return self.ttl > 0 and self.max_per_person > 0

    def add(self, scope, identity, embedding, ts):
        """Remember one face of a confirmed person (identity = (kind, id))."""
        if not self.enabled:
            return
        unit = _unit(embedding)
        if unit is None:
            return
        people = self._faces.setdefault(scope, {})
        faces = people.get(identity)
        if faces is None:
            faces = people[identity] = deque(maxlen=self.max_per_person)
        faces.append((ts, unit))

    def match(self, scope, embedding, ts, kinds=None):
        """
        (identity, similarity) of the remembered person this face matches, or None.
        A match needs similarity >= threshold and must beat every other remembered
        person by margin (look-alikes seen the same day are not told apart here).
        kinds limits the people considered, e.g. {"employee"}.
        """
        if not self.enabled:
            return None
        self._expire(scope, ts)
        people = self._faces.get(scope)
        unit = _unit(embedding)
        if not people or unit is None:
            return None

        best = {}
        for identity, faces in people.items():
            if kinds is not None and identity[0] not in kinds:
                continue
            stored = np.stack([e for _, e in faces])
            best[identity] = float(np.max(stored @ unit))
        if not best:
            return None
        ranked = sorted(best.items(), key=lambda kv: kv[1], reverse=True)
        identity, score = ranked[0]
        if score < self.threshold:
            return None
        if len(ranked) > 1 and score - ranked[1][1] < self.margin:
            return None
        return identity, score

    def size(self, scope=None):
        scopes = [scope] if scope is not None else list(self._faces)
        return sum(len(f) for s in scopes for f in self._faces.get(s, {}).values())

    def _expire(self, scope, ts):
        people = self._faces.get(scope)
        if not people:
            return
        for identity in list(people):
            faces = people[identity]
            while faces and ts - faces[0][0] > self.ttl:
                faces.popleft()
            if not faces:
                del people[identity]
        if not people:
            del self._faces[scope]
