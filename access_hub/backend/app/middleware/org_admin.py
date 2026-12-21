"""Constrain organization admins even on list or record routes without an org in the URL."""
from functools import lru_cache

from flask import has_request_context, request
from sqlalchemy import event, inspect
from sqlalchemy.orm import Session, with_loader_criteria

from ..extensions import db
from ..models import Camera, Organization, PushSubscription
from ..utils.exceptions import ForbiddenError
from ..utils.modules import request_organization_id


def bind_admin_scope(user):
    if not user or not user.role or user.role.name.lower() not in ('org_admin', 'admin'):
        return
    own = user.organization_id
    if not own:
        raise ForbiddenError('No organization assigned')
    requested = request_organization_id(include_caller=False)
    # Notification endpoints always derive an admin's organization from their account.
    if requested and str(requested) != str(own) and request.blueprint != 'notifications_api':
        raise ForbiddenError('Access denied to another organization')
    camera_id = (request.view_args or {}).get('camera_id')
    if camera_id and not getattr(request, 'admin_org_id', None):
        owner = db.session.query(Camera.organization_id).filter(Camera.id == camera_id).scalar()
        if owner and owner != own:
            raise ForbiddenError('Access denied to another organization')
    if request.endpoint in ('organizations_api.create_organization', 'organizations_api.update_organization',
                            'organizations_api.delete_organization', 'stats.visitor_count', 'stats.stats_overview'):
        raise ForbiddenError('Super administrator access required')
    request.admin_org_id = own


@lru_cache(maxsize=1)
def _tenant_models():
    """Models with an organization_id column; the mapper registry is fixed once the app has loaded."""
    return tuple(m.class_ for m in db.Model.registry.mappers if 'organization_id' in m.columns)


@event.listens_for(Session, 'do_orm_execute')
def _scope_queries(state):
    org_id = getattr(request, 'admin_org_id', None) if has_request_context() else None
    if not org_id or not (state.is_select or state.is_update or state.is_delete):
        return
    # Apply to joins, counts, subqueries and direct lookups, including aliased models.
    options = [with_loader_criteria(Organization, Organization.id == org_id,
                                    include_aliases=True, propagate_to_loaders=False)]
    for model in _tenant_models():
        if model is PushSubscription and state.execution_options.get('rebind_browser'):
            continue
        options.append(with_loader_criteria(model, model.organization_id == org_id,
                                            include_aliases=True, propagate_to_loaders=False))
    state.statement = state.statement.options(*options)


@event.listens_for(Session, 'before_flush')
def _scope_writes(session, flush_context, instances):
    org_id = getattr(request, 'admin_org_id', None) if has_request_context() else None
    if not org_id:
        return
    for row in session.new | session.dirty | session.deleted:
        if isinstance(row, Organization) and row.id != org_id:
            raise ForbiddenError('Access denied to another organization')
        if 'organization_id' in inspect(row).mapper.columns and row.organization_id != org_id:
            raise ForbiddenError('Cannot write outside your organization')
