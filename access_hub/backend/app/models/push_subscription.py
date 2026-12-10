"""
Browser (Web Push) subscriptions: lets security alerts reach an admin's desktop
even when the app is closed or they are logged out.
"""
from datetime import datetime
import uuid

from ..extensions import db


class PushSubscription(db.Model):
    """
    One row per browser. The endpoint is the browser's push address; it is unique,
    so when someone else logs in on the same browser the row moves to them.

    organization_id is the organization the subscription receives alerts for: an
    org admin's own organization, or for a super admin the organization they last
    opened (empty until they open one).
    """
    __tablename__ = "push_subscriptions"

    id = db.Column(db.String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = db.Column(db.String(36), db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user = db.relationship("User")
    organization_id = db.Column(db.String(36), db.ForeignKey("organizations.id", ondelete="CASCADE"),
                                nullable=True, index=True)

    endpoint = db.Column(db.Text, nullable=False, unique=True)
    p256dh = db.Column(db.String(255), nullable=False)
    auth = db.Column(db.String(255), nullable=False)
    user_agent = db.Column(db.String(255), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_sent_at = db.Column(db.DateTime, nullable=True)

    def subscription_info(self):
        """The shape pywebpush expects."""
        return {"endpoint": self.endpoint, "keys": {"p256dh": self.p256dh, "auth": self.auth}}

    def __repr__(self):
        return f"<PushSubscription {self.id} user={self.user_id} org={self.organization_id}>"
