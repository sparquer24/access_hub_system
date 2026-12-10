"""Shared face-enrollment status and image lookup helpers for Employee and OrganizationVisitor."""
from datetime import datetime


class FaceEnrollmentMixin:
    """Common enrollment state and Image lookups parameterized by `_face_entity_type`."""

    _face_entity_type: str = ""

    @property
    def enrollment_state(self):
        """Status shown in the UI: a job stuck in 'processing' > 15m died on restart -> failed."""
        status = self.face_enrollment_status
        if (
            status == "processing"
            and self.face_enrollment_updated_at
            and (datetime.utcnow() - self.face_enrollment_updated_at).total_seconds() > 900
        ):
            return "failed"
        return status or "unknown"

    @property
    def enrollment_error(self):
        if self.enrollment_state == "failed" and self.face_enrollment_status == "processing":
            return "Interrupted (the server restarted during enrollment). Retry."
        return self.face_enrollment_error

    @property
    def has_face_registered(self):
        return self.enrollment_state == "enrolled"

    def get_images(self):
        """Get all active images associated with this person."""
        from .image import Image

        return (
            Image.query.filter_by(
                entity_type=self._face_entity_type,
                entity_id=self.id,
                organization_id=self.organization_id,
                deleted=False,
                is_active=True,
            )
            .order_by(Image.primary.desc(), Image.created_at.desc())
            .all()
        )

    def get_primary_image(self):
        """Get the primary/profile photo of this person."""
        from .image import Image

        return (
            Image.query.filter_by(
                entity_type=self._face_entity_type,
                entity_id=self.id,
                organization_id=self.organization_id,
                primary=True,
                deleted=False,
                is_active=True,
            )
            .order_by(Image.created_at.desc())
            .first()
        )

    def get_face_angles(self):
        """Map of saved face angles {left|right|up|down: data_url} for edit prefill."""
        from ..utils.face_index import stored_face_angles

        return stored_face_angles(self._face_entity_type, self.id, organization_id=self.organization_id)
