"""
Event Management API (independent of Visitor Management).

admin_routes:  /api/v2/organizations/<organization_id>/events...  (login required)
public_routes: /api/v2/public/...                                 (no login, rate-limited)
"""
from .admin_routes import bp as admin_bp
from .public_routes import bp as public_bp

__all__ = ['admin_bp', 'public_bp']
