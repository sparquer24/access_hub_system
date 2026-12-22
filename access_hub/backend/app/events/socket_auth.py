"""
Authorization for Socket.IO events. Socket.IO messages carry no Authorization header,
so clients send their access token in the event payload ({..., token}); every handler
that joins a room checks it here first.
"""
from flask_jwt_extended import decode_token

from ..models import User
from ..utils.modules import active_org_id


def user_from_token(token):
    """The active user behind an access token; raises PermissionError otherwise."""
    if not token:
        raise PermissionError('unauthorized')
    try:
        claims = decode_token(token)  # raises on a bad, expired or tampered token
    except Exception:
        raise PermissionError('unauthorized')
    if claims.get('type') != 'access':
        raise PermissionError('unauthorized')
    user = User.query.filter_by(id=claims.get('sub'), is_active=True).first()
    if not user or not user.role:
        raise PermissionError('unauthorized')
    return user


def is_super_admin(user):
    return bool(user.role and user.role.name == 'super_admin')


def assert_socket_org_access(user, organization_id):
    """Super admins may follow any organization; everyone else only their own."""
    if not active_org_id(organization_id):
        raise PermissionError('Organization is inactive')
    if is_super_admin(user):
        return
    if not user.organization_id or str(user.organization_id) != str(organization_id):
        raise PermissionError('forbidden')
