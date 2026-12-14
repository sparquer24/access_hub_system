"""
How many faces one frame may check (align, liveness, embed), so a crowd can't make a frame
take seconds. The cost per face is measured as frames are processed (smoothed), so the same
budget fits a handful of faces on a CPU and dozens on a GPU.
"""


class FaceBudget:
    # Cost assumed before the first measurement: a CPU-like figure, so a crowded first frame
    # after a restart can't take seconds. A GPU's real cost replaces it within a few frames.
    PRIOR_MS_PER_FACE = 50.0
    # Weight of the newest frame's cost per face in the running estimate
    SMOOTHING = 0.3

    def __init__(self, budget_ms, min_faces):
        self.budget_ms = float(budget_ms)
        self.min_faces = max(1, int(min_faces))
        self.cost_ms = self.PRIOR_MS_PER_FACE

    @property
    def enabled(self):
        return self.budget_ms > 0

    def limit(self):
        """Faces this frame may check, or None for no limit."""
        if not self.enabled:
            return None
        return max(self.min_faces, int(self.budget_ms // max(self.cost_ms, 0.1)))

    def record(self, faces, seconds):
        """A frame checked `faces` faces in `seconds` (alignment through matching)."""
        if faces <= 0 or seconds < 0:
            return
        per_face = 1000.0 * seconds / faces
        self.cost_ms = (1 - self.SMOOTHING) * self.cost_ms + self.SMOOTHING * per_face
